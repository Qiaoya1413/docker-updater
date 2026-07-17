import importlib
from unittest.mock import patch


def _prep(tmp_data, monkeypatch):
    from app import config, db

    importlib.reload(config)
    importlib.reload(db)
    db.init_db()
    db.add_monitor("nginx")


def test_check_container_up_to_date(tmp_data, monkeypatch):
    _prep(tmp_data, monkeypatch)
    from app import updater

    importlib.reload(updater)
    with patch("app.updater.docker_service.get_container") as gc, patch(
        "app.updater.docker_service.pull_image", return_value="sha256:same"
    ), patch(
        "app.updater.docker_service._image_ref", return_value="nginx:latest"
    ):
        c = gc.return_value
        c.image.id = "sha256:same"
        c.name = "nginx"
        result = updater.check_container("nginx", auto_update=False)
    assert result["status"] == "up_to_date"


def test_check_container_updates_when_new(tmp_data, monkeypatch):
    _prep(tmp_data, monkeypatch)
    from app import updater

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
