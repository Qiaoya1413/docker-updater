from fastapi import APIRouter, Depends, HTTPException

from app import db
from app.api.deps import require_user
from app.docker_service import is_self_container
from app.models import MonitorBody, MonitorPatch

router = APIRouter(prefix="/api", tags=["monitors"])


@router.get("/monitors")
def get_monitors(_user: str = Depends(require_user)):
    return {"items": db.list_monitors()}


@router.post("/monitors")
def add(body: MonitorBody, _user: str = Depends(require_user)):
    if is_self_container(body.name):
        raise HTTPException(400, "cannot monitor self container")
    db.add_monitor(body.name)
    if not body.enabled:
        db.set_monitor_enabled(body.name, False)
    return {"ok": True}


@router.delete("/monitors/{name}")
def remove(name: str, _user: str = Depends(require_user)):
    db.remove_monitor(name)
    return {"ok": True}


@router.patch("/monitors/{name}")
def patch(name: str, body: MonitorPatch, _user: str = Depends(require_user)):
    db.set_monitor_enabled(name, body.enabled)
    return {"ok": True}
