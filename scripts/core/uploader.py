"""Zero-F12 Steam Showcase Auto-Uploader, Auto-Equipper & Profile Background Fetcher.

Powered by pre-installed Windows Microsoft Edge + Playwright with persistent login in
`~/.steam-showcase/edge_profile`:
- `upload_showcase_dir`: batch-uploads 1/2/5 showcase GIFs with exact hidden-field overrides
  (`image_width=1000, image_height=1` or Workshop `480/0/0`) and blank title; optionally runs
  `equip_steam_showcase` immediately afterward for true 0-click end-to-end deployment.
- `equip_steam_showcase`: automatically equips uploaded item IDs onto `steamcommunity.com/my/edit/showcases`
  (reusing an existing matching showcase slot or claiming the first empty `<未选择>` slot; never
  overwriting unrelated showcases unless `--equip-slot` is explicitly given).
- `fetch_current_profile_background`: reads the logged-in user's live Steam profile (`steamcommunity.com/my/`),
  extracts the active animated `.webm`/`.mp4` or static background URL, and detects game-theme frosted
  glass (`backdrop-filter: blur(Npx)` + `rgba(0,0,0,A)`).
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import unquote

from .media import requests_proxies, resolve_proxy
from .specs import STEAM_UPLOAD_URL


SHARED_PROFILE_DIR = Path.home() / ".steam-showcase" / "edge_profile"
APP_ROOT_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[2]
)
SKILL_PROFILE_DIR = APP_ROOT_DIR / ".edge_profile"
STEAM_LOGIN_URL = "https://steamcommunity.com/login/home/?goto=my/"
SESSION_META_FILENAME = "_steam_showcase_meta.json"

# Centralized Steam Community DOM selectors (single place to update if Steam changes page markup)
STEAM_SELECTORS: Dict[str, str] = {
    "account_logged_in": '#account_pulldown, #global_actions a.user_avatar, a[href*="/profiles/"], a[href*="/id/"]',
    "account_pulldown": "#account_pulldown",
    "persona_name": ".actual_persona_name",
    "avatar_link": '#global_actions a.user_avatar, a.user_avatar[href*="steamcommunity.com"]',
    "upload_file_input": 'input[type="file"]',
    "upload_title": '#title, input[name="title"]',
    "upload_error": ".error_ctn, #error_display, .newmodal_content",
    "upload_submit_btn": '#SubmitItemForm .btn_green_white_innerfade, a[href*="SubmitItem"]',
    "showcase_select": 'select[name="profile_showcase[]"]',
    "showcase_save_btn": 'button.DialogButton.Primary[type="submit"], button:has-text("保存"), button:has-text("Save")',
    "bg_video_source": ".profile_animated_background video source, .has_profile_background video source",
    "bg_video": ".profile_animated_background video, .has_profile_background video",
    "bg_page": ".no_header.profile_page, .profile_page.has_profile_background, .profile_page",
    "bg_showcase_box": ".profile_customization",
}


def _capture_error_screenshot(page, out_dir: Optional[Path], filename: str = "upload_error.png") -> Optional[Path]:
    """Capture a diagnostic screenshot when Steam upload/equip fails (helpful for UI change debugging)."""
    if page is None or out_dir is None:
        return None
    try:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        shot = out_dir / filename
        page.screenshot(path=str(shot), full_page=False)
        cur_url = ""
        try:
            cur_url = page.url
        except Exception:
            pass
        print(f"  [诊断截图] 已保存失败现场截图: {shot} (URL: {cur_url})", flush=True)
        return shot
    except Exception:
        return None


def resolve_profile_dir(profile_dir: Optional[Path] = None) -> Path:
    """Resolve persistent Edge profile across source, pip, or standalone builds."""
    if profile_dir is not None:
        return Path(profile_dir).resolve()
    env_dir = os.environ.get("STEAM_SHOWCASE_PROFILE", "").strip()
    if env_dir:
        return Path(env_dir).resolve()
    if (SHARED_PROFILE_DIR / "Default").exists():
        return SHARED_PROFILE_DIR.resolve()
    if (SKILL_PROFILE_DIR / "Default").exists():
        return SKILL_PROFILE_DIR.resolve()
    return SHARED_PROFILE_DIR.resolve()


PROFILE_HOME_URL = "https://steamcommunity.com/my/"
SHOWCASE_EDIT_URL = "https://steamcommunity.com/my/edit/showcases"
STEAM_GUIDE_APP_ID = "753"
STEAM_GUIDE_CREATE_URL = f"https://steamcommunity.com/sharedfiles/editguide/?appid={STEAM_GUIDE_APP_ID}"
STEAM_GUIDE_MAX_BYTES = 2 * 1024 * 1024


def _meta_path(profile_dir: Path) -> Path:
    return profile_dir / SESSION_META_FILENAME


def _save_session_meta(profile_dir: Path, info: Dict[str, Any]) -> None:
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "logged_in": bool(info.get("logged_in")),
            "verified": bool(info.get("verified", True)),
            "account_name": info.get("account_name") or None,
            "profile_url": info.get("profile_url") or None,
            "avatar_url": info.get("avatar_url") or None,
            "checked_at": int(time.time()),
        }
        _meta_path(profile_dir).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def read_cached_steam_session(profile_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Instant disk-only read of local Steam login status & cached account identity."""
    prof = resolve_profile_dir(profile_dir)
    if not (prof / "Default").exists():
        return {
            "logged_in": False,
            "verified": True,
            "account_name": None,
            "profile_url": None,
            "avatar_url": None,
            "profile": str(prof),
        }
    mp = _meta_path(prof)
    if mp.exists():
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            return {
                "logged_in": bool(data.get("logged_in", True)),
                "verified": bool(data.get("verified", False)),
                "account_name": data.get("account_name") or None,
                "profile_url": data.get("profile_url") or None,
                "avatar_url": data.get("avatar_url") or None,
                "checked_at": data.get("checked_at"),
                "profile": str(prof),
            }
        except Exception:
            pass
    return {
        "logged_in": True,
        "verified": False,
        "account_name": None,
        "profile_url": None,
        "avatar_url": None,
        "profile": str(prof),
    }


def _parse_steam_login_secure_cookie(cookies: List[Dict[str, Any]]) -> Optional[str]:
    """Extract SteamID64 (or 'authenticated') when a valid `steamLoginSecure` cookie is present."""
    # Prefer steamcommunity.com cookie; fall back to store.steampowered.com if community cookie hasn't flushed yet
    ordered = sorted(
        cookies,
        key=lambda c: 0 if "steamcommunity.com" in str(c.get("domain") or "").lower() else 1,
    )
    for c in ordered:
        if c.get("name") == "steamLoginSecure":
            val = unquote(str(c.get("value") or "")).strip()
            if val and len(val) > 20:
                head = val.split("||", 1)[0].strip()
                return head if head.isdigit() else "authenticated"
    return None


def _get_steam_login_cookie_id(context) -> Optional[str]:
    """Read authoritative Steam login cookie directly from browser context (immune to DOM/redirect changes)."""
    try:
        cookies = context.cookies(["https://steamcommunity.com", "https://store.steampowered.com"])
        return _parse_steam_login_secure_cookie(cookies)
    except Exception:
        return None


def _extract_steam_identity(page, fallback_steamid: Optional[str] = None) -> Dict[str, Optional[str]]:
    """Read Steam display name, profile URL, and avatar URL from any logged-in Steam Community page."""
    ident: Dict[str, Optional[str]] = {"account_name": None, "profile_url": None, "avatar_url": None}
    try:
        raw = page.evaluate(
            """(sel) => {
                const persona = document.querySelector(sel.persona_name);
                const pull = document.querySelector(sel.account_pulldown);
                const avatarLink = document.querySelector(sel.avatar_link);
                const avatarImg = avatarLink ? avatarLink.querySelector('img') : null;
                const profData = window.g_rgProfileData || {};
                const name = (persona && persona.innerText.trim())
                    || (profData.personaname && String(profData.personaname).trim())
                    || (pull && pull.innerText.trim())
                    || '';
                const profileUrl = (avatarLink && avatarLink.href)
                    || (profData.url && String(profData.url).trim())
                    || (window.g_steamID ? `https://steamcommunity.com/profiles/${window.g_steamID}/` : '');
                const avatarUrl = avatarImg ? avatarImg.src : '';
                return { account_name: name || null, profile_url: profileUrl || null, avatar_url: avatarUrl || null };
            }""",
            STEAM_SELECTORS,
        )
        if isinstance(raw, dict):
            ident["account_name"] = raw.get("account_name") or None
            ident["profile_url"] = raw.get("profile_url") or None
            ident["avatar_url"] = raw.get("avatar_url") or None
    except Exception:
        pass
    if not ident["profile_url"] and fallback_steamid and fallback_steamid.isdigit():
        ident["profile_url"] = f"https://steamcommunity.com/profiles/{fallback_steamid}/"
    return ident

# Steam `profile_showcase[]` <select> values (verified live on steamcommunity.com/my/edit/showcases)
SHOWCASE_TYPE_IDS: Dict[str, str] = {
    "screenshot": "7",
    "workshop": "12",
    "artwork": "13",
    "vinyl": "15",
    "guide": "16",
    "featured": "22",
}


