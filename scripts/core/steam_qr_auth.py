"""Official Steam Mobile QR Code login (`IAuthenticationService`) + pure-Python ISO 18004 QR SVG encoder.

Allows users to sign in to Steam directly inside the local web workbench (`http://127.0.0.1:18765/`)
by scanning an official Steam Guard QR code — zero popup Edge window required, zero third-party QR
dependencies, and full proxy support.

Flow:
  1. `begin_qr_login()` -> `IAuthenticationService/BeginAuthSessionViaQR/v1/` (pure JSON)
     returns `client_id`, `request_id`, `challenge_url` (`https://s.team/q/1/...`), and crisp QR SVG.
  2. `poll_qr_login()` -> `IAuthenticationService/PollAuthSessionStatus/v1/`
     detects `waiting` / `scanned` (`had_remote_interaction`) / challenge rotation / `confirmed` (`refresh_token`).
  3. `finalize_qr_login()` -> `https://login.steampowered.com/jwt/finalizelogin` + `settoken` transfers
     to obtain authoritative `steamLoginSecure` + `sessionid` cookies for `steamcommunity.com` and
     `store.steampowered.com`, then silently injects them into the isolated persistent Edge profile
     in headless mode so all existing upload/equip/background-sync features work seamlessly.
"""

from __future__ import annotations

import json
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests

from .media import requests_proxies

STEAM_API_BASE = "https://api.steampowered.com/IAuthenticationService"
STEAM_FINALIZE_URL = "https://login.steampowered.com/jwt/finalizelogin"
STEAM_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


# =============================================================================
# Pure-Python ISO/IEC 18004 QR Code Encoder (Versions 1..6, Byte Mode, EC-M)
# =============================================================================

# (version, num_blocks, data_cw_per_block, ec_cw_per_block, align_centers)
_QR_VERSION_SPECS: List[Tuple[int, int, int, int, List[int]]] = [
    (1, 1, 16, 10, []),
    (2, 1, 28, 16, [6, 18]),
    (3, 1, 44, 26, [6, 22]),
    (4, 2, 32, 18, [6, 26]),
    (5, 2, 43, 24, [6, 30]),
    (6, 4, 27, 16, [6, 34]),
]

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_encode(data: List[int], ec_len: int) -> List[int]:
    gen = _rs_generator_poly(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        factor = rem[i]
        if factor != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], factor)
    return rem[len(data) :]


def _format_bits_m(mask_id: int) -> int:
    """Compute 15-bit BCH(15, 5) format info for EC level M (00) + 3-bit mask_id."""
    data = (0b00 << 3) | (mask_id & 0b111)
    rem = data << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    return ((data << 10) | rem) ^ 0x5412


def _mask_predicate(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2 + (r * c) % 3) % 2) == 0
    return (((r + c) % 2 + (r * c) % 3) % 2) == 0


