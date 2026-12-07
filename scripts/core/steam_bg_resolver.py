"""Resolve Steam Points Shop & Community Market listing URLs into direct 1920px / .webm CDN URLs."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from .media import requests_proxies


STEAM_ITEM_CDN_BASE = "https://shared.fastly.steamstatic.com/community_assets/images/items"
POINTS_SHOP_API_URL = "https://api.steampowered.com/ILoyaltyRewardsService/QueryRewardItems/v1/"

_CDN_MEDIA_RE = re.compile(
    r"https?://[a-zA-Z0-9._-]+/(?:community_assets|steamcommunity/public)/images/items/\d+/[^\"'\s\\<>]+\.(?:webm|mp4|jpg|jpeg|png|webp)",
    re.IGNORECASE,
)


def is_steam_bg_page_url(value: str) -> bool:
    """Return True if `value` is a Steam Points Shop reward or Community Market 753 listing page URL."""
    s = (value or "").strip()
    if not s.lower().startswith(("http://", "https://")):
        return False
    parsed = urlparse(s)
    host = (parsed.netloc or "").lower()
    path = (parsed.path or "").lower()
    if "store.steampowered.com" in host and "/points/shop" in path:
        return True
    if "steamcommunity.com" in host and "/market/listings/753/" in path:
        return True
    return False


def extract_points_shop_defid(url: str) -> Optional[int]:
    """Extract numeric reward definition ID from a Steam Points Shop URL."""
    m = re.search(r"/reward/(\d+)", url)
    if m:
        return int(m.group(1))
    m2 = re.search(r"[?&](?:reward|defid|definitionid)=(\d+)", url, re.IGNORECASE)
    if m2:
        return int(m2.group(1))
    return None


def _classify_media_url(url: str) -> str:
    low = url.lower().split("?", 1)[0]
    if low.endswith(".webm"):
        return "animated_webm"
    if low.endswith(".mp4"):
        return "animated_video"
    return "static_image"


def parse_points_shop_api_response(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Parse `ILoyaltyRewardsService/QueryRewardItems/v1` JSON into a direct Steam CDN background URL."""
    resp = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(resp, dict):
        return None
    defs = resp.get("definitions") or []
    if not isinstance(defs, list) or not defs:
        return None
    item = defs[0] if isinstance(defs[0], dict) else None
    if not item:
        return None

    appid = item.get("appid")
    title = item.get("name") or item.get("internal_description") or ""
    cid = item.get("community_item_data") or {}
    if not isinstance(cid, dict):
        cid = {}

    # Prefer animated .webm > .mp4 > high-res static image
    candidates = [
        cid.get("item_movie_webm"),
        cid.get("item_movie_mp4"),
        cid.get("item_image_large"),
        cid.get("item_image_small"),
    ]
    for cand in candidates:
        if not cand or not isinstance(cand, str):
            continue
        cand = cand.strip()
        if cand.startswith(("http://", "https://")):
            bg_url = cand
        elif appid:
            bg_url = f"{STEAM_ITEM_CDN_BASE}/{appid}/{cand.lstrip('/')}"
        else:
            continue
        return {
            "bg_url": bg_url,
            "bg_kind": _classify_media_url(bg_url),
            "title": str(title),
            "appid": appid,
            "resolver": "points_shop_api",
        }
    return None


def extract_cdn_media_from_html(html_text: str) -> Optional[Dict[str, Any]]:
    """Fallback extractor scanning HTML / embedded JSON for Steam profile background CDN URLs."""
    if not html_text:
        return None
    unescaped = html_text.replace(r"\/", "/")
    matches = _CDN_MEDIA_RE.findall(unescaped)
    if not matches:
        return None
    # Deduplicate while preserving order; rank .webm > .mp4 > .jpg/.png
    seen = []
    for u in matches:
        if u not in seen:
            seen.append(u)
    for ext in (".webm", ".mp4", ".jpg", ".jpeg", ".png", ".webp"):
        for u in seen:
            if u.lower().split("?", 1)[0].endswith(ext):
                return {
                    "bg_url": u,
                    "bg_kind": _classify_media_url(u),
                    "title": "",
                    "appid": None,
                    "resolver": "html_cdn_regex",
                }
    return None


def parse_market_listing_html(html_text: str) -> Optional[Dict[str, Any]]:
    """Extract the full-resolution background image/video URL from a Steam Market 753 listing HTML."""
    if not html_text:
        return None

    # Steam Market embeds `var g_rgAssets = {...};` with `actions: [{"link": "https://.../images/items/<app>/<file>"}]`
    m = re.search(r"var\s+g_rgAssets\s*=\s*(\{.*?\});", html_text, re.DOTALL)
    if m:
        try:
            assets = json.loads(m.group(1))
            stack: list[Any] = [assets]
            while stack:
                node = stack.pop()
                if isinstance(node, dict):
                    actions = node.get("actions")
                    if isinstance(actions, list):
                        for act in actions:
                            if isinstance(act, dict):
                                link = str(act.get("link") or "").strip()
                                if link.startswith(("http://", "https://")) and "/images/items/" in link:
                                    return {
                                        "bg_url": link,
                                        "bg_kind": _classify_media_url(link),
                                        "title": str(node.get("market_name") or node.get("name") or ""),
                                        "appid": node.get("market_fee_app"),
                                        "resolver": "market_g_rgAssets",
                                    }
                    for v in node.values():
                        if isinstance(v, (dict, list)):
                            stack.append(v)
                elif isinstance(node, list):
                    stack.extend(node)
        except Exception:
            pass

    return extract_cdn_media_from_html(html_text)


def resolve_steam_bg_url(url: str, proxy: Optional[str] = None, timeout: int = 25) -> Dict[str, Any]:
    """Resolve a Steam Points Shop or Community Market URL into a downloadable direct CDN media URL."""
    import requests  # type: ignore

    url = url.strip()
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
    }
    proxies = requests_proxies(proxy)
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()

    if "store.steampowered.com" in host and "/points/shop" in (parsed.path or "").lower():
        defid = extract_points_shop_defid(url)
        if defid is not None:
            try:
                api_resp = requests.get(
                    POINTS_SHOP_API_URL,
                    params={"definitionids[0]": str(defid)},
                    headers=headers,
                    proxies=proxies,
                    timeout=timeout,
                )
                if api_resp.ok:
                    parsed_api = parse_points_shop_api_response(api_resp.json())
                    if parsed_api:
                        parsed_api["source_url"] = url
                        parsed_api["defid"] = defid
                        return parsed_api
            except Exception:
                pass

        resp = requests.get(url, headers=headers, proxies=proxies, timeout=timeout)
        resp.raise_for_status()
        parsed_html = extract_cdn_media_from_html(resp.text)
        if parsed_html:
            parsed_html["source_url"] = url
            return parsed_html
        raise RuntimeError(f"未能从 Steam 点数商店页面解析出背景资源链接: {url}")

    if "steamcommunity.com" in host and "/market/listings/753/" in (parsed.path or "").lower():
        resp = requests.get(url, headers=headers, proxies=proxies, timeout=timeout)
        resp.raise_for_status()
        parsed_mkt = parse_market_listing_html(resp.text)
        if parsed_mkt:
            parsed_mkt["source_url"] = url
            return parsed_mkt
        raise RuntimeError(f"未能从 Steam 社区市场页面解析出高清背景图链接: {url}")

    raise ValueError(f"不支持解析的 Steam 背景页面链接: {url}")
