"""Local Steam Desktop Client Screenshot Library importer (`screenshots.vdf` + JPEG + thumbnails).

Because Valve cryptographically locked `steamcommunity.com/sharedfiles/edititem/767/3/` to
`file_type=3` (Artwork) via `wg_hmac`, web uploads can no longer spoof `file_type=5` (Screenshot).
For static showcase images (`.png` / `.jpg` / `.webp`), importing them directly into the local
Steam Desktop Client's screenshot directory (`<Steam>/userdata/<AccountID>/760/remote/<AppID>/screenshots/`)
and updating `760/screenshots.vdf` lets the user click "Upload" inside Steam's official Screenshot
Manager (`View -> Screenshots`) to publish 100% genuine `file_type=5` Screenshots that equip into
the Steam Screenshot Showcase (`type=7`).
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

STEAM_ID64_BASE = 76561197960265728
DEFAULT_FALLBACK_APPID = "730"


def steamid64_to_account_id(steamid64: Optional[str]) -> Optional[str]:
    """Convert a 17-digit SteamID64 string to Steam3 32-bit AccountID string."""
    s = str(steamid64 or "").strip()
    if not s.isdigit():
        return None
    val = int(s)
    if val <= STEAM_ID64_BASE:
        return None
    return str(val - STEAM_ID64_BASE)


def find_steam_install_dir(steam_dir: Optional[Path] = None) -> Optional[Path]:
    """Locate the local Steam installation directory via Windows Registry or standard paths."""
    if steam_dir is not None:
        p = Path(steam_dir).resolve()
        return p if (p / "userdata").is_dir() else None

    if sys.platform == "win32":
        try:
            import winreg  # type: ignore

            for reg_path, value_name in (
                (r"Software\Valve\Steam", "SteamPath"),
                (r"Software\Valve\Steam", "InstallPath"),
            ):
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path) as key:
                        raw, _ = winreg.QueryValueEx(key, value_name)
                        cand = Path(str(raw)).resolve()
                        if (cand / "userdata").is_dir():
                            return cand
                except OSError:
                    pass
        except Exception:
            pass
        for cand in (
            Path(r"C:\Program Files (x86)\Steam"),
            Path(r"C:\Program Files\Steam"),
            Path(r"D:\Steam"),
            Path(r"E:\Steam"),
            Path(r"F:\Steam"),
        ):
            if (cand / "userdata").is_dir():
                return cand.resolve()
    elif sys.platform == "darwin":
        cand = Path.home() / "Library" / "Application Support" / "Steam"
        if (cand / "userdata").is_dir():
            return cand.resolve()
    else:
        for cand in (
            Path.home() / ".steam" / "steam",
            Path.home() / ".local" / "share" / "Steam",
        ):
            if (cand / "userdata").is_dir():
                return cand.resolve()
    return None


def find_steam_userdata_account(
    steam_root: Path,
    steamid64_hint: Optional[str] = None,
    account_id_hint: Optional[str] = None,
) -> Path:
    """Resolve `<Steam>/userdata/<AccountID>` honoring explicit hints or most recently active account."""
    userdata = Path(steam_root) / "userdata"
    if not userdata.is_dir():
        raise FileNotFoundError(f"未在 Steam 目录下找到 userdata 文件夹: {userdata}")

    for raw_aid in (account_id_hint, steamid64_to_account_id(steamid64_hint)):
        if raw_aid and str(raw_aid).isdigit():
            cand = userdata / str(raw_aid)
            if cand.is_dir():
                return cand

    # Fallback: pick most recently modified numeric account dir that already has 760/screenshots.vdf (or 760/)
    candidates: List[Tuple[int, float, Path]] = []
    for entry in userdata.iterdir():
        if not entry.is_dir() or not entry.name.isdigit() or entry.name == "0":
            continue
        vdf = entry / "760" / "screenshots.vdf"
        d760 = entry / "760"
        if vdf.is_file():
            candidates.append((2, vdf.stat().st_mtime, entry))
        elif d760.is_dir():
            candidates.append((1, d760.stat().st_mtime, entry))
        else:
            candidates.append((0, entry.stat().st_mtime, entry))
    if not candidates:
        raise FileNotFoundError(f"Steam userdata 目录下未找到已登录账号目录: {userdata}")
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]


def _tokenize_vdf(text: str) -> List[Tuple[str, str]]:
    """Tokenize Valve KeyValues VDF into `('STR', val)`, `('{', '{')`, `('}', '}')`."""
    tokens: List[Tuple[str, str]] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n\ufeff":
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch in "{}":
            tokens.append((ch, ch))
            i += 1
            continue
        if ch == '"':
            i += 1
            buf: List[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
                    i += 2
                elif c == '"':
                    i += 1
                    break
                else:
                    buf.append(c)
                    i += 1
            tokens.append(("STR", "".join(buf)))
            continue
        # Bare unquoted token
        j = i
        while j < n and text[j] not in ' \t\r\n{}"':
            j += 1
        tokens.append(("STR", text[i:j]))
        i = j
    return tokens


def parse_vdf(text: str) -> Dict[str, Any]:
    """Parse Valve KeyValues VDF text into nested dicts."""
    tokens = _tokenize_vdf(text)
    pos = 0

    def _parse_block() -> Dict[str, Any]:
        nonlocal pos
        obj: Dict[str, Any] = {}
        while pos < len(tokens):
            kind, val = tokens[pos]
            if kind == "}":
                pos += 1
                break
            if kind != "STR":
                pos += 1
                continue
            key = val
            pos += 1
            if pos >= len(tokens):
                break
            vkind, vval = tokens[pos]
            if vkind == "{":
                pos += 1
                obj[key] = _parse_block()
            elif vkind == "STR":
                pos += 1
                obj[key] = vval
            else:
                break
        return obj

    return _parse_block()


def _escape_vdf(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def dump_vdf(data: Dict[str, Any], indent: int = 0) -> str:
    """Serialize nested dict into Valve's standard tab-indented KeyValues VDF format."""
    lines: List[str] = []
    pad = "\t" * indent
    for key, val in data.items():
        ek = _escape_vdf(key)
        if isinstance(val, dict):
            lines.append(f'{pad}"{ek}"')
            lines.append(f"{pad}{{")
            if val:
                lines.append(dump_vdf(val, indent + 1))
            lines.append(f"{pad}}}")
        else:
            ev = _escape_vdf(str(val))
            lines.append(f'{pad}"{ek}"\t\t"{ev}"')
    return "\n".join(lines)


