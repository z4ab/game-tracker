"""Every error response has the form {"detail": "..."}."""
import logging

import pymysql
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .db import DatabaseUnavailable

log = logging.getLogger("app")

# Lost connection (2006, 2013), lock wait timeout (1205), deadlock (1213): worth retrying.
TRANSIENT = {1205, 1213, 2006, 2013}


def error_response(status, detail, headers=None, **extra):
    return JSONResponse({"detail": detail, **extra}, status_code=status, headers=headers)


def unavailable():
    return error_response(503, "The service is busy or unavailable. Please try again shortly.",
                          headers={"Retry-After": "5"})


def unexpected(request_id):
    return error_response(500, f"Something went wrong on our side (request id {request_id}).",
                          request_id=request_id)


def validation_failed(request, exc):
    fields = {}
    for error in exc.errors():
        location = error["loc"]
        if error["type"] == "json_invalid":
            name, message = "body", "Invalid JSON"
        else:
            # ("body", "username") -> "username"; a missing body is just "body".
            name = ".".join(str(part) for part in location[1:]) or str(location[0])
            message = error["msg"].removeprefix("Value error, ")
        fields.setdefault(name, message)
    detail = "; ".join(f"{name}: {message}" for name, message in fields.items())
    return error_response(422, detail, fields=fields)


def http_error(request, exc):
    return error_response(exc.status_code, exc.detail, headers=exc.headers)


def database_unavailable(request, exc):
    log.warning("database unavailable: %s", exc)
    return unavailable()


def operational_error(request, exc):
    if exc.args and exc.args[0] in TRANSIENT:
        log.warning("transient database error: %s", exc)
        return unavailable()
    raise exc  # a real bug: the request middleware turns it into a 500


def install(app):
    app.add_exception_handler(RequestValidationError, validation_failed)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(DatabaseUnavailable, database_unavailable)
    app.add_exception_handler(pymysql.err.OperationalError, operational_error)
