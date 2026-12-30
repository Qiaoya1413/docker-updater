import importlib
from unittest.mock import patch

from fastapi import FastAPI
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
            page = c.get("/")
            version = c.get("/api/version").json()["version"]
            assert page.headers["Cache-Control"] == "no-cache"
            assert f'/static/js/app.js?v={version}"' in page.text
            assert f'/static/css/app.css?v={version}"' in page.text
            assert "data-custom-tag" in c.get(f"/static/js/app.js?v={version}").text

            r = c.post(
                "/api/login", json={"username": "admin", "password": "testpass"}
            )
            assert r.status_code == 200
            r = c.get("/api/containers")
            assert r.status_code == 200
            assert r.json()["items"][0]["name"] == "nginx"


def test_update_with_explicit_tag(tmp_data):
    from app import config, db, updater
    from app.api.actions import router
    from app.api.deps import require_user

    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.set_setting("prune_dangling", "true")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_user] = lambda: "admin"
    client = TestClient(app)

    with (
        patch.object(updater.docker_service, "get_container") as get_container,
        patch.object(updater.docker_service, "pull_image") as pull,
        patch.object(
            updater.docker_service, "recreate_container", return_value={"success": True}
        ) as recreate,
        patch.object(updater, "send_message"),
        patch.object(updater.docker_service, "prune_dangling_images") as prune,
    ):
        container = get_container.return_value
        container.attrs = {"Config": {"Image": "registry.example:5000/team/app:latest"}}
        container.image.tags = ["another-repo:latest"]
        container.image.id = "sha256:same"

        bad = client.post("/api/update/demo", json={"target_tag": "other/app:dev"})
        assert bad.status_code == 422
        pull.assert_not_called()

        payload = {"target_tag": "Dev-20261226-4"}
        target = "registry.example:5000/team/app:Dev-20261226-4"
        pull.side_effect = RuntimeError("tag unavailable")
        failed = client.post("/api/update/demo", json=payload)
        assert failed.json()["status"] == "failed"
        recreate.assert_not_called()
        prune.assert_not_called()

        pull.reset_mock(side_effect=True)
        pull.return_value = "sha256:same"
        response = client.post("/api/update/demo", json=payload)
        assert response.status_code == 200
        assert response.json()["status"] == "updated"
        pull.assert_called_once_with(target)
        recreate.assert_called_once_with("demo", image=target)
        prune.assert_called_once_with()
        assert db.get_monitor("demo") is None
