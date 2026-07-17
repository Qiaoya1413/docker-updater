from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from app import db
from app import docker_service
from app.docker_service import is_self_container
from app.telegram import send_message

log = logging.getLogger(__name__)


def check_container(name: str, auto_update: bool = True) -> dict[str, Any]:
    if is_self_container(name):
        return {"name": name, "status": "skipped", "message": "self container"}

    try:
        c = docker_service.get_container(name)
    except Exception as e:
        db.add_history(name, "", "", "", "failed", f"container not found: {e}")
        return {"name": name, "status": "failed", "message": str(e)}

    image = docker_service._image_ref(c)
    current_id = c.image.id
    try:
        latest_id = docker_service.pull_image(image)
    except Exception as e:
        db.set_check_cache(name, image, "pull_failed", current_id, "")
        db.add_history(name, image, current_id, "", "failed", f"pull failed: {e}")
        send_message(f"❌ Pull failed\nContainer: {name}\nImage: {image}\n{e}")
        return {"name": name, "status": "failed", "message": str(e)}

    if latest_id == current_id:
        db.set_check_cache(name, image, "up_to_date", current_id, latest_id)
        # Always record: "no history" made users think the check never ran.
        db.add_history(
            name,
            image,
            current_id,
            latest_id,
            "up_to_date",
            "image id unchanged after pull (same tag is already latest)",
        )
        return {
            "name": name,
            "status": "up_to_date",
            "image": image,
            "old_id": current_id,
            "new_id": latest_id,
            "message": "same image id after pull; tag has no newer digest",
        }

    db.set_check_cache(name, image, "update_available", current_id, latest_id)
    if not auto_update:
        return {
            "name": name,
            "status": "update_available",
            "image": image,
            "old_id": current_id,
            "new_id": latest_id,
        }

    result = docker_service.recreate_container(name)
    if result.get("success"):
        db.add_history(
            name,
            image,
            result.get("old_id", current_id),
            result.get("new_id", latest_id),
            "success",
            "",
        )
        new_id = result.get("new_id", latest_id)
        db.set_check_cache(name, image, "up_to_date", new_id, new_id)
        send_message(
            f"✅ Updated\nContainer: {name}\nImage: {image}\n"
            f"{str(result.get('old_id', ''))[:12]} → {str(new_id)[:12]}"
        )
        if (db.get_setting("prune_dangling") or "false").lower() == "true":
            try:
                docker_service.prune_dangling_images()
            except Exception as e:
                log.warning("prune failed: %s", e)
        return {"name": name, "status": "updated", "image": image}

    err = result.get("error", "unknown")
    db.add_history(name, image, current_id, latest_id, "failed", err)
    send_message(f"❌ Update failed\nContainer: {name}\nImage: {image}\n{err}")
    return {"name": name, "status": "failed", "message": err}


def check_all(auto_update: bool = True, only_enabled: bool = True) -> list[dict[str, Any]]:
    monitors = db.list_monitors()
    names = [m["name"] for m in monitors if m["enabled"] or not only_enabled]
    results = []
    for name in names:
        results.append(check_container(name, auto_update=auto_update))
    db.set_setting("last_global_check", datetime.now(timezone.utc).isoformat())
    updated = sum(1 for r in results if r.get("status") == "updated")
    failed = sum(1 for r in results if r.get("status") == "failed")
    send_message(
        f"🔎 Check finished\nMonitored: {len(names)}\nUpdated: {updated}\nFailed: {failed}"
    )
    return results
