# Docker Auto-Updater Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Docker-deployed management app with a modern light Web UI (port 3009) that lists local containers, monitors selected ones, schedules image checks (interval/cron), auto-recreates on updates, and notifies via Telegram.

**Architecture:** Single FastAPI process serves API + static UI, uses Docker SDK via mounted `docker.sock`, APScheduler for jobs, SQLite under `/data` for auth/history/settings. Update flow: pull → compare image IDs → rename old container → create/start new → remove old (rollback rename on failure).

**Tech Stack:** Python 3.12, FastAPI, uvicorn, docker, APScheduler, passlib[bcrypt], itsdangerous/PyJWT, httpx, SQLite, static HTML/CSS/JS (light theme).

**Spec:** `docs/superpowers/specs/2026-07-17-docker-updater-design.md`

---

## File Structure

```
docker容器自动更新/
├── app/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app, lifespan, static mount
│   ├── config.py               # env + paths
│   ├── db.py                   # SQLite schema + helpers
│   ├── auth.py                 # password hash, session token
│   ├── models.py               # pydantic request/response models
│   ├── docker_service.py       # list/inspect/pull/recreate
│   ├── updater.py              # check + update orchestration
│   ├── scheduler.py            # APScheduler wire-up
│   ├── telegram.py             # Bot notify
│   └── api/
│       ├── __init__.py
│       ├── deps.py             # auth dependency
│       ├── auth_routes.py
│       ├── containers.py
│       ├── monitors.py
│       ├── actions.py          # check/update
│       ├── history.py
│       └── settings.py
├── static/
│   ├── index.html
│   ├── css/app.css
│   └── js/app.js
├── tests/
│   ├── conftest.py
│   ├── test_auth.py
│   ├── test_db.py
│   ├── test_docker_service.py
│   ├── test_updater.py
│   ├── test_telegram.py
│   └── test_api.py
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .dockerignore
└── README.md
```

---

### Task 1: Project scaffold + dependencies

**Files:**
- Create: `requirements.txt`
- Create: `app/__init__.py`
- Create: `app/config.py`
- Create: `tests/conftest.py`
- Create: `.gitignore`

- [ ] **Step 1: Create requirements and gitignore**

```txt
# requirements.txt
fastapi==0.115.6
uvicorn[standard]==0.32.1
docker==7.1.0
apscheduler==3.10.4
passlib[bcrypt]==1.7.4
bcrypt==4.2.1
httpx==0.28.1
pydantic==2.10.3
python-multipart==0.0.17
itsdangerous==2.2.0
pytest==8.3.4
pytest-asyncio==0.24.0
```

```gitignore
# .gitignore
__pycache__/
*.py[cod]
.pytest_cache/
.venv/
venv/
data/
*.db
.env
```

- [ ] **Step 2: Create config module**

```python
# app/config.py
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "./data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "app.db"
SECRET_FILE = DATA_DIR / "secret.key"
PORT = int(os.environ.get("PORT", "3009"))
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SELF_CONTAINER_NAME = os.environ.get("SELF_CONTAINER_NAME", "docker-updater")
TZ = os.environ.get("TZ", "Asia/Shanghai")


def get_or_create_secret() -> str:
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text(encoding="utf-8").strip()
    import secrets

    key = secrets.token_hex(32)
    SECRET_FILE.write_text(key, encoding="utf-8")
    return key
```

```python
# app/__init__.py
# docker-updater package
```

```python
# tests/conftest.py
import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture()
def tmp_data(monkeypatch, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("DATA_DIR", str(data))
    monkeypatch.setenv("ADMIN_USER", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "testpass")
    # reload config paths after env set — tests import app modules after fixture
    return data
```

- [ ] **Step 3: Commit**

```bash
git add requirements.txt .gitignore app/__init__.py app/config.py tests/conftest.py
git commit -m "chore: scaffold project config and dependencies"
```

---

### Task 2: SQLite database layer

