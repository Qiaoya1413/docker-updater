from unittest.mock import MagicMock, patch

from app.docker_service import (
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
    fake.containers.get.side_effect = [
        __import__("docker").errors.NotFound("no backup"),
        old,
        new,
    ]
    # first get backup fails, then get old in recreate already done...
    # simplify: get always returns old first calls then new
    def get_side_effect(n):
        if n == "nginx__old_updater":
            raise __import__("docker").errors.NotFound("x")
        if n == "nginx":
            # after create, refreshed container
            return new
        return old

    fake.containers.get.side_effect = get_side_effect
    # But recreate first calls get(name) for old
    calls = {"n": 0}

    def get2(n):
        calls["n"] += 1
        if n == "nginx__old_updater":
            raise __import__("docker").errors.NotFound("x")
        if calls["n"] == 1:
            return old
        return new

    fake.containers.get.side_effect = get2
    fake.containers.create.return_value = new
    fake.images.get.return_value = MagicMock(id="sha256:new")

    with patch("app.docker_service.get_client", return_value=fake):
        result = recreate_container("nginx")

    old.rename.assert_called()
    fake.containers.create.assert_called()
    new.start.assert_called()
    old.remove.assert_called()
    assert result["success"] is True
