from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from docker.errors import NotFound

from app import db
from app import docker_service
from app import registry
from app.docker_service import is_self_container
from app.telegram import send_message
from app.versioning import (
    is_date_like_tag,
    is_floating_tag,
    parse_image_ref,
    prefer_target_image,
)

log = logging.getLogger(__name__)


def _upgrade_version_tags_enabled() -> bool:
    return (db.get_setting("upgrade_version_tags") or "true").lower() == "true"


def _monitor_tag_strategy(name: str) -> str:
    mon = db.get_monitor(name)
    if not mon:
        return "auto"
    return mon.get("tag_strategy") or "auto"


def resolve_target_image(
    current_image: str,
    tag_strategy: str = "auto",
) -> tuple[str, str]:
    """Return (target_image, note). note explains version jump if any.

    Strategies:
    - newest: always pick newest non-floating tag by time/date
    - auto: semver upgrade when possible; date-like tags (casby-YYYYMMDD-N)
      automatically fall back to newest-by-time so builds like -3 -> -4 work
    """
    repo, tag = parse_image_ref(current_image)
    strategy = (tag_strategy or "auto").lower()
    if strategy not in ("auto", "newest"):
        strategy = "auto"

    if is_floating_tag(tag):
        return current_image, ""

    def _newest_jump() -> tuple[str, str]:
        infos = registry.list_tag_infos(current_image)
        target = prefer_target_image(current_image, infos, strategy="newest")
        t_repo, t_tag = parse_image_ref(target)
        if t_tag != tag:
            return target, f"newest tag upgrade {tag} -> {t_tag}"
        return f"{repo}:{tag}" if repo else current_image, ""

    if strategy == "newest":
        return _newest_jump()

    # auto
    if _upgrade_version_tags_enabled():
        tags = registry.list_tags(current_image)
        target = prefer_target_image(current_image, tags, strategy="auto")
        t_repo, t_tag = parse_image_ref(target)
        if t_tag != tag:
            return target, f"version tag upgrade {tag} -> {t_tag}"

    # Non-semver date-like tags cannot use semver; fall back to newest-by-time.
    if is_date_like_tag(tag):
        return _newest_jump()

    return current_image if ":" in current_image else f"{repo}:{tag}", ""


def check_container(
    name: str,
    auto_update: bool = True,
    tag_strategy: Optional[str] = None,
) -> dict[str, Any]:
    # Keep the entry point used by the installed source updater extension.
    return check_container_image(name, auto_update, tag_strategy)


def check_container_image(
    name: str,
    auto_update: bool = True,
    tag_strategy: Optional[str] = None,
    *,
    target_tag: Optional[str] = None,
) -> dict[str, Any]:
    if is_self_container(name):
        return {"name": name, "status": "skipped", "message": "self container"}

    try:
        c = docker_service.get_container(name)
    except NotFound:
        db.remove_monitor(name)
        return {
            "name": name,
            "status": "removed",
            "message": "container not found; monitor removed",
        }
    except Exception as e:
        db.add_history(name, "", "", "", "failed", f"container not found: {e}")
        send_message(
            f"❌ 监控失败\n容器: {name}\n原因: 容器不存在或无法访问\n{e}"
        )
        return {"name": name, "status": "failed", "message": str(e)}

    current_image = docker_service._image_ref(c)
    current_id = c.image.id

    if target_tag is not None:
        configured_image = c.attrs.get("Config", {}).get("Image", "")
        if (
            not configured_image
            or configured_image.startswith("sha256:")
            or configured_image == current_id.removeprefix("sha256:")
        ):
            return {
                "name": name,
                "status": "failed",
                "message": "container does not have a configured image repository",
            }
        current_image = configured_image
        repo, old_tag = parse_image_ref(current_image)
        target_image = f"{repo}:{target_tag}"
        upgrade_note = f"selected tag {old_tag} -> {target_tag}"
        strategy = "custom"
    else:
        strategy = (tag_strategy or _monitor_tag_strategy(name) or "auto").lower()
        if strategy not in ("auto", "newest"):
            strategy = "auto"
        target_image, upgrade_note = resolve_target_image(
            current_image, tag_strategy=strategy
        )
    try:
        latest_id = docker_service.pull_image(target_image)
    except Exception as e:
        db.set_check_cache(name, current_image, "pull_failed", current_id, "")
        db.add_history(
            name, current_image, current_id, "", "failed", f"pull failed: {e}"
        )
        send_message(
            f"❌ 监控失败\n容器: {name}\n镜像: {target_image}\n原因: 拉取失败\n{e}"
        )
        return {"name": name, "status": "failed", "message": str(e)}

    same_image_ref = target_image == current_image or (
        (target_tag is None or "@" not in current_image)
        and parse_image_ref(target_image) == parse_image_ref(current_image)
    )
    if latest_id == current_id and same_image_ref:
        msg = (
            f"already on {parse_image_ref(target_image)[1]} "
            f"(strategy={strategy}, image id unchanged)"
        )
        db.set_check_cache(name, current_image, "up_to_date", current_id, latest_id)
        db.add_history(
            name,
            current_image,
            current_id,
            latest_id,
            "up_to_date",
            msg,
        )
        return {
            "name": name,
            "status": "up_to_date",
            "image": current_image,
            "target_image": target_image,
            "old_id": current_id,
            "new_id": latest_id,
            "message": msg,
            "tag_strategy": strategy,
        }

    db.set_check_cache(name, target_image, "update_available", current_id, latest_id)
    if not auto_update:
        return {
            "name": name,
            "status": "update_available",
            "image": current_image,
            "target_image": target_image,
            "old_id": current_id,
            "new_id": latest_id,
            "message": upgrade_note or "new image available",
            "tag_strategy": strategy,
        }

    result = docker_service.recreate_container(name, image=target_image)
    if result.get("success"):
        msg = upgrade_note or f"updated to {target_image}"
        db.add_history(
            name,
            target_image,
            result.get("old_id", current_id),
            result.get("new_id", latest_id),
            "success",
            msg,
        )
        new_id = result.get("new_id", latest_id)
        db.set_check_cache(name, target_image, "up_to_date", new_id, new_id)
        send_message(
            f"✅ 更新成功\n容器: {name}\n镜像: {target_image}\n{str(result.get('old_id', ''))[:12]} -> {str(new_id)[:12]}"
        )
        if (db.get_setting("prune_dangling") or "false").lower() == "true":
            try:
                docker_service.prune_dangling_images()
            except Exception as e:
                log.warning("prune failed: %s", e)
        return {
            "name": name,
            "status": "updated",
            "image": target_image,
            "from_image": current_image,
            "message": msg,
            "tag_strategy": strategy,
        }

    err = result.get("error", "unknown")
    db.add_history(name, target_image, current_id, latest_id, "failed", err)
    send_message(f"❌ 监控失败\n容器: {name}\n镜像: {target_image}\n原因: 更新失败\n{err}")
    return {"name": name, "status": "failed", "message": err, "tag_strategy": strategy}


def check_all(
    auto_update: bool = True, only_enabled: bool = True
) -> list[dict[str, Any]]:
    monitors = db.list_monitors()
    names = [m["name"] for m in monitors if m["enabled"] or not only_enabled]
    results = []
    for name in names:
        results.append(check_container(name, auto_update=auto_update))
    db.set_setting("last_global_check", datetime.now(timezone.utc).isoformat())
    # 定时/全局检查不再发汇总 TG；仅各容器失败时单独通知
    return results