**Files:**
- Create: `app/db.py`
- Create: `tests/test_db.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_db.py
import importlib

from app import config, db


def test_init_creates_tables(tmp_data, monkeypatch):
    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    assert config.DB_PATH.exists()
    with db.connect() as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert "users" in tables
    assert "settings" in tables
    assert "monitors" in tables
    assert "history" in tables


def test_settings_roundtrip(tmp_data):
    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.set_setting("schedule.mode", "cron")
    assert db.get_setting("schedule.mode") == "cron"
    assert db.get_setting("missing", "default") == "default"


def test_monitor_crud(tmp_data):
    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.add_monitor("nginx")
    m = db.list_monitors()
    assert m[0]["name"] == "nginx"
    assert m[0]["enabled"] is True
    db.set_monitor_enabled("nginx", False)
    assert db.list_monitors()[0]["enabled"] is False
    db.remove_monitor("nginx")
    assert db.list_monitors() == []


def test_history_insert_and_list(tmp_data):
    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.add_history(
        container="nginx",
        image="nginx:latest",
        old_id="aaa",
        new_id="bbb",
        result="success",
        message="",
    )
    rows = db.list_history(limit=10)
    assert len(rows) == 1
    assert rows[0]["container"] == "nginx"
    assert rows[0]["result"] == "success"
```

- [ ] **Step 2: Run tests — expect fail**

```bash
cd "C:\Users\admin\Desktop\docker容器自动更新"
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pytest tests/test_db.py -v
```

Expected: FAIL (module `app.db` missing)

- [ ] **Step 3: Implement `app/db.py`**

```python
# app/db.py
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from app.config import DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS monitors (
                name TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                container TEXT NOT NULL,
                image TEXT,
                old_id TEXT,
                new_id TEXT,
                result TEXT NOT NULL,
                message TEXT
            );
            CREATE TABLE IF NOT EXISTS check_cache (
                name TEXT PRIMARY KEY,
                image TEXT,
                status TEXT,
                current_id TEXT,
                latest_id TEXT,
                checked_at TEXT
            );
            """
        )
        # defaults
        defaults = {
            "schedule.mode": "interval",
            "schedule.interval_hours": "6",
            "schedule.cron": "0 3 * * *",
            "telegram.enabled": "false",
            "telegram.bot_token": "",
            "telegram.chat_id": "",
            "prune_dangling": "false",
            "last_global_check": "",
        }
        for k, v in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v)
            )


def get_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    with connect() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def get_all_settings() -> dict[str, str]:
    with connect() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


def ensure_user(username: str, password_hash: str) -> None:
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM users WHERE username = ?", (username,)
        ).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO users(username, password_hash) VALUES (?, ?)",
                (username, password_hash),
            )


def get_user(username: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        row = conn.execute(
            "SELECT username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        return dict(row) if row else None


def update_password(username: str, password_hash: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (password_hash, username),
        )


def list_monitors() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT name, enabled FROM monitors ORDER BY name"
        ).fetchall()
        return [{"name": r["name"], "enabled": bool(r["enabled"])} for r in rows]


def add_monitor(name: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO monitors(name, enabled) VALUES (?, 1)", (name,)
        )


def remove_monitor(name: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM monitors WHERE name = ?", (name,))


def set_monitor_enabled(name: str, enabled: bool) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE monitors SET enabled = ? WHERE name = ?",
            (1 if enabled else 0, name),
        )


def add_history(
    container: str,
    image: str,
    old_id: str,
    new_id: str,
    result: str,
    message: str = "",
) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO history(ts, container, image, old_id, new_id, result, message) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (_utc_now(), container, image, old_id, new_id, result, message),
        )


def list_history(limit: int = 50) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, ts, container, image, old_id, new_id, result, message "
            "FROM history ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def set_check_cache(
    name: str,
    image: str,
    status: str,
    current_id: str,
    latest_id: str,
) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO check_cache(name, image, status, current_id, latest_id, checked_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET "
            "image=excluded.image, status=excluded.status, "
            "current_id=excluded.current_id, latest_id=excluded.latest_id, "
            "checked_at=excluded.checked_at",
            (name, image, status, current_id, latest_id, _utc_now()),
        )


def get_check_cache() -> dict[str, dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM check_cache").fetchall()
        return {r["name"]: dict(r) for r in rows}
```