def _pick_target_appid(root_dict: Dict[str, Any], remote_dir: Path, explicit_appid: Optional[str]) -> str:
    if explicit_appid and str(explicit_appid).strip().isdigit():
        return str(explicit_appid).strip()
    # Prefer an AppID that already exists inside screenshots.vdf (so Steam groups under a game the user owns)
    for k, v in root_dict.items():
        if k.isdigit() and isinstance(v, dict):
            return k
    if remote_dir.is_dir():
        for entry in sorted(remote_dir.iterdir()):
            if entry.is_dir() and entry.name.isdigit():
                return entry.name
    return DEFAULT_FALLBACK_APPID


def _is_animated_file(path: Path) -> bool:
    if path.suffix.lower() == ".gif":
        try:
            with Image.open(path) as im:
                return bool(getattr(im, "is_animated", False) or getattr(im, "n_frames", 1) > 1)
        except Exception:
            return True
    return False


def import_showcase_to_steam_screenshots(
    files: List[Path],
    steam_dir: Optional[Path] = None,
    steamid64_hint: Optional[str] = None,
    account_id_hint: Optional[str] = None,
    appid: Optional[str] = None,
) -> Dict[str, Any]:
    """Import static showcase images into local Steam Client Screenshot Library (`screenshots.vdf`).

    Rejects animated GIFs cleanly because Steam's Desktop Screenshot Uploader only accepts static JPEG.
    """
    if not files:
        raise ValueError("没有可导入 Steam 截图库的图片文件。")

    for p in files:
        if not p.is_file():
            raise FileNotFoundError(f"找不到待导入截图文件: {p}")
        if _is_animated_file(p) or p.suffix.lower() == ".gif":
            raise ValueError(
                "[SCREENSHOT_WEB_BLOCKED] Steam 截图展柜不支持动态 GIF 导入（Valve 已通过 wg_hmac 封堵网页端 file_type=5 动图伪装，且客户端截图库仅支持静态 JPG）。"
                "如需制作 506+100 双联动态图，请改选视觉完全一致的「艺术作品展柜」；如需装入「截图展柜」，请切换为「静态展柜」后导入。"
            )

    root = find_steam_install_dir(steam_dir)
    if root is None:
        raise FileNotFoundError(
            "未自动检测到本机 Steam 安装目录（无法写入 userdata/760 截图库）。请确认已安装 Steam 客户端，或改用「仅本地生成」后手动导入。"
        )

    acct_dir = find_steam_userdata_account(root, steamid64_hint=steamid64_hint, account_id_hint=account_id_hint)
    dir_760 = acct_dir / "760"
    remote_dir = dir_760 / "remote"
    vdf_path = dir_760 / "screenshots.vdf"

    if vdf_path.is_file():
        raw_vdf = vdf_path.read_text(encoding="utf-8", errors="replace")
        parsed = parse_vdf(raw_vdf)
    else:
        parsed = {}

    ss_root = parsed.get("screenshots")
    if not isinstance(ss_root, dict):
        ss_root = {}
        parsed = {"screenshots": ss_root}

    target_appid = _pick_target_appid(ss_root, remote_dir, appid)
    app_entries = ss_root.get(target_appid)
    if not isinstance(app_entries, dict):
        app_entries = {}
        ss_root[target_appid] = app_entries

    existing_indices = [int(k) for k in app_entries.keys() if str(k).isdigit()]
    next_idx = (max(existing_indices) + 1) if existing_indices else 0

    ss_dir = remote_dir / target_appid / "screenshots"
    thumb_dir = ss_dir / "thumbnails"
    ss_dir.mkdir(parents=True, exist_ok=True)
    thumb_dir.mkdir(parents=True, exist_ok=True)

    now_ts = int(time.time())
    ts_prefix = time.strftime("%Y%m%d%H%M%S", time.localtime(now_ts))
    imported: List[Dict[str, Any]] = []

    for offset, src in enumerate(files, 1):
        fname = f"{ts_prefix}_{offset}.jpg"
        while (ss_dir / fname).exists():
            offset += 1
            fname = f"{ts_prefix}_{offset}.jpg"
        dst_jpg = ss_dir / fname
        dst_thumb = thumb_dir / fname

        with Image.open(src) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            rgb.save(dst_jpg, format="JPEG", quality=95, subsampling=0)
            tw = 200
            th = max(1, int(round(h * (tw / max(1, w)))))
            thumb = rgb.resize((tw, th), Image.Resampling.LANCZOS)
            thumb.save(dst_thumb, format="JPEG", quality=88)

        entry_ts = now_ts + offset
        rel_img = f"{target_appid}/screenshots/{fname}"
        rel_thumb = f"{target_appid}/screenshots/thumbnails/{fname}"
        app_entries[str(next_idx)] = {
            "type": "1",
            "filename": rel_img,
            "thumbnail": rel_thumb,
            "imported": "1",
            "width": str(w),
            "height": str(h),
            "gameid": str(target_appid),
            "creation": str(entry_ts),
            "Permissions": "2",
            "hscreenshot": "18446744073709551615",
        }
        imported.append({
            "source": src.name,
            "file": fname,
            "path": str(dst_jpg),
            "thumbnail": str(dst_thumb),
            "width": w,
            "height": h,
            "vdf_index": next_idx,
        })
        next_idx += 1

    if "shortcutnames" not in ss_root:
        ss_root["shortcutnames"] = {}

    # Backup existing VDF once & write atomically
    dir_760.mkdir(parents=True, exist_ok=True)
    if vdf_path.is_file():
        bak_path = dir_760 / "screenshots.vdf.bak"
        if not bak_path.exists():
            try:
                shutil.copy2(vdf_path, bak_path)
            except OSError:
                pass
    tmp_vdf = dir_760 / f"screenshots.vdf.tmp.{os.getpid()}"
    tmp_vdf.write_text(dump_vdf(parsed) + "\n", encoding="utf-8")
    tmp_vdf.replace(vdf_path)

    return {
        "ok": True,
        "mode": "screenshot_local_import",
        "steam_dir": str(root),
        "account_id": acct_dir.name,
        "appid": target_appid,
        "screenshots_dir": str(ss_dir),
        "vdf_path": str(vdf_path),
        "imported": imported,
        "instructions": (
            f"已将 {len(imported)} 张静态截图导入本机 Steam 截图库（账号 {acct_dir.name} / AppID {target_appid}）。"
            "请重启或打开 Steam 客户端 → 左上角「查看 → 截图」→ 选中并点击「上传」，上传后即可在个人资料「截图展柜」中正常装配！"
        ),
    }
