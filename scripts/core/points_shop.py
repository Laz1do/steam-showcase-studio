"""Steam Points Shop Profile Background Search & Try-On Catalog (zero-login public Web API)."""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from .media import requests_proxies
from .steam_bg_resolver import POINTS_SHOP_API_URL, STEAM_ITEM_CDN_BASE

STORE_SEARCH_API_URL = "https://store.steampowered.com/api/storesearch/"

STEAM_LANG_MAP: Dict[str, str] = {
    "zh": "schinese",
    "en": "english",
    "ja": "japanese",
    "ru": "russian",
}

# Curated iconic Steam games with beloved animated & static profile backgrounds for the Featured tab
FEATURED_GAMES: List[Tuple[int, str]] = [
    (1091500, "Cyberpunk 2077"),
    (292030, "The Witcher 3"),
    (524220, "NieR:Automata"),
    (1145360, "Hades"),
    (367520, "Hollow Knight"),
    (1245620, "Elden Ring"),
    (2358720, "Black Myth: Wukong"),
    (1687950, "Persona 5 Royal"),
    (2161700, "Persona 3 Reload"),
    (1086940, "Baldur's Gate 3"),
    (413150, "Stardew Valley"),
    (582010, "Monster Hunter: World"),
    (1174180, "Red Dead Redemption 2"),
    (730, "Counter-Strike 2"),
]
FEATURED_APP_NAMES: Dict[int, str] = dict(FEATURED_GAMES)

_CACHE_TTL_SEC = 600.0
_CACHE_LOCK = threading.Lock()
_SEARCH_CACHE: Dict[Tuple[str, str, str, int], Tuple[float, Dict[str, Any]]] = {}


def _full_cdn_url(appid: int, asset: Optional[str]) -> str:
    if not asset or not isinstance(asset, str):
        return ""
    s = asset.strip()
    if not s:
        return ""
    if s.startswith(("http://", "https://")):
        return s
    return f"{STEAM_ITEM_CDN_BASE}/{appid}/{s.lstrip('/')}"


def normalize_reward_definition(
    defn: Dict[str, Any],
    game_names: Optional[Dict[int, str]] = None,
) -> Optional[Dict[str, Any]]:
    """Normalize one `ILoyaltyRewardsService/QueryRewardItems` definition into a clean try-on item."""
    if not isinstance(defn, dict):
        return None
    if int(defn.get("community_item_class") or 0) != 3:
        return None
    if defn.get("active") is False:
        return None

    appid = int(defn.get("appid") or 0)
    defid = int(defn.get("defid") or 0)
    if not appid or not defid:
        return None

    cid = defn.get("community_item_data")
    if not isinstance(cid, dict):
        return None

    webm_url = _full_cdn_url(appid, cid.get("item_movie_webm"))
    mp4_url = _full_cdn_url(appid, cid.get("item_movie_mp4"))
    large_url = _full_cdn_url(appid, cid.get("item_image_large"))
    small_url = _full_cdn_url(appid, cid.get("item_image_small"))

    is_animated = bool(cid.get("animated") or webm_url or mp4_url)
    if webm_url:
        bg_url, bg_kind = webm_url, "animated_webm"
    elif mp4_url:
        bg_url, bg_kind = mp4_url, "animated_video"
    elif large_url:
        bg_url, bg_kind = large_url, "static_image"
    elif small_url:
        bg_url, bg_kind = small_url, "static_image"
    else:
        return None

    thumb_url = large_url or small_url or bg_url
    title = (
        str(cid.get("item_title") or "").strip()
        or str(cid.get("item_name") or "").strip()
        or str(defn.get("internal_description") or "").strip()
        or f"Background #{defid}"
    )
    names = game_names or FEATURED_APP_NAMES
    game_name = names.get(appid) or FEATURED_APP_NAMES.get(appid) or f"App {appid}"
    try:
        point_cost = int(defn.get("point_cost") or 0)
    except (TypeError, ValueError):
        point_cost = 0

    return {
        "defid": defid,
        "appid": appid,
        "game_name": game_name,
        "title": title,
        "point_cost": point_cost,
        "animated": is_animated,
        "bg_kind": bg_kind,
        "thumb_url": thumb_url,
        "bg_url": bg_url,
        "shop_url": f"https://store.steampowered.com/points/shop/reward/{defid}",
    }