- [ ] **Step 4: Run tests — expect pass**

```bash
.\.venv\Scripts\pytest tests/test_db.py -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add app/db.py tests/test_db.py
git commit -m "feat: add SQLite persistence layer"
```

---

### Task 3: Auth (hash + signed session)

**Files:**
- Create: `app/auth.py`
- Create: `tests/test_auth.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_auth.py
import importlib

from app import auth, config, db


def test_password_hash_verify(tmp_data):
    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(auth)
    h = auth.hash_password("secret")
    assert auth.verify_password("secret", h)
    assert not auth.verify_password("wrong", h)


def test_session_token_roundtrip(tmp_data):
    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(auth)
    token = auth.create_session_token("admin")
    assert auth.verify_session_token(token) == "admin"
    assert auth.verify_session_token("bad.token") is None
```

- [ ] **Step 2: Run — expect fail**

```bash
.\.venv\Scripts\pytest tests/test_auth.py -v
```

- [ ] **Step 3: Implement `app/auth.py`**

```python
# app/auth.py
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from passlib.context import CryptContext

from app.config import get_or_create_secret

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 days


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return pwd_context.verify(password, password_hash)


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_or_create_secret(), salt="session")


def create_session_token(username: str) -> str:
    return _serializer().dumps({"u": username})


def verify_session_token(token: str) -> str | None:
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE)
        return data.get("u")
    except (BadSignature, SignatureExpired):
        return None
```

- [ ] **Step 4: Run — expect pass; commit**

```bash
.\.venv\Scripts\pytest tests/test_auth.py -v
git add app/auth.py tests/test_auth.py
git commit -m "feat: add password hashing and session tokens"
```

---

### Task 4: Docker service (list + recreate) with mocks

**Files:**
- Create: `app/docker_service.py`
- Create: `tests/test_docker_service.py`

- [ ] **Step 1: Write failing tests using a fake container object**

```python
# tests/test_docker_service.py
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.docker_service import (
    build_host_config_kwargs,
    is_self_container,
    list_containers,
    pull_image,
    recreate_container,
)


def test_is_self_container():
    assert is_self_container("docker-updater") is True
    assert is_self_container("/docker-updater") is True
    assert is_self_container("nginx") is False


def test_list_containers_maps_fields():
    fake = MagicMock()
    c = MagicMock()
    c.name = "nginx"
    c.short_id = "abc123"
    c.status = "running"
    c.image.tags = ["nginx:latest"]
    c.image.id = "sha256:old"
    c.attrs = {"Config": {"Image": "nginx:latest"}}
    fake.containers.list.return_value = [c]
    with patch("app.docker_service.get_client", return_value=fake):
        rows = list_containers()
    assert rows[0]["name"] == "nginx"
    assert rows[0]["image"] == "nginx:latest"
    assert rows[0]["status"] == "running"
    assert rows[0]["is_self"] is False


def test_pull_image_returns_id():
    fake = MagicMock()
    img = MagicMock()
    img.id = "sha256:new"
    fake.images.pull.return_value = img
    with patch("app.docker_service.get_client", return_value=fake):
        assert pull_image("nginx:latest") == "sha256:new"


def test_recreate_uses_rename_strategy():
    fake = MagicMock()
    old = MagicMock()
    old.name = "nginx"
    old.image.id = "sha256:old"
    old.attrs = {
        "Config": {
            "Image": "nginx:latest",
            "Env": ["FOO=1"],
            "Cmd": ["nginx", "-g", "daemon off;"],
            "Entrypoint": None,
            "WorkingDir": "",
            "User": "",
            "Labels": {},
        },
        "HostConfig": {
            "Binds": ["/data:/data:rw"],
            "PortBindings": {"80/tcp": [{"HostPort": "8080"}]},
            "RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0},
            "NetworkMode": "bridge",
            "Privileged": False,
            "Devices": None,
            "CapAdd": None,
            "CapDrop": None,
            "ExtraHosts": None,
            "Dns": None,
        },
        "NetworkSettings": {
            "Networks": {
                "bridge": {"IPAMConfig": None, "Aliases": None, "Links": None}
            }
        },
    }
    new = MagicMock()
    new.id = "newid"
    new.image.id = "sha256:new"
    fake.containers.get.return_value = old
    fake.containers.create.return_value = new
    fake.images.get.return_value = MagicMock(id="sha256:new")

    with patch("app.docker_service.get_client", return_value=fake):
        result = recreate_container("nginx")

    old.rename.assert_called()
    fake.containers.create.assert_called()
    new.start.assert_called()
    old.remove.assert_called()
    assert result["success"] is True
```

