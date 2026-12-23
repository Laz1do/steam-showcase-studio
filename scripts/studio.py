#!/usr/bin/env python3
"""Local Visual Workbench server for Steam Showcase Studio (zero third-party web frameworks)."""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hmac
import io
import json
import mimetypes
import os
import re
import queue
import shutil
import secrets
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Set
from urllib.parse import parse_qs, urlparse

sys.dont_write_bytecode = True

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from PIL import Image

from core import __version__
from core.ai_cutout import is_model_available, is_onnxruntime_available
from core.effects import discover_user_effects, resolve_user_effects_dir
from core.media import (
    GIF_EXTS,
    IMAGE_EXTS,
    VIDEO_EXTS,
    ensure_system_ca_bundle,
    find_gifsicle,
    is_steam_cdn_host,
    probe_video_info,
    refresh_system_ca_bundle,
    requests_proxies,
    resolve_input_source,
    steam_cdn_fallback_urls,
)
from core.points_shop import search_points_shop_backgrounds
from core.runtime_manager import (
    COMPONENT_IDS,
    ensure_runtime_paths,
    get_all_components_status,
    get_bundled_edition,
    get_component_status,
    install_component,
    is_playwright_available,
)
from core.steam_bg_resolver import is_steam_bg_page_url, resolve_steam_bg_url
from core.steam_qr_auth import begin_qr_login, finalize_qr_tokens_to_cookies, poll_qr_login
from core.update_check import (
    can_self_update_exe,
    check_for_update,
    download_release_update,
    launch_windows_self_update,
)
from core.upscaler import is_sr_model_available
from core.uploader import (
    check_steam_session,
    delete_steam_guide,
    fetch_current_profile_background,
    inject_steam_cookies_into_profile,
    list_steam_guides,
    list_steam_showcase_slots,
    login_steam_account,
    logout_steam_account,
    read_cached_steam_session,
)


def _resolve_ui_html_path() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cand = Path(meipass) / "scripts" / "studio_ui.html"
        if cand.exists():
            return cand
    return SCRIPT_DIR / "studio_ui.html"


UI_HTML_PATH = _resolve_ui_html_path()
CLI_PATH = SCRIPT_DIR / "steam_showcase.py"
STAGING_DIR = Path.home() / ".steam-showcase" / "studio_imports"
BG_PREVIEW_CACHE_DIR = Path.home() / ".steam-showcase" / "bg_cache"
MEDIA_EXTS = VIDEO_EXTS | IMAGE_EXTS | GIF_EXTS
MAX_UPLOAD_BYTES = 512 * 1024 * 1024  # 512 MB sanity limit

STUDIO_TOKEN = secrets.token_urlsafe(24)
SERVER_BOOT_ID = uuid.uuid4().hex[:10]
ACTIVE_SERVER: Optional[ThreadingHTTPServer] = None
JOBS: Dict[str, Dict[str, Any]] = {}
JOB_PROCS: Dict[str, subprocess.Popen] = {}
JOB_THREADS: Dict[str, int] = {}
INITIAL_FILE: Optional[Path] = None
ALLOWED_FILES: Set[Path] = set()
ALLOWED_DIRS: Set[Path] = set()
STEAM_BG_PREVIEW_CACHE: Optional[Dict[str, Any]] = None
SHOP_THUMB_CACHE: Dict[str, tuple[str, bytes]] = {}
SHOP_THUMB_LOCK = threading.Lock()
COMP_TASKS: Dict[str, Dict[str, Any]] = {}
COMP_LOCK = threading.Lock()
UPDATE_TASKS: Dict[str, Dict[str, Any]] = {}
UPDATE_LOCK = threading.Lock()
STATE_LOCK = threading.Lock()


def _schedule_self_exit(delay_sec: float = 0.35) -> None:
    """Release the listening socket and exit cleanly so the detached updater can swap the exe immediately."""
    def _do_exit() -> None:
        time.sleep(delay_sec)
        srv = ACTIVE_SERVER
        if srv is not None:
            try:
                srv.socket.close()
            except Exception:
                pass
        os._exit(0)

    threading.Thread(target=_do_exit, daemon=True).start()
STEAM_LOCK = threading.Lock()
QR_LOCK = threading.Lock()
STEAM_LOGIN_CANCEL = threading.Event()
INPROC_BUILD_LOCK = threading.Lock()
QR_LOGIN_STATE: Optional[Dict[str, Any]] = None
STEAM_AUTH: Dict[str, Any] = {
    "busy": False,
    "action": None,
    "status": "idle",
    "message": "",
    "result": None,
}


class _JobCancelled(BaseException):
    """Internal control-flow exception raised when cancelling an in-process frozen build job."""


class _JobLogStream(io.TextIOBase):
    """Line-buffered stdout/stderr sink for in-process frozen jobs (avoids PyInstaller double-unpack)."""

    def __init__(self, job: Dict[str, Any], has_upload: bool) -> None:
        self._job = job
        self._has_upload = has_upload
        self._buf = ""

    def write(self, s: str) -> int:
        if not s:
            return 0
        if self._job.get("cancel_requested"):
            raise _JobCancelled()
        self._job["logs"] += s
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            _update_job_progress(self._job, line, self._has_upload)
        return len(s)

    def flush(self) -> None:
        if self._buf:
            _update_job_progress(self._job, self._buf, self._has_upload)
            self._buf = ""
        if self._job.get("cancel_requested"):
            raise _JobCancelled()


def register_allowed_file(path: Path) -> Path:
    rp = path.resolve()
    with STATE_LOCK:
        ALLOWED_FILES.add(rp)
    return rp


def register_allowed_dir(path: Path) -> Path:
    rp = path.resolve()
    with STATE_LOCK:
        ALLOWED_DIRS.add(rp)
    return rp


def is_path_allowed(path: Path, allow_dir: bool = False) -> bool:
    try:
        rp = path.resolve()
    except Exception:
        return False
    with STATE_LOCK:
        if rp in ALLOWED_FILES:
            return True
        if allow_dir and rp in ALLOWED_DIRS:
            return True
        for d in ALLOWED_DIRS:
            if rp == d or d in rp.parents:
                return True
    return False


def _cleanup_old_staging(max_age_days: int = 3, keep_latest: int = 20) -> None:
    if not STAGING_DIR.exists():
        return
    try:
        files = [p for p in STAGING_DIR.iterdir() if p.is_file()]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        cutoff = time.time() - max_age_days * 86400
        for idx, p in enumerate(files):
            if idx >= keep_latest or p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
    except Exception:
        pass


def _open_local_path(target: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


def _has_running_job() -> bool:
    return any(j.get("status") in ("queued", "running") for j in JOBS.copy().values())


def _run_steam_login(force_relogin: bool) -> None:
    STEAM_LOGIN_CANCEL.clear()
    with STEAM_LOCK:
        try:
            res = login_steam_account(force_relogin=force_relogin, cancel_event=STEAM_LOGIN_CANCEL)
            name = res.get("account_name") or "Steam 账号"
            STEAM_AUTH.update({
                "busy": False,
                "action": "login",
                "status": "done",
                "message": f"已登录：{name}",
                "result": res,
            })
        except BaseException as exc:
            STEAM_AUTH.update({
                "busy": False,
                "action": "login",
                "status": "error",
                "message": str(exc),
                "result": read_cached_steam_session(),
            })
        finally:
            STEAM_AUTH["busy"] = False
            STEAM_LOGIN_CANCEL.clear()


def probe_media_summary(path: Path) -> dict:
    path = path.resolve()
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"找不到文件: {path}")
    ext = path.suffix.lower()
    if ext not in MEDIA_EXTS:
        raise ValueError(f"不支持的文件格式: {ext or '未知'}")
    if ext in VIDEO_EXTS:
        info = probe_video_info(path)
        return {
            "path": str(path),
            "name": path.name,
            "kind": "video",
            "width": info["width"],
            "height": info["height"],
            "fps": round(info["fps"], 2),
            "duration": round(info["duration"], 2),
        }
    with Image.open(path) as im:
        n_frames = int(getattr(im, "n_frames", 1) or 1)
        is_anim = bool(getattr(im, "is_animated", False)) or n_frames > 1
        duration = 0
        if is_anim:
            for i in range(n_frames):
                im.seek(i)
                duration += max(20, im.info.get("duration", 100) or 100)
        return {
            "path": str(path),
            "name": path.name,
            "kind": "gif" if is_anim else "image",
            "width": im.width,
            "height": im.height,
            "fps": round(n_frames * 1000 / duration, 2) if duration else None,
            "duration": round(duration / 1000, 3) if duration else None,
        }


def find_latest_download() -> Optional[Path]:
    dl = Path.home() / "Downloads"
    if not dl.exists():
        return None
    cands = [p for p in dl.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTS]
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


def _present(val: Any) -> bool:
    return val is not None and str(val).strip() != ""