def _query_reward_items(
    input_payload: Dict[str, Any],
    proxies: Optional[Dict[str, str]],
    timeout: int = 15,
) -> List[Dict[str, Any]]:
    import requests  # type: ignore

    resp = requests.get(
        POINTS_SHOP_API_URL,
        params={"input_json": json.dumps(input_payload, ensure_ascii=False)},
        headers={"User-Agent": "steam-showcase-studio"},
        proxies=proxies,
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    defs = (data.get("response") or {}).get("definitions") or []
    return [d for d in defs if isinstance(d, dict)]


def _search_store_appids(
    term: str,
    steam_lang: str,
    proxies: Optional[Dict[str, str]],
    timeout: int = 10,
) -> Dict[int, str]:
    """Resolve a user-typed game name (e.g. '赛博朋克', 'NieR', 'Hollow Knight') to Steam appids."""
    import requests  # type: ignore

    out: Dict[int, str] = {}
    try:
        resp = requests.get(
            STORE_SEARCH_API_URL,
            params={"term": term, "l": steam_lang, "cc": "US"},
            headers={"User-Agent": "steam-showcase-studio"},
            proxies=proxies,
            timeout=timeout,
        )
        if not resp.ok:
            return out
        for item in (resp.json().get("items") or [])[:6]:
            aid = int(item.get("id") or 0)
            name = str(item.get("name") or "").strip()
            if aid:
                out[aid] = name or f"App {aid}"
    except Exception:
        pass
    return out


def search_points_shop_backgrounds(
    query: str = "",
    bg_type: str = "all",
    lang: str = "zh",
    limit: int = 24,
    proxy: Optional[str] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Search Steam Points Shop profile backgrounds (animated & static) with game-name resolution."""
    q = (query or "").strip()
    kind = (bg_type or "all").strip().lower()
    if kind not in ("all", "animated", "static"):
        kind = "all"
    steam_lang = STEAM_LANG_MAP.get((lang or "zh").strip().lower(), "english")
    lim = max(4, min(48, int(limit or 24)))
    cache_key = (q.lower(), kind, steam_lang, lim)

    if use_cache:
        with _CACHE_LOCK:
            cached = _SEARCH_CACHE.get(cache_key)
            if cached and (time.time() - cached[0]) < _CACHE_TTL_SEC:
                return dict(cached[1])

    proxies = requests_proxies(proxy)
    raw_defs: List[Dict[str, Any]] = []
    game_names: Dict[int, str] = dict(FEATURED_APP_NAMES)

    if not q:
        # Featured catalog: query iconic AAA & indie games in two clean batches for balanced animated + static picks
        appids = [aid for aid, _ in FEATURED_GAMES]
        raw_defs.extend(
            _query_reward_items(
                {
                    "language": steam_lang,
                    "count": 80,
                    "community_item_classes": [3],
                    "appids": appids,
                },
                proxies=proxies,
            )
        )
    else:
        # 1) Direct item title search across all 64,000+ Steam Points Shop backgrounds
        try:
            raw_defs.extend(
                _query_reward_items(
                    {
                        "language": steam_lang,
                        "count": 48,
                        "community_item_classes": [3],
                        "search_term": q,
                    },
                    proxies=proxies,
                )
            )
        except Exception:
            pass

        # 2) Resolve game name -> Steam AppIDs so searching '赛博朋克' / '空洞骑士' / 'NieR' finds that game's backgrounds!
        found_apps = _search_store_appids(q, steam_lang=steam_lang, proxies=proxies)
        if found_apps:
            game_names.update(found_apps)
            try:
                raw_defs.extend(
                    _query_reward_items(
                        {
                            "language": steam_lang,
                            "count": 48,
                            "community_item_classes": [3],
                            "appids": list(found_apps.keys()),
                        },
                        proxies=proxies,
                    )
                )
            except Exception:
                pass

    seen: set[int] = set()
    items: List[Dict[str, Any]] = []
    for defn in raw_defs:
        norm = normalize_reward_definition(defn, game_names=game_names)
        if not norm or norm["defid"] in seen:
            continue
        if kind == "animated" and not norm["animated"]:
            continue
        if kind == "static" and norm["animated"]:
            continue
        seen.add(norm["defid"])
        items.append(norm)

    # Sort animated items first so the fitting room pops immediately, while keeping diversity across games
    if kind == "all":
        anim = [x for x in items if x["animated"]]
        stat = [x for x in items if not x["animated"]]
        items = anim + stat

    result = {
        "query": q,
        "type": kind,
        "lang": lang,
        "total": len(items),
        "items": items[:lim],
    }
    if use_cache and items:
        with _CACHE_LOCK:
            _SEARCH_CACHE[cache_key] = (time.time(), dict(result))
    return result