- [ ] **Step 2: Implement `app/docker_service.py`**

```python
# app/docker_service.py
from __future__ import annotations

import logging
from typing import Any, Optional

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
    # pull may return Image or list
    if isinstance(img, list):
        img = img[0]
    return img.id


def image_id(image: str) -> str:
    return get_client().images.get(image).id


def build_host_config_kwargs(host_config: dict) -> dict[str, Any]:
    """Map inspect HostConfig to create kwargs subset."""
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
    if host_config.get("NetworkMode") and host_config["NetworkMode"] not in (
        "default",
        "bridge",
    ):
        # custom network mode (e.g. container:xxx or host)
        if host_config["NetworkMode"] == "host":
            kwargs["network_mode"] = "host"
    return kwargs


def recreate_container(name: str) -> dict[str, Any]:
    """Rename-old → create/start-new → remove-old; rollback rename on failure."""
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
    # ensure backup name free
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
        "ports": None,
    }
    hc = build_host_config_kwargs(host_config)
    # docker-py prefers ports= for published ports via host_config
    create_kwargs.update(hc)

    if primary_network and primary_network not in ("bridge", "host", "none"):
        create_kwargs["network"] = primary_network

    try:
        new = client.containers.create(**create_kwargs)
        # attach extra networks
        for net_name in networks[1:]:
            try:
                net = client.networks.get(net_name)
                net.connect(new)
            except DockerException as e:
                log.warning("attach network %s failed: %s", net_name, e)
        new.start()
        old.remove(force=True)
        return {
            "success": True,
            "old_id": old_image_id,
            "new_id": new.image.id if hasattr(new, "image") else new_image_id,
            "image": image,
        }
    except Exception as e:
        log.exception("recreate failed for %s", name)
        # rollback: remove failed new if any, rename backup back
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
        return {"success": False, "error": str(e), "old_id": old_image_id, "image": image}


def prune_dangling_images() -> None:
    get_client().images.prune(filters={"dangling": True})
```

- [ ] **Step 3: Run tests; fix until pass; commit**

```bash
.\.venv\Scripts\pytest tests/test_docker_service.py -v
git add app/docker_service.py tests/test_docker_service.py
git commit -m "feat: docker list/pull/recreate with rename rollback"
```

---

### Task 5: Updater orchestration + Telegram

**Files:**
- Create: `app/telegram.py`
- Create: `app/updater.py`
- Create: `tests/test_telegram.py`
- Create: `tests/test_updater.py`

- [ ] **Step 1: Telegram tests + impl**

```python
# tests/test_telegram.py
from unittest.mock import MagicMock, patch

from app.telegram import send_message


def test_send_message_skips_when_disabled():
    with patch("app.telegram.db.get_setting", side_effect=lambda k, d=None: {
        "telegram.enabled": "false",
        "telegram.bot_token": "t",
        "telegram.chat_id": "1",
    }.get(k, d)):
        assert send_message("hi") is False


def test_send_message_posts():
    with patch("app.telegram.db.get_setting", side_effect=lambda k, d=None: {
        "telegram.enabled": "true",
        "telegram.bot_token": "tok",
        "telegram.chat_id": "42",
    }.get(k, d)), patch("app.telegram.httpx.Client") as Client:
        client = MagicMock()
        Client.return_value.__enter__.return_value = client
        client.post.return_value = MagicMock(status_code=200)
        assert send_message("hello") is True
        client.post.assert_called()
```