def build_cli_argv_from_payload(payload: dict) -> tuple[list[str], Path]:
    src = Path(payload["input_path"]).resolve()
    if not is_path_allowed(src, allow_dir=False):
        raise PermissionError("输入素材未通过导入校验，请先在工作台导入素材")

    mode = payload.get("mode", "artwork")
    if mode not in ("artwork", "featured", "guide", "screenshot", "workshop", "vinyl"):
        raise ValueError("Invalid mode")
    is_static = bool(payload.get("is_static", False))
    cutout = payload.get("cutout", "none")

    safe_stem = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff-]+", "_", src.stem)[:24] or "showcase"
    tag = "static" if is_static else "anim"
    out_dir = (src.parent if src.parent != STAGING_DIR else Path.home() / "Downloads") / f"steam_{mode}_{tag}_{safe_stem}"

    if mode == "vinyl":
        argv = ["vinyl", "-i", str(src), "-o", str(out_dir)]
        for key in ("size", "duration", "start", "fps", "title", "artist", "lyrics", "length"):
            value = payload.get(key)
            if _present(value):
                argv.append(f"--{key}={value}")
        if payload.get("reverse"):
            argv.append("--reverse")
        vstyle = str(payload.get("vinyl_style") or "clean").strip().lower()
        if vstyle in ("clean", "grooves", "tonearm", "pulse") and vstyle != "clean":
            argv += ["--vinyl-style", vstyle]
        dither = str(payload.get("dither") or "auto").strip().lower()
        if dither in ("none", "bayer", "sierra", "floyd"):
            argv += ["--dither", dither]
        for ck in ("brightness", "contrast", "saturation", "temperature"):
            if _present(payload.get(ck)):
                cv = float(payload[ck])
                if abs(cv) > 1e-4:
                    argv += [f"--{ck}", str(cv)]
        deploy = payload.get("deploy", "local")
        if deploy == "auto-equip":
            argv += ["--upload", "--auto-equip"]
            if _present(payload.get("equip_slot")):
                argv += ["--equip-slot", str(payload["equip_slot"])]
        elif deploy == "upload":
            argv += ["--upload"]
        return argv, out_dir

    argv = ["build", "-m", mode, "-o", str(out_dir)]

    if cutout != "none":
        bg_src = (payload.get("bg_source") or "auto").strip() or "auto"
        argv += ["--bg", bg_src, "--fg", str(src), "--blend", cutout]
        if not payload.get("auto_glass", True):
            argv.append("--no-auto-glass")
        if payload.get("with_avatar"):
            argv.append("--with-avatar")
        if _present(payload.get("fg_scale")):
            argv += ["--fg-scale", str(payload["fg_scale"])]
        if _present(payload.get("fg_x")):
            argv += ["--fg-x", str(payload["fg_x"])]
        if _present(payload.get("fg_y")):
            argv += ["--fg-y", str(payload["fg_y"])]
        if _present(payload.get("bg_x")):
            argv += ["--bg-x", str(int(round(float(payload["bg_x"]))))]
        if _present(payload.get("bg_y")):
            argv += ["--bg-y", str(int(round(float(payload["bg_y"]))))]
        if _present(payload.get("bg_dx")):
            bg_dx_val = int(round(float(payload["bg_dx"])))
            if bg_dx_val != 0:
                argv += ["--bg-dx", str(bg_dx_val)]
        if _present(payload.get("bg_dy")):
            bg_dy_val = int(round(float(payload["bg_dy"])))
            if bg_dy_val != 0:
                argv += ["--bg-dy", str(bg_dy_val)]
        if _present(payload.get("bg_render_width")):
            rw_val = int(round(float(payload["bg_render_width"])))
            if rw_val > 0:
                argv += ["--bg-render-width", str(rw_val)]
        if cutout in ("ai", "ai-static"):
            if payload.get("download_ai_model"):
                argv.append("--download-ai-model")
            else:
                argv.append("--no-download-ai-model")
            if _present(payload.get("cutout_clean")):
                argv += ["--cutout-clean", str(payload["cutout_clean"])]
            if _present(payload.get("cutout_choke")):
                argv += ["--cutout-choke", str(payload["cutout_choke"])]
            if payload.get("no_trim_fg"):
                argv.append("--no-trim-fg")
            if payload.get("no_temporal_smooth"):
                argv.append("--no-temporal-smooth")
        if payload.get("no_light_wrap"):
            argv.append("--no-light-wrap")
        else:
            if _present(payload.get("light_wrap")):
                argv += ["--light-wrap", str(payload["light_wrap"])]
            if _present(payload.get("color_harmonize")):
                argv += ["--color-harmonize", str(payload["color_harmonize"])]
        if not is_static and payload.get("parallax_3d"):
            p3d_val = payload["parallax_3d"]
            if isinstance(p3d_val, bool):
                argv.append("--parallax-3d")
            elif float(p3d_val) > 0:
                argv += ["--parallax-3d", str(p3d_val)]
    else:
        argv += ["-i", str(src)]

    if is_static:
        argv.append("--static")
        if _present(payload.get("start")):
            argv += ["--start", str(payload["start"])]
    else:
        if _present(payload.get("start")):
            argv += ["--start", str(payload["start"])]
        if _present(payload.get("duration")):
            argv += ["--duration", str(payload["duration"])]
        if _present(payload.get("fps")):
            argv += ["--fps", str(payload["fps"])]
        loop_mode = str(payload.get("loop_mode") or "normal").strip().lower()
        if loop_mode in ("crossfade", "pingpong"):
            argv += ["--loop-mode", loop_mode]
        if payload.get("auto_loop"):
            argv.append("--auto-loop")
        if payload.get("motion_adaptive"):
            argv.append("--motion-adaptive")
        if payload.get("stabilize"):
            stab_val = payload["stabilize"]
            if isinstance(stab_val, bool):
                argv.append("--stabilize")
            elif float(stab_val) > 0:
                argv += ["--stabilize", str(stab_val)]
        effects = [e for e in (payload.get("effects") or []) if e]
        if effects:
            argv += ["--effect", ",".join(effects)]
        if payload.get("particle_style"):
            argv += ["--effect-opt", f"particles_style={payload['particle_style']}"]

        # Validate custom effect plugin paths strictly against ~/.steam-showcase/effects/ or bundled custom_effects/
        allowed_fx_roots = [resolve_user_effects_dir(), (SCRIPT_DIR / "custom_effects").resolve()]
        custom_list = payload.get("custom_effects") or (
            [payload["custom_effect"]] if payload.get("custom_effect") else []
        )
        for ce in custom_list:
            ce_p = Path(str(ce)).resolve()
            if ce_p.is_file() and ce_p.suffix.lower() == ".py" and any(root in ce_p.parents for root in allowed_fx_roots):
                argv += ["--custom-effect", str(ce_p)]

    if _present(payload.get("height")):
        argv += ["--height", str(payload["height"])]
    if _present(payload.get("focus_x")):
        argv += ["--focus-x", str(payload["focus_x"])]
    if _present(payload.get("focus_y")):
        argv += ["--focus-y", str(payload["focus_y"])]
    if _present(payload.get("target_mb")):
        argv += ["--target-mb", str(payload["target_mb"])]
    if payload.get("title"):
        argv += ["--title", str(payload["title"])]
    if payload.get("subtitle"):
        argv += ["--subtitle", str(payload["subtitle"])]
    if payload.get("watermark"):
        argv += ["--watermark", str(payload["watermark"])]
    if payload.get("text_style"):
        argv += ["--text-style", str(payload["text_style"])]

    upscale = str(payload.get("upscale") or "none").strip().lower()
    if upscale in ("fast", "ai"):
        argv += ["--upscale", upscale]
        if upscale == "ai" and "--download-ai-model" not in argv and "--no-download-ai-model" not in argv:
            argv.append("--download-ai-model" if payload.get("download_ai_model") else "--no-download-ai-model")
    if not is_static and payload.get("smooth_interp"):
        argv.append("--smooth-interp")
    dither = str(payload.get("dither") or "auto").strip().lower()
    if dither in ("none", "bayer", "sierra", "floyd"):
        argv += ["--dither", dither]
    for ck in ("brightness", "contrast", "saturation", "temperature"):
        if _present(payload.get(ck)):
            cv = float(payload[ck])
            if abs(cv) > 1e-4:
                argv += [f"--{ck}", str(cv)]

    deploy = payload.get("deploy", "local")
    if deploy == "auto-equip":
        argv += ["--upload", "--auto-equip"]
        if _present(payload.get("equip_slot")):
            argv += ["--equip-slot", str(payload["equip_slot"])]
    elif deploy == "upload":
        argv += ["--upload"]

    return argv, out_dir


def build_cli_args_from_payload(payload: dict) -> tuple[list[str], Path]:
    argv, out_dir = build_cli_argv_from_payload(payload)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--internal-cli"] + argv
    else:
        cmd = [sys.executable, "-B", "-u", str(CLI_PATH)] + argv
    return cmd, out_dir