def _is_isolated_windows_desktop() -> bool:
    """Detect if running inside a non-Default Windows desktop (e.g., agent exebox) where GUI windows are hidden."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        hdesk = user32.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
        buf = ctypes.create_unicode_buffer(256)
        needed = ctypes.c_uint()
        user32.GetUserObjectInformationW(hdesk, 2, buf, 512, ctypes.byref(needed))
        name = buf.value.strip().lower()
        return bool(name and name != "default")
    except Exception:
        return False


def _ensure_playwright():
    try:
        from .runtime_manager import ensure_runtime_paths

        ensure_runtime_paths()
    except Exception:
        pass
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
        return sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "[PLAYWRIGHT_MISSING] 未安装 Steam 自动上传驱动（Playwright）。请在工作台右上角「组件」中一键下载，或运行 `steam-showcase install-component playwright`。"
        ) from exc


def _launch_persistent_edge(p, profile_dir: Path, headless: bool, proxy: Optional[str] = None):
    """Launch persistent Chromium context preferring pre-installed Microsoft Edge (with optional proxy)."""
    profile_dir.mkdir(parents=True, exist_ok=True)
    resolved_proxy = resolve_proxy(proxy)
    last_err = None
    for ch in ("msedge", "chrome", None):
        try:
            kwargs: Dict[str, Any] = dict(
                user_data_dir=str(profile_dir),
                headless=headless,
                viewport={"width": 1366, "height": 900},
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-background-mode",
                ],
            )
            if ch:
                kwargs["channel"] = ch
            if resolved_proxy:
                server = resolved_proxy if "://" in resolved_proxy else f"http://{resolved_proxy}"
                kwargs["proxy"] = {"server": server}
            return p.chromium.launch_persistent_context(**kwargs)
        except Exception as e:
            last_err = e
    err_str = str(last_err or "")
    if any(k in err_str.lower() for k in ("singleton", "existing browser", "in use", "target page, context or browser has been closed")):
        raise RuntimeError(
            "Edge 登录配置目录正被另一个浏览器窗口占用，请先关闭已弹出的 Steam 登录/上传 Edge 窗口后重试。"
            f"\n原始错误: {err_str}"
        )
    raise RuntimeError(f"无法启动浏览器 (Edge/Chrome): {last_err}")


def _wait_for_upload_form(page, login_timeout_sec: int = 240, headless: bool = False) -> None:
    """Ensure the user is signed in and Steam's upload form (`#title` + file input) is ready."""
    page.goto(STEAM_UPLOAD_URL, wait_until="domcontentloaded", timeout=60000)
    if not headless:
        try:
            page.bring_to_front()
        except Exception:
            pass

    deadline = time.time() + login_timeout_sec
    announced_login = False
    while time.time() < deadline:
        url = page.url.lower()
        has_file_input = page.locator(STEAM_SELECTORS["upload_file_input"]).count() > 0
        has_title = page.locator(STEAM_SELECTORS["upload_title"]).count() > 0
        if "edititem/767/3" in url and has_file_input and has_title:
            return

        if ("login" in url or not has_file_input) and not announced_login:
            if headless or _is_isolated_windows_desktop():
                raise RuntimeError(
                    "Steam 登录态未保存或已过期（当前处于静默/隔离桌面模式，无法显示扫码窗口）。"
                    "请在资源管理器中双击输出目录下的 `一键上传到Steam.bat` 重新扫码登录一次即可恢复全自动上传！"
                )
            print("\n>>> 请在弹出的 Microsoft Edge 窗口中用 Steam 手机扫码（或输账号密码）登录。")
            print(">>> 登录完成后脚本会自动继续上传全部文件，并记住登录态，下次无需再扫！\n", flush=True)
            announced_login = True

        if announced_login and "login" not in url and "steamcommunity.com" in url and "edititem/767/3" not in url:
            if page.locator(STEAM_SELECTORS["account_logged_in"]).count() > 0:
                page.goto(STEAM_UPLOAD_URL, wait_until="domcontentloaded", timeout=60000)
                continue

        time.sleep(1.5)

    raise TimeoutError(f"等待 Steam 登录超时（>{login_timeout_sec}秒）。请登录后重试。")


def _wait_for_guide_form(page, login_timeout_sec: int = 240, headless: bool = False) -> None:
    """Ensure the user is signed in and Steam's official Guide creation form (`editguide/?appid=753`) is ready."""
    page.goto(STEAM_GUIDE_CREATE_URL, wait_until="domcontentloaded", timeout=60000)
    if not headless:
        try:
            page.bring_to_front()
        except Exception:
            pass

    deadline = time.time() + login_timeout_sec
    announced_login = False
    while time.time() < deadline:
        url = page.url.lower()
        has_file_input = page.locator('#SubmitGuideForm input[type="file"], input[name="file"]').count() > 0
        has_title = page.locator("#title, input[name='title']").count() > 0
        if "editguide" in url and has_file_input and has_title:
            return

        if ("login" in url or not has_file_input) and not announced_login:
            if headless or _is_isolated_windows_desktop():
                raise RuntimeError("Steam 登录态未保存或已过期，请先在工作台扫码登录后重试。")
            print("\n>>> 请在弹出的 Microsoft Edge 窗口中用 Steam 手机扫码登录，登录后会自动创建指南。", flush=True)
            announced_login = True

        if announced_login and "login" not in url and "steamcommunity.com" in url and "editguide" not in url:
            if page.locator(STEAM_SELECTORS["account_logged_in"]).count() > 0:
                page.goto(STEAM_GUIDE_CREATE_URL, wait_until="domcontentloaded", timeout=60000)
                continue

        time.sleep(1.5)

    raise TimeoutError(f"等待 Steam 指南创建页超时（>{login_timeout_sec}秒）。请登录后重试。")


