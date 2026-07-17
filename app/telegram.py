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