def _update_job_progress(job: Dict[str, Any], line: str, has_upload: bool) -> None:
    s = line.strip()
    if not s:
        return
    m_ai = re.search(r"\[AI抠图\]\s*进度\s*(\d+)/(\d+)", s)
    if m_ai:
        cur, tot = int(m_ai.group(1)), max(1, int(m_ai.group(2)))
        pct = 25 + int(round((cur / tot) * 21))
        job["progress"] = max(job["progress"], min(46, pct))
        job["stage"] = f"2/5 AI 动漫抠图 ({cur}/{tot} 帧)"
        return
    m_sr = re.search(r"\[AI超分\]\s*进度\s*(\d+)/(\d+)", s)
    if m_sr:
        cur, tot = int(m_sr.group(1)), max(1, int(m_sr.group(2)))
        pct = 16 + int(round((cur / tot) * 8))
        job["progress"] = max(job["progress"], min(24, pct))
        job["stage"] = f"1/5 AI 动漫超分 ({cur}/{tot} 帧)"
        return
    if "[1/5]" in s:
        job["progress"] = max(job["progress"], 14)
        job["stage"] = "1/5 加载素材与背景"
    elif "[2/5]" in s:
        job["progress"] = max(job["progress"], 24)
        job["stage"] = "2/5 前景抠图与背景融合"
    elif "[AI抠图]" in s:
        job["progress"] = max(job["progress"], 25)
        job["stage"] = "2/5 AI 动漫抠图处理中"
    elif "[3/5]" in s:
        job["progress"] = max(job["progress"], 48)
        job["stage"] = "3/5 应用动态特效"
    elif "[4/5]" in s:
        job["progress"] = max(job["progress"], 62)
        job["stage"] = "4/5 切片与 ≤5MB 压制修补"
    elif s.startswith("-> ") and job["progress"] >= 62 and job["progress"] < 80:
        job["progress"] = min(80, job["progress"] + 5)
    elif "[5/5]" in s:
        job["progress"] = max(job["progress"], 84 if has_upload else 95)
        job["stage"] = "5/5 生成离线预览页"
    elif "[自动上传" in s or "[提交上传]" in s or "[提交创建 Steam 指南]" in s:
        job["progress"] = max(job["progress"], 88)
        job["stage"] = "自动上传到 Steam"
    elif "[上传成功" in s or "[指南创建成功" in s or "[自动公开发布指南]" in s or "[自动收藏黑胶指南]" in s:
        job["progress"] = min(94, max(job["progress"], 90) + 2)
    elif "[自动装配]" in s:
        job["progress"] = max(job["progress"], 95)
        job["stage"] = "自动装进 Steam 展柜"


def _finalize_job_outputs(job: Dict[str, Any], out_dir: Path) -> None:
    _artifacts(job)
    job.update(status="done", progress=100, stage="全部完成")


def _cli_uses_steam_edge(cli_argv: list[str]) -> bool:
    """Return True if this CLI invocation will launch Playwright Edge against edge_profile."""
    if (cli_argv and cli_argv[0] in ("upload", "equip")) or "--upload" in cli_argv or "--auto-equip" in cli_argv:
        return True
    for i, tok in enumerate(cli_argv):
        if tok == "--bg" and i + 1 < len(cli_argv):
            val = cli_argv[i + 1].strip().lower()
            if val == "auto" or val.startswith("auto:"):
                return True
    return False


def run_build_job_inprocess(job_id: str, cli_argv: list[str], out_dir: Path, has_upload: bool) -> None:
    """Execute CLI build inside the current process (used by single-file .exe to avoid double PyInstaller unpack)."""
    import steam_showcase

    job = JOBS[job_id]
    tid = threading.current_thread().ident
    if tid is not None:
        JOB_THREADS[job_id] = tid
    stream = _JobLogStream(job, has_upload)
    needs_steam = _cli_uses_steam_edge(cli_argv)
    try:
        steam_ctx = STEAM_LOCK if needs_steam else contextlib.nullcontext()
        with steam_ctx, INPROC_BUILD_LOCK:
            if job.get("cancel_requested"):
                raise _JobCancelled()
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                try:
                    rc = int(steam_showcase.main(cli_argv))
                except SystemExit as se:
                    rc = int(se.code) if isinstance(se.code, int) else (0 if se.code is None else 1)
            stream.flush()
        if job.get("cancel_requested"):
            job["status"] = "cancelled"
            job["stage"] = "任务已中止"
            job["logs"] += "\n[已取消] 用户手动中止了本次任务。\n"
        elif rc == 0:
            _finalize_job_outputs(job, out_dir)
        else:
            job["status"] = "error"
            job["stage"] = f"执行失败 (退出码 {rc})"
            job["logs"] += f"\n[退出码 {rc}] 执行未完成，请查看上方日志。\n"
    except _JobCancelled:
        job["status"] = "cancelled"
        job["stage"] = "任务已中止"
        job["logs"] += "\n[已取消] 用户手动中止了本次任务。\n"
    except Exception as exc:
        if job.get("cancel_requested"):
            job["status"] = "cancelled"
            job["stage"] = "任务已中止"
        else:
            job["status"] = "error"
            job["stage"] = "执行异常"
            job["logs"] += f"\n异常: {exc}\n"
    finally:
        JOB_THREADS.pop(job_id, None)


def run_build_job(job_id: str, cmd: list[str], out_dir: Path, has_upload: bool, needs_steam: bool = False) -> None:
    job = JOBS[job_id]
    try:
        sub_env = os.environ.copy()
        sub_env["PYTHONUTF8"] = "1"
        sub_env["PYTHONIOENCODING"] = "utf-8"
        steam_ctx = STEAM_LOCK if needs_steam else contextlib.nullcontext()
        with steam_ctx:
            if job.get("cancel_requested"):
                job["status"] = "cancelled"
                job["stage"] = "任务已中止"
                return
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=sub_env,
            )
            JOB_PROCS[job_id] = proc
            assert proc.stdout is not None
            for line in proc.stdout:
                job["logs"] += line
                _update_job_progress(job, line, has_upload)
            proc.stdout.close()
            rc = proc.wait()
        if job.get("cancel_requested"):
            job["status"] = "cancelled"
            job["stage"] = "任务已中止"
            job["logs"] += "\n[已取消] 用户手动中止了本次任务。\n"
        elif rc == 0:
            _finalize_job_outputs(job, out_dir)
        else:
            job["status"] = "error"
            job["stage"] = f"执行失败 (退出码 {rc})"
            job["logs"] += f"\n[退出码 {rc}] 执行未完成，请查看上方日志。\n"
    except Exception as exc:
        if job.get("cancel_requested"):
            job["status"] = "cancelled"
            job["stage"] = "任务已中止"
        else:
            job["status"] = "error"
            job["stage"] = "执行异常"
            job["logs"] += f"\n异常: {exc}\n"
    finally:
        JOB_PROCS.pop(job_id, None)


def cancel_build_job(job_id: str) -> bool:
    job = JOBS.get(job_id)
    with QUEUE_LOCK:
        if job and job["status"] == "queued":
            job.update(status="cancelled", stage="已取消", cancel_requested=True)
            return True
    if not job or job.get("status") != "running":
        return False
    job["cancel_requested"] = True
    job["stage"] = "正在中止…"
    proc = JOB_PROCS.get(job_id)
    if proc and proc.poll() is None:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=2.5)
            except subprocess.TimeoutExpired:
                proc.kill()
        except Exception:
            pass
    tid = JOB_THREADS.get(job_id)
    if tid is not None:
        try:
            ctypes.pythonapi.PyThreadState_SetAsyncExc(
                ctypes.c_ulong(tid), ctypes.py_object(_JobCancelled)
            )
        except Exception:
            pass
    return True


WORK = queue.Queue()
QUEUE_LOCK = threading.Lock()
WORKER = None
COMMANDS = {}
HISTORY = STAGING_DIR.parent / "studio_history.json"
DRAFTS = STAGING_DIR.parent / "drafts"


def _artifacts(job):
    folder = Path(job["out_dir"])
    for name, key in (("manifest", "manifest"), ("uploaded_items", "uploaded"),
                      ("upload_pending", "partial"), ("equipped_result", "equipped"),
                      ("screenshot_import", "screenshot_import")):
        path = folder / (name + ".json")
        if path.is_file():
            try:
                job[key] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                job.pop(key, None)
        else:
            job.pop(key, None)
    if isinstance(job.get("screenshot_import"), dict) and job["screenshot_import"].get("screenshots_dir"):
        ss_dir = Path(job["screenshot_import"]["screenshots_dir"])
        if ss_dir.is_dir():
            register_allowed_dir(ss_dir)
    mf = job.get("manifest") or {}
    files = mf.get("files", [])
    is_guide = mf.get("mode") in ("vinyl", "guide")
    job["over_limit"] = any(
        (not f.get("within_5mb", True)) or (is_guide and float(f.get("size_mb") or 0) > 2.0)
        for f in files
    )


