"""Liveness, readiness and the settings the frontend needs before anyone logs in."""
import logging

import pymysql
from fastapi import APIRouter, HTTPException, Request

from .. import db, migrate

log = logging.getLogger("app")
router = APIRouter()


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/ready")
def ready():
    try:
        with db.connection() as conn:
            waiting = migrate.pending(conn)
    except (db.DatabaseUnavailable, pymysql.MySQLError) as err:
        log.warning("not ready: %s", err)
        raise HTTPException(503, "The database is unavailable.")
    if waiting:
        raise HTTPException(503, "Database migrations are pending.")
    return {"status": "ok"}


@router.get("/config")
def config(request: Request):
    settings = request.app.state.settings
    return {"registration_enabled": settings.registration_enabled, "demo_enabled": settings.demo_enabled}
