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


def tag_family(tag: str) -> str:
    """Prefix family before the embedded date.

    casby-20260731-4      -> casby
    emby-20260731-4       -> emby
    v0.1.0-alpha_20260712-2 -> v0.1.0-alpha
    20260731-1            -> ""
    """
    text = (tag or "").strip()
    if not text:
        return ""
    m = _DASH_DATE_RE.search(text)
    if not m:
        matches = list(_COMPACT_DATE_RE.finditer(text))
        m = matches[-1] if matches else None
    if not m:
        # no date: whole tag is the family token-ish
        return text.lower()
    prefix = text[: m.start()].rstrip("-_.")
    return prefix.lower()


def same_tag_family(a: str, b: str) -> bool:
    fa, fb = tag_family(a), tag_family(b)
    if not fa or not fb:
        # empty family (pure date tags) compares equal only if both empty
        return fa == fb
    return fa == fb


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


def _iter_tag_items(
    tags: list[str] | list[dict],
) -> list[tuple[str, object | None]]:
    out: list[tuple[str, object | None]] = []
    for item in tags:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("tag") or "").strip()
            updated = item.get("last_updated") or item.get("last_pushed")
        else:
            name = str(item or "").strip()
            updated = None
        if name:
            out.append((name, updated))
    return out


def _pick_newer(
    scored: list[tuple[tuple[int, float, int, str], str]],
    current: str,
    current_key: tuple[int, float, int, str],
) -> Optional[str]:
    if not scored:
        return None
    scored = sorted(scored, key=lambda x: x[0])
    best_key, best_tag = scored[-1]
    if best_tag == current:
        return None
    if current and any(name == current for _, name in scored):
        if best_key <= current_key:
            return None
        return best_tag
    # current absent from this candidate set
    if best_key > current_key or not current:
        return best_tag
    return None


def max_newest_tag(
    tags: list[str] | list[dict],
    current_tag: str,
) -> Optional[str]:
    """Pick the newest non-floating tag by registry time and/or date-like tag name.

    Preference order for date-like current tags:
    1) newer tag in the **same family** (casby-* stays on casby-*)
    2) if family has no newer build (e.g. renamed casby -> emby), fall back to
       newer **date-like** tags across families
    3) otherwise absolute newest non-floating tag

    Returns None when current is already the newest, or no comparable candidate exists.
    """
    current = (current_tag or "").strip()
    if is_floating_tag(current):
        return None

    items = _iter_tag_items(tags)
    scored_all: list[tuple[tuple[int, float, int, str], str]] = []
    for name, updated in items:
        if is_floating_tag(name):
            continue
        scored_all.append((tag_recency_key(name, updated), name))
    if not scored_all:
        return None

    current_key = tag_recency_key(current, None)

    # 1) same family first (handles normal casby-3 -> casby-4)
    if current and is_date_like_tag(current):
        family_scored = [
            (key, name)
            for key, name in scored_all
            if same_tag_family(current, name)
        ]
        picked = _pick_newer(family_scored, current, current_key)
        if picked:
            return picked

        # 2) family renamed / no newer sibling: allow other date-like tags
        date_scored = [
            (key, name)
            for key, name in scored_all
            if is_date_like_tag(name)
        ]
        picked = _pick_newer(date_scored, current, current_key)
        if picked:
            return picked
        # same family exists but nothing newer, and no newer date-like elsewhere
        if family_scored and any(name == current for _, name in family_scored):
            return None

    # 3) absolute newest among all non-floating
    return _pick_newer(scored_all, current, current_key)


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