def _save_history():
    # Only remember locally issued result directories. Never re-run jobs on startup.
    recent = [{k: job.get(k) for k in ("id", "name", "out_dir", "status", "deploy", "slot")}
              for job in JOBS.copy().values() if not job.get("draft") and not job.get("replaced") and (
                  job.get("manifest") or job.get("status") == "running")]
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY.with_suffix(".tmp")
    tmp.write_text(json.dumps(recent[-30:]), encoding="utf-8")
    tmp.replace(HISTORY)


def _restore_history():
    if not HISTORY.is_file():
        return
    try:
        entries = json.loads(HISTORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(entries, list):
        return
    for job in entries:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            if not isinstance(job, dict) or not job.get("id") or not job.get("out_dir"):
                continue
            folder = Path(job["out_dir"]).resolve()
            if not folder.name.startswith("steam_") or not (folder / "manifest.json").is_file():
                continue
            _artifacts(job)
            if not job.get("manifest"):
                continue
            register_allowed_dir(folder)
            if job.get("status") == "running":
                job["status"] = "done" if job.get("equipped") or (
                    job.get("uploaded") and job.get("deploy") == "upload") else "error"
            job.update(progress=100 if job.get("status") == "done" else 0, logs="", stage=job.get("status") or "done")
            JOBS[job["id"]] = job


def _collect_local_uploaded_guides() -> list:
    """Return locally recorded Steam Guides (vinyl / guide uploads) newest-first, excluding deleted items."""
    out = []
    seen = set()
    for job in reversed(list(JOBS.copy().values())):
        if job.get("draft"):
            continue
        mf = job.get("manifest") or {}
        mode = str(mf.get("mode") or "")
        for rec_key in ("uploaded", "partial"):
            rec = job.get(rec_key)
            if not isinstance(rec, dict):
                continue
            rec_mode = str(rec.get("mode") or mode)
            if rec_mode not in ("vinyl", "guide"):
                continue
            for item in rec.get("items") or []:
                if not isinstance(item, dict) or item.get("deleted"):
                    continue
                gid = str(item.get("id") or "").strip()
                if not re.fullmatch(r"\d{5,20}", gid) or gid in seen:
                    continue
                seen.add(gid)
                title = str(mf.get("guide_title") or job.get("name") or f"Guide #{gid}").strip()
                fname = str(item.get("file") or "").strip()
                thumb = f"/api/job/{job['id']}/file/{fname}" if (job.get("id") and fname) else ""
                out.append({
                    "id": gid,
                    "title": title,
                    "mode": rec_mode,
                    "appid": str(item.get("appid") or mf.get("guide_appid") or "753"),
                    "url": str(item.get("url") or f"https://steamcommunity.com/sharedfiles/filedetails/?id={gid}"),
                    "thumb_url": thumb,
                    "source": "local",
                })
    return out


def _mark_local_guide_deleted(guide_id: str) -> None:
    """Mark a deleted guide ID in JOBS and on-disk upload records so it stays removed locally."""
    gid = str(guide_id or "").strip()
    if not gid:
        return
    changed_any = False
    for job in list(JOBS.copy().values()):
        out_dir_raw = job.get("out_dir")
        if not out_dir_raw:
            continue
        folder = Path(out_dir_raw)
        for rec_key, fname in (("uploaded", "uploaded_items.json"), ("partial", "upload_pending.json")):
            rec = job.get(rec_key)
            if not isinstance(rec, dict):
                continue
            items = rec.get("items")
            if not isinstance(items, list):
                continue
            touched = False
            for item in items:
                if isinstance(item, dict) and str(item.get("id") or "").strip() == gid:
                    item["deleted"] = True
                    touched = True
            if touched:
                changed_any = True
                rec_path = folder / fname
                if rec_path.is_file():
                    with contextlib.suppress(OSError):
                        tmp = rec_path.with_suffix(".tmp")
                        tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
                        tmp.replace(rec_path)
    if changed_any:
        with contextlib.suppress(OSError):
            _save_history()


def _job_snapshot(jid):
    """Include live FIFO counts without exposing other jobs' files or logs."""
    with QUEUE_LOCK:
        job = JOBS.get(jid)
        if not job:
            return None
        result = job.copy()
        if result["status"] == "queued":
            ahead = previews = 0
            # enqueue inserts into JOBS and WORK together under QUEUE_LOCK.
            for key, other in JOBS.copy().items():
                if key == jid:
                    break
                if other["status"] in ("queued", "running"):
                    ahead += 1
                    previews += int(bool(other.get("draft")))
            result.update(ahead=ahead, previews_ahead=previews)
        return result


def _worker():
    while True:
        jid = WORK.get()
        job = JOBS.get(jid)
        try:
            # A cancelled draft can age out of the cache before it reaches the worker.
            if job is None:
                continue
            with QUEUE_LOCK:
                if job["status"] == "cancelled":
                    continue
                job.update(status="running", stage="正在启动", progress=6)
            args = COMMANDS[jid]
            folder = Path(job["out_dir"])
            uses_steam = _cli_uses_steam_edge(args)
            upload = job["deploy"] != "local"
            if upload:
                with contextlib.suppress(OSError):
                    _save_history()
            if getattr(sys, "frozen", False):
                run_build_job_inprocess(jid, args, folder, upload)
            else:
                run_build_job(jid, [sys.executable, "-B", "-u", str(CLI_PATH)] + args,
                              folder, upload, uses_steam)
            if job["status"] != "done":
                _artifacts(job)
            if job["status"] == "error" and job.get("over_limit"):
                lim_mb = 2 if (job.get("manifest") or {}).get("mode") == "vinyl" else 5
                job["stage"] = f"超过 {lim_mb} MB，请缩小尺寸、缩短时长或降低帧率"
            if job["draft"]:
                # A browser may still be viewing a recent proxy. Keep a small rolling window.
                finished = [j for j in JOBS.copy().values() if j.get("draft") and
                            j["status"] not in ("running", "queued")]
                for old in finished[:-12]:
                    key = old["id"]
                    old_dir = DRAFTS / key
                    if old_dir.resolve().parent == DRAFTS.resolve() and re.fullmatch(r"[a-f0-9]{12}", key):
                        shutil.rmtree(old_dir, ignore_errors=True)
                        JOBS.pop(key, None)
                        COMMANDS.pop(key, None)
                        with STATE_LOCK:
                            ALLOWED_DIRS.discard(old_dir.resolve())
            else:
                with contextlib.suppress(OSError):
                    _save_history()
        except Exception as exc:
            job.update(status="error", stage=str(exc))
        finally:
            WORK.task_done()


def enqueue(payload, draft=False, retry=None):
    global WORKER
    jid = uuid.uuid4().hex[:12]
    if retry:
        prior = JOBS[retry]
        if prior.get("replaced"):
            raise ValueError("请从最近一次任务重试")
        if prior.get("draft") or prior["status"] not in ("cancelled", "error"):
            raise ValueError("Job is not retryable")
        folder = Path(prior["out_dir"])
        deploy, slot, name = prior["deploy"], prior["slot"], prior["name"]
        if prior.get("manifest") and not prior.get("over_limit") and deploy != "local":
            args = ["upload", str(folder), "--resume", "--no-editor"]
            if deploy == "auto-equip":
                if prior.get("uploaded") and not prior.get("partial"):
                    args = ["equip", str(folder)]
                else:
                    args.append("--auto-equip")
                if _present(slot):
                    args += ["--equip-slot", str(slot)]
        else:
            args = COMMANDS[retry]
    else:
        src = Path(payload["input_path"])
        name = src.name
        deploy = payload.get("deploy", "local")
        if deploy not in ("local", "upload", "auto-equip"):
            raise ValueError("Invalid delivery mode")
        slot = payload.get("equip_slot")
        if draft:
            if payload.get("mode") == "vinyl":
                raise ValueError("Use the live vinyl preview")
            seconds = float(payload.get("duration") or payload.get("media_duration") or 4)
            if payload.get("media_duration"):
                seconds = min(seconds, float(payload["media_duration"]))
            fps = float(payload.get("fps") or payload.get("media_fps") or 16)
            payload = dict(payload, deploy="local", duration=min(3, max(.5, seconds)), fps=max(1, min(6, fps)),
                           with_avatar=False)
            deploy = "local"
        args, base = build_cli_argv_from_payload(payload)
        folder = (DRAFTS / jid if draft else base.with_name(base.name + "_" + jid[:8])).resolve()
        args[args.index("-o") + 1] = str(folder)
        if draft:
            args += ["--draft", "--max-frames", "18"]
            if _present(slot):
                args += ["--equip-slot", str(slot)]
    with QUEUE_LOCK:
        if any(j["out_dir"] == str(folder) and j["status"] in ("queued", "running") for j in JOBS.values()):
            raise ValueError("Already queued")
        if WORK.qsize() >= 100:
            raise ValueError("Queue full")
        register_allowed_dir(folder)
        JOBS[jid] = {"id": jid, "status": "queued", "stage": "排队中", "progress": 0, "name": name,
                     "deploy": deploy, "slot": slot, "draft": draft, "cancel_requested": False,
                     "used_ai": "--blend" in args and args[args.index("--blend")+1] in ("ai", "ai-static"),
                     "used_sr": "--upscale" in args and args[args.index("--upscale")+1] == "ai",
                     "out_dir": str(folder), "logs": f">>> 输出目录: {folder}\n"}
        if retry:
            prior["replaced"] = True
        COMMANDS[jid] = args
        WORK.put(jid)
        if not WORKER or not WORKER.is_alive():
            WORKER = threading.Thread(target=_worker, daemon=True)
            WORKER.start()
    return {"job_id": jid, "out_dir": str(folder)}


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return  # Keep terminal clean

    def _allowed_hosts(self) -> Set[str]:
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _is_local_request(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        allowed_hosts = self._allowed_hosts()
        if host not in allowed_hosts:
            return False
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin:
            allowed_origins = {f"http://{h}" for h in allowed_hosts}
            if origin not in allowed_origins:
                return False
        return True

    def _check_post_security(self) -> bool:
        if not self._is_local_request():
            self._send_json({"error": "拒绝非本机来源请求"}, 403)
            return False
        token = (self.headers.get("X-Studio-Token") or "").strip()
        if not token or not hmac.compare_digest(token, STUDIO_TOKEN):
            self._send_json({"error": "无效的会话安全令牌，请刷新工作台页面"}, 403)
            return False
        return True

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        global QR_LOGIN_STATE, STEAM_BG_PREVIEW_CACHE
        if not self._is_local_request():
            self._send_json({"error": "Forbidden Host/Origin"}, 403)
            return

        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html_text = UI_HTML_PATH.read_text(encoding="utf-8").replace("__STUDIO_TOKEN__", STUDIO_TOKEN)
            tools = UI_HTML_PATH.with_name("studio_tools.js").read_text(encoding="utf-8")
            raw = html_text.replace("/* STUDIO_TOOLS */", tools).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return

        if parsed.path == "/api/init":
            ensure_runtime_paths()
            init_media = None
            if INITIAL_FILE and INITIAL_FILE.exists():
                try:
                    register_allowed_file(INITIAL_FILE)
                    init_media = probe_media_summary(INITIAL_FILE)
                except Exception:
                    init_media = None
            steam_state = read_cached_steam_session()
            ai_rt = is_onnxruntime_available()
            pw_ok = is_playwright_available()
            bundled_ed = get_bundled_edition()
            comps = get_all_components_status()
            ffmpeg_ok = any(c["id"] == "ffmpeg" and c["installed"] for c in comps)
            self._send_json({
                "version": __version__,
                "boot_id": SERVER_BOOT_ID,
                "edition": "full" if ai_rt else "lite",
                "bundled_edition": bundled_ed,
                "is_frozen": bool(getattr(sys, "frozen", False)),
                "can_self_update": can_self_update_exe(),
                "ai_runtime": ai_rt,
                "ffmpeg": ffmpeg_ok,
                "playwright": pw_ok,
                "components": comps,
                "gifsicle": bool(find_gifsicle()),
                "ai_model": is_model_available(),
                "sr_model": is_sr_model_available(),
                "edge_profile": bool(steam_state.get("logged_in")),
                "steam": steam_state,
                "steam_auth": dict(STEAM_AUTH),
                "initial_media": init_media,
                "custom_effects": discover_user_effects(),
                "effects_dir": str(resolve_user_effects_dir()),
            })
            return

        if parsed.path == "/api/components":
            ensure_runtime_paths()
            with COMP_LOCK:
                active = [dict(v) for v in COMP_TASKS.values() if v.get("status") == "running"]
            self._send_json({
                "components": get_all_components_status(),
                "active_tasks": active,
            })
            return

        if parsed.path == "/api/components/task":
            qs = parse_qs(parsed.query)
            tid = (qs.get("id") or [""])[0].strip()
            with COMP_LOCK:
                task = dict(COMP_TASKS[tid]) if tid in COMP_TASKS else None
            if not task:
                self._send_json({"error": "组件下载任务不存在"}, 404)
                return
            payload = {"task": task}
            if task.get("status") in ("done", "error"):
                payload["components"] = get_all_components_status()
                payload["ai_runtime"] = is_onnxruntime_available()
                payload["playwright"] = is_playwright_available()
                payload["ffmpeg"] = get_component_status("ffmpeg")["installed"]
                payload["ai_model"] = is_model_available()
                payload["sr_model"] = is_sr_model_available()
            self._send_json(payload)
            return

        if parsed.path == "/api/effects":
            self._send_json({
                "custom_effects": discover_user_effects(),
                "effects_dir": str(resolve_user_effects_dir()),
            })
            return

        if parsed.path == "/api/update-check":
            qs = parse_qs(parsed.query)
            force_chk = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
            self._send_json(check_for_update(current_version=__version__, force=force_chk))
            return

        if parsed.path == "/api/update/task":
            qs = parse_qs(parsed.query)
            tid = (qs.get("id") or [""])[0].strip()
            with UPDATE_LOCK:
                task = dict(UPDATE_TASKS[tid]) if tid in UPDATE_TASKS else None
            if not task:
                self._send_json({"error": "更新下载任务不存在"}, 404)
                return
            self._send_json({"task": task})
            return

        if parsed.path == "/api/steam/qr/poll":
            qs = parse_qs(parsed.query)
            qr_id = (qs.get("qr_id") or [""])[0].strip()
            with QR_LOCK:
                cur = dict(QR_LOGIN_STATE) if QR_LOGIN_STATE else None
            if not cur or (qr_id and cur.get("qr_id") != qr_id):
                self._send_json({"ok": False, "status": "expired", "error": "二维码会话已关闭或过期"})
                return
            try:
                res = poll_qr_login(cur["client_id"], cur["request_id"])
            except Exception as e:
                self._send_json({"ok": True, "status": "waiting", "error": str(e)})
                return

            st = res.get("status")
            if st == "rotated":
                with QR_LOCK:
                    if QR_LOGIN_STATE and QR_LOGIN_STATE.get("qr_id") == cur["qr_id"]:
                        QR_LOGIN_STATE["client_id"] = res["client_id"]
                        QR_LOGIN_STATE["challenge_url"] = res["challenge_url"]
                        QR_LOGIN_STATE["qr_svg"] = res["qr_svg"]
                self._send_json({
                    "ok": True,
                    "qr_id": cur["qr_id"],
                    "status": "rotated",
                    "qr_svg": res["qr_svg"],
                    "challenge_url": res["challenge_url"],
                })
                return

            if st == "confirmed":
                try:
                    steam_id, cookies = finalize_qr_tokens_to_cookies(
                        refresh_token=res["refresh_token"],
                        access_token=res.get("access_token") or "",
                    )
                    with STEAM_LOCK:
                        ident = inject_steam_cookies_into_profile(
                            cookies,
                            steam_id_hint=steam_id,
                            account_name=res.get("account_name") or "",
                            force_clean=bool(cur.get("force")),
                        )
                        STEAM_BG_PREVIEW_CACHE = None
                    with QR_LOCK:
                        QR_LOGIN_STATE = None
                    STEAM_AUTH.update({
                        "busy": False,
                        "action": "qr_login",
                        "status": "done",
                        "message": f"已登录 Steam：{ident.get('persona_name') or 'Steam 账号'}",
                        "result": ident,
                    })
                    self._send_json({
                        "ok": True,
                        "status": "logged_in",
                        "steam": ident,
                        "steam_auth": dict(STEAM_AUTH),
                    })
                except Exception as e:
                    with QR_LOCK:
                        QR_LOGIN_STATE = None
                    self._send_json({"ok": False, "status": "error", "error": str(e)}, 500)
                return

            if st == "expired":
                with QR_LOCK:
                    if QR_LOGIN_STATE and QR_LOGIN_STATE.get("qr_id") == cur["qr_id"]:
                        QR_LOGIN_STATE = None
                self._send_json({"ok": True, "status": "expired"})
                return

            self._send_json({"ok": True, "qr_id": cur["qr_id"], "status": st})
            return

        if parsed.path == "/api/steam/status":
            qs = parse_qs(parsed.query)
            verify = (qs.get("verify") or ["0"])[0] in ("1", "true", "yes")
            if verify and not _has_running_job() and not STEAM_AUTH["busy"]:
                with STEAM_LOCK:
                    try:
                        steam_state = check_steam_session()
                    except Exception as e:
                        self._send_json({"error": str(e), "steam": read_cached_steam_session()}, 500)
                        return
                self._send_json({"steam": steam_state, "steam_auth": dict(STEAM_AUTH)})
                return
            self._send_json({
                "steam": read_cached_steam_session(),
                "steam_auth": dict(STEAM_AUTH),
                "skipped": verify,
            })
            return

        if parsed.path == "/api/steam/slots":
            if _has_running_job() or STEAM_AUTH["busy"]:
                self._send_json({"error": "当前有任务或登录操作正在运行，请稍后读取展柜槽位"}, 409)
                return
            try:
                with STEAM_LOCK:
                    res = list_steam_showcase_slots()
                self._send_json(res)
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if parsed.path == "/api/steam/points-shop/search":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip()
            bg_type = (qs.get("type") or ["all"])[0].strip().lower()
            lang = (qs.get("lang") or ["zh"])[0].strip().lower()
            try:
                limit = int((qs.get("limit") or ["24"])[0])
            except ValueError:
                limit = 24
            try:
                data = search_points_shop_backgrounds(query=q, bg_type=bg_type, lang=lang, limit=limit)
                self._send_json({"ok": True, **data})
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, 502)
            return

        if parsed.path == "/api/steam/points-shop/thumb":
            qs = parse_qs(parsed.query)
            raw_url = (qs.get("url") or [""])[0].strip()
            pu = urlparse(raw_url)
            host = (pu.hostname or "").lower()
            allowed_host = is_steam_cdn_host(host)
            if pu.scheme != "https" or not allowed_host or "/images/items/" not in (pu.path or ""):
                self._send_json({"error": "Forbidden thumbnail URL"}, 403)
                return
            with SHOP_THUMB_LOCK:
                cached = SHOP_THUMB_CACHE.get(raw_url)
            if cached is None:
                try:
                    import requests  # type: ignore

                    proxies = requests_proxies(None)
                    resp = None
                    last_exc: Optional[BaseException] = None
                    refreshed_ca = False
                    for cand_url in steam_cdn_fallback_urls(raw_url):
                        try:
                            resp = requests.get(
                                cand_url,
                                headers={"User-Agent": "steam-showcase-studio"},
                                proxies=proxies,
                                timeout=15,
                            )
                            resp.raise_for_status()
                            break
                        except requests.exceptions.SSLError as ssl_exc:
                            last_exc = ssl_exc
                            if not refreshed_ca and refresh_system_ca_bundle():
                                refreshed_ca = True
                                try:
                                    resp = requests.get(
                                        cand_url,
                                        headers={"User-Agent": "steam-showcase-studio"},
                                        proxies=proxies,
                                        timeout=15,
                                    )
                                    resp.raise_for_status()
                                    break
                                except Exception as retry_exc:
                                    last_exc = retry_exc
                                    resp = None
                            else:
                                resp = None
                        except Exception as req_exc:
                            last_exc = req_exc
                            resp = None
                    if resp is None:
                        raise last_exc or RuntimeError("Thumbnail fetch failed")
                    ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";", 1)[0].strip()
                    if not ctype.startswith("image/"):
                        self._send_json({"error": "Not an image"}, 400)
                        return
                    body = resp.content
                    if len(body) > 8 * 1024 * 1024:
                        self._send_json({"error": "Image too large"}, 413)
                        return
                    cached = (ctype, body)
                    with SHOP_THUMB_LOCK:
                        if len(SHOP_THUMB_CACHE) >= 128:
                            SHOP_THUMB_CACHE.pop(next(iter(SHOP_THUMB_CACHE)))
                        SHOP_THUMB_CACHE[raw_url] = cached
                except Exception as e:
                    self._send_json({"error": str(e)}, 502)
                    return
            ctype, body = cached
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/steam/guides":
            qs = parse_qs(parsed.query)
            remote = (qs.get("remote") or ["0"])[0] in ("1", "true", "yes")
            appid = re.sub(r"[^0-9]", "", (qs.get("appid") or ["753"])[0]) or "753"
            local_items = _collect_local_uploaded_guides()
            if not remote:
                self._send_json({"ok": True, "items": local_items, "remote_loaded": False})
                return
            if not is_playwright_available():
                self._send_json({
                    "ok": False,
                    "items": local_items,
                    "remote_loaded": False,
                    "error": "未安装自动上传浏览器驱动（Playwright），无法拉取远端 Steam 指南列表。",
                }, 400)
                return
            try:
                remote_items = list_steam_guides(appid=appid, headless=True, limit=30)
                local_by_id = {it["id"]: it for it in local_items}
                merged = []
                seen_ids = set()
                for rit in remote_items:
                    gid = str(rit.get("id") or "").strip()
                    if not gid or gid in seen_ids:
                        continue
                    seen_ids.add(gid)
                    loc = local_by_id.get(gid) or {}
                    merged.append({
                        "id": gid,
                        "title": str(rit.get("title") or loc.get("title") or f"Guide #{gid}"),
                        "mode": str(loc.get("mode") or "guide"),
                        "appid": str(rit.get("appid") or appid),
                        "url": str(rit.get("url") or f"https://steamcommunity.com/sharedfiles/filedetails/?id={gid}"),
                        "thumb_url": str(loc.get("thumb_url") or rit.get("thumb_url") or ""),
                        "source": "steam",
                    })
                for lit in local_items:
                    if lit["id"] not in seen_ids:
                        seen_ids.add(lit["id"])
                        merged.append(lit)
                self._send_json({"ok": True, "items": merged, "remote_loaded": True})
            except Exception as exc:
                self._send_json({"ok": False, "items": local_items, "remote_loaded": False, "error": str(exc)}, 502)
            return

        if parsed.path == "/api/steam/bg-preview":
            qs = parse_qs(parsed.query)
            custom_url = (qs.get("url") or [""])[0].strip()
            refresh = (qs.get("refresh") or ["0"])[0] in ("1", "true", "yes")

            if custom_url:
                try:
                    bg_url = custom_url
                    bg_kind = "static_image"
                    title = ""
                    if is_steam_bg_page_url(bg_url):
                        resolved = resolve_steam_bg_url(bg_url)
                        bg_url = resolved["bg_url"]
                        bg_kind = resolved["bg_kind"]
                        title = resolved.get("title") or ""
                    local_p = resolve_input_source(bg_url, BG_PREVIEW_CACHE_DIR)
                    register_allowed_file(local_p)
                    if local_p.suffix.lower() in VIDEO_EXTS:
                        bg_kind = "animated_video"
                    bg_w, bg_h = None, None
                    try:
                        ms = probe_media_summary(local_p)
                        bg_w, bg_h = ms.get("width"), ms.get("height")
                    except Exception:
                        pass
                    self._send_json({
                        "bg_path": str(local_p),
                        "bg_kind": bg_kind,
                        "is_video": local_p.suffix.lower() in VIDEO_EXTS,
                        "bg_width": bg_w,
                        "bg_height": bg_h,
                        "glass_blur": 0.0,
                        "glass_dark": 0.0,
                        "is_full_width_bg": False,
                        "header_height": 224,
                        "content_top_rel": 240,
                        "slots": [],
                        "title": title,
                    })
                except Exception as e:
                    self._send_json({"error": str(e)}, 400)
                return

            if STEAM_BG_PREVIEW_CACHE and not refresh:
                cached_p = Path(STEAM_BG_PREVIEW_CACHE["bg_path"])
                if cached_p.exists():
                    register_allowed_file(cached_p)
                    self._send_json(STEAM_BG_PREVIEW_CACHE)
                    return

            if _has_running_job() or STEAM_AUTH["busy"]:
                self._send_json({"error": "当前有任务或登录操作正在运行，请稍后再载入主页背景"}, 409)
                return
            try:
                with STEAM_LOCK:
                    meta = fetch_current_profile_background()
                if not meta.get("bg_url"):
                    self._send_json({"error": "当前 Steam 主页未装备自定义背景"}, 404)
                    return
                local_p = resolve_input_source(meta["bg_url"], BG_PREVIEW_CACHE_DIR)
                register_allowed_file(local_p)
                bg_w, bg_h = None, None
                try:
                    ms = probe_media_summary(local_p)
                    bg_w, bg_h = ms.get("width"), ms.get("height")
                except Exception:
                    pass
                payload = {
                    "bg_path": str(local_p),
                    "bg_kind": meta.get("bg_kind") or "static_image",
                    "is_video": local_p.suffix.lower() in VIDEO_EXTS,
                    "bg_width": bg_w,
                    "bg_height": bg_h,
                    "glass_blur": float(meta.get("glass_blur") or 0.0),
                    "glass_dark": float(meta.get("glass_dark") or 0.0),
                    "is_full_width_bg": bool(meta.get("is_full_width_bg", False)),
                    "header_height": int(meta.get("header_height") or 224),
                    "content_top_rel": meta.get("content_top_rel"),
                    "slots": meta.get("slots") or [],
                    "persona_name": meta.get("persona_name"),
                }
                STEAM_BG_PREVIEW_CACHE = payload
                self._send_json(payload)
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if parsed.path == "/api/import-latest":
            latest = find_latest_download()
            if not latest:
                self._send_json({"error": "Downloads 目录下未找到视频或图片文件"}, 404)
                return
            try:
                register_allowed_file(latest)
                self._send_json(probe_media_summary(latest))
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if parsed.path == "/api/media":
            qs = parse_qs(parsed.query)
            job_id = (qs.get("job") or [""])[0].strip()
            rel_file = (qs.get("file") or [""])[0].strip()
            raw_p = (qs.get("path") or [""])[0]

            if job_id and rel_file:
                job = JOBS.get(job_id)
                if not job:
                    self._send_json({"error": "Job not found"}, 404)
                    return
                out_root = Path(job["out_dir"]).resolve()
                p = (out_root / rel_file).resolve()
                if out_root not in p.parents and p != out_root:
                    self._send_json({"error": "非法文件路径"}, 403)
                    return
            elif raw_p:
                p = Path(raw_p)
            else:
                self._send_json({"error": "缺少文件路径参数"}, 400)
                return

            if not is_path_allowed(p, allow_dir=False):
                self._send_json({"error": "拒绝访问未授权的本地文件路径"}, 403)
                return
            if p.suffix.lower() not in MEDIA_EXTS:
                self._send_json({"error": "仅允许读取受支持的媒体文件"}, 403)
                return
            if not p.exists() or not p.is_file():
                self.send_error(404)
                return
            ctype, _ = mimetypes.guess_type(str(p))
            data = p.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path.startswith("/api/job/"):
            jid = parsed.path.split("/")[-1]
            job = _job_snapshot(jid)
            if not job:
                self._send_json({"error": "Job not found"}, 404)
                return
            self._send_json(job)
            return

        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        global QR_LOGIN_STATE, STEAM_BG_PREVIEW_CACHE
        if not self._check_post_security():
            return

        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > MAX_UPLOAD_BYTES:
            self._send_json({"error": "请求体积超出限制"}, 413)
            return
        body = self.rfile.read(length) if length > 0 else b""

        if parsed.path == "/api/import-upload":
            qs = parse_qs(parsed.query)
            orig_name = Path((qs.get("name") or ["upload.bin"])[0]).name
            ext = Path(orig_name).suffix.lower()
            if ext not in MEDIA_EXTS:
                self._send_json({"error": f"不支持的素材格式: {ext or '未知'}"}, 400)
                return
            safe_stem = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff-]+", "_", Path(orig_name).stem)[:40] or "media"
            STAGING_DIR.mkdir(parents=True, exist_ok=True)
            dst = STAGING_DIR / f"{safe_stem}_{uuid.uuid4().hex[:6]}{ext}"
            dst.write_bytes(body)
            try:
                summary = probe_media_summary(dst)
                summary["name"] = orig_name
                register_allowed_file(dst)
                self._send_json(summary)
            except Exception as e:
                dst.unlink(missing_ok=True)
                self._send_json({"error": str(e)}, 400)
            return

        if parsed.path == "/api/import-path":
            try:
                data = json.loads(body.decode("utf-8"))
                p = Path(str(data.get("path", "")).strip().strip("\"'")).resolve()
                summary = probe_media_summary(p)
                register_allowed_file(p)
                self._send_json(summary)
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if parsed.path == "/api/open-path":
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
                job_id = str(data.get("job_id") or "").strip()
                rel_file = str(data.get("file") or "").strip()
                if job_id:
                    job = JOBS.get(job_id)
                    if not job:
                        self._send_json({"error": "Job not found"}, 404)
                        return
                    target = Path(job["out_dir"]) / Path(rel_file).name if rel_file else Path(job["out_dir"])
                else:
                    target = Path(str(data.get("path", "")))
                if not is_path_allowed(target, allow_dir=True):
                    self._send_json({"error": "拒绝打开未授权路径"}, 403)
                    return
                if not target.exists():
                    self._send_json({"error": "目标路径不存在"}, 404)
                    return
                _open_local_path(target.resolve())
                self._send_json({"ok": True})
            except Exception as e:
                self._send_json({"error": str(e)}, 400)
            return

        if parsed.path == "/api/components/install":
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                self._send_json({"error": "无效的 JSON 请求体"}, 400)
                return
            comp_id = str(data.get("component") or "").strip().lower()
            mirror = str(data.get("mirror") or "auto").strip().lower()
            if comp_id not in COMPONENT_IDS:
                self._send_json({"error": f"不支持的组件: {comp_id}"}, 400)
                return
            if mirror not in ("auto", "aliyun", "tsinghua", "pypi"):
                mirror = "auto"

            with COMP_LOCK:
                for existing in COMP_TASKS.values():
                    if existing.get("component") == comp_id and existing.get("status") == "running":
                        self._send_json({"ok": True, "task_id": existing["id"], "task": dict(existing)})
                        return
                tid = uuid.uuid4().hex[:10]
                task = {
                    "id": tid,
                    "component": comp_id,
                    "mirror": mirror,
                    "status": "running",
                    "progress": 1,
                    "message": "正在准备下载…",
                    "error": None,
                    "result": None,
                }
                COMP_TASKS[tid] = task

            def _run_install() -> None:
                def _cb(pct: int, msg: str) -> None:
                    with COMP_LOCK:
                        t_ref = COMP_TASKS.get(tid)
                        if t_ref is not None:
                            t_ref["progress"] = max(0, min(100, int(pct)))
                            t_ref["message"] = str(msg)

                try:
                    res = install_component(comp_id, mirror=mirror, progress_cb=_cb)
                    with COMP_LOCK:
                        t_ref = COMP_TASKS.get(tid)
                        if t_ref is not None:
                            t_ref["status"] = "done"
                            t_ref["progress"] = 100
                            t_ref["message"] = "安装完成"
                            t_ref["result"] = res
                except Exception as exc:
                    with COMP_LOCK:
                        t_ref = COMP_TASKS.get(tid)
                        if t_ref is not None:
                            t_ref["status"] = "error"
                            t_ref["error"] = str(exc)
                            t_ref["message"] = str(exc)

            threading.Thread(target=_run_install, daemon=True).start()
            self._send_json({"ok": True, "task_id": tid, "task": dict(task)})
            return

        if parsed.path == "/api/update/download":
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                self._send_json({"error": "无效的 JSON 请求体"}, 400)
                return
            edition = str(data.get("edition") or get_bundled_edition()).strip().lower()
            mirror = str(data.get("mirror") or "auto").strip().lower()
            if edition not in ("lite", "full"):
                self._send_json({"error": f"不支持的更新版本: {edition}"}, 400)
                return
            if mirror not in ("auto", "gh-proxy", "ghfast", "github"):
                mirror = "auto"

            with UPDATE_LOCK:
                for existing in UPDATE_TASKS.values():
                    if existing.get("status") == "running":
                        self._send_json({"ok": True, "task_id": existing["id"], "task": dict(existing)})
                        return
                tid = uuid.uuid4().hex[:10]
                task = {
                    "id": tid,
                    "edition": edition,
                    "mirror": mirror,
                    "status": "running",
                    "progress": 1,
                    "message": "正在准备下载新版本…",
                    "error": None,
                    "result": None,
                }
                UPDATE_TASKS[tid] = task

            def _run_update_dl() -> None:
                def _cb(pct: int, msg: str) -> None:
                    with UPDATE_LOCK:
                        t_ref = UPDATE_TASKS.get(tid)
                        if t_ref is not None:
                            t_ref["progress"] = max(0, min(100, int(pct)))
                            t_ref["message"] = str(msg)

                try:
                    res = download_release_update(edition=edition, mirror=mirror, progress_cb=_cb)
                    if res.get("dir"):
                        register_allowed_dir(Path(res["dir"]))
                    with UPDATE_LOCK:
                        t_ref = UPDATE_TASKS.get(tid)
                        if t_ref is not None:
                            t_ref["status"] = "done"
                            t_ref["progress"] = 100
                            t_ref["message"] = "新版本下载并校验完成"
                            t_ref["result"] = res
                except Exception as exc:
                    with UPDATE_LOCK:
                        t_ref = UPDATE_TASKS.get(tid)
                        if t_ref is not None:
                            t_ref["status"] = "error"
                            t_ref["error"] = str(exc)
                            t_ref["message"] = str(exc)

            threading.Thread(target=_run_update_dl, daemon=True).start()
            self._send_json({"ok": True, "task_id": tid, "task": dict(task)})
            return

        if parsed.path == "/api/update/apply":
            if _has_running_job():
                self._send_json({"error": "当前有展柜任务正在执行，请等待完成后再重启更新"}, 409)
                return
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                self._send_json({"error": "无效的 JSON 请求体"}, 400)
                return
            tid = str(data.get("task_id") or "").strip()
            with UPDATE_LOCK:
                task = dict(UPDATE_TASKS[tid]) if tid in UPDATE_TASKS else None
            if not task or task.get("status") != "done" or not isinstance(task.get("result"), dict):
                self._send_json({"error": "请先完成新版本下载与校验后再应用更新"}, 400)
                return
            res = task["result"]
            try:
                applied = launch_windows_self_update(Path(res["path"]), str(res.get("edition") or ""))
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
                return
            self._send_json(applied)
            _schedule_self_exit(0.35)
            return

        if parsed.path == "/api/steam/guides/delete":
            if _has_running_job():
                self._send_json({"error": "当前有展柜任务正在执行，请等待完成后再删除 Steam 指南"}, 409)
                return
            if not is_playwright_available():
                self._send_json({"error": "未安装 Playwright 浏览器驱动，请先在右上角「组件」中下载或直接在网页版 Steam 删除"}, 400)
                return
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                self._send_json({"error": "无效的 JSON 请求体"}, 400)
                return
            gid = str(data.get("id") or "").strip()
            appid = re.sub(r"[^0-9]", "", str(data.get("appid") or "753")) or "753"
            if not re.fullmatch(r"\d{5,20}", gid):
                self._send_json({"error": f"无效的 Steam 指南 ID: {gid}"}, 400)
                return
            try:
                res = delete_steam_guide(guide_id=gid, appid=appid, headless=True)
                _mark_local_guide_deleted(gid)
                self._send_json(res)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 502)
            return

        if parsed.path == "/api/steam/qr/start":
            if _has_running_job():
                self._send_json({"error": "当前有展柜任务正在执行，请等待完成后再登录 Steam"}, 409)
                return
            if STEAM_AUTH["busy"]:
                self._send_json({"error": "当前已有浏览器登录窗口正在等待，请先完成或取消"}, 409)
                return
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                data = {}
            force_relogin = bool(data.get("force", False))
            try:
                sess_info = begin_qr_login()
                qr_id = uuid.uuid4().hex[:12]
                with QR_LOCK:
                    QR_LOGIN_STATE = {
                        "qr_id": qr_id,
                        "client_id": sess_info["client_id"],
                        "request_id": sess_info["request_id"],
                        "challenge_url": sess_info["challenge_url"],
                        "qr_svg": sess_info["qr_svg"],
                        "interval": sess_info["interval"],
                        "force": force_relogin,
                        "created_at": sess_info["created_at"],
                    }
                self._send_json({
                    "ok": True,
                    "qr_id": qr_id,
                    "qr_svg": sess_info["qr_svg"],
                    "challenge_url": sess_info["challenge_url"],
                    "interval": sess_info["interval"],
                    "status": "waiting",
                })
            except Exception as e:
                self._send_json({"error": f"获取 Steam 二维码失败：{e}"}, 502)
            return

        if parsed.path == "/api/steam/qr/cancel":
            with QR_LOCK:
                QR_LOGIN_STATE = None
            self._send_json({"ok": True})
            return

        if parsed.path == "/api/steam/login":
            if _has_running_job():
                self._send_json({"error": "当前有展柜任务正在执行，请等待完成后再登录 Steam"}, 409)
                return
            if STEAM_AUTH["busy"]:
                self._send_json({"ok": True, "already_running": True, "steam_auth": dict(STEAM_AUTH)})
                return
            try:
                data = json.loads(body.decode("utf-8")) if body else {}
            except Exception:
                data = {}
            force_relogin = bool(data.get("force", False))
            STEAM_AUTH.update({
                "busy": True,
                "action": "login",
                "status": "running",
                "message": "请在弹出的 Microsoft Edge 窗口中扫码或输密码登录 Steam...",
                "result": None,
            })
            t = threading.Thread(target=_run_steam_login, args=(force_relogin,), daemon=True)
            t.start()
            self._send_json({"ok": True, "steam_auth": dict(STEAM_AUTH)})
            return

        if parsed.path == "/api/steam/login/cancel":
            STEAM_LOGIN_CANCEL.set()
            if not STEAM_AUTH["busy"]:
                self._send_json({"ok": True, "steam_auth": dict(STEAM_AUTH)})
                return
            STEAM_AUTH["message"] = "正在关闭 Steam 登录窗口..."
            self._send_json({"ok": True, "cancelling": True, "steam_auth": dict(STEAM_AUTH)})
            return

        if parsed.path == "/api/steam/logout":
            if _has_running_job():
                self._send_json({"error": "当前有展柜任务正在执行，请等待完成后再退出登录"}, 409)
                return
            if STEAM_AUTH["busy"]:
                self._send_json({"error": "当前正在等待 Steam 登录完成，请先关闭弹出的登录窗口"}, 409)
                return
            try:
                with STEAM_LOCK:
                    res = logout_steam_account()
                    STEAM_BG_PREVIEW_CACHE = None
                STEAM_AUTH.update({
                    "busy": False,
                    "action": "logout",
                    "status": "done",
                    "message": "已退出 Steam 账号",
                    "result": res,
                })
                self._send_json({"ok": True, "steam": res, "steam_auth": dict(STEAM_AUTH)})
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
            return

        if parsed.path.startswith("/api/job/") and parsed.path.endswith("/cancel"):
            parts = [x for x in parsed.path.split("/") if x]
            jid = parts[2] if len(parts) >= 4 else ""
            if cancel_build_job(jid):
                self._send_json({"ok": True, "id": jid})
            else:
                self._send_json({"error": "任务不存在或已结束"}, 404)
            return

        if parsed.path in ("/api/build", "/api/draft", "/api/retry", "/api/jobs"):
            try:
                data = json.loads(body.decode("utf-8") or "{}")
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object")
                if parsed.path == "/api/jobs":
                    self._send_json({"jobs": [
                        {key: job.get(key) for key in ("id", "name", "status", "progress", "stage", "deploy",
                                                       "over_limit", "out_dir")} |
                        {"ready": bool(job.get("manifest")),
                         "retryable": jid in COMMANDS or (job.get("deploy") != "local" and bool(job.get("manifest"))),
                         "equippable": bool(job.get("uploaded") and not job.get("partial") and job.get("deploy") == "auto-equip")}
                        for jid, job in JOBS.copy().items() if not job.get("draft") and not job.get("replaced")]})
                elif STEAM_AUTH["busy"]:
                    self._send_json({"error": "正在等待 Steam 登录完成"}, 409)
                elif parsed.path == "/api/retry":
                    self._send_json(enqueue({}, retry=data["job_id"]))
                else:
                    self._send_json(enqueue(data, draft=parsed.path == "/api/draft"))
            except PermissionError as e:
                self._send_json({"error": str(e)}, 403)
            except (ValueError, TypeError, KeyError, OSError) as e:
                self._send_json({"error": str(e)}, 400)
            return

        self.send_error(404)


