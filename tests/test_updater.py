import importlib
from unittest.mock import patch

from docker.errors import NotFound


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
    ), patch(
        "app.updater.resolve_target_image", return_value=("nginx:latest", "")
    ):
        c = gc.return_value
        c.image.id = "sha256:same"
        c.name = "nginx"
        result = updater.check_container("nginx", auto_update=False)
    assert result["status"] == "up_to_date"


def test_check_container_removes_missing_monitor(tmp_data, monkeypatch):
    _prep(tmp_data, monkeypatch)
    from app import db, updater

    importlib.reload(updater)
    with patch(
        "app.updater.docker_service.get_container",
        side_effect=NotFound("No such container: nginx"),
    ), patch("app.updater.send_message") as send:
        result = updater.check_container("nginx", auto_update=False)

    assert result["status"] == "removed"
    assert db.get_monitor("nginx") is None
    send.assert_not_called()


def test_check_container_updates_when_new(tmp_data, monkeypatch):
    _prep(tmp_data, monkeypatch)
    from app import updater

    importlib.reload(updater)
    with patch("app.updater.docker_service.get_container") as gc, patch(
        "app.updater.docker_service.pull_image", return_value="sha256:new"
    ), patch(
        "app.updater.docker_service._image_ref", return_value="nginx:latest"
    ), patch(
        "app.updater.resolve_target_image", return_value=("nginx:latest", "")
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
    rec.assert_called_once_with("nginx", image="nginx:latest")


def test_check_container_version_tag_upgrade(tmp_data, monkeypatch):
    _prep(tmp_data, monkeypatch)
    from app import updater

    importlib.reload(updater)
    with patch("app.updater.docker_service.get_container") as gc, patch(
        "app.updater.docker_service.pull_image", return_value="sha256:new"
    ), patch(
        "app.updater.docker_service._image_ref",
        return_value="xia1307/cloud189-auto-save-pro:1.1.24",
    ), patch(
        "app.updater.resolve_target_image",
        return_value=(
            "xia1307/cloud189-auto-save-pro:1.1.25",
            "version tag upgrade 1.1.24 → 1.1.25",
        ),
    ), patch(
        "app.updater.docker_service.recreate_container",
        return_value={
            "success": True,
            "old_id": "sha256:old",
            "new_id": "sha256:new",
            "image": "xia1307/cloud189-auto-save-pro:1.1.25",
        },
    ) as rec, patch("app.updater.send_message"):
        c = gc.return_value
        c.image.id = "sha256:old"
        result = updater.check_container("cloud189pro", auto_update=True)
    assert result["status"] == "updated"
    rec.assert_called_once_with(
        "cloud189pro", image="xia1307/cloud189-auto-save-pro:1.1.25"
    )


def test_check_container_newest_tag_upgrade(tmp_data, monkeypatch):
    _prep(tmp_data, monkeypatch)
    from app import db, updater
    import importlib

    importlib.reload(updater)
    db.set_monitor_tag_strategy("nginx", "newest")
    with patch("app.updater.docker_service.get_container") as gc, patch(
        "app.updater.docker_service.pull_image", return_value="sha256:new"
    ), patch(
        "app.updater.docker_service._image_ref",
        return_value="example/app:casby-20260712-1",
    ), patch(
        "app.updater.resolve_target_image",
        return_value=(
            "example/app:casby-20260731-3",
            "newest tag upgrade casby-20260712-1 → casby-20260731-3",
        ),
    ), patch(
        "app.updater.docker_service.recreate_container",
        return_value={
            "success": True,
            "old_id": "sha256:old",
            "new_id": "sha256:new",
            "image": "example/app:casby-20260731-3",
        },
    ) as rec, patch("app.updater.send_message"):
        c = gc.return_value
        c.image.id = "sha256:old"
        result = updater.check_container("nginx", auto_update=True)
    assert result["status"] == "updated"
    rec.assert_called_once_with("nginx", image="example/app:casby-20260731-3")


def test_resolve_target_image_newest(tmp_data, monkeypatch):
    _prep(tmp_data, monkeypatch)
    from app import updater
    import importlib

    importlib.reload(updater)
    with patch(
        "app.updater.registry.list_tag_infos",
        return_value=[
            {"name": "casby-20260712-1", "last_updated": None},
            {"name": "casby-20260731-3", "last_updated": None},
            {"name": "latest", "last_updated": None},
        ],
    ):
        target, note = updater.resolve_target_image(
            "example/app:casby-20260712-1", tag_strategy="newest"
        )
    assert target == "example/app:casby-20260731-3"
    assert "newest" in note


def test_resolve_target_image_date_like_auto_fallback(tmp_data, monkeypatch):
    """casby-YYYYMMDD-N under auto should jump to newer build without explicit newest."""
    _prep(tmp_data, monkeypatch)
    from app import updater
    import importlib

    importlib.reload(updater)
    with patch(
        "app.updater.registry.list_tags",
        return_value=["casby-20260731-3", "casby-20260731-4", "latest"],
    ), patch(
        "app.updater.registry.list_tag_infos",
        return_value=[
            {"name": "casby-20260731-3", "last_updated": None},
            {"name": "casby-20260731-4", "last_updated": None},
            {"name": "latest", "last_updated": None},
        ],
    ):
        target, note = updater.resolve_target_image(
            "ghcr.io/1307super/cloud115-auto-save:casby-20260731-3",
            tag_strategy="auto",
        )
    assert target.endswith(":casby-20260731-4")
    assert "newest" in note