```python
# app/telegram.py
import logging

import httpx

from app import db

log = logging.getLogger(__name__)


def send_message(text: str) -> bool:
    enabled = (db.get_setting("telegram.enabled") or "false").lower() == "true"
    token = db.get_setting("telegram.bot_token") or ""
    chat_id = db.get_setting("telegram.chat_id") or ""
    if not enabled or not token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(url, json={"chat_id": chat_id, "text": text})
            r.raise_for_status()
            return True
    except Exception as e:
        log.error("telegram send failed: %s", e)
        return False
```

- [ ] **Step 2: Updater tests + impl**

```python
# tests/test_updater.py
import importlib
from unittest.mock import patch

from app import config, db, updater


def _prep(tmp_data):
    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.add_monitor("nginx")


def test_check_container_up_to_date(tmp_data):
    _prep(tmp_data)
    importlib.reload(updater)
    with patch("app.updater.docker_service.get_container") as gc, patch(
        "app.updater.docker_service.pull_image", return_value="sha256:same"
    ), patch("app.updater.docker_service._image_ref", return_value="nginx:latest"):
        c = gc.return_value
        c.image.id = "sha256:same"
        c.name = "nginx"
        result = updater.check_container("nginx", auto_update=False)
    assert result["status"] == "up_to_date"


def test_check_container_updates_when_new(tmp_data):
    _prep(tmp_data)
    importlib.reload(updater)
    with patch("app.updater.docker_service.get_container") as gc, patch(
        "app.updater.docker_service.pull_image", return_value="sha256:new"
    ), patch(
        "app.updater.docker_service._image_ref", return_value="nginx:latest"
    ), patch(
        "app.updater.docker_service.recreate_container",
        return_value={
            "success": True,
            "old_id": "sha256:old",
            "new_id": "sha256:new",
            "image": "nginx:latest",
        },
    ) as rec, patch("app.updater.send_message"):
        c = gc.return_value
        c.image.id = "sha256:old"
        c.name = "nginx"
        result = updater.check_container("nginx", auto_update=True)
    assert result["status"] == "updated"
    rec.assert_called_once_with("nginx")
```

```python
# app/updater.py
from __future__ import annotations

import logging
from typing import Any, Optional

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
        return {"name": name, "status": "up_to_date", "image": image}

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
        db.set_check_cache(
            name, image, "up_to_date", result.get("new_id", latest_id), result.get("new_id", latest_id)
        )
        send_message(
            f"✅ Updated\nContainer: {name}\nImage: {image}\n"
            f"{result.get('old_id', '')[:12]} → {result.get('new_id', '')[:12]}"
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
    from datetime import datetime, timezone

    db.set_setting("last_global_check", datetime.now(timezone.utc).isoformat())
    updated = sum(1 for r in results if r.get("status") == "updated")
    failed = sum(1 for r in results if r.get("status") == "failed")
    send_message(
        f"🔎 Check finished\nMonitored: {len(names)}\nUpdated: {updated}\nFailed: {failed}"
    )
    return results
```

- [ ] **Step 3: Run tests; commit**

```bash
.\.venv\Scripts\pytest tests/test_telegram.py tests/test_updater.py -v
git add app/telegram.py app/updater.py tests/test_telegram.py tests/test_updater.py
git commit -m "feat: check/update orchestration and Telegram notify"
```

---

### Task 6: Scheduler

**Files:**
- Create: `app/scheduler.py`

- [ ] **Step 1: Implement scheduler module**

```python
# app/scheduler.py
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app import db
from app.updater import check_all

log = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def _job():
    log.info("scheduled check starting")
    try:
        check_all(auto_update=True, only_enabled=True)
    except Exception:
        log.exception("scheduled check failed")


def reload_schedule() -> None:
    scheduler.remove_all_jobs()
    mode = db.get_setting("schedule.mode") or "interval"
    if mode == "cron":
        expr = db.get_setting("schedule.cron") or "0 3 * * *"
        parts = expr.split()
        if len(parts) != 5:
            log.error("invalid cron: %s", expr)
            return
        minute, hour, day, month, day_of_week = parts
        trigger = CronTrigger(
            minute=minute,
            hour=hour,
            day=day,
            month=month,
            day_of_week=day_of_week,
        )
    else:
        hours = int(db.get_setting("schedule.interval_hours") or "6")
        trigger = IntervalTrigger(hours=max(1, hours))
    scheduler.add_job(_job, trigger=trigger, id="global_check", replace_existing=True)
    log.info("schedule reloaded mode=%s", mode)


def start() -> None:
    if not scheduler.running:
        scheduler.start()
    reload_schedule()


def shutdown() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
```