def main(argv: Optional[list[str]] = None) -> int:
    global INITIAL_FILE, ACTIVE_SERVER
    ap = argparse.ArgumentParser(description="Steam 展柜可视化本地工作台")
    ap.add_argument("file", nargs="?", default=None, help="可选：启动时自动导入的素材路径")
    ap.add_argument("--port", type=int, default=None, help="指定端口（默认优先使用 18765，占用则自动分配）")
    ap.add_argument("--open", action="store_true", help="兼容参数：启动后自动打开默认浏览器（现已为默认行为）")
    ap.add_argument("--no-browser", action="store_true", help="不自动打开浏览器（用于服务器、终端或自动化测试）")
    ap.add_argument("--no-update-check", action="store_true", help="启动时不检查 GitHub 新版本")
    ap.add_argument("--wait-port", action="store_true", help="重启更新时等待旧进程释放 18765 端口后再绑定")
    args = ap.parse_args(argv)

    if args.no_update_check or args.port == 0:
        os.environ.setdefault("STEAM_SHOWCASE_NO_UPDATE_CHECK", "1")

    ensure_system_ca_bundle()
    _cleanup_old_staging()
    _restore_history()
    if DRAFTS.is_dir():
        for folder in DRAFTS.iterdir():
            if re.fullmatch(r"[a-f0-9]{12}", folder.name) and folder.stat().st_mtime < time.time() - 86400:
                shutil.rmtree(folder, ignore_errors=True)

    if args.file:
        p = Path(args.file.strip("\"'"))
        if p.exists():
            INITIAL_FILE = register_allowed_file(p)

    if args.port is not None:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), StudioHandler)
    else:
        server = None
        retries = 16 if args.wait_port else 1
        for _ in range(retries):
            try:
                server = ThreadingHTTPServer(("127.0.0.1", 18765), StudioHandler)
                break
            except OSError:
                if retries > 1:
                    time.sleep(0.35)
        if server is None:
            server = ThreadingHTTPServer(("127.0.0.1", 0), StudioHandler)
    ACTIVE_SERVER = server

    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print("================================================")
    print(f"  Steam 展柜工坊 v{__version__} 已启动（关闭此窗口即退出）")
    print("  工作台地址:")
    print()
    print(f"  {url}")
    print()
    print("================================================", flush=True)

    def _bg_console_update_check() -> None:
        info = check_for_update(current_version=__version__)
        if info.get("available"):
            latest = info.get("latest_version") or info.get("latest_tag") or ""
            rel_url = info.get("release_url") or ""
            print(
                f"\n  [更新提示] 发现新版本 v{latest}（当前 v{__version__}）\n"
                f"  下载地址: {rel_url}\n",
                flush=True,
            )

    if os.environ.get("STEAM_SHOWCASE_NO_UPDATE_CHECK", "").strip().lower() not in ("1", "true", "yes"):
        threading.Thread(target=_bg_console_update_check, daemon=True).start()

    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
