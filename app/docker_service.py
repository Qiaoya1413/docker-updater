from __future__ import annotations

import logging
import threading
from typing import Any

import docker
from docker.errors import DockerException, NotFound

from app.config import SELF_CONTAINER_NAME

log = logging.getLogger(__name__)
_client = None
_recreate_locks_guard = threading.Lock()
_recreate_locks: dict[str, threading.Lock] = {}


def _lock_for(name: str) -> threading.Lock:
    key = name.lstrip("/")
    with _recreate_locks_guard:
        if key not in _recreate_locks:
            _recreate_locks[key] = threading.Lock()
        return _recreate_locks[key]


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
    """Args for client.api.create_host_config (not containers.create)."""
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
    if host_config.get("Runtime"):
        kwargs["runtime"] = host_config["Runtime"]
    if host_config.get("ShmSize"):
        kwargs["shm_size"] = host_config["ShmSize"]
    if host_config.get("NanoCpus"):
        kwargs["nano_cpus"] = host_config["NanoCpus"]
    if host_config.get("Memory"):
        kwargs["mem_limit"] = host_config["Memory"]
    if host_config.get("MemorySwap") is not None:
        kwargs["memswap_limit"] = host_config["MemorySwap"]
    if host_config.get("CpuShares"):
        kwargs["cpu_shares"] = host_config["CpuShares"]
    if host_config.get("PidMode"):
        kwargs["pid_mode"] = host_config["PidMode"]
    if host_config.get("IpcMode"):
        kwargs["ipc_mode"] = host_config["IpcMode"]
    if host_config.get("Sysctls"):
        kwargs["sysctls"] = host_config["Sysctls"]
    if host_config.get("SecurityOpt"):
        kwargs["security_opt"] = host_config["SecurityOpt"]
    if host_config.get("GroupAdd"):
        kwargs["group_add"] = host_config["GroupAdd"]
    if host_config.get("Ulimits"):
        kwargs["ulimits"] = host_config["Ulimits"]
    if host_config.get("LogConfig"):
        lc = host_config["LogConfig"]
        if lc.get("Type"):
            kwargs["log_config"] = {"type": lc["Type"], "config": lc.get("Config") or {}}
    return kwargs


def _exposed_ports(config: dict) -> list[str] | None:
    exposed = config.get("ExposedPorts") or {}
    if not exposed:
        return None
    return list(exposed.keys())


def recreate_container(name: str, image: str | None = None) -> dict[str, Any]:
    if is_self_container(name):
        return {"success": False, "error": "refusing to update self container"}

    with _lock_for(name):
        return _recreate_container_locked(name, image)


def _recreate_container_locked(name: str, image: str | None = None) -> dict[str, Any]:
    client = get_client()
    old = client.containers.get(name)
    attrs = old.attrs
    config = attrs["Config"]
    host_config = attrs["HostConfig"]
    image = image or config.get("Image") or _image_ref(old)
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

    try:
        old.stop(timeout=30)
    except NotFound:
        return {"success": False, "error": f"container disappeared during update: {name}"}
    except DockerException as e:
        log.warning("stop %s: %s", name, e)
    try:
        old.rename(backup_name)
    except NotFound:
        return {"success": False, "error": f"container disappeared during rename: {name}"}

    hc_kwargs = build_host_config_kwargs(host_config)
    # custom network: prefer network= on create; avoid forcing bridge network_mode
    if primary_network and primary_network not in ("bridge", "host", "none"):
        hc_kwargs.pop("network_mode", None)

    host_cfg = client.api.create_host_config(**hc_kwargs)

    create_kwargs: dict[str, Any] = {
        "image": image,
        "name": name,
        "environment": config.get("Env"),
        "command": config.get("Cmd"),
        "entrypoint": config.get("Entrypoint"),
        "working_dir": config.get("WorkingDir") or None,
        "user": config.get("User") or None,
        "labels": config.get("Labels") or {},
        "host_config": host_cfg,
    }
    ports = _exposed_ports(config)
    if ports:
        create_kwargs["ports"] = ports

    if primary_network and primary_network not in ("bridge", "host", "none"):
        create_kwargs["networking_config"] = client.api.create_networking_config(
            {primary_network: client.api.create_endpoint_config()}
        )

    try:
        # Low-level create is reliable with host_config object
        resp = client.api.create_container(**create_kwargs)
        new_id = resp.get("Id")
        for net_name in networks[1:]:
            try:
                net = client.networks.get(net_name)
                net.connect(new_id)
            except DockerException as e:
                log.warning("attach network %s failed: %s", net_name, e)
        client.api.start(new_id)
        old.remove(force=True)
        try:
            refreshed = client.containers.get(name)
            image_new = refreshed.image.id
        except Exception:
            image_new = new_image_id
        return {
            "success": True,
            "old_id": old_image_id,
            "new_id": image_new,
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
    result = get_client().images.prune(filters={"dangling": True})
    log.info(
        "Dangling image cleanup complete: %d image(s) deleted, %d bytes reclaimed",
        sum("Deleted" in item for item in (result.get("ImagesDeleted") or [])),
        result.get("SpaceReclaimed", 0),
    )
