import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from app.config import DB_PATH

VALID_TAG_STRATEGIES = {"auto", "newest"}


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


def _normalize_tag_strategy(value: Optional[str]) -> str:
    s = (value or "auto").strip().lower()
    return s if s in VALID_TAG_STRATEGIES else "auto"


def _ensure_monitor_schema(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(monitors)").fetchall()}
    if "tag_strategy" not in cols:
        conn.execute(
            "ALTER TABLE monitors ADD COLUMN tag_strategy TEXT NOT NULL DEFAULT 'auto'"
        )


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
                enabled INTEGER NOT NULL DEFAULT 1,
                tag_strategy TEXT NOT NULL DEFAULT 'auto'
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
        _ensure_monitor_schema(conn)
        defaults = {
            "schedule.mode": "interval",
            "schedule.interval_hours": "6",
            "schedule.cron": "0 3 * * *",
            "telegram.enabled": "false",
            "telegram.bot_token": "",
            "telegram.chat_id": "",
            "prune_dangling": "false",
            "upgrade_version_tags": "true",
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
        _ensure_monitor_schema(conn)
        rows = conn.execute(
            "SELECT name, enabled, tag_strategy FROM monitors ORDER BY name"
        ).fetchall()
        return [
            {
                "name": r["name"],
                "enabled": bool(r["enabled"]),
                "tag_strategy": _normalize_tag_strategy(r["tag_strategy"]),
            }
            for r in rows
        ]


def get_monitor(name: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        _ensure_monitor_schema(conn)
        row = conn.execute(
            "SELECT name, enabled, tag_strategy FROM monitors WHERE name = ?",
            (name,),
        ).fetchone()
        if not row:
            return None
        return {
            "name": row["name"],
            "enabled": bool(row["enabled"]),
            "tag_strategy": _normalize_tag_strategy(row["tag_strategy"]),
        }


def add_monitor(name: str, tag_strategy: str = "auto") -> None:
    strategy = _normalize_tag_strategy(tag_strategy)
    with connect() as conn:
        _ensure_monitor_schema(conn)
        conn.execute(
            "INSERT OR IGNORE INTO monitors(name, enabled, tag_strategy) VALUES (?, 1, ?)",
            (name, strategy),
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


def set_monitor_tag_strategy(name: str, tag_strategy: str) -> None:
    strategy = _normalize_tag_strategy(tag_strategy)
    with connect() as conn:
        _ensure_monitor_schema(conn)
        conn.execute(
            "UPDATE monitors SET tag_strategy = ? WHERE name = ?",
            (strategy, name),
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
