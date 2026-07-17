from __future__ import annotations

import re
from typing import Optional

# e.g. 1.1.24, v1.2.3, 2.0.0-rc1 (pre-release ignored for "stable" max)
_SEMVER_RE = re.compile(
    r"^v?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?P<pre>[-+].*)?$",
    re.IGNORECASE,
)
_FLOATING = {"latest", "stable", "main", "master", "dev", "develop", "edge", "nightly", "canary"}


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


def prefer_target_image(current_image: str, candidate_tags: list[str]) -> str:
    """Decide which image:tag to pull for update checks.
    - floating tags (latest): keep same ref
    - version tags: upgrade to newer semver if available
    """
    repo, tag = parse_image_ref(current_image)
    if not repo:
        return current_image
    if is_floating_tag(tag):
        return f"{repo}:{tag}" if ":" in current_image or tag != "latest" else current_image
    newer = max_semver_tag(candidate_tags, tag)
    if newer:
        return f"{repo}:{newer}"
    return f"{repo}:{tag}"