- [ ] **Step 2: Commit**

```bash
git add app/scheduler.py
git commit -m "feat: APScheduler interval/cron reload"
```

---

### Task 7: FastAPI routes + main

**Files:**
- Create: `app/models.py`
- Create: `app/api/deps.py`
- Create: `app/api/auth_routes.py`
- Create: `app/api/containers.py`
- Create: `app/api/monitors.py`
- Create: `app/api/actions.py`
- Create: `app/api/history.py`
- Create: `app/api/settings.py`
- Create: `app/api/__init__.py`
- Create: `app/main.py`
- Create: `tests/test_api.py`

- [ ] **Step 1: Implement models, deps, routes, main**

```python
# app/models.py
from typing import Optional

from pydantic import BaseModel, Field


class LoginBody(BaseModel):
    username: str
    password: str


class MonitorBody(BaseModel):
    name: str
    enabled: bool = True


class MonitorPatch(BaseModel):
    enabled: bool


class CheckBody(BaseModel):
    name: Optional[str] = None
    auto_update: bool = True


class SettingsBody(BaseModel):
    schedule_mode: Optional[str] = Field(None, pattern="^(interval|cron)$")
    interval_hours: Optional[int] = Field(None, ge=1, le=168)
    cron: Optional[str] = None
    telegram_enabled: Optional[bool] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    prune_dangling: Optional[bool] = None
    new_password: Optional[str] = None
```

```python
# app/api/deps.py
from fastapi import Cookie, HTTPException, status

from app.auth import verify_session_token

COOKIE_NAME = "session"


def require_user(session: str | None = Cookie(default=None, alias=COOKIE_NAME)) -> str:
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not logged in")
    user = verify_session_token(session)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session")
    return user
```

```python
# app/api/auth_routes.py
from fastapi import APIRouter, HTTPException, Response

from app import db
from app.api.deps import COOKIE_NAME, require_user
from app.auth import create_session_token, hash_password, verify_password
from app.models import LoginBody

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/login")
def login(body: LoginBody, response: Response):
    user = db.get_user(body.username)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="invalid credentials")
    token = create_session_token(body.username)
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return {"ok": True, "username": body.username}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me")
def me(user: str = __import__("fastapi").Depends(require_user)):
    return {"username": user}
```

Fix `me` to use proper Depends import in real file:

```python
from fastapi import APIRouter, Depends, HTTPException, Response
...
@router.get("/me")
def me(user: str = Depends(require_user)):
    return {"username": user}
```

```python
# app/api/containers.py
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
```

```python
# app/api/monitors.py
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
```

```python
# app/api/actions.py
from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_user
from app.docker_service import is_self_container
from app.models import CheckBody
from app.updater import check_all, check_container

router = APIRouter(prefix="/api", tags=["actions"])


@router.post("/check")
def check(body: CheckBody, _user: str = Depends(require_user)):
    if body.name:
        if is_self_container(body.name):
            raise HTTPException(400, "cannot check/update self")
        return check_container(body.name, auto_update=body.auto_update)
    return {"results": check_all(auto_update=body.auto_update)}


@router.post("/update/{name}")
def update(name: str, _user: str = Depends(require_user)):
    if is_self_container(name):
        raise HTTPException(400, "cannot update self")
    return check_container(name, auto_update=True)
```

```python
# app/api/history.py
from fastapi import APIRouter, Depends

from app import db
from app.api.deps import require_user

router = APIRouter(prefix="/api", tags=["history"])


@router.get("/history")
def history(limit: int = 50, _user: str = Depends(require_user)):
    return {"items": db.list_history(limit=min(limit, 200))}
```

