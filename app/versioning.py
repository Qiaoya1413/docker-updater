from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

# e.g. 1.1.24, v1.2.3, 2.0.0-rc1 (pre-release ignored for "stable" max)
_SEMVER_RE = re.compile(
    r"^v?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?P<pre>[-+].*)?$",
    re.IGNORECASE,
)
_FLOATING = {"latest", "stable", "main", "master", "dev", "develop", "edge", "nightly", "canary"}

# Compact date inside tags: casby-20260731-3, v0.1.0-alpha_20260712-2, 2026-07-31
_COMPACT_DATE_RE = re.compile(
    r"(?P<y>20\d{2})(?P<m>0[1-9]|1[0-2])(?P<d>0[1-9]|[12]\d|3[01])"
    r"(?:(?P<h>[01]\d|2[0-3])(?P<min>[0-5]\d)(?:(?P<s>[0-5]\d))?)?"
)
_DASH_DATE_RE = re.compile(
    r"(?P<y>20\d{2})-(?P<m>0[1-9]|1[0-2])-(?P<d>0[1-9]|[12]\d|3[01])"
    r"(?:[tT _-]?(?P<h>[01]\d|2[0-3])[:.-]?(?P<min>[0-5]\d)(?:[:.-]?(?P<s>[0-5]\d))?)?"
)
_TRAILING_BUILD_RE = re.compile(r"[-_.](?P<build>\d+)$")


def parse_image_ref(image: str) -> tuple[str, str]:
    """Return (repository, tag). Default tag is latest."""
    image = (image or "").strip()
    if not image:
        return "", "latest"
    # digest form repo@sha256:...
    if "@" in image and image.rsplit("@", 1)[-1].startswith("sha256:"):
        return image.rsplit("@", 1)[0], "latest"
    if ":" in image:
        # careful with registry:port/repo:tag
        host_part, rest = image.split("/", 1) if "/" in image else ("", image)
        if host_part and (":" in host_part) and "/" in image:
            # registry:5000/ns/name:tag
            if image.rfind(":") > image.rfind("/"):
                repo, tag = image.rsplit(":", 1)
                return repo, tag
            return image, "latest"
        if image.rfind(":") > image.rfind("/"):
            repo, tag = image.rsplit(":", 1)
            return repo, tag
    return image, "latest"


def is_floating_tag(tag: str) -> bool:
    return (tag or "").lower() in _FLOATING


def parse_semver(tag: str) -> Optional[tuple[int, int, int]]:
    m = _SEMVER_RE.match((tag or "").strip())
    if not m:
        return None
    if m.group("pre"):
        # skip pre-releases for auto major/minor upgrade safety
        return None
    return int(m.group("major")), int(m.group("minor")), int(m.group("patch"))


def max_semver_tag(tags: list[str], current_tag: str) -> Optional[str]:
    """Pick highest stable semver tag that is > current when current is semver.
    If current is not semver, pick absolute max stable semver among tags.
    """
    scored: list[tuple[tuple[int, int, int], str]] = []
    for t in tags:
        v = parse_semver(t)
        if v is not None:
            scored.append((v, t))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0])
    best_v, best_t = scored[-1]
    cur = parse_semver(current_tag)
    if cur is None:
        return best_t
    if best_v > cur:
        return best_t
    return None


def _dt_from_groups(m: re.Match[str]) -> datetime:
    y = int(m.group("y"))
    mo = int(m.group("m"))
    d = int(m.group("d"))
    h = int(m.group("h") or 0)
    mi = int(m.group("min") or 0)
    s = int(m.group("s") or 0)
    return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc)


def parse_tag_datetime(tag: str) -> Optional[datetime]:
    """Extract a comparable datetime from common date-like tag patterns."""
    text = (tag or "").strip()
    if not text:
        return None
    m = _DASH_DATE_RE.search(text)
    if m:
        try:
            return _dt_from_groups(m)
        except ValueError:
            pass
    # Prefer the right-most compact date so prefixes like v0.1.0 do not confuse us.
    matches = list(_COMPACT_DATE_RE.finditer(text))
    for m in reversed(matches):
        try:
            return _dt_from_groups(m)
        except ValueError:
            continue
    return None


def is_date_like_tag(tag: str) -> bool:
    """True when tag embeds a comparable date (e.g. casby-20260731-4)."""
    if is_floating_tag(tag) or parse_semver(tag) is not None:
        return False
    return parse_tag_datetime(tag) is not None


def parse_tag_build_number(tag: str) -> int:
    m = _TRAILING_BUILD_RE.search((tag or "").strip())
    return int(m.group("build")) if m else 0


def _parse_registry_time(value: object) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def tag_recency_key(
    tag: str,
    last_updated: object | None = None,
) -> tuple[int, float, int, str]:
    """Sort key: higher is newer.

    Priority:
    1) registry last_updated timestamp
    2) date/time embedded in tag name
    3) trailing build number
    4) tag string
    """
    reg = _parse_registry_time(last_updated)
    parsed = parse_tag_datetime(tag)
    source_dt = reg or parsed
    has_time = 1 if source_dt is not None else 0
    epoch = source_dt.timestamp() if source_dt is not None else float("-inf")
    build = parse_tag_build_number(tag)
    return (has_time, epoch, build, tag)


def max_newest_tag(
    tags: list[str] | list[dict],
    current_tag: str,
) -> Optional[str]:
    """Pick the newest non-floating tag by registry time and/or date-like tag name.

    Returns None when current is already the newest, or no comparable candidate exists.
    Accepts plain tag strings or dicts with keys name/tag and optional last_updated.
    """
    current = (current_tag or "").strip()
    if is_floating_tag(current):
        return None

    scored: list[tuple[tuple[int, float, int, str], str]] = []
    for item in tags:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("tag") or "").strip()
            updated = item.get("last_updated") or item.get("last_pushed")
        else:
            name = str(item or "").strip()
            updated = None
        if not name or is_floating_tag(name):
            continue
        scored.append((tag_recency_key(name, updated), name))

    if not scored:
        return None

    scored.sort(key=lambda x: x[0])
    best_key, best_tag = scored[-1]
    if best_tag == current:
        return None

    # If current is known, only upgrade when candidate is strictly newer.
    current_key = tag_recency_key(current, None)
    if current and any(name == current for _, name in scored):
        if best_key <= current_key:
            return None
        return best_tag

    # Current tag absent from registry listing: still move to absolute newest.
    return best_tag


def prefer_target_image(
    current_image: str,
    candidate_tags: list[str] | list[dict],
    strategy: str = "auto",
) -> str:
    """Decide which image:tag to pull for update checks.

    - floating tags (latest): keep same ref
    - strategy=newest: upgrade to newest-by-time tag
    - strategy=auto/semver: upgrade to newer semver if available
    """
    repo, tag = parse_image_ref(current_image)
    if not repo:
        return current_image
    if is_floating_tag(tag):
        return f"{repo}:{tag}" if ":" in current_image or tag != "latest" else current_image

    names: list[str] = []
    for item in candidate_tags:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("tag") or "").strip()
        else:
            name = str(item or "").strip()
        if name:
            names.append(name)

    strategy = (strategy or "auto").lower()
    if strategy == "newest":
        newer = max_newest_tag(candidate_tags, tag)
        if newer:
            return f"{repo}:{newer}"
        return f"{repo}:{tag}"

    newer = max_semver_tag(names, tag)
    if newer:
        return f"{repo}:{newer}"
    return f"{repo}:{tag}"
