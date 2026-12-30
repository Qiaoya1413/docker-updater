import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.api import actions, auth_routes, containers, history, monitors, settings
from app.auth import hash_password
from app.config import ADMIN_PASSWORD, ADMIN_USER
from app.scheduler import shutdown as scheduler_shutdown
from app.scheduler import start as scheduler_start

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)
STATIC = Path(__file__).resolve().parent.parent / "static"
ROOT = Path(__file__).resolve().parent.parent


def _app_version() -> str:
    import os

    env_v = os.environ.get("APP_VERSION")
    if env_v:
        return env_v
    vf = ROOT / "VERSION"
    if vf.exists():
        return vf.read_text(encoding="utf-8").strip()
    return "0.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if not ADMIN_PASSWORD:
        log.warning("ADMIN_PASSWORD empty — using default 'admin' (change it!)")
    pwd = ADMIN_PASSWORD or "admin"
    db.ensure_user(ADMIN_USER, hash_password(pwd))
    scheduler_start()
    yield
    scheduler_shutdown()


app = FastAPI(title="Docker Updater", version=_app_version(), lifespan=lifespan)
app.include_router(auth_routes.router)
app.include_router(containers.router)
app.include_router(monitors.router)
app.include_router(actions.router)
app.include_router(history.router)
app.include_router(settings.router)

if STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.get("/api/version")
def version():
    return {"version": _app_version()}


@app.get("/")
def index():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(
        html.replace("__ASSET_VERSION__", quote(_app_version(), safe="")),
        headers={"Cache-Control": "no-cache"},
    )