```python
# app/api/settings.py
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
        db.set_setting("telegram.enabled", "true" if body.telegram_enabled else "false")
    if body.telegram_bot_token is not None and body.telegram_bot_token != "":
        db.set_setting("telegram.bot_token", body.telegram_bot_token)
    if body.telegram_chat_id is not None:
        db.set_setting("telegram.chat_id", body.telegram_chat_id)
    if body.prune_dangling is not None:
        db.set_setting("prune_dangling", "true" if body.prune_dangling else "false")
    if body.new_password:
        if len(body.new_password) < 6:
            raise HTTPException(400, "password too short")
        db.update_password(user, hash_password(body.new_password))
    reload_schedule()
    return {"ok": True}
```

```python
# app/api/__init__.py
# api package
```

```python
# app/main.py
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.auth import hash_password
from app.config import ADMIN_PASSWORD, ADMIN_USER, PORT
from app.api import actions, auth_routes, containers, history, monitors, settings
from app.scheduler import shutdown as scheduler_shutdown
from app.scheduler import start as scheduler_start

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)
STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if not ADMIN_PASSWORD:
        log.warning("ADMIN_PASSWORD empty — set env for initial password")
    pwd = ADMIN_PASSWORD or "admin"
    db.ensure_user(ADMIN_USER, hash_password(pwd))
    scheduler_start()
    yield
    scheduler_shutdown()


app = FastAPI(title="Docker Updater", lifespan=lifespan)
app.include_router(auth_routes.router)
app.include_router(containers.router)
app.include_router(monitors.router)
app.include_router(actions.router)
app.include_router(history.router)
app.include_router(settings.router)

if STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
```

- [ ] **Step 2: API smoke tests with TestClient + mocks**

```python
# tests/test_api.py
import importlib
from unittest.mock import patch

from fastapi.testclient import TestClient


def _client(tmp_data, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_data))
    monkeypatch.setenv("ADMIN_PASSWORD", "testpass")
    from app import config, db, main

    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(main)
    return TestClient(main.app)


def test_login_and_containers(tmp_data, monkeypatch):
    with patch("app.scheduler.start"), patch("app.scheduler.shutdown"), patch(
        "app.docker_service.list_containers",
        return_value=[
            {
                "id": "1",
                "name": "nginx",
                "image": "nginx:latest",
                "image_id": "sha",
                "status": "running",
                "is_self": False,
            }
        ],
    ):
        c = _client(tmp_data, monkeypatch)
        r = c.post("/api/login", json={"username": "admin", "password": "testpass"})
        assert r.status_code == 200
        r = c.get("/api/containers")
        assert r.status_code == 200
        assert r.json()["items"][0]["name"] == "nginx"
```

- [ ] **Step 3: Run pytest; fix imports/lifespan until pass; commit**

```bash
.\.venv\Scripts\pytest tests/ -v
git add app tests/test_api.py
git commit -m "feat: FastAPI routes auth containers monitors actions"
```

---

### Task 8: Modern light Web UI

**Files:**
- Create: `static/index.html`
- Create: `static/css/app.css`
- Create: `static/js/app.js`

- [ ] **Step 1: Build light-theme SPA shell**

Requirements for UI (must match spec §4.0):

- Default **light** theme: page bg `#f4f6fb`, cards white, soft shadow, 12–16px radius
- Primary indigo `#4f46e5`
- Status badges: running green, exited gray, update amber, failed red
- Layout: left sidebar (Dashboard / Containers / History / Settings) + main content
- Login: centered card on soft gradient
- Dashboard: 4 stat cards + recent history + primary “Check now”
- Containers table: name, image, status badge, monitor toggle, check/update buttons
- Confirm modal before update
- Toast notifications
- Empty states
- Responsive: sidebar collapses on narrow screens

Implement in three files only (no build step). Use `fetch` with `credentials: 'include'`.

Key `app.js` API helpers:

```javascript
async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (res.status === 401) {
    showLogin();
    throw new Error("unauthorized");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}
```

Pages switch via sidebar without full reload.

- [ ] **Step 2: Manual visual check**

```bash
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 3009
```

Open `http://127.0.0.1:3009` — login card, dashboard cards, light theme must look polished.

- [ ] **Step 3: Commit**

```bash
git add static/
git commit -m "feat: modern light management UI"
```

