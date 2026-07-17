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
