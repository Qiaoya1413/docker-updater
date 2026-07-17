from unittest.mock import MagicMock, patch

from docker.errors import NotFound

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


def test_build_host_config_kwargs_maps_binds_and_ports():
    kwargs = build_host_config_kwargs(
        {
            "Binds": ["/data:/data:rw"],
            "PortBindings": {"80/tcp": [{"HostPort": "8080"}]},
            "RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0},
            "NetworkMode": "bridge",
        }
    )
    assert kwargs["binds"] == ["/data:/data:rw"]
    assert kwargs["port_bindings"]["80/tcp"][0]["HostPort"] == "8080"
    assert kwargs["restart_policy"]["Name"] == "unless-stopped"
    assert "network_mode" not in kwargs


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


def test_recreate_uses_api_host_config():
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
            "ExposedPorts": {"80/tcp": {}},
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
    new.image.id = "sha256:new"
    fake.api.create_host_config.return_value = {"Binds": ["/data:/data:rw"]}
    fake.api.create_container.return_value = {"Id": "newcid"}
    fake.images.get.return_value = MagicMock(id="sha256:new")

    calls = {"n": 0}

    def get2(n):
        calls["n"] += 1
        if n == "nginx__old_updater":
            raise NotFound("x")
        if calls["n"] == 1:
            return old
        return new

    fake.containers.get.side_effect = get2

    with patch("app.docker_service.get_client", return_value=fake):
        result = recreate_container("nginx")

    old.rename.assert_called()
    fake.api.create_host_config.assert_called()
    hc_call = fake.api.create_host_config.call_args.kwargs
    assert "binds" in hc_call
    assert "port_bindings" in hc_call
    fake.api.create_container.assert_called()
    create_kwargs = fake.api.create_container.call_args.kwargs
    assert "host_config" in create_kwargs
    assert "binds" not in create_kwargs
    assert "port_bindings" not in create_kwargs
    fake.api.start.assert_called_with("newcid")
    old.remove.assert_called()
    assert result["success"] is True
