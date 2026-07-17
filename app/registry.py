from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote

import httpx

from app.versioning import parse_image_ref

log = logging.getLogger(__name__)

_DOCKER_HUB = "https://registry-1.docker.io"
_AUTH = "https://auth.docker.io/token"


def _split_repo(repo: str) -> tuple[str, str]:
    """Return (registry_host_or_empty, path). Docker Hub path becomes library/x if needed."""
    if repo.startswith("localhost") or re.match(r"^[\w.-]+:\d+/", repo):
        host, path = repo.split("/", 1)
        return host, path
    parts = repo.split("/")
    # ghcr.io/org/name, quay.io/..., docker.io/...
    if "." in parts[0] or parts[0] == "localhost":
        return parts[0], "/".join(parts[1:])
    # Docker Hub official or user/repo
    if len(parts) == 1:
        return "docker.io", f"library/{parts[0]}"
    return "docker.io", repo


def list_tags(image_or_repo: str, limit: int = 100) -> list[str]:
    """List tags for a repository. Best-effort; returns [] on failure."""
    repo, _ = parse_image_ref(image_or_repo)
    if not repo:
        return []
    host, path = _split_repo(repo)
    try:
        if host in ("docker.io", "registry-1.docker.io", "index.docker.io"):
            return _docker_hub_tags(path, limit=limit)
        if host == "ghcr.io":
            return _oci_tags("https://ghcr.io", path, limit=limit, auth_url=None)
        # generic OCI registry (anonymous)
        return _oci_tags(f"https://{host}", path, limit=limit, auth_url=None)
    except Exception as e:
        log.warning("list_tags failed for %s: %s", repo, e)
        return []


def _docker_hub_tags(path: str, limit: int = 100) -> list[str]:
    # Docker Hub registry API v2 with bearer token
    token = _hub_token(path)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    url = f"{_DOCKER_HUB}/v2/{path}/tags/list"
    tags: list[str] = []
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        # v2 tags/list may paginate poorly; also try Hub catalog API
        r = client.get(url, headers=headers)
        if r.status_code == 200:
            tags = list(r.json().get("tags") or [])
        # Docker Hub web API is more complete for many tags
        hub = client.get(
            f"https://hub.docker.com/v2/repositories/{path}/tags",
            params={"page_size": min(limit, 100), "ordering": "last_updated"},
        )
        if hub.status_code == 200:
            results = hub.json().get("results") or []
            hub_tags = [x.get("name") for x in results if x.get("name")]
            # merge, prefer hub order for recency then unique
            merged: list[str] = []
            seen = set()
            for t in hub_tags + tags:
                if t not in seen:
                    seen.add(t)
                    merged.append(t)
            return merged[:limit]
    return tags[:limit]


def _hub_token(path: str) -> Optional[str]:
    try:
        with httpx.Client(timeout=20.0) as client:
            r = client.get(
                _AUTH,
                params={
                    "service": "registry.docker.io",
                    "scope": f"repository:{path}:pull",
                },
            )
            if r.status_code == 200:
                return r.json().get("token")
    except Exception as e:
        log.debug("hub token failed: %s", e)
    return None


def _oci_tags(
    base: str, path: str, limit: int = 100, auth_url: Optional[str] = None
) -> list[str]:
    url = f"{base.rstrip('/')}/v2/{path}/tags/list"
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        r = client.get(url)
        if r.status_code == 401:
            # try anonymous bearer from www-authenticate
            www = r.headers.get("www-authenticate", "")
            token = _bearer_from_challenge(client, www, path)
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            r = client.get(url, headers=headers)
        r.raise_for_status()
        tags = list(r.json().get("tags") or [])
        return tags[:limit]


def _bearer_from_challenge(client: httpx.Client, www: str, path: str) -> Optional[str]:
    # Bearer realm="...",service="...",scope="..."
    if not www.lower().startswith("bearer "):
        return None
    parts = dict(
        re.findall(r'([a-zA-Z]+)="([^"]+)"', www[len("Bearer ") :])
    )
    realm = parts.get("realm")
    if not realm:
        return None
    params = {}
    if "service" in parts:
        params["service"] = parts["service"]
    params["scope"] = parts.get("scope") or f"repository:{path}:pull"
    try:
        r = client.get(realm, params=params)
        if r.status_code == 200:
            data = r.json()
            return data.get("token") or data.get("access_token")
    except Exception:
        return None
    return None
