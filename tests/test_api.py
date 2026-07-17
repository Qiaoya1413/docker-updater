import importlib
from unittest.mock import patch

from fastapi.testclient import TestClient


def test_login_and_containers(tmp_data, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_data))
    monkeypatch.setenv("ADMIN_PASSWORD", "testpass")
    monkeypatch.setenv("ADMIN_USER", "admin")

    from app import auth, config, db

    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(auth)
    db.init_db()
    db.ensure_user("admin", auth.hash_password("testpass"))

    with patch("app.main.scheduler_start"), patch(
        "app.main.scheduler_shutdown"
    ), patch(
        "app.api.containers.list_containers",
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
        import app.main as main

        importlib.reload(main)
        with TestClient(main.app) as c:
            r = c.post(
                "/api/login", json={"username": "admin", "password": "testpass"}
            )
            assert r.status_code == 200
            r = c.get("/api/containers")
            assert r.status_code == 200
            assert r.json()["items"][0]["name"] == "nginx"
