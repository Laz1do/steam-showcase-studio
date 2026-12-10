"""Unobtrusive asynchronous GitHub Releases update checker for Steam Showcase Studio."""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Dict, Optional, Tuple

import requests

from . import __version__
from .media import requests_proxies

GITHUB_LATEST_RELEASE_API = "https://api.github.com/repos/Laz1do/steam-showcase-studio/releases/latest"
GITHUB_RELEASES_PAGE = "https://github.com/Laz1do/steam-showcase-studio/releases/latest"

_CACHE_LOCK = threading.Lock()
_CACHE_DATA: Optional[Dict[str, Any]] = None
_CACHE_TS: float = 0.0
_CACHE_TTL_SEC = 1800.0


def parse_semver(tag: str) -> Optional[Tuple[int, int, int]]:
    """Parse strict `vX.Y.Z` / `X.Y.Z` release version; ignore prereleases like `-beta` or `-rc1`."""
    s = (tag or "").strip()
    if s.lower().startswith("v"):
        s = s[1:]
    if "-" in s or "+" in s:
        return None
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", s)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def is_newer_version(latest_tag: str, current_version: str) -> bool:
    """Return True iff `latest_tag` is a strictly higher stable semver than `current_version`."""
    latest = parse_semver(latest_tag)
    current = parse_semver(current_version)
    if latest is None or current is None:
        return False
    return latest > current


def check_for_update(
    current_version: str = __version__,
    proxy: Optional[str] = None,
    timeout: float = 3.5,
    force: bool = False,
) -> Dict[str, Any]:
    """Query GitHub Releases latest tag with short timeout & memory cache; silently returns no-update on error."""
    global _CACHE_DATA, _CACHE_TS

    disabled = os.environ.get("STEAM_SHOWCASE_NO_UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes")
    if disabled:
        return {
            "checked": False,
            "available": False,
            "current_version": current_version,
            "latest_version": current_version,
            "release_url": GITHUB_RELEASES_PAGE,
        }

    with _CACHE_LOCK:
        if not force and _CACHE_DATA is not None and (time.time() - _CACHE_TS) < _CACHE_TTL_SEC:
            return dict(_CACHE_DATA)

    result: Dict[str, Any] = {
        "checked": False,
        "available": False,
        "current_version": current_version,
        "latest_version": current_version,
        "release_url": GITHUB_RELEASES_PAGE,
        "release_name": "",
    }
    try:
        proxies = requests_proxies(proxy)
        resp = requests.get(
            GITHUB_LATEST_RELEASE_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"steam-showcase-studio/{current_version}",
            },
            proxies=proxies,
            timeout=timeout,
        )
        if resp.status_code == 200:
            data = resp.json()
            if not data.get("draft") and not data.get("prerelease"):
                tag = str(data.get("tag_name") or "").strip()
                url = str(data.get("html_url") or GITHUB_RELEASES_PAGE).strip()
                name = str(data.get("name") or tag).strip()
                newer = is_newer_version(tag, current_version)
                result = {
                    "checked": True,
                    "available": newer,
                    "current_version": current_version,
                    "latest_version": tag.lstrip("vV") or current_version,
                    "latest_tag": tag,
                    "release_url": url,
                    "release_name": name,
                }
    except Exception:
        # Completely silent on offline, timeout, or GitHub rate limit
        pass

    with _CACHE_LOCK:
        _CACHE_DATA = dict(result)
        _CACHE_TS = time.time()
    return result
