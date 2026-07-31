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
    db.add_monitor(body.name, tag_strategy=body.tag_strategy)
    if not body.enabled:
        db.set_monitor_enabled(body.name, False)
    if body.tag_strategy:
        db.set_monitor_tag_strategy(body.name, body.tag_strategy)
    return {"ok": True}


@router.delete("/monitors/{name}")
def remove(name: str, _user: str = Depends(require_user)):
    db.remove_monitor(name)
    return {"ok": True}


@router.patch("/monitors/{name}")
def patch(name: str, body: MonitorPatch, _user: str = Depends(require_user)):
    mon = db.get_monitor(name)
    if not mon:
        # allow enabling by creating first? keep old behavior: only update existing
        # but UI always POSTs before patch for new monitors
        if body.enabled is None and body.tag_strategy is None:
            raise HTTPException(404, "monitor not found")
        if body.enabled is not None or body.tag_strategy is not None:
            # if monitor missing and only patch, 404
            raise HTTPException(404, "monitor not found")
    if body.enabled is not None:
        db.set_monitor_enabled(name, body.enabled)
    if body.tag_strategy is not None:
        db.set_monitor_tag_strategy(name, body.tag_strategy)
    return {"ok": True, "item": db.get_monitor(name)}
