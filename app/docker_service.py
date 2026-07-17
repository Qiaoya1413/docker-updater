from __future__ import annotations

import logging
from typing import Any

import docker
from docker.errors import DockerException, NotFound

from app.config import SELF_CONTAINER_NAME

log = logging.getLogger(__name__)
_client = None


def get_client():
    global _client
    if _client is None:
        _client = docker.from_env()
    return _client


def is_self_container(name: str) -> bool:
    n = name.lstrip("/")
    return n == SELF_CONTAINER_NAME


def _image_ref(container) -> str:
    tags = getattr(container.image, "tags", None) or []
    if tags:
        return tags[0]
    return container.attrs.get("Config", {}).get("Image", "")


def list_containers() -> list[dict[str, Any]]:
    client = get_client()
    out = []
    for c in client.containers.list(all=True):
        name = c.name.lstrip("/")
        out.append(
            {
                "id": c.short_id,
                "name": name,
                "image": _image_ref(c),
                "image_id": c.image.id,
                "status": c.status,
                "is_self": is_self_container(name),
            }
        )
    out.sort(key=lambda x: x["name"])
    return out


def get_container(name: str):
    return get_client().containers.get(name)


def pull_image(image: str) -> str:
    client = get_client()
    img = client.images.pull(image)
    if isinstance(img, list):
        img = img[0]
    return img.id


def image_id(image: str) -> str:
    return get_client().images.get(image).id


def build_host_config_kwargs(host_config: dict) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if host_config.get("Binds"):
        kwargs["binds"] = host_config["Binds"]
    if host_config.get("PortBindings"):
        kwargs["port_bindings"] = host_config["PortBindings"]
    rp = host_config.get("RestartPolicy") or {}
    if rp.get("Name"):
        kwargs["restart_policy"] = rp
    if host_config.get("Privileged"):
        kwargs["privileged"] = True
    if host_config.get("Devices"):
        kwargs["devices"] = host_config["Devices"]
    if host_config.get("CapAdd"):
        kwargs["cap_add"] = host_config["CapAdd"]
    if host_config.get("CapDrop"):
        kwargs["cap_drop"] = host_config["CapDrop"]
    if host_config.get("ExtraHosts"):
        kwargs["extra_hosts"] = host_config["ExtraHosts"]
    if host_config.get("Dns"):
        kwargs["dns"] = host_config["Dns"]
    if host_config.get("NetworkMode") == "host":
        kwargs["network_mode"] = "host"
    return kwargs


def recreate_container(name: str) -> dict[str, Any]:
    if is_self_container(name):
        return {"success": False, "error": "refusing to update self container"}

    client = get_client()
    old = client.containers.get(name)
    attrs = old.attrs
    config = attrs["Config"]
    host_config = attrs["HostConfig"]
    image = config.get("Image") or _image_ref(old)
    old_image_id = old.image.id
    new_image_id = client.images.get(image).id

    networks = list((attrs.get("NetworkSettings") or {}).get("Networks") or {}.keys())
    primary_network = networks[0] if networks else None

    backup_name = f"{name}__old_updater"
    try:
        dead = client.containers.get(backup_name)
        dead.remove(force=True)
    except NotFound:
        pass

    old.stop(timeout=30)
    old.rename(backup_name)

    create_kwargs: dict[str, Any] = {
        "image": image,
        "name": name,
        "environment": config.get("Env"),
        "command": config.get("Cmd"),
        "entrypoint": config.get("Entrypoint"),
        "working_dir": config.get("WorkingDir") or None,
        "user": config.get("User") or None,
        "labels": config.get("Labels") or {},
        "detach": True,
    }
    create_kwargs.update(build_host_config_kwargs(host_config))

    if primary_network and primary_network not in ("bridge", "host", "none"):
        create_kwargs["network"] = primary_network

    try:
        new = client.containers.create(**create_kwargs)
        for net_name in networks[1:]:
            try:
                net = client.networks.get(net_name)
                net.connect(new)
            except DockerException as e:
                log.warning("attach network %s failed: %s", net_name, e)
        new.start()
        old.remove(force=True)
        try:
            refreshed = client.containers.get(name)
            new_id = refreshed.image.id
        except Exception:
            new_id = new_image_id
        return {
            "success": True,
            "old_id": old_image_id,
            "new_id": new_id,
            "image": image,
        }
    except Exception as e:
        log.exception("recreate failed for %s", name)
        try:
            failed = client.containers.get(name)
            failed.remove(force=True)
        except Exception:
            pass
        try:
            backup = client.containers.get(backup_name)
            backup.rename(name)
            backup.start()
        except Exception as re:
            log.error("rollback failed: %s", re)
        return {
            "success": False,
            "error": str(e),
            "old_id": old_image_id,
            "image": image,
        }


def prune_dangling_images() -> None:
    get_client().images.prune(filters={"dangling": True})
