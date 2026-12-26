"""The FastAPI application: `uvicorn app.main:app`."""
import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import db, errors, security
from .config import load_settings
from .routers import auth, catalog, health, me

log = logging.getLogger("app")


def setup_logging():
    if not log.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    # uvicorn's access log includes query strings; RequestLog below replaces it.
    logging.getLogger("uvicorn.access").disabled = True


class RequestLog:
    """Gives each request an id, logs it, and turns unexpected errors into a 500."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid.uuid4().hex[:12]
        scope.setdefault("state", {})["request_id"] = request_id
        # The raw path is still percent-encoded, so it cannot forge extra log lines.
        path = (scope.get("raw_path") or scope["path"].encode()).split(b"?")[0].decode("latin-1")
        status = None
        started = time.perf_counter()

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message["headers"] = [*message.get("headers", []), (b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            log.exception("unhandled error request_id=%s", request_id)
            if status is not None:
                raise  # the response has already started
            await errors.unexpected(request_id)(scope, receive, send_with_id)
        finally:
            log.info("%s %s %s %.0fms request_id=%s", scope["method"], path, status,
                     (time.perf_counter() - started) * 1000, request_id)


@asynccontextmanager
async def lifespan(app):
    yield
    db.close()


def create_app(settings=None):
    settings = settings or load_settings()
    setup_logging()
    db.configure(settings)
    docs = not settings.production
    app = FastAPI(title="Game Tracker", lifespan=lifespan, redoc_url=None,
                  docs_url="/api/docs" if docs else None,
                  openapi_url="/api/openapi.json" if docs else None)
    app.state.settings = settings
    errors.install(app)
    app.add_middleware(security.OriginCheck, public_origin=settings.public_origin)
    app.add_middleware(RequestLog)  # added last, so it is outermost and logs refusals too
    for router in (health.router, catalog.router, auth.router, me.router):
        app.include_router(router, prefix="/api")
    return app


app = create_app()
