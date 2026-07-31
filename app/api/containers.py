from fastapi import APIRouter, Depends

from app import db
from app.api.deps import require_user
from app.docker_service import list_containers

router = APIRouter(prefix="/api", tags=["containers"])


@router.get("/containers")
def containers(_user: str = Depends(require_user)):
    monitors = {m["name"]: m for m in db.list_monitors()}
    cache = db.get_check_cache()
    rows = list_containers()
    for r in rows:
        m = monitors.get(r["name"])
        r["monitored"] = m is not None
        r["monitor_enabled"] = bool(m["enabled"]) if m else False
        r["tag_strategy"] = m.get("tag_strategy", "auto") if m else "auto"
        c = cache.get(r["name"])
        r["update_status"] = c["status"] if c else "unknown"
        r["checked_at"] = c.get("checked_at") if c else None
    return {"items": rows}


@router.get("/dashboard")
def dashboard(_user: str = Depends(require_user)):
    items = list_containers()
    monitors = db.list_monitors()
    cache = db.get_check_cache()
    running = sum(1 for i in items if i["status"] == "running")
    pending = sum(1 for v in cache.values() if v.get("status") == "update_available")
    return {
        "total": len(items),
        "running": running,
        "monitored": len(monitors),
        "pending_updates": pending,
        "last_global_check": db.get_setting("last_global_check") or "",
        "recent_history": db.list_history(limit=8),
    }