def _upload_steam_guide(
    page,
    gif_path: Path,
    custom_title: Optional[str] = None,
    description: Optional[str] = None,
    auto_favorite: bool = True,
    upload_timeout_sec: int = 90,
    headless: bool = False,
) -> Dict[str, str]:
    """Create a real Steam Community Guide via `editguide/?appid=753` (file_type=9, <=2MB branding image),
    add a minimal content section via `setguidesubsection`, publish it publicly, and optionally favorite it
    for Favorite Guide Showcase (`type=15`, used by `vinyl`)."""
    if gif_path.stat().st_size > STEAM_GUIDE_MAX_BYTES:
        raise ValueError(
            f"Steam 指南封面不能超过 2 MB: {gif_path.name} ({gif_path.stat().st_size / 1048576:.2f} MB)"
        )

    _wait_for_guide_form(page, headless=headless)

    # 1. Attach branding image (<= 2MB)
    file_input = page.locator('#SubmitGuideForm input[type="file"], input[name="file"]').first
    file_input.set_input_files(str(gif_path))
    time.sleep(1.0)

    # 2. Fill title, description, ownership check, and category tag
    # Note: Steam Guide SubmitGuide() runs v_trim(title) >= 1; Braille blank U+2800 stays visually blank.
    guide_title = (custom_title or "").strip() or ("\u2800" if not auto_favorite else "♫")
    guide_desc = (description or "").strip() or guide_title
    prep = page.evaluate(
        """({ title, desc }) => {
            const titleEl = document.getElementById('title') || document.querySelector('[name="title"]');
            if (titleEl) titleEl.value = title;
            const descEl = document.getElementById('description') || document.querySelector('textarea[name="description"]');
            if (descEl) descEl.value = desc;
            const own = document.getElementById('ownership_check') || document.querySelector('input[name="ownership_check"]');
            if (own) own.checked = true;
            const tags = Array.from(document.querySelectorAll('#SubmitGuideForm input[name="tags[]"]'));
            if (tags.length && !tags.some(c => c.checked)) {
                const pref = tags.find(c => /secrets|workshop/i.test(c.value)) || tags[0];
                pref.checked = true;
            }
            return {
                title_len: titleEl ? titleEl.value.length : 0,
                desc_len: descEl ? descEl.value.length : 0,
                owned: Boolean(own && own.checked),
                tagged: tags.some(c => c.checked),
            };
        }""",
        {"title": guide_title, "desc": guide_desc},
    )
    print(f"  [指南创建表单校验] {prep}", flush=True)

    # 3. Submit via Valve's native SubmitGuide() (signs & posts to ugc depot with appid=766, consumer_app_id=753, file_type=9)
    page.evaluate(
        """() => {
            if (typeof window.SubmitGuide === 'function') {
                window.SubmitGuide();
                return 'SubmitGuide()';
            }
            const f = document.getElementById('SubmitGuideForm');
            if (f) { f.submit(); return 'form.submit'; }
            throw new Error('未找到 Steam 指南提交表单 #SubmitGuideForm');
        }"""
    )
    print(f"  [提交创建 Steam 指南] {gif_path.name} ({gif_path.stat().st_size / 1048576:.2f} MB)...", flush=True)

    # 4. Wait for redirect to manageguide/?id=<ID> or filedetails/?id=<ID>
    guide_id: Optional[str] = None
    deadline = time.time() + upload_timeout_sec
    while time.time() < deadline:
        cur_url = page.url
        m = re.search(r"(?:manageguide|filedetails)/\?(?:[^#]*&)?id=(\d+)", cur_url)
        if m:
            guide_id = m.group(1)
            print(f"  [指南创建成功 ✓] id={guide_id} -> {cur_url}", flush=True)
            break
        err_loc = page.locator(STEAM_SELECTORS["upload_error"])
        if err_loc.count() > 0:
            try:
                txt = err_loc.first.inner_text(timeout=500).strip()
                if txt and ("错误" in txt or "Error" in txt or "失败" in txt or "MB" in txt):
                    raise RuntimeError(f"Steam 指南创建报错: {txt}")
            except RuntimeError:
                raise
            except Exception:
                pass
        time.sleep(1.0)

    if not guide_id:
        raise TimeoutError(f"创建 Steam 指南超时（>{upload_timeout_sec}s），当前页面: {page.url}")

    # 5. Add a minimal content section if needed, then publish guide publicly (visibility=0)
    try:
        page.wait_for_timeout(1200)
        # Check if guide management page has an "Add Section" form/action or PublishGuide form
        sec_res = page.evaluate(
            """({ guideId, title, desc }) => {
                const sid = window.g_sessionID || document.querySelector('input[name="sessionid"]')?.value || '';
                const hasSections = document.querySelectorAll('.subSection, .guideSubSection, [id^="SubSection_"]').length > 0;
                return { sid, hasSections, hasPublishForm: Boolean(document.getElementById('GuidePublish')), url: location.href };
            }""",
            {"guideId": guide_id, "title": guide_title, "desc": guide_desc},
        )
        sid = sec_res.get("sid") or ""

        # If no content section exists yet, create 1 minimal section via Steam's official `setguidesubsection` endpoint
        if not sec_res.get("hasSections") and sid:
            added = page.evaluate(
                """async ({ guideId, sid, title, desc }) => {
                    try {
                        const body = new URLSearchParams({
                            sessionid: sid,
                            id: guideId,
                            title: title,
                            description: desc,
                        });
                        const r = await fetch('https://steamcommunity.com/sharedfiles/setguidesubsection', {
                            method: 'POST',
                            credentials: 'include',
                            headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
                            body: body.toString(),
                        });
                        return { status: r.status, ok: r.ok };
                    } catch (e) {
                        return { error: String(e) };
                    }
                }""",
                {"guideId": guide_id, "sid": sid, "title": guide_title, "desc": guide_desc},
            )
            print(f"  [自动补充指南章节] {added}", flush=True)
            page.wait_for_timeout(800)

        # Publish the guide publicly (try GuidePublish form + official itemsetvisibility endpoint)
        if sid:
            pub_res = page.evaluate(
                """async ({ guideId, sid }) => {
                    const out = {};
                    try {
                        const b1 = new URLSearchParams({ sessionid: sid, id: guideId, visibility: '0' });
                        const r1 = await fetch('https://steamcommunity.com/sharedfiles/itemsetvisibility', {
                            method: 'POST',
                            credentials: 'include',
                            headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
                            body: b1.toString(),
                        });
                        out.setVisibility = r1.status;
                    } catch (e) {
                        out.setVisibilityErr = String(e);
                    }
                    try {
                        const f = document.getElementById('GuidePublish');
                        if (f) {
                            const b2 = new URLSearchParams(new FormData(f));
                            const r2 = await fetch(f.action || 'https://steamcommunity.com/sharedfiles/publishguide', {
                                method: 'POST',
                                credentials: 'include',
                                headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
                                body: b2.toString(),
                            });
                            out.publishGuide = r2.status;
                        }
                    } catch (e) {
                        out.publishGuideErr = String(e);
                    }
                    return out;
                }""",
                {"guideId": guide_id, "sid": sid},
            )
            print(f"  [自动公开发布指南] {pub_res}", flush=True)
            page.wait_for_timeout(1000)
    except Exception as exc:
        print(f"  [指南发布提示] 自动发布步骤遇异常（可于指南页手动点发布）: {exc}", flush=True)

    # 6. Optionally visit guide filedetails page and auto-favorite (required for Favorite Guide Showcase type=15)
    details_url = f"https://steamcommunity.com/sharedfiles/filedetails/?id={guide_id}"
    if auto_favorite:
        try:
            page.goto(details_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(1200)
            fav_res = page.evaluate(
                """() => {
                    const btn = document.getElementById('FavoriteItemBtn');
                    if (!btn) return 'no_btn';
                    if (btn.classList.contains('toggled')) return 'already_favorited';
                    btn.click();
                    return 'clicked';
                }"""
            )
            if fav_res == "clicked":
                page.wait_for_timeout(1200)
            print(f"  [自动收藏黑胶指南] status={fav_res}", flush=True)
        except Exception as exc:
            print(f"  [自动收藏提示] 收藏按钮点击跳过: {exc}", flush=True)

    return {"file": gif_path.name, "id": guide_id, "appid": STEAM_GUIDE_APP_ID, "url": details_url}


def _upload_vinyl_guide(
    page,
    gif_path: Path,
    custom_title: Optional[str] = None,
    description: Optional[str] = None,
    upload_timeout_sec: int = 90,
    headless: bool = False,
) -> Dict[str, str]:
    """Backward-compatible wrapper for creating & favoriting a vinyl Steam Guide (`editguide/?appid=753`)."""
    return _upload_steam_guide(
        page,
        gif_path=gif_path,
        custom_title=custom_title,
        description=description,
        auto_favorite=True,
        upload_timeout_sec=upload_timeout_sec,
        headless=headless,
    )


def _upload_single_file(
    page,
    gif_path: Path,
    mode: str,
    blank_title: bool = True,
    custom_title: Optional[str] = None,
    description: Optional[str] = None,
    upload_timeout_sec: int = 90,
    headless: bool = False,
) -> Dict[str, str]:
    """Upload one Artwork / Featured Artwork file via `edititem/767/3/` with long-artwork dimension override."""
    if mode not in ("artwork", "featured"):
        raise ValueError(
            f"edititem/767/3/ 已被 Steam wg_hmac 锁定为艺术作品 (file_type=3)，拒绝在此接口上传 mode={mode}"
        )
    _wait_for_upload_form(page, headless=headless)

    # 1. Attach GIF/PNG file FIRST (Steam's onchange handler populates image_width/image_height)
    file_input = page.locator(STEAM_SELECTORS["upload_file_input"]).first
    file_input.set_input_files(str(gif_path))
    time.sleep(1.5)

    # 2. Inject long-artwork width/height override (not covered by wg_hmac), blank title, and creator agreement
    inject_result = page.evaluate(
        """({ blankTitle, customTitle, description }) => {
            const titleEl = document.getElementById('title') || document.querySelector('[name="title"]');
            if (titleEl) {
                if (customTitle && customTitle.trim()) {
                    titleEl.value = customTitle.trim();
                } else if (blankTitle) {
                    window.v_trim = function(s) { return s; };
                    titleEl.value = ' \\n' + '\\t'.repeat(126);
                } else {
                    titleEl.value = '\\u{E0021}';
                }
            }
            if (description && description.trim()) {
                const descEl = document.getElementById('description') || document.querySelector('textarea[name="description"]');
                if (descEl) descEl.value = description.trim();
            }

            const $J = window.$J || window.jQuery;
            if ($J) {
                $J('#image_width').val(1000).attr('id', '');
                $J('#image_height').val(1).attr('id', '');
            } else {
                const w = document.getElementsByName('image_width')[0];
                const h = document.getElementsByName('image_height')[0];
                if (w) { w.value = 1000; w.removeAttribute('id'); }
                if (h) { h.value = 1; h.removeAttribute('id'); }
            }

            const agree = document.getElementById('agree_terms') || document.querySelector('input[name="agree_terms"]');
            if (agree) agree.checked = true;

            return {
                width: document.getElementsByName('image_width')[0]?.value || '',
                height: document.getElementsByName('image_height')[0]?.value || '',
                consumer_app_id: document.getElementsByName('consumer_app_id')[0]?.value || '',
                file_type: document.getElementsByName('file_type')[0]?.value || '',
                agreed: Boolean(agree && agree.checked),
                title_len: titleEl ? titleEl.value.length : 0,
                desc_len: description ? description.trim().length : 0,
            };
        }""",
        {"blankTitle": blank_title, "customTitle": custom_title, "description": description or ""},
    )
    print(f"  [参数注入校验] {inject_result}", flush=True)

    # 3. Submit via Steam's native SubmitItem(false) or Save button
    submitted = page.evaluate(
        """(submitBtnSel) => {
            if (typeof window.SubmitItem === 'function') {
                window.SubmitItem(false);
                return 'SubmitItem(false)';
            }
            const btn = document.querySelector(submitBtnSel);
            if (btn) {
                btn.click();
                return 'button.click';
            }
            const form = document.getElementById('SubmitItemForm') || document.querySelector('form[name="ugcupload"]');
            if (form) {
                form.submit();
                return 'form.submit';
            }
            return 'not_found';
        }""",
        STEAM_SELECTORS["upload_submit_btn"],
    )
    print(f"  [提交上传] {gif_path.name} ({gif_path.stat().st_size / 1048576:.2f} MB) via {submitted}...", flush=True)

    # 4. Wait for redirect to sharedfiles/filedetails/?id=...
    deadline = time.time() + upload_timeout_sec
    while time.time() < deadline:
        cur_url = page.url
        m = re.search(r"filedetails/\?id=(\d+)", cur_url)
        if m:
            item_id = m.group(1)
            print(f"  [上传成功 ✓] {gif_path.name} -> {cur_url}", flush=True)
            return {"file": gif_path.name, "id": item_id, "url": cur_url}

        err_loc = page.locator(STEAM_SELECTORS["upload_error"])
        if err_loc.count() > 0:
            try:
                txt = err_loc.first.inner_text(timeout=500).strip()
                if txt and ("错误" in txt or "Error" in txt or "失败" in txt or "MB" in txt):
                    raise RuntimeError(f"Steam 上传报错: {txt}")
            except RuntimeError:
                raise
            except Exception:
                pass

        time.sleep(1.0)

    raise TimeoutError(f"上传 {gif_path.name} 超时（>{upload_timeout_sec}s），当前页面: {page.url}")


def _equip_on_page(
    page,
    mode: str,
    item_ids: List[str],
    equip_slot: Optional[int] = None,
    dry_run: bool = False,
    screenshot_path: Optional[Path] = None,
) -> dict:
    """Equip uploaded item IDs onto `steamcommunity.com/my/edit/showcases` inside an active authenticated page.

    Slot selection policy:
    - If `equip_slot` (1-based) is given, targets showcase slot `equip_slot - 1`.
    - Otherwise prefers the FIRST slot that already displays the matching showcase type (`13`/`22`/`12`/`7`).
    - If none matches, claims the FIRST empty (`value="0"`, `<未选择>`) slot.
    - Never silently overwrites an unrelated showcase slot.
    """
    target_type = SHOWCASE_TYPE_IDS.get(mode)
    if not target_type:
        raise ValueError(f"不支持自动装配的展柜模式: {mode}")

    page.goto(SHOWCASE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2500)
    if "login" in page.url.lower():
        raise RuntimeError("Steam 登录态已过期，请重新扫码登录。")

    # Inspect current showcase slots
    slots = page.evaluate(
        """(selectSel) => {
            return Array.from(document.querySelectorAll(selectSel)).map((sel, i) => {
                const pidEl = document.getElementById(`showcase_${i}_purchaseid`);
                return {
                    idx: i,
                    id: sel.id,
                    value: sel.value,
                    purchaseid: pidEl ? pidEl.value : '0',
                    label: sel.options[sel.selectedIndex]?.text?.trim() || '',
                    hasTargetOption: Array.from(sel.options).some(o => ['7', '12', '13', '15', '16', '22'].includes(o.value)),
                };
            });
        }""",
        STEAM_SELECTORS["showcase_select"],
    )
    if not slots:
        raise RuntimeError("未能在 Steam 展柜设置页找到展柜槽位（可能账号等级 < 10 级或页面未加载完成）。")

    chosen = None
    switched_type = False
    if equip_slot is not None:
        idx0 = equip_slot - 1
        if idx0 < 0 or idx0 >= len(slots):
            raise ValueError(f"--equip-slot {equip_slot} 超出范围（当前账号共有 {len(slots)} 个展柜槽位）")
        chosen = slots[idx0]
        switched_type = chosen["value"] != target_type
    else:
        for s in slots:
            if s["value"] == target_type:
                chosen = s
                break
        if chosen is None:
            for s in slots:
                if s["value"] == "0":
                    chosen = s
                    switched_type = True
                    break
        if chosen is None:
            summary = ", ".join(f"#{s['idx']+1}:{s['label']}" for s in slots[:10])
            raise RuntimeError(
                f"未找到现成的 {mode} 展柜或空闲展柜槽位（现有槽位: {summary}）。"
                "为防止误覆盖其他展柜，请显式传入 `--equip-slot N` 指定要替换第几个展柜槽位。"
            )

    slot_idx = chosen["idx"]
    print(
        f"[自动装配] 选中第 {slot_idx + 1} 个展柜槽位 ({chosen['id']}, 当前='{chosen['label']}', "
        f"{'切换类型' if switched_type else '复用同类型槽位'})",
        flush=True,
    )

    if dry_run:
        return {
            "dry_run": True,
            "slot_number": slot_idx + 1,
            "select_id": chosen["id"],
            "current_label": chosen["label"],
            "will_switch_type": switched_type,
            "target_type": target_type,
            "item_ids": item_ids,
        }

    # If the slot wasn't already the target showcase type, switch it and let Steam load the sub-form
    if switched_type:
        page.evaluate(
            """({ selectId, targetType }) => {
                const sel = document.getElementById(selectId);
                if (!sel) throw new Error('Select not found: ' + selectId);
                const opt = Array.from(sel.options).find(o => o.value === targetType && !o.disabled);
                if (!opt) throw new Error('该账号目前没有可用的目标展柜选项 (type=' + targetType + ')');
                sel.value = targetType;
                opt.selected = true;
                sel.dispatchEvent(new Event('change', { bubbles: true }));
                if (window.$J) window.$J(sel).trigger('change');
            }""",
            {"selectId": chosen["id"], "targetType": target_type},
        )
        page.wait_for_timeout(2500)

    # Re-read purchaseid after potential showcase switch
    purchase_id = page.evaluate(
        """(idx) => {
            const el = document.getElementById(`showcase_${idx}_purchaseid`);
            return el ? (el.value || '0') : '0';
        }""",
        slot_idx,
    )
    cfg_key = f"{target_type}_{purchase_id}"

    # Build slot->publishedfileid map (+ extra per-slot fields like [appid] required by Favorite Guide type 15)
    # For artwork/screenshot (2-piece): slot 0 = main, slot 1 = side, slots 2 & 3 = "" (cleanly hides extra small boxes!)
    # For featured (1-piece): slot 0 = main
    # For vinyl (Favorite Guide type 15): slot 0 publishedfileid = guide_id AND slot 0 appid = "753"
    # For workshop (5-piece): slots 0..4 = 5 workshop IDs
    slot_values: Dict[int, str] = {}
    extra_slot_fields: Dict[str, str] = {}
    if mode in ("artwork", "screenshot"):
        slot_values[0] = str(item_ids[0])
        slot_values[1] = str(item_ids[1]) if len(item_ids) > 1 else ""
        slot_values[2] = ""
        slot_values[3] = ""
    elif mode == "featured":
        slot_values[0] = str(item_ids[0])
    elif mode == "vinyl":
        slot_values[0] = str(item_ids[0])
        extra_slot_fields[f"rgShowcaseConfig[{cfg_key}][0][appid]"] = STEAM_GUIDE_APP_ID
    elif mode == "workshop":
        for k in range(5):
            slot_values[k] = str(item_ids[k]) if k < len(item_ids) else ""
    elif mode == "guide":
        for k in range(4):
            val = str(item_ids[k]) if k < len(item_ids) else ""
            slot_values[k] = val
            if val:
                extra_slot_fields[f"rgShowcaseConfig[{cfg_key}][{k}][appid]"] = STEAM_GUIDE_APP_ID

    # Populate Steam's exact hidden inputs `rgShowcaseConfig[<type>_<pid>][<slot>][publishedfileid]` (+ optional `[appid]`)
    apply_res = page.evaluate(
        """({ cfgKey, slotValues, extraFields, selectId }) => {
            const form = document.querySelector('form[action*="edit"], form');
            if (!form) throw new Error('Showcase edit form not found');
            const sel = document.getElementById(selectId);
            const container = sel ? (sel.closest('.profile_showcase_selector') || form) : form;

            const setHidden = (name, val) => {
                let inp = document.querySelector(`input[name="${name}"]`);
                if (!inp) {
                    inp = document.createElement('input');
                    inp.type = 'hidden';
                    inp.name = name;
                    container.appendChild(inp);
                }
                inp.value = val;
            };

            const updated = {};
            for (const [slotStr, val] of Object.entries(slotValues)) {
                const name = `rgShowcaseConfig[${cfgKey}][${slotStr}][publishedfileid]`;
                setHidden(name, val);
                updated[name] = val;
            }
            for (const [name, val] of Object.entries(extraFields || {})) {
                setHidden(name, val);
                updated[name] = val;
            }
            return updated;
        }""",
        {"cfgKey": cfg_key, "slotValues": slot_values, "extraFields": extra_slot_fields, "selectId": chosen["id"]},
    )
    print(f"  [写入展柜字段] {apply_res}", flush=True)

    # Click primary Save button and wait for Steam confirmation
    save_btn = page.locator(STEAM_SELECTORS["showcase_save_btn"]).first
    save_btn.scroll_into_view_if_needed()
    save_btn.click()
    page.wait_for_timeout(3000)

    # Verify by visiting the user's live profile page and optionally capturing a verification screenshot
    page.goto(PROFILE_HOME_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2500)
    verified = page.evaluate(
        """(ids) => {
            const html = document.documentElement.innerHTML;
            const found = ids.filter(id => html.includes(id));
            return { profileUrl: location.href, foundIds: found, allPresent: found.length === ids.length };
        }""",
        item_ids,
    )
    if screenshot_path:
        try:
            page.screenshot(path=str(screenshot_path), full_page=False)
        except Exception:
            pass

    print(
        f"[装配完成 ✓] 个人主页: {verified['profileUrl']} | 页面命中作品 ID: {verified['foundIds']}",
        flush=True,
    )
    return {
        "dry_run": False,
        "slot_number": slot_idx + 1,
        "cfg_key": cfg_key,
        "item_ids": item_ids,
        "profile_url": verified["profileUrl"],
        "verified_ids": verified["foundIds"],
        "all_verified": verified["allPresent"],
        "screenshot": str(screenshot_path) if screenshot_path and screenshot_path.exists() else None,
    }


def equip_showcase_dir(
    out_dir: Path,
    mode: Optional[str] = None,
    equip_slot: Optional[int] = None,
    profile_dir: Optional[Path] = None,
    dry_run: bool = False,
    proxy: Optional[str] = None,
) -> dict:
    """Equip previously uploaded items (from `uploaded_items.json`) directly onto the user's Steam profile."""
    out_dir = Path(out_dir).resolve()
    rec_path = out_dir / "uploaded_items.json"
    if not rec_path.exists():
        raise FileNotFoundError(f"找不到上传记录 {rec_path}，请先运行 upload 或 build --upload。")

    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    if (out_dir / "upload_pending.json").exists():
        raise ValueError("上传尚未完成，请先续传。")
    mode = mode or rec.get("mode", "artwork")
    item_ids = [str(x["id"]) for x in rec.get("items", []) if x.get("id")]
    if not item_ids:
        raise ValueError(f"{rec_path} 中没有有效的 Steam 作品 ID。")

    sync_playwright = _ensure_playwright()
    prof = resolve_profile_dir(profile_dir)
    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=True, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            if rec.get("account") and rec["account"] != _get_steam_login_cookie_id(context):
                raise ValueError("请使用原上传账号装柜。")
            shot = out_dir / "equipped_profile.png" if not dry_run else None
            try:
                res = _equip_on_page(page, mode=mode, item_ids=item_ids, equip_slot=equip_slot, dry_run=dry_run, screenshot_path=shot)
            except Exception:
                _capture_error_screenshot(page, out_dir, "equip_error.png")
                raise
            if not dry_run:
                (out_dir / "equipped_result.json").write_text(
                    json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            return res
        finally:
            context.close()


def fetch_current_profile_background(
    profile_url: Optional[str] = None,
    profile_dir: Optional[Path] = None,
    proxy: Optional[str] = None,
) -> dict:
    """Detect the active Steam profile background URL (animated .webm/.mp4 or static image),
    game-theme frosted glass, and LIVE layout geometry at Steam's 1920x1080 reference viewport
    (header height, full_width_background mode, and per-slot showcase coordinates).
    """
    sync_playwright = _ensure_playwright()
    prof = resolve_profile_dir(profile_dir)
    target_url = profile_url or PROFILE_HOME_URL

    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=True, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            try:
                page.set_viewport_size({"width": 1920, "height": 1080})
            except Exception:
                pass
            page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
            if "login" in page.url.lower():
                raise RuntimeError("尚未登录 Steam，无法读取个人主页背景（可传入公开主页 URL 或先扫码登录一次）。")

            raw = page.evaluate(
                """(sel) => {
                    const sources = Array.from(
                        document.querySelectorAll(sel.bg_video_source)
                    ).map(s => ({ src: s.src, type: s.type || '' }));
                    const vids = Array.from(
                        document.querySelectorAll(sel.bg_video)
                    ).map(v => v.currentSrc || v.src).filter(Boolean);

                    const pageEl = document.querySelector(sel.bg_page);
                    const bgImage = pageEl ? getComputedStyle(pageEl).backgroundImage : '';
                    const isFullWidthBg = Boolean(pageEl && pageEl.classList.contains('full_width_background'));
                    const bgSize = pageEl ? getComputedStyle(pageEl).backgroundSize : '';

                    const videoEl = document.querySelector('.profile_animated_background video');
                    const pageRect = pageEl ? pageEl.getBoundingClientRect() : null;
                    const videoRect = (videoEl && videoEl.getBoundingClientRect().width > 0)
                        ? videoEl.getBoundingClientRect()
                        : null;
                    const originX = videoRect ? videoRect.left : (pageRect ? pageRect.left : 0);
                    const originY = videoRect ? videoRect.top : (pageRect ? pageRect.top : 0);

                    const headerEl = document.querySelector('.profile_header_bg');
                    const headerRect = headerEl ? headerEl.getBoundingClientRect() : null;
                    const leftCol = document.querySelector('.profile_leftcol');
                    const leftRect = leftCol ? leftCol.getBoundingClientRect() : null;

                    const area = document.querySelector('.profile_customization_area');
                    const slotEls = area
                        ? Array.from(area.querySelectorAll(':scope > .profile_customization'))
                        : Array.from(document.querySelectorAll('.profile_leftcol .profile_customization'))
                            .filter(el => !el.querySelector('.recent_games'));

                    const slots = slotEls.map((c, idx) => {
                        const cr = c.getBoundingClientRect();
                        const hdr = c.querySelector('.profile_customization_header');
                        let modeGuess = 'other';
                        if (c.classList.contains('myart')) {
                            modeGuess = c.querySelector('.screenshot_showcase_primary.single') ? 'featured' : 'artwork';
                        } else if (c.querySelector('.screenshot_showcase')) {
                            modeGuess = 'screenshot';
                        } else if (c.querySelector('.workshop_showcase_multiitem, .workshop_showcase_item_image')) {
                            modeGuess = 'workshop';
                        } else if (c.querySelector('.myguide_showcase_item, .myworkshop_showcase_header.guides')) {
                            modeGuess = 'guide';
                        }
                        const imgEl = c.querySelector(
                            '.screenshot_showcase_screenshot img, .workshop_showcase_item_image, .guide_showcase_image'
                        );
                        let imgRelX = null;
                        let imgRelY = null;
                        if (imgEl) {
                            const ir = imgEl.getBoundingClientRect();
                            if (ir.width > 40 && ir.height > 10) {
                                imgRelX = Math.round(ir.left - originX);
                                imgRelY = Math.round(ir.top - originY);
                            }
                        }
                        return {
                            slot: idx + 1,
                            mode_guess: modeGuess,
                            header_text: hdr ? hdr.innerText.trim() : '',
                            top_rel_y: Math.round(cr.top - originY),
                            left_rel_x: Math.round(cr.left - originX),
                            height: Math.round(cr.height),
                            first_img_rel_x: imgRelX,
                            first_img_rel_y: imgRelY,
                        };
                    });

                    const box = document.querySelector(sel.bg_showcase_box);
                    const boxStyle = box ? {
                        bg: getComputedStyle(box).backgroundColor || '',
                        backdrop: getComputedStyle(box).backdropFilter || getComputedStyle(box).webkitBackdropFilter || ''
                    } : { bg: '', backdrop: '' };

                    const nameEl = document.querySelector(sel.persona_name);
                    return {
                        profile_url: location.href,
                        persona_name: nameEl ? nameEl.innerText.trim() : document.title,
                        sources,
                        vids,
                        bgImage,
                        bgSize,
                        isFullWidthBg,
                        headerHeight: headerRect ? Math.round(headerRect.height) : 224,
                        contentTopRel: leftRect ? Math.round(leftRect.top - originY) : null,
                        bgRenderedWidth: videoRect ? Math.round(videoRect.width) : (pageRect ? Math.round(pageRect.width) : 1920),
                        bgRenderedHeight: videoRect ? Math.round(videoRect.height) : null,
                        slots,
                        boxStyle,
                    };
                }""",
                STEAM_SELECTORS,
            )
        finally:
            context.close()

    # Pick best background URL: prefer .webm > .mp4 > static CSS background-image
    bg_url = None
    bg_kind = "none"
    for s in raw.get("sources", []):
        if ".webm" in s.get("src", "").lower():
            bg_url = s["src"]
            bg_kind = "animated_webm"
            break
    if not bg_url:
        for s in raw.get("sources", []):
            if s.get("src"):
                bg_url = s["src"]
                bg_kind = "animated_video"
                break
    if not bg_url and raw.get("vids"):
        bg_url = raw["vids"][0]
        bg_kind = "animated_video"
    if not bg_url:
        m = re.search(r'url\(["\']?(https?://[^"\')]+)["\']?\)', raw.get("bgImage", ""))
        if m:
            bg_url = m.group(1)
            bg_kind = "static_image"

    # Parse frosted glass blur & dark alpha from `.profile_customization`
    glass_blur = 0.0
    glass_dark = 0.0
    m_blur = re.search(r"blur\(([0-9.]+)px\)", raw.get("boxStyle", {}).get("backdrop", ""))
    if m_blur:
        glass_blur = float(m_blur.group(1))
    m_rgba = re.search(r"rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([0-9.]+)\s*\)", raw.get("boxStyle", {}).get("bg", ""))
    if m_rgba:
        glass_dark = float(m_rgba.group(1))

    return {
        "profile_url": raw.get("profile_url"),
        "persona_name": raw.get("persona_name"),
        "bg_url": bg_url,
        "bg_kind": bg_kind,
        "glass_blur": glass_blur,
        "glass_dark": glass_dark,
        "is_full_width_bg": bool(raw.get("isFullWidthBg", False)),
        "bg_css_size": raw.get("bgSize") or "",
        "header_height": int(raw.get("headerHeight") or 224),
        "content_top_rel": raw.get("contentTopRel"),
        "bg_rendered_width": raw.get("bgRenderedWidth"),
        "bg_rendered_height": raw.get("bgRenderedHeight"),
        "slots": raw.get("slots") or [],
        "all_sources": raw.get("sources", []),
    }


def _save_upload_record(path, record):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _upload_signature(files, mode, blank_title, custom_title, out_dir: Optional[Path] = None, description: Optional[str] = None):
    entries = []
    for file in files:
        label = file.name
        if out_dir is not None:
            try:
                label = file.resolve().relative_to(out_dir).as_posix()
            except ValueError:
                label = file.name
        entries.append([label, hashlib.sha256(file.read_bytes()).hexdigest()])
    sig = {"mode": mode, "blank_title": blank_title, "title": custom_title, "files": entries}
    if description:
        sig["description_sha256"] = hashlib.sha256(description.encode("utf-8")).hexdigest()
    return sig


def upload_showcase_dir(
    out_dir: Path,
    mode: Optional[str] = None,
    blank_title: bool = True,
    custom_title: Optional[str] = None,
    profile_dir: Optional[Path] = None,
    open_showcase_editor: bool = True,
    keep_open_sec: int = 0,
    headless: Optional[bool] = None,
    auto_equip: bool = False,
    equip_slot: Optional[int] = None,
    proxy: Optional[str] = None,
    resume: bool = False,
) -> List[Dict[str, str]]:
    """Read `manifest.json` (or GIFs) in `out_dir`, upload all pieces to Steam, and optionally auto-equip."""
    out_dir = Path(out_dir).resolve()
    manifest_path = out_dir / "manifest.json"
    files: List[Path] = []

    description: Optional[str] = None
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if int(manifest.get("waterfall_rows") or 1) > 1 and auto_equip:
            raise ValueError(
                "多展柜瀑布流目录包含多个独立展柜排（row_1/、row_2/…），请对每个 row_N 子目录分别执行 "
                "`upload row_N --auto-equip --equip-slot N` 装配到各自槽位。"
            )
        if manifest.get("draft"):
            raise ValueError("预览文件仅供本地查看，不能上传到 Steam。")
        mode = mode or manifest.get("mode", "artwork")
        if mode == "vinyl":
            player_file = out_dir / "player.txt"
            if player_file.is_file():
                description = player_file.read_text(encoding="utf-8").strip()
            elif manifest.get("player"):
                description = str(manifest["player"]).strip()
            if not custom_title:
                gt = str(manifest.get("guide_title") or "").strip()
                if not gt and description:
                    gt = description.splitlines()[0].strip()
                custom_title = gt or "♫"
                blank_title = False
        for entry in manifest.get("files", []):
            p = out_dir / entry["name"]
            rp = p.resolve()
            if not rp.is_file() or out_dir not in rp.parents:
                raise ValueError(f"无效或缺失的切片: {p.name}")
            files.append(rp)
    else:
        mode = mode or "artwork"
        files = sorted([p for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() in (".gif", ".png", ".jpg") and not p.name.startswith("_") and not p.name.startswith("avatar")])

    if not files:
        raise FileNotFoundError(f"目录中没有找到可上传的展柜文件: {out_dir}")

    # Guard against Valve wg_hmac-patched legacy web uploads that would mis-file into Artwork
    if mode == "workshop":
        raise RuntimeError(
            "[WORKSHOP_WEB_BLOCKED] Valve 已在 edititem/767/3/ 启用 wg_hmac 服务端签名，旧的网页创意工坊上传方式（480/0）已被服务端忽略并会误存为艺术作品。"
            "为防止污染你的艺术作品画廊已自动拦截本次上传；5 格切片已完整保存在本地目录，如需一键上传并自动装柜请使用「艺术作品 / 精选艺术 / 指南展柜 4 格 / 黑胶唱片」。"
        )

    if mode == "screenshot":
        from .steam_screenshots import import_showcase_to_steam_screenshots

        has_gif = any(f.suffix.lower() == ".gif" for f in files)
        if has_gif:
            raise RuntimeError(
                "[SCREENSHOT_WEB_BLOCKED] Valve 已通过 wg_hmac 服务端签名封堵了网页端将动态 GIF 伪装成截图（file_type=5）的接口，强行上传只会误传到「艺术作品 / 精选艺术作品」。"
                "如需 506+100 双联动态图，请直接改选视觉完全一致的「艺术作品展柜」；如需真正装入「截图展柜」，请切为「静态展柜」以自动导入本机 Steam 截图库。"
            )
        cached = read_cached_steam_session(profile_dir)
        sid_hint = None
        prof_url = str(cached.get("profile_url") or "")
        m_sid = re.search(r"/profiles/(\d{17})", prof_url)
        if m_sid:
            sid_hint = m_sid.group(1)
        imp = import_showcase_to_steam_screenshots(files, steamid64_hint=sid_hint)
        (out_dir / "screenshot_import.json").write_text(
            json.dumps(imp, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"\n[本机 Steam 截图库导入成功 ✓] {imp['instructions']}", flush=True)
        print(f"  截图目录: {imp['screenshots_dir']}", flush=True)
        return [
            {
                "file": item["source"],
                "id": f"local:{item['file']}",
                "url": "",
                "local_screenshot": item["path"],
                "appid": imp["appid"],
            }
            for item in imp["imported"]
        ]

    is_guide_mode = mode in ("vinyl", "guide")
    max_bytes = STEAM_GUIDE_MAX_BYTES if is_guide_mode else (5 * 1024 * 1024)
    for f in files:
        if f.stat().st_size > max_bytes:
            limit_label = "2MB (Steam 指南封面)" if is_guide_mode else "5MB"
            raise ValueError(f"文件超过 Steam {limit_label} 上限，无法上传: {f.name} ({f.stat().st_size / 1048576:.2f} MB)")

    auto_isolated = _is_isolated_windows_desktop()
    use_headless = auto_isolated if headless is None else bool(headless)
    if use_headless:
        open_showcase_editor = False
        keep_open_sec = 0

    sync_playwright = _ensure_playwright()
    prof = resolve_profile_dir(profile_dir)

    signature = _upload_signature(files, mode, blank_title, custom_title, out_dir=out_dir, description=description)
    pending = out_dir / "upload_pending.json"
    record_path = out_dir / "uploaded_items.json"
    uploaded: List[Dict[str, str]] = []
    run_mode_label = "静默无头" if use_headless else "前台窗口"
    print(f"[自动上传({run_mode_label})] 模式={mode}, 待传文件 {len(files)} 个: {[f.name for f in files]}", flush=True)

    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=use_headless, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            account = _get_steam_login_cookie_id(context)
            prior = pending if pending.exists() else record_path
            if prior.exists() and (prior == pending or resume):
                record = json.loads(prior.read_text(encoding="utf-8"))
                if not record.get("items"):
                    # Failure before the first successful upload leaves nothing to reuse.
                    pass
                elif record.get("signature") == signature and account and record.get("account") == account:
                    uploaded = record["items"]
                    if len(uploaded) > len(files) or any(
                        item.get("file") != files[i].name or not item.get("id") for i, item in enumerate(uploaded)
                    ):
                        raise ValueError("上传记录与切片不一致")
                    print(f"[续传] 已完成 {len(uploaded)}/{len(files)}", flush=True)
                else:
                    raise ValueError("账号或切片已改变，请用原账号和原文件续传，或使用新输出目录。")
            record = {"mode": mode, "signature": signature, "account": account, "items": uploaded}
            _save_upload_record(pending, record)
            (out_dir / "equipped_result.json").unlink(missing_ok=True)
            for idx, gif_path in enumerate(files, 1):
                if idx <= len(uploaded):
                    continue
                print(f"\n[{idx}/{len(files)}] 正在上传 {gif_path.name}...", flush=True)
                try:
                    if mode == "vinyl":
                        res = _upload_vinyl_guide(
                            page,
                            gif_path=gif_path,
                            custom_title=custom_title,
                            description=description,
                            headless=use_headless,
                        )
                    elif mode == "guide":
                        res = _upload_steam_guide(
                            page,
                            gif_path=gif_path,
                            custom_title=custom_title,
                            description=description,
                            auto_favorite=False,
                            headless=use_headless,
                        )
                    else:
                        res = _upload_single_file(
                            page,
                            gif_path=gif_path,
                            mode=mode,
                            blank_title=blank_title,
                            custom_title=custom_title,
                            description=description,
                            headless=use_headless,
                        )
                except Exception:
                    _capture_error_screenshot(page, out_dir, "upload_error.png")
                    raise
                uploaded.append(res)
                if not record["account"]:
                    record["account"] = _get_steam_login_cookie_id(context)
                _save_upload_record(pending, record)
            pending.replace(record_path)

            ident = _extract_steam_identity(page)
            if ident.get("account_name") or ident.get("profile_url"):
                _save_session_meta(prof, {"logged_in": True, **ident})

            print(f"\n全部 {len(uploaded)} 个文件已上传成功！记录已保存到: {record_path}", flush=True)

            if auto_equip:
                item_ids = [x["id"] for x in uploaded]
                try:
                    eq = _equip_on_page(
                        page,
                        mode=mode,
                        item_ids=item_ids,
                        equip_slot=equip_slot,
                        dry_run=False,
                        screenshot_path=out_dir / "equipped_profile.png",
                    )
                except Exception:
                    _capture_error_screenshot(page, out_dir, "equip_error.png")
                    raise
                (out_dir / "equipped_result.json").write_text(
                    json.dumps(eq, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            elif open_showcase_editor:
                print(f"正在打开 Steam 展柜设置页: {SHOWCASE_EDIT_URL}", flush=True)
                page.goto(SHOWCASE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
                if mode == "artwork":
                    print("提示：在艺术作品展柜里左边选主图，右边若显示 3 个小格，3 格全选同一张侧栏图并保存即可合并。", flush=True)
                if keep_open_sec > 0:
                    print(f"浏览器窗口将保持打开（最多 {keep_open_sec} 秒，关掉窗口或装配保存后可随时结束）...", flush=True)
                    end_t = time.time() + keep_open_sec
                    while time.time() < end_t:
                        if not context.pages or page.is_closed():
                            break
                        time.sleep(1.0)
            else:
                print(f"展柜装配地址: {SHOWCASE_EDIT_URL}", flush=True)
        finally:
            try:
                context.close()
            except Exception:
                pass

    return uploaded


def check_steam_session(profile_dir: Optional[Path] = None, proxy: Optional[str] = None) -> dict:
    """Fast headless check verifying whether the persistent Edge profile currently holds a valid Steam login session."""
    prof = resolve_profile_dir(profile_dir)
    if not (prof / "Default").exists():
        return {
            "logged_in": False,
            "verified": True,
            "reason": "profile_not_found",
            "account_name": None,
            "profile_url": None,
            "avatar_url": None,
            "profile": str(prof),
        }

    sync_playwright = _ensure_playwright()
    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=True, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(STEAM_UPLOAD_URL, wait_until="domcontentloaded", timeout=45000)
            url = page.url
            cookie_id = _get_steam_login_cookie_id(context)
            ok = (
                ("edititem/767/3" in url.lower() and page.locator('input[type="file"]').count() > 0)
                or (bool(cookie_id) and "/login" not in url.lower())
            )
            ident = (
                _extract_steam_identity(page, fallback_steamid=cookie_id)
                if ok
                else {"account_name": None, "profile_url": None, "avatar_url": None}
            )
            res = {
                "logged_in": ok,
                "verified": True,
                "url": url,
                "account_name": ident.get("account_name"),
                "profile_url": ident.get("profile_url"),
                "avatar_url": ident.get("avatar_url"),
                "profile": str(prof),
            }
            _save_session_meta(prof, res)
            return res
        finally:
            context.close()


def logout_steam_account(profile_dir: Optional[Path] = None) -> dict:
    """Clear the dedicated local Steam Edge profile and cached session metadata."""
    prof = resolve_profile_dir(profile_dir)
    targets: List[Path] = [prof]
    if profile_dir is None and not os.environ.get("STEAM_SHOWCASE_PROFILE", "").strip():
        legacy = SKILL_PROFILE_DIR.resolve()
        if legacy != prof and legacy.exists():
            targets.append(legacy)

    cleared_all = True
    last_err: Optional[str] = None
    for target in targets:
        if not target.exists():
            continue
        removed = False
        for _ in range(5):
            try:
                shutil.rmtree(target)
                removed = True
                break
            except Exception as e:
                last_err = str(e)
                time.sleep(0.35)
        if not removed and target.exists():
            cleared_all = False
            # Fallback: clear cookies via headless browser if directory is transiently locked
            try:
                sync_playwright = _ensure_playwright()
                with sync_playwright() as p:
                    context = _launch_persistent_edge(p, target, headless=True)
                    try:
                        context.clear_cookies()
                    finally:
                        context.close()
                _save_session_meta(target, {"logged_in": False})
                cleared_all = True
            except Exception as e:
                last_err = str(e)

    if not cleared_all:
        raise RuntimeError(f"退出登录时清理本地缓存失败，请先关闭已弹出的 Edge 窗口后重试: {last_err}")

    return {
        "logged_in": False,
        "verified": True,
        "cleared": True,
        "account_name": None,
        "profile_url": None,
        "avatar_url": None,
        "profile": str(prof),
    }


def login_steam_account(
    profile_dir: Optional[Path] = None,
    timeout_sec: int = 240,
    force_relogin: bool = False,
    proxy: Optional[str] = None,
    cancel_event: Optional[threading.Event] = None,
) -> dict:
    """Launch a visible Microsoft Edge window for interactive Steam login and persist the session locally."""
    if _is_isolated_windows_desktop():
        raise RuntimeError(
            "当前运行在无界面/隔离桌面环境中，无法显示 Steam 登录窗口。"
            "请在本地桌面打开网页工作台或双击启动脚本后再点击登录。"
        )

    if force_relogin:
        logout_steam_account(profile_dir=profile_dir)

    sync_playwright = _ensure_playwright()
    prof = resolve_profile_dir(profile_dir)
    prev_cached = read_cached_steam_session(profile_dir=prof)
    had_valid_session = bool(prev_cached.get("logged_in") and prev_cached.get("account_name"))

    def _finalize_logged_in(context, active_page, steamid_hint: Optional[str]) -> dict:
        # Ensure cookies are flushed and pull persona name + avatar if not already visible on active_page
        time.sleep(0.8)
        ident = (
            _extract_steam_identity(active_page, fallback_steamid=steamid_hint)
            if (active_page is not None and not active_page.is_closed())
            else {"account_name": None, "profile_url": None, "avatar_url": None}
        )
        if not ident.get("account_name"):
            try:
                p_info = active_page if (active_page is not None and not active_page.is_closed()) else context.new_page()
                p_info.goto(PROFILE_HOME_URL, wait_until="domcontentloaded", timeout=18000)
                time.sleep(0.8)
                ident = _extract_steam_identity(p_info, fallback_steamid=steamid_hint)
            except Exception:
                pass
        if not ident.get("profile_url") and steamid_hint and steamid_hint.isdigit():
            ident["profile_url"] = f"https://steamcommunity.com/profiles/{steamid_hint}/"
        res = {
            "logged_in": True,
            "verified": True,
            "account_name": ident.get("account_name"),
            "profile_url": ident.get("profile_url") or PROFILE_HOME_URL,
            "avatar_url": ident.get("avatar_url"),
            "profile": str(prof),
        }
        _save_session_meta(prof, res)
        print(f">>> Steam 登录成功: {res.get('account_name') or '已登录'}\n", flush=True)
        return res

    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=False, proxy=proxy)
        succeeded = False
        try:
            page = context.pages[0] if context.pages else context.new_page()
            try:
                page.goto(STEAM_LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            except Exception:
                # Even if initial navigation is slow or interrupted, keep polling in case login/cookies complete
                pass
            try:
                page.bring_to_front()
            except Exception:
                pass
            print("\n>>> 请在弹出的 Microsoft Edge 窗口中用 Steam 手机扫码或输入账号密码登录。", flush=True)

            deadline = time.time() + timeout_sec
            while time.time() < deadline:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("已取消 Steam 登录等待。")

                # 1. Authoritative check: `steamLoginSecure` cookie (instant, immune to URL/tab/DOM changes!)
                cookie_id = _get_steam_login_cookie_id(context)
                open_pages = [pg for pg in context.pages if not pg.is_closed()]

                if cookie_id:
                    active_pg = open_pages[-1] if open_pages else None
                    res = _finalize_logged_in(context, active_pg, cookie_id)
                    succeeded = True
                    return res

                if not open_pages:
                    raise RuntimeError("登录窗口已关闭，未完成登录。")

                # 2. Secondary DOM / JS fallback across ALL open tabs
                for pg in open_pages:
                    try:
                        cur_url = pg.url.lower()
                    except Exception:
                        continue
                    if "steamcommunity.com" in cur_url and "/login" not in cur_url:
                        try:
                            has_account = bool(
                                pg.evaluate(
                                    """() => Boolean(
                                        window.g_steamID
                                        || document.querySelector('#account_pulldown, #global_actions a.user_avatar, .actual_persona_name')
                                    )"""
                                )
                            )
                        except Exception:
                            has_account = False
                        if has_account:
                            res = _finalize_logged_in(context, pg, _get_steam_login_cookie_id(context))
                            succeeded = True
                            return res

                time.sleep(0.5)

            raise TimeoutError(f"等待 Steam 登录超时（>{timeout_sec} 秒），请重试。")
        finally:
            try:
                context.close()
            except Exception:
                pass
            if not succeeded and not had_valid_session and prof.exists():
                _save_session_meta(prof, {"logged_in": False})


def inject_steam_cookies_into_profile(
    cookies: List[Dict[str, Any]],
    steam_id_hint: str = "",
    account_name: str = "",
    force_clean: bool = False,
    profile_dir: Optional[Path] = None,
    proxy: Optional[str] = None,
) -> Dict[str, Any]:
    """Silently persist Steam session cookies (from QR login) into the isolated Edge profile in headless mode.

    Zero visible browser window pops up; subsequent upload/equip/BG-sync calls work natively.
    """
    prof = resolve_profile_dir(profile_dir)
    if force_clean and prof.exists():
        shutil.rmtree(prof, ignore_errors=True)
    prof.mkdir(parents=True, exist_ok=True)

    sync_playwright = _ensure_playwright()
    now_ts = int(time.time())
    default_exp = now_ts + 30 * 86400
    persistent_cookies: List[Dict[str, Any]] = []
    for ck in cookies or []:
        c = dict(ck)
        # Chromium discards session cookies (missing or <=0 expires) when context.close() runs!
        exp = c.get("expires")
        if not exp or float(exp) <= now_ts + 60:
            c["expires"] = default_exp
        persistent_cookies.append(c)

    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=True, proxy=proxy)
        try:
            # Clear stale/expired cookies from any prior account before writing fresh QR session cookies
            try:
                context.clear_cookies()
            except Exception:
                pass
            if persistent_cookies:
                context.add_cookies(persistent_cookies)

            fallback_name = account_name or (f"Steam ({steam_id_hint[-4:]})" if steam_id_hint else "Steam 账号")
            ident: Dict[str, Any] = {
                "logged_in": True,
                "verified": True,
                "steam_id": steam_id_hint or None,
                "account_name": fallback_name,
                "persona_name": fallback_name,
                "avatar_url": None,
                "profile_url": f"https://steamcommunity.com/profiles/{steam_id_hint}/" if steam_id_hint else PROFILE_HOME_URL,
                "profile": str(prof),
            }
            page = context.pages[0] if context.pages else context.new_page()
            try:
                page.goto(PROFILE_HOME_URL, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1200)
                cookie_id = _get_steam_login_cookie_id(context)
                if "/login" not in page.url.lower() and (cookie_id or steam_id_hint):
                    live = _extract_steam_identity(page, fallback_steamid=steam_id_hint or cookie_id)
                    if live.get("account_name"):
                        ident["account_name"] = live["account_name"]
                        ident["persona_name"] = live["account_name"]
                    if live.get("avatar_url"):
                        ident["avatar_url"] = live["avatar_url"]
                    if live.get("profile_url"):
                        ident["profile_url"] = live["profile_url"]
            except Exception:
                # Persistent cookies are already written to the Edge profile even if profile fetch was slow
                pass
            if not _get_steam_login_cookie_id(context):
                raise RuntimeError("扫码登录 Cookie 未能写入本地 Edge 配置，请重试或改用 Edge 窗口登录。")
            _save_session_meta(prof, ident)
            return ident
        finally:
            try:
                context.close()
            except Exception:
                pass


def list_steam_showcase_slots(
    profile_dir: Optional[Path] = None,
    proxy: Optional[str] = None,
) -> Dict[str, Any]:
    """Read the logged-in Steam account's available profile showcase slots (1-based) and current assignments."""
    prof = resolve_profile_dir(profile_dir)
    if not (prof / "Default").exists():
        raise RuntimeError("尚未登录 Steam，无法读取展柜槽位列表。")

    sync_playwright = _ensure_playwright()
    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=True, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(SHOWCASE_EDIT_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
            if "login" in page.url.lower():
                raise RuntimeError("Steam 登录态已过期，请重新扫码登录。")

            raw = page.evaluate(
                """(selectSel) => {
                    const sels = Array.from(document.querySelectorAll(selectSel));
                    const slots = sels.map((sel, i) => ({
                        slot: i + 1,
                        id: sel.id || `showcase_${i}`,
                        type_id: sel.value || '0',
                        label: (sel.options[sel.selectedIndex]?.text || '').trim(),
                        is_empty: (sel.value || '0') === '0',
                    }));
                    const lvlEl = document.querySelector('.friendPlayerLevelNum');
                    const lvl = lvlEl ? parseInt(lvlEl.textContent.trim(), 10) : null;
                    return { slots, account_level: Number.isFinite(lvl) ? lvl : null };
                }""",
                STEAM_SELECTORS["showcase_select"],
            )
            return {
                "slots": raw.get("slots", []),
                "slot_count": len(raw.get("slots", [])),
                "account_level": raw.get("account_level"),
                "showcase_type_ids": dict(SHOWCASE_TYPE_IDS),
            }
        finally:
            context.close()


def preflight_steam_upload(
    out_dir: Optional[Path] = None,
    profile_dir: Optional[Path] = None,
    proxy: Optional[str] = None,
    check_network: bool = True,
) -> Dict[str, Any]:
    """Pre-flight diagnostic check before Steam batch upload:
    1. Verifies slice files exist and each <= 5 MB (when `out_dir` is provided).
    2. Verifies proxy resolution & Steam Community reachability.
    3. Verifies saved Steam login session (and warns if account level < 10 or no showcase slots).
    """
    checks: List[Dict[str, Any]] = []
    warnings: List[str] = []
    errors: List[str] = []

    resolved_proxy = resolve_proxy(proxy)
    checks.append({
        "name": "proxy",
        "ok": True,
        "detail": resolved_proxy or "direct (no proxy)",
    })

    if out_dir is not None:
        out_path = Path(out_dir).resolve()
        manifest_path = out_path / "manifest.json"
        files: List[Path] = []
        manifest_mode = None
        if manifest_path.exists():
            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_mode = mf.get("mode")
            for entry in mf.get("files", []):
                p = out_path / entry["name"]
                if p.exists():
                    files.append(p)
                else:
                    errors.append(f"缺少切片文件: {entry['name']}")
        elif out_path.exists():
            files = sorted([
                p for p in out_path.iterdir()
                if p.is_file() and p.suffix.lower() in (".gif", ".png", ".jpg")
                and not p.name.startswith(("_", "avatar"))
            ])
        else:
            errors.append(f"输出目录不存在: {out_path}")

        if not files:
            errors.append("未找到任何可上传的展柜切片文件")
            checks.append({"name": "files", "ok": False, "detail": "0 files found"})
        else:
            if manifest_mode == "workshop":
                errors.append(
                    "[WORKSHOP_WEB_BLOCKED] Steam 已通过 wg_hmac 封堵网页创意工坊（480/0）上传，请使用本地导出。"
                )
                checks.append({"name": "mode_support", "ok": False, "detail": "workshop web upload patched by Valve"})
            elif manifest_mode == "screenshot" and any(f.suffix.lower() == ".gif" for f in files):
                errors.append(
                    "[SCREENSHOT_WEB_BLOCKED] Steam 已通过 wg_hmac 封堵网页动图截图（file_type=5）上传，动图请改用「艺术作品展柜」，截图展柜请切静态模式导入客户端截图库。"
                )
                checks.append({"name": "mode_support", "ok": False, "detail": "animated screenshot web upload patched by Valve"})
            is_guide_mode = manifest_mode in ("vinyl", "guide")
            limit_bytes = STEAM_GUIDE_MAX_BYTES if is_guide_mode else (5 * 1024 * 1024)
            limit_mb = "2 MB" if is_guide_mode else "5 MB"
            oversized = [f for f in files if f.stat().st_size > limit_bytes]
            if oversized:
                for f in oversized:
                    errors.append(f"文件超过 {limit_mb} 上限: {f.name} ({f.stat().st_size / 1048576:.2f} MB)")
                checks.append({"name": "files", "ok": False, "detail": f"{len(oversized)}/{len(files)} over {limit_mb}"})
            else:
                checks.append({"name": "files", "ok": True, "detail": f"{len(files)} files ready (all <= {limit_mb})"})

    if check_network:
        try:
            import requests  # type: ignore

            t0 = time.time()
            resp = requests.head(
                "https://steamcommunity.com/",
                timeout=10,
                allow_redirects=True,
                proxies=requests_proxies(proxy),
                headers={"User-Agent": "steam-showcase-studio"},
            )
            ms = int((time.time() - t0) * 1000)
            net_ok = resp.status_code < 500
            checks.append({"name": "steam_network", "ok": net_ok, "detail": f"HTTP {resp.status_code} ({ms}ms)"})
            if not net_ok:
                errors.append(f"Steam 社区返回异常状态码: HTTP {resp.status_code}")
        except Exception as exc:
            checks.append({"name": "steam_network", "ok": False, "detail": str(exc)})
            errors.append(f"无法连接 Steam 社区（可配置 --proxy 或开启系统代理）: {exc}")

        if not errors:
            try:
                sess = check_steam_session(profile_dir=profile_dir, proxy=proxy)
                logged_in = bool(sess.get("logged_in"))
                checks.append({
                    "name": "steam_login",
                    "ok": logged_in,
                    "detail": sess.get("account_name") or ("logged_in" if logged_in else "not_logged_in"),
                })
                if not logged_in:
                    warnings.append("尚未保存有效 Steam 登录态，上传前需扫码登录一次")
                else:
                    try:
                        slot_info = list_steam_showcase_slots(profile_dir=profile_dir, proxy=proxy)
                        sc = int(slot_info.get("slot_count") or 0)
                        lvl = slot_info.get("account_level")
                        checks.append({
                            "name": "showcase_slots",
                            "ok": sc > 0,
                            "detail": f"{sc} slots" + (f" (Level {lvl})" if lvl is not None else ""),
                        })
                        if sc == 0:
                            warnings.append("未检测到可用展柜槽位（Steam 账号需满 10 级或在点数商店兑换展柜）")
                    except Exception as exc:
                        warnings.append(f"读取展柜槽位失败: {exc}")
            except Exception as exc:
                warnings.append(f"登录态检测跳过: {exc}")

    return {
        "ok": len(errors) == 0,
        "proxy": resolved_proxy,
        "checks": checks,
        "warnings": warnings,
        "errors": errors,
    }


def list_steam_guides(
    profile_dir: Optional[Path] = None,
    appid: str = STEAM_GUIDE_APP_ID,
    proxy: Optional[str] = None,
    headless: bool = True,
    limit: int = 30,
) -> List[Dict[str, str]]:
    """List the signed-in user's published Steam Guides via Web Steam (`myworkshopfiles/?section=guides`)."""
    sync_playwright = _ensure_playwright()
    prof = resolve_profile_dir(profile_dir)
    clean_app = re.sub(r"[^0-9]", "", str(appid or ""))
    target_url = (
        f"https://steamcommunity.com/my/myworkshopfiles/?section=guides&appid={clean_app}"
        if clean_app
        else "https://steamcommunity.com/my/myworkshopfiles/?section=guides"
    )

    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=headless, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1500)
            if "login" in page.url.lower():
                raise RuntimeError("尚未登录 Steam，无法获取指南列表（请先扫码登录 Steam）。")

            raw = page.evaluate(
                r"""(defaultAppId) => {
                    const out = [];
                    const seen = new Set();
                    const cards = Array.from(document.querySelectorAll('.workshopItem, .workshopItemPreviewHolder'));
                    const pushItem = (id, title, thumb, href, appid) => {
                        if (!id || seen.has(id)) return;
                        seen.add(id);
                        out.push({
                            id: String(id),
                            title: String(title || '').trim() || ('Guide #' + id),
                            thumb_url: String(thumb || '').trim(),
                            url: href || ('https://steamcommunity.com/sharedfiles/filedetails/?id=' + id),
                            appid: String(appid || defaultAppId || '753'),
                        });
                    };
                    for (const card of cards) {
                        const a = card.querySelector('a[href*="filedetails/?id="]') || card.closest('a[href*="filedetails/?id="]');
                        const href = a ? (a.href || a.getAttribute('href') || '') : '';
                        const m = href.match(/[?&]id=(\d+)/);
                        const id = m ? m[1] : (card.getAttribute('data-publishedfileid') || '');
                        const titleEl = card.querySelector('.workshopItemTitle, .guideTitle, .title');
                        const imgEl = card.querySelector('img.workshopItemPreviewImage, img');
                        const appAttr = card.getAttribute('data-appid') || defaultAppId;
                        pushItem(id, titleEl ? titleEl.textContent : '', imgEl ? (imgEl.currentSrc || imgEl.src) : '', href, appAttr);
                    }
                    if (!out.length) {
                        for (const a of Array.from(document.querySelectorAll('a[href*="sharedfiles/filedetails/?id="]'))) {
                            const href = a.href || a.getAttribute('href') || '';
                            const m = href.match(/[?&]id=(\d+)/);
                            if (!m) continue;
                            const img = a.querySelector('img');
                            pushItem(m[1], a.textContent || a.title || '', img ? (img.currentSrc || img.src) : '', href, defaultAppId);
                        }
                    }
                    return out;
                }""",
                clean_app or STEAM_GUIDE_APP_ID,
            )
            items = [item for item in (raw or []) if isinstance(item, dict) and item.get("id")]
            return items[: max(1, int(limit or 30))]
        finally:
            context.close()


def delete_steam_guide(
    guide_id: str,
    profile_dir: Optional[Path] = None,
    appid: str = STEAM_GUIDE_APP_ID,
    proxy: Optional[str] = None,
    headless: bool = True,
) -> Dict[str, Any]:
    """Delete a published Steam Guide via official Web Steam endpoints (unfavorite + DeleteItemForm/delete).

    Solves Steam Desktop Client occasionally ignoring guide deletion clicks by executing the same
    authenticated POST flow as Web Steam and verifying removal afterwards.
    """
    gid = str(guide_id or "").strip()
    if not re.fullmatch(r"\d{5,20}", gid):
        raise ValueError(f"无效的 Steam 指南 ID: {guide_id}")
    clean_app = re.sub(r"[^0-9]", "", str(appid or "")) or STEAM_GUIDE_APP_ID
    details_url = f"https://steamcommunity.com/sharedfiles/filedetails/?id={gid}"

    sync_playwright = _ensure_playwright()
    prof = resolve_profile_dir(profile_dir)

    with sync_playwright() as p:
        context = _launch_persistent_edge(p, prof, headless=headless, proxy=proxy)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(details_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(1200)
            if "login" in page.url.lower():
                raise RuntimeError("尚未登录 Steam，无法删除指南（请先扫码登录 Steam）。")

            state_info = page.evaluate(
                """() => {
                    const sid = window.g_sessionID || document.querySelector('input[name="sessionid"]')?.value || '';
                    const delForm = document.getElementById('DeleteItemForm')
                        || document.querySelector('form[action*="/sharedfiles/delete"]');
                    const msgEl = document.getElementById('message');
                    const titleEl = document.querySelector('.workshopItemTitle');
                    const favBtn = document.getElementById('FavoriteItemBtn');
                    const ownerCtrl = Boolean(
                        delForm
                        || document.querySelector('a[href*="DeleteItem"], a[onclick*="DeleteItem"], #ManageGuideForm')
                    );
                    let formAction = '';
                    let formFields = {};
                    if (delForm) {
                        formAction = delForm.action || 'https://steamcommunity.com/sharedfiles/delete';
                        for (const [k, v] of new FormData(delForm).entries()) {
                            formFields[k] = String(v);
                        }
                    }
                    return {
                        sid: String(sid || ''),
                        hasDeleteForm: Boolean(delForm),
                        ownerCtrl,
                        formAction,
                        formFields,
                        hasTitle: Boolean(titleEl && titleEl.textContent.trim()),
                        errorText: msgEl ? msgEl.innerText.trim() : '',
                        isFavorited: Boolean(favBtn && favBtn.classList.contains('toggled')),
                    };
                }"""
            )

            if not state_info.get("hasTitle") and not state_info.get("hasDeleteForm") and state_info.get("errorText"):
                return {
                    "ok": True,
                    "deleted": True,
                    "already_deleted": True,
                    "id": gid,
                    "appid": clean_app,
                    "url": details_url,
                }

            sid = str(state_info.get("sid") or "")
            if not sid:
                raise RuntimeError("Steam 登录态已过期（未获取到 sessionid），请重新扫码登录后再删除。")
            if not state_info.get("ownerCtrl"):
                raise RuntimeError("当前 Steam 账号不是该指南的作者或页面未加载删除控件，无法自动删除（可在网页版 Steam 手动确认）。")

            # 1. Best-effort unfavorite first so deleted vinyl guides don't linger in Favorite Guides
            unfav_status = None
            try:
                unfav_res = page.evaluate(
                    """async ({ gid, appid, sid }) => {
                        try {
                            const body = new URLSearchParams({ id: gid, appid: appid, sessionid: sid });
                            const r = await fetch('https://steamcommunity.com/sharedfiles/unfavorite', {
                                method: 'POST',
                                credentials: 'include',
                                headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
                                body: body.toString(),
                            });
                            return r.status;
                        } catch (e) {
                            return String(e);
                        }
                    }""",
                    {"gid": gid, "appid": clean_app, "sid": sid},
                )
                unfav_status = unfav_res
            except Exception:
                pass

            # 2. Submit official Web Steam delete request (#DeleteItemForm or /sharedfiles/delete)
            del_fields = dict(state_info.get("formFields") or {})
            del_fields.setdefault("sessionid", sid)
            del_fields.setdefault("id", gid)
            del_fields.setdefault("appid", clean_app)
            del_action = str(state_info.get("formAction") or "https://steamcommunity.com/sharedfiles/delete")

            del_res = page.evaluate(
                """async ({ action, fields }) => {
                    const body = new URLSearchParams(fields);
                    const r = await fetch(action, {
                        method: 'POST',
                        credentials: 'include',
                        headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
                        body: body.toString(),
                    });
                    return { status: r.status, ok: r.ok, url: r.url };
                }""",
                {"action": del_action, "fields": del_fields},
            )
            page.wait_for_timeout(1200)

            # 3. Verify deletion by revisiting filedetails page
            page.goto(details_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(1000)
            still_alive = page.evaluate(
                """() => {
                    const hasDel = Boolean(
                        document.getElementById('DeleteItemForm')
                        || document.querySelector('form[action*="/sharedfiles/delete"]')
                    );
                    const titleEl = document.querySelector('.workshopItemTitle');
                    const msgEl = document.getElementById('message');
                    return {
                        hasDel,
                        hasTitle: Boolean(titleEl && titleEl.textContent.trim()),
                        hasErrorMsg: Boolean(msgEl && msgEl.innerText.trim()),
                    };
                }"""
            )
            if still_alive.get("hasDel") or (still_alive.get("hasTitle") and not still_alive.get("hasErrorMsg")):
                raise RuntimeError(
                    f"Steam 服务端未确认删除指南 #{gid}（HTTP {del_res.get('status')}），"
                    f"请直接打开网页版 Steam 手动删除: {details_url}"
                )

            return {
                "ok": True,
                "deleted": True,
                "already_deleted": False,
                "id": gid,
                "appid": clean_app,
                "url": details_url,
                "unfavorite_status": unfav_status,
                "delete_status": del_res.get("status"),
            }
        finally:
            context.close()
