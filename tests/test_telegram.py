from unittest.mock import MagicMock, patch

from app.telegram import send_message


def test_send_message_skips_when_disabled():
    with patch(
        "app.telegram.db.get_setting",
        side_effect=lambda k, d=None: {
            "telegram.enabled": "false",
            "telegram.bot_token": "t",
            "telegram.chat_id": "1",
        }.get(k, d),
    ):
        assert send_message("hi") is False


def test_send_message_posts():
    with patch(
        "app.telegram.db.get_setting",
        side_effect=lambda k, d=None: {
            "telegram.enabled": "true",
            "telegram.bot_token": "tok",
            "telegram.chat_id": "42",
        }.get(k, d),
    ), patch("app.telegram.httpx.Client") as Client:
        client = MagicMock()
        Client.return_value.__enter__.return_value = client
        client.post.return_value = MagicMock(status_code=200, raise_for_status=lambda: None)
        assert send_message("hello") is True
        client.post.assert_called()
