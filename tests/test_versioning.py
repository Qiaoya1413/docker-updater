from app.versioning import (
    tag_family,
    is_date_like_tag,
    max_newest_tag,
    max_semver_tag,
    parse_image_ref,
    parse_tag_datetime,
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


def test_parse_tag_datetime_from_custom_tags():
    d1 = parse_tag_datetime("casby-20260731-3")
    d2 = parse_tag_datetime("v0.1.0-alpha_20260712-2")
    assert d1 is not None and d1.year == 2026 and d1.month == 7 and d1.day == 31
    assert d2 is not None and d2.day == 12
    assert d1 > d2


def test_max_newest_tag_by_embedded_date():
    tags = [
        "casby-20260712-1",
        "casby-20260731-3",
        "casby-20260730-9",
        "latest",
        "v0.1.0-alpha_20260712-2",
    ]
    assert max_newest_tag(tags, "casby-20260712-1") == "casby-20260731-3"
    assert max_newest_tag(tags, "casby-20260731-3") is None


def test_max_newest_tag_uses_registry_time():
    tags = [
        {"name": "build-a", "last_updated": "2026-07-01T00:00:00Z"},
        {"name": "build-b", "last_updated": "2026-07-20T12:00:00Z"},
        {"name": "latest", "last_updated": "2026-07-30T00:00:00Z"},
    ]
    assert max_newest_tag(tags, "build-a") == "build-b"


def test_prefer_target_newest_strategy():
    cur = "example/app:casby-20260712-1"
    tags = ["casby-20260712-1", "casby-20260731-3", "latest"]
    assert (
        prefer_target_image(cur, tags, strategy="newest")
        == "example/app:casby-20260731-3"
    )


def test_is_date_like_tag():
    assert is_date_like_tag("casby-20260731-4")
    assert is_date_like_tag("v0.1.0-alpha_20260712-2")
    assert not is_date_like_tag("1.2.3")
    assert not is_date_like_tag("latest")


def test_prefer_auto_keeps_semver_path():
    cur = "xia1307/cloud189-auto-save-pro:1.1.24"
    tags = ["1.1.24", "1.1.25", "latest"]
    assert prefer_target_image(cur, tags, strategy="auto") == "xia1307/cloud189-auto-save-pro:1.1.25"


def test_tag_family_extracts_prefix():
    assert tag_family("casby-20260731-4") == "casby"
    assert tag_family("emby-20260731-4") == "emby"
    assert tag_family("v0.1.0-alpha_20260712-2") == "v0.1.0-alpha"


def test_max_newest_prefers_same_family():
    tags = [
        "casby-20260731-3",
        "casby-20260731-4",
        "emby-20260801-1",  # newer date but different family
        "latest",
    ]
    # stay on casby line when casby still has a newer build
    assert max_newest_tag(tags, "casby-20260731-3") == "casby-20260731-4"


def test_max_newest_cross_family_on_rename():
    """Publisher renames casby-* to emby-*; no newer casby left."""
    tags = [
        "casby-20260731-3",
        "emby-20260731-4",
        "emby-20260801-1",
        "latest",
    ]
    assert max_newest_tag(tags, "casby-20260731-3") == "emby-20260801-1"
    assert (
        prefer_target_image(
            "ghcr.io/1307super/cloud115-auto-save:casby-20260731-3",
            tags,
            strategy="newest",
        )
        == "ghcr.io/1307super/cloud115-auto-save:emby-20260801-1"
    )
