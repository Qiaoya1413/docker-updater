from fastapi import APIRouter, Depends, HTTPException

from app import db
from app.api.deps import require_user
from app.auth import hash_password
from app.models import SettingsBody
from app.scheduler import reload_schedule

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/settings")
def get_settings(_user: str = Depends(require_user)):
    s = db.get_all_settings()
    token = s.get("telegram.bot_token") or ""
    masked = ("*" * max(0, len(token) - 4) + token[-4:]) if token else ""
    return {
        "schedule_mode": s.get("schedule.mode"),
        "interval_hours": int(s.get("schedule.interval_hours") or 6),
        "cron": s.get("schedule.cron"),
        "telegram_enabled": (s.get("telegram.enabled") or "false").lower() == "true",
        "telegram_bot_token_masked": masked,
        "telegram_chat_id": s.get("telegram.chat_id") or "",
        "prune_dangling": (s.get("prune_dangling") or "false").lower() == "true",
        "upgrade_version_tags": (
            s.get("upgrade_version_tags") or "true"
        ).lower()
        == "true",
    }


@router.put("/settings")
def put_settings(body: SettingsBody, user: str = Depends(require_user)):
    if body.schedule_mode is not None:
        db.set_setting("schedule.mode", body.schedule_mode)
    if body.interval_hours is not None:
        db.set_setting("schedule.interval_hours", str(body.interval_hours))
    if body.cron is not None:
        db.set_setting("schedule.cron", body.cron.strip())
    if body.telegram_enabled is not None:
        db.set_setting(
            "telegram.enabled", "true" if body.telegram_enabled else "false"
        )
    if body.telegram_bot_token is not None and body.telegram_bot_token != "":
        db.set_setting("telegram.bot_token", body.telegram_bot_token)
    if body.telegram_chat_id is not None:
        db.set_setting("telegram.chat_id", body.telegram_chat_id)
    if body.prune_dangling is not None:
        db.set_setting(
            "prune_dangling", "true" if body.prune_dangling else "false"
        )
    if body.upgrade_version_tags is not None:
        db.set_setting(
            "upgrade_version_tags",
            "true" if body.upgrade_version_tags else "false",
        )
    if body.new_password:
        if len(body.new_password) < 6:
            raise HTTPException(400, "password too short")
        db.update_password(user, hash_password(body.new_password))
    reload_schedule()
    return {"ok": True}