def _qr_penalty(grid: List[List[int]]) -> int:
    n = len(grid)
    score = 0
    # Rule 1: runs of >= 5 identical modules in row/col
    for r in range(n):
        run = 1
        for c in range(1, n):
            if grid[r][c] == grid[r][c - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for c in range(n):
        run = 1
        for r in range(1, n):
            if grid[r][c] == grid[r - 1][c]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    # Rule 2: 2x2 blocks
    for r in range(n - 1):
        for c in range(n - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    # Rule 3: finder-like patterns
    pat1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    pat2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for r in range(n):
        row = grid[r]
        for c in range(n - 10):
            seg = row[c : c + 11]
            if seg == pat1 or seg == pat2:
                score += 40
    for c in range(n):
        col = [grid[r][c] for r in range(n)]
        for r in range(n - 10):
            seg = col[r : r + 11]
            if seg == pat1 or seg == pat2:
                score += 40
    # Rule 4: dark ratio balance
    dark = sum(sum(row) for row in grid)
    pct = (dark * 100) / (n * n)
    score += int(abs(pct - 50) // 5) * 10
    return score


def encode_qr_matrix(text: str) -> List[List[int]]:
    """Encode UTF-8 string (up to 106 bytes) into an ISO/IEC 18004 QR matrix (0=light, 1=dark)."""
    raw = text.encode("utf-8")
    spec = None
    for cand in _QR_VERSION_SPECS:
        _, n_blocks, d_per, _, _ = cand
        total_data_cw = n_blocks * d_per
        # 4-bit mode + 8-bit length = 12 bits -> max payload bytes is total_data_cw - 2
        if len(raw) <= total_data_cw - 2:
            spec = cand
            break
    if spec is None:
        raise ValueError(f"QR payload too long ({len(raw)} bytes > 106)")

    ver, n_blocks, d_per, ec_per, align_centers = spec
    total_data_cw = n_blocks * d_per
    size = 17 + 4 * ver

    # 1. Build Byte-mode bitstream
    bits: List[int] = []

    def _push(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    _push(0b0100, 4)  # Byte mode
    _push(len(raw), 8)  # Character count (V1..V9)
    for b in raw:
        _push(b, 8)
    # Terminator (up to 4 zero bits)
    max_bits = total_data_cw * 8
    term = min(4, max_bits - len(bits))
    bits.extend([0] * term)
    while len(bits) % 8 != 0:
        bits.append(0)
    data_cw: List[int] = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for b in bits[i : i + 8]:
            byte_val = (byte_val << 1) | b
        data_cw.append(byte_val)
    pad_bytes = (0xEC, 0x11)
    p_idx = 0
    while len(data_cw) < total_data_cw:
        data_cw.append(pad_bytes[p_idx & 1])
        p_idx += 1

    # 2. Split into RS blocks & interleave
    data_blocks = [data_cw[i * d_per : (i + 1) * d_per] for i in range(n_blocks)]
    ec_blocks = [_rs_encode(blk, ec_per) for blk in data_blocks]
    final_cw: List[int] = []
    for col in range(d_per):
        for blk in data_blocks:
            final_cw.append(blk[col])
    for col in range(ec_per):
        for eblk in ec_blocks:
            final_cw.append(eblk[col])

    # Remainder bits (V2..V6 have 7 remainder bits; V1 has 0)
    final_bits: List[int] = []
    for cw in final_cw:
        for shift in range(7, -1, -1):
            final_bits.append((cw >> shift) & 1)
    final_bits.extend([0] * (7 if ver >= 2 else 0))

    # 3. Place function patterns
    base = [[0] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def _set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            base[r][c] = val
            func[r][c] = True

    def _place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    if 0 <= dr <= 6 and 0 <= dc <= 6:
                        dist = max(abs(dr - 3), abs(dc - 3))
                        v = 1 if dist in (0, 1, 3) else 0
                    else:
                        v = 0
                    _set_func(r, c, v)

    _place_finder(0, 0)
    _place_finder(0, size - 7)
    _place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        v = 1 if (i % 2 == 0) else 0
        _set_func(6, i, v)
        _set_func(i, 6, v)

    # Alignment patterns
    for ar in align_centers:
        for ac in align_centers:
            if func[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dist = max(abs(dr), abs(dc))
                    _set_func(ar + dr, ac + dc, 1 if dist in (0, 2) else 0)

    # Reserve format info cells & dark module
    for i in range(9):
        if i != 6:
            _set_func(8, i, 0)
            _set_func(i, 8, 0)
    for i in range(8):
        _set_func(8, size - 1 - i, 0)
        _set_func(size - 1 - i, 8, 0)
    _set_func(size - 8, 8, 1)  # Dark module

    # 4. Place data bits in standard zigzag order
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not func[r][c]:
                    base[r][c] = final_bits[bit_idx] if bit_idx < len(final_bits) else 0
                    bit_idx += 1
        upward = not upward
        col -= 2

    # 5. Evaluate all 8 masks & pick minimum penalty
    best_grid: Optional[List[List[int]]] = None
    best_score = 10**9

    for mask_id in range(8):
        g = [row[:] for row in base]
        for r in range(size):
            for c in range(size):
                if not func[r][c] and _mask_predicate(mask_id, r, c):
                    g[r][c] ^= 1

        # Write 15-bit format info around finders
        fmt = _format_bits_m(mask_id)
        f_bits = [(fmt >> (14 - i)) & 1 for i in range(15)]
        # Top-left horizontal & vertical
        coords1 = [
            (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
            (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
        ]
        # Bottom-left vertical & top-right horizontal
        coords2 = [
            (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
            (size - 5, 8), (size - 6, 8), (size - 7, 8),
            (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
            (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
        ]
        for bit, (r1, c1), (r2, c2) in zip(f_bits, coords1, coords2):
            g[r1][c1] = bit
            g[r2][c2] = bit

        sc = _qr_penalty(g)
        if sc < best_score:
            best_score = sc
            best_grid = g

    assert best_grid is not None
    return best_grid


def render_qr_svg(text: str, module_px: int = 7, quiet: int = 4, dark: str = "#18191C") -> str:
    """Render an ISO 18004 QR code as a crisp, self-contained inline `<svg>` string."""
    grid = encode_qr_matrix(text)
    n = len(grid)
    total = (n + quiet * 2) * module_px
    rects: List[str] = []
    for r, row in enumerate(grid):
        c = 0
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                x = (start + quiet) * module_px
                y = (r + quiet) * module_px
                w = (c - start) * module_px
                rects.append(f'<rect x="{x}" y="{y}" width="{w}" height="{module_px}"/>')
            else:
                c += 1
    body = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#FFFFFF"/>'
        f'<g fill="{dark}">{body}</g></svg>'
    )


# =============================================================================
# Official Steam QR Code Authentication API Client
# =============================================================================

def _steam_api_headers() -> Dict[str, str]:
    return {
        "User-Agent": STEAM_UA,
        "Origin": "https://steamcommunity.com",
        "Referer": "https://steamcommunity.com/",
    }


def begin_qr_login(
    device_name: str = "Steam Showcase Studio",
    proxy: Optional[str] = None,
    timeout: float = 15.0,
) -> Dict[str, Any]:
    """Start an official Steam Mobile QR authentication session and return challenge + SVG."""
    proxies = requests_proxies(proxy)
    payload = json.dumps(
        {
            "device_friendly_name": device_name,
            "platform_type": 2,  # WebBrowser
            "website_id": "Community",
        }
    )
    resp = requests.post(
        f"{STEAM_API_BASE}/BeginAuthSessionViaQR/v1/",
        data={"input_json": payload},
        headers=_steam_api_headers(),
        proxies=proxies,
        timeout=timeout,
    )
    resp.raise_for_status()
    eresult = resp.headers.get("X-eresult")
    if eresult and eresult != "1":
        raise RuntimeError(f"Steam QR 接口返回异常状态 (EResult={eresult})")
    data = resp.json().get("response") or {}
    challenge_url = str(data.get("challenge_url") or "")
    client_id = str(data.get("client_id") or "")
    request_id = str(data.get("request_id") or "")
    if not challenge_url or not client_id or not request_id:
        raise RuntimeError("Steam QR 接口未返回有效的二维码挑战链接")
    return {
        "client_id": client_id,
        "request_id": request_id,
        "challenge_url": challenge_url,
        "interval": max(2, min(10, int(data.get("interval") or 5))),
        "qr_svg": render_qr_svg(challenge_url),
        "created_at": time.time(),
    }


def poll_qr_login(
    client_id: str,
    request_id: str,
    proxy: Optional[str] = None,
    timeout: float = 12.0,
) -> Dict[str, Any]:
    """Poll Steam Mobile QR session status once.

    Returns dict with `status` in:
      - `"waiting"`: QR not scanned yet
      - `"scanned"`: scanned on phone, waiting for user tap to confirm
      - `"rotated"`: Steam rotated `new_client_id` + `new_challenge_url` (includes fresh `qr_svg`)
      - `"confirmed"`: approved! Contains `refresh_token`, `access_token`, `account_name`
      - `"expired"`: session expired or rejected
    """
    proxies = requests_proxies(proxy)
    payload = json.dumps({"client_id": str(client_id), "request_id": str(request_id)})
    resp = requests.post(
        f"{STEAM_API_BASE}/PollAuthSessionStatus/v1/",
        data={"input_json": payload},
        headers=_steam_api_headers(),
        proxies=proxies,
        timeout=timeout,
    )
    eresult = resp.headers.get("X-eresult")
    if resp.status_code != 200 or (eresult and eresult != "1"):
        return {"status": "expired", "eresult": eresult or str(resp.status_code)}

    data = resp.json().get("response") or {}
    if data.get("refresh_token"):
        return {
            "status": "confirmed",
            "refresh_token": str(data["refresh_token"]),
            "access_token": str(data.get("access_token") or ""),
            "account_name": str(data.get("account_name") or ""),
        }
    if data.get("new_challenge_url"):
        new_url = str(data["new_challenge_url"])
        return {
            "status": "rotated",
            "client_id": str(data.get("new_client_id") or client_id),
            "challenge_url": new_url,
            "qr_svg": render_qr_svg(new_url),
        }
    if data.get("had_remote_interaction"):
        return {"status": "scanned"}
    return {"status": "waiting"}


def finalize_qr_tokens_to_cookies(
    refresh_token: str,
    access_token: str = "",
    proxy: Optional[str] = None,
    timeout: float = 15.0,
) -> Tuple[str, List[Dict[str, Any]]]:
    """Exchange a confirmed Steam `refresh_token` for real `steamcommunity.com` / `store.steampowered.com` cookies."""
    proxies = requests_proxies(proxy)
    sess = requests.Session()
    sess.headers.update(_steam_api_headers())
    if proxies:
        sess.proxies.update(proxies)

    sessionid = secrets.token_hex(12)
    fin_resp = sess.post(
        STEAM_FINALIZE_URL,
        data={
            "nonce": refresh_token,
            "sessionid": sessionid,
            "redir": "https://steamcommunity.com/login/home/?goto=my/",
        },
        cookies={"sessionid": sessionid},
        timeout=timeout,
    )
    fin_resp.raise_for_status()
    fin = fin_resp.json()
    steam_id = str(fin.get("steamID") or "").strip()
    if not steam_id:
        raise RuntimeError("Steam finalizelogin 未返回有效 SteamID")

    collected: List[Dict[str, Any]] = []
    seen_keys = set()
    now_ts = int(time.time())
    default_exp = now_ts + 30 * 86400
    refresh_exp = now_ts + 180 * 86400

    def _add_cookie(
        name: str,
        value: str,
        domain: str,
        secure: bool = True,
        http_only: bool = False,
        expires: Optional[int] = None,
    ) -> None:
        if not name or not value or not domain:
            return
        d_clean = domain.lstrip(".")
        key = (name, d_clean)
        if key in seen_keys:
            return
        seen_keys.add(key)
        min_exp = refresh_exp if "refresh" in name.lower() else default_exp
        exp_val = int(expires) if (expires and int(expires) > now_ts + 3600) else min_exp
        collected.append(
            {
                "name": name,
                "value": value,
                "domain": d_clean,
                "path": "/",
                "secure": secure,
                "httpOnly": http_only,
                "sameSite": "None" if secure else "Lax",
                "expires": exp_val,
            }
        )

    allowed_transfer_hosts = {
        "steamcommunity.com",
        "store.steampowered.com",
        "checkout.steampowered.com",
        "login.steampowered.com",
        "help.steampowered.com",
    }
    for item in fin.get("transfer_info") or []:
        t_url = str(item.get("url") or "")
        params = item.get("params") or {}
        if not t_url:
            continue
        host = (urlparse(t_url).hostname or "").lower()
        if host not in allowed_transfer_hosts:
            continue
        post_data = dict(params)
        post_data["steamID"] = steam_id
        try:
            r = sess.post(t_url, data=post_data, timeout=timeout)
            for ck in r.cookies:
                _add_cookie(
                    ck.name,
                    ck.value,
                    ck.domain or host,
                    secure=bool(ck.secure),
                    http_only=(ck.name in ("steamLoginSecure", "steamRefresh_steam")),
                    expires=getattr(ck, "expires", None),
                )
        except Exception:
            continue

    # Also harvest any cookies stored on the session jar across redirects (e.g., steamRefresh_steam)
    for ck in sess.cookies:
        dom = (getattr(ck, "domain", "") or "").lstrip(".").lower()
        if dom in allowed_transfer_hosts or dom.endswith(".steampowered.com") or dom.endswith(".steamcommunity.com"):
            _add_cookie(
                ck.name,
                ck.value,
                dom,
                secure=bool(getattr(ck, "secure", True)),
                http_only=(ck.name in ("steamLoginSecure", "steamRefresh_steam")),
                expires=getattr(ck, "expires", None),
            )

    # Ensure both community & store carry persistent sessionid + steamLoginSecure (fallback from access_token if needed)
    for dom in ("steamcommunity.com", "store.steampowered.com"):
        _add_cookie("sessionid", sessionid, dom, secure=True, http_only=False, expires=default_exp)
        if ("steamLoginSecure", dom) not in seen_keys and access_token:
            _add_cookie(
                "steamLoginSecure",
                f"{steam_id}%7C%7C{access_token}",
                dom,
                secure=True,
                http_only=True,
                expires=default_exp,
            )

    if not any(c["name"] == "steamLoginSecure" for c in collected):
        raise RuntimeError("未能从 Steam 获取有效的 steamLoginSecure 登录 Cookie")

    return steam_id, collected