---

### Task 9: Docker image + compose + README

**Files:**
- Create: `Dockerfile`
- Create: `docker-compose.yml`
- Create: `.dockerignore`
- Create: `README.md`

- [ ] **Step 1: Dockerfile**

```dockerfile
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=3009

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static

EXPOSE 3009
VOLUME ["/data"]

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
```

```dockerignore
.venv
.git
data
__pycache__
tests
docs
*.md
.pytest_cache
```

```yaml
# docker-compose.yml
services:
  docker-updater:
    build: .
    container_name: docker-updater
    ports:
      - "3009:3009"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
      - updater-data:/data
    environment:
      - ADMIN_USER=admin
      - ADMIN_PASSWORD=change-me
      - TZ=Asia/Shanghai
      - SELF_CONTAINER_NAME=docker-updater
    restart: unless-stopped

volumes:
  updater-data:
```

```markdown
# Docker 容器自动更新管理器

带浅色 Web 管理界面的 Docker 容器定时检测与自动更新工具。

## 快速启动

```bash
# 修改 docker-compose.yml 中的 ADMIN_PASSWORD
docker compose up -d --build
```

浏览器打开: http://localhost:3009

## 功能

- 登录鉴权
- 查看本机容器
- 自定义监控名单
- 间隔 / Cron 定时检查镜像
- 有更新自动重建容器（保留卷与常见配置）
- Telegram 通知

## Telegram

1. 找 @BotFather 创建 Bot，拿到 Token  
2. 获取 Chat ID  
3. 在 Web「设置」中填写并启用  

## 注意

- 需要挂载 `docker.sock`
- 默认不会更新名为 `docker-updater` 的自身容器
```

- [ ] **Step 2: Build and run**

```bash
docker compose up -d --build
docker compose ps
curl -s -o NUL -w "%{http_code}" http://127.0.0.1:3009/
```

Expected: container up, HTTP 200

- [ ] **Step 3: Commit**

```bash
git add Dockerfile docker-compose.yml .dockerignore README.md
git commit -m "chore: add Docker packaging and README"
```

---

### Task 10: End-to-end hardening pass

- [ ] **Step 1: Run full test suite**

```bash
.\.venv\Scripts\pytest tests/ -v
```

Expected: all PASS

- [ ] **Step 2: Fix any recreate kwargs issues found against real Docker**

If `containers.create` rejects kwargs, adjust `build_host_config_kwargs` / create call to use `host_config=client.api.create_host_config(...)` pattern. Add a regression unit test for the chosen approach.

- [ ] **Step 3: Verify acceptance checklist from spec §11**

1. Login at :3009  
2. List + monitor  
3. interval + cron settings reload schedule  
4. Update path (manual trigger on a test container if available)  
5. TG optional smoke (if token provided)  
6. Self not updatable  
7. Restart keeps data volume  
8. Light UI polish check  

- [ ] **Step 4: Final commit if fixes needed**

```bash
git add -A
git commit -m "fix: harden recreate and E2E acceptance"
```

---

## Spec coverage check

| Spec item | Task |
|-----------|------|
| Web login | 3, 7, 8 |
| Dashboard / container list | 7, 8 |
| Custom monitors | 2, 7, 8 |
| Interval + cron | 6, 7, 8 |
| Pull + compare + auto recreate | 4, 5 |
| Rename rollback safety | 4 |
| No self-update | 4, 5, 7 |
| Telegram | 5, 7, 8 |
| Port 3009 + compose | 9 |
| Light modern UI | 8 |
| SQLite persistence | 2 |
| History | 2, 7, 8 |
| Prune dangling optional | 5, 7 |

## Placeholder / consistency review

- No TBD left in tasks  
- Session cookie name `session` consistent across deps and login  
- Settings keys `schedule.mode` etc. consistent  
- Self name `docker-updater` via `SELF_CONTAINER_NAME`  

---

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-17-docker-updater.md`.

**Two execution options:**

1. **Subagent-Driven (recommended)** — fresh subagent per task, review between tasks  
2. **Inline Execution** — this session, batch with checkpoints  

Which approach?
