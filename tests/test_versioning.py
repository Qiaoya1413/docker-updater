from app.versioning import (
    max_semver_tag,
    parse_image_ref,
    prefer_target_image,
)


def test_parse_image_ref():
    assert parse_image_ref("nginx:latest") == ("nginx", "latest")
    assert parse_image_ref("xia1307/cloud189-auto-save-pro:1.1.24") == (
        "xia1307/cloud189-auto-save-pro",
        "1.1.24",
    )
    assert parse_image_ref("ghcr.io/org/app:1.2.3") == ("ghcr.io/org/app", "1.2.3")


def test_max_semver_picks_newer():
    tags = ["1.1.22", "1.1.24", "1.2.0", "latest", "test-0.1"]
    assert max_semver_tag(tags, "1.1.24") == "1.2.0"
    assert max_semver_tag(tags, "1.2.0") is None


def test_prefer_target_image_upgrades_version_tag():
    cur = "xia1307/cloud189-auto-save-pro:1.1.24"
    tags = ["1.1.24", "1.1.25", "latest"]
    assert prefer_target_image(cur, tags) == "xia1307/cloud189-auto-save-pro:1.1.25"


def test_prefer_target_keeps_latest():
    cur = "nginx:latest"
    assert prefer_target_image(cur, ["1.0.0", "latest"]) == "nginx:latest"
