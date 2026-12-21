"""Media I/O: FFmpeg discovery, video/GIF/image decoding, and URL downloading."""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse, urlunparse

import numpy as np
from PIL import Image, ImageSequence


VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v", ".flv", ".wmv"}
IMAGE_EXTS = {".png", ".apng", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
GIF_EXTS = {".gif"}

STEAM_ASSET_CDN_HOSTS: Tuple[str, ...] = (
    "shared.fastly.steamstatic.com",
    "shared.akamai.steamstatic.com",
    "shared.steamstatic.com",
    "shared.st.dl.eccdnx.com",
)
STEAM_LEGACY_CDN_HOSTS: Tuple[str, ...] = (
    "cdn.fastly.steamstatic.com",
    "cdn.akamai.steamstatic.com",
    "steamcdn-a.akamaihd.net",
    "shared.fastly.steamstatic.com",
)

_CA_BUNDLE_LOCK = threading.Lock()
_CA_BUNDLE_INITIALIZED = False
_MANAGED_CA_BUNDLE: Optional[str] = None


def _default_managed_ca_path() -> Path:
    base = Path.home() / ".steam-showcase" / "cache"
    try:
        base.mkdir(parents=True, exist_ok=True)
        return base / "cacert_merged.pem"
    except OSError:
        return Path(tempfile.gettempdir()) / "steam_showcase_cacert.pem"


def _collect_windows_system_pems() -> List[str]:
    """Read trusted SERVER_AUTH certificates from Windows ROOT & CA stores, skipping any OpenSSL-incompatible entries."""
    if sys.platform != "win32" or not hasattr(ssl, "enum_certificates"):
        return []

    pems: List[str] = []
    seen_der: set[bytes] = set()
    purpose_oid = ssl.Purpose.SERVER_AUTH.oid

    for store_name in ("ROOT", "CA"):
        try:
            entries = ssl.enum_certificates(store_name)
        except Exception:
            continue
        for cert_bytes, encoding, trust in entries:
            if encoding != "x509_asn":
                continue
            if trust is not True:
                try:
                    if purpose_oid not in trust:
                        continue
                except TypeError:
                    continue
            if cert_bytes in seen_der:
                continue
            seen_der.add(cert_bytes)
            try:
                # Validate each cert individually just like CPython's _load_windows_store_certs
                probe = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                probe.load_verify_locations(cadata=cert_bytes)
                pems.append(ssl.DER_cert_to_PEM_cert(cert_bytes))
            except Exception:
                continue
    return pems


def ensure_system_ca_bundle(force_refresh: bool = False) -> Optional[str]:
    """Merge certifi + Windows ROOT/CA stores into a verified PEM bundle and expose via REQUESTS_CA_BUNDLE.

    Fixes `[SSL: CERTIFICATE_VERIFY_FAILED] unable to get local issuer certificate` when users run
    Watt Toolkit (Steam++), game accelerators, local HTTPS proxies, or antivirus HTTPS scanning on Windows,
    while preserving strict TLS certificate verification.
    """
    global _CA_BUNDLE_INITIALIZED, _MANAGED_CA_BUNDLE

    if not force_refresh and _CA_BUNDLE_INITIALIZED:
        if _MANAGED_CA_BUNDLE and not Path(_MANAGED_CA_BUNDLE).is_file():
            force_refresh = True
        else:
            return _MANAGED_CA_BUNDLE

    with _CA_BUNDLE_LOCK:
        if not force_refresh and _CA_BUNDLE_INITIALIZED:
            if _MANAGED_CA_BUNDLE and not Path(_MANAGED_CA_BUNDLE).is_file():
                force_refresh = True
            else:
                return _MANAGED_CA_BUNDLE

        existing_env = (os.environ.get("REQUESTS_CA_BUNDLE") or "").strip()
        if (
            existing_env
            and existing_env != _MANAGED_CA_BUNDLE
            and Path(existing_env).is_file()
        ):
            _CA_BUNDLE_INITIALIZED = True
            return existing_env

        if sys.platform != "win32" or not hasattr(ssl, "enum_certificates"):
            _CA_BUNDLE_INITIALIZED = True
            return existing_env or None

        try:
            base_pem = ""
            try:
                import certifi  # type: ignore

                certifi_path = Path(certifi.where())
                if certifi_path.is_file():
                    base_pem = certifi_path.read_text(encoding="utf-8", errors="ignore").strip()
            except Exception:
                pass

            win_pems = _collect_windows_system_pems()
            if not win_pems:
                _CA_BUNDLE_INITIALIZED = True
                return existing_env or None

            parts: List[str] = []
            if base_pem:
                parts.append(base_pem)
            parts.append("# --- Windows System Certificates (ROOT + CA) ---")
            parts.extend(p.strip() for p in win_pems if p.strip())
            combined = "\n\n".join(parts) + "\n"

            target = _default_managed_ca_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                tmp_path.write_text(combined, encoding="utf-8")
                # Verify OpenSSL accepts the merged bundle before activating it globally
                ssl.create_default_context(cafile=str(tmp_path))
                os.replace(tmp_path, target)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise

            prev_managed = _MANAGED_CA_BUNDLE
            _MANAGED_CA_BUNDLE = str(target)
            os.environ["REQUESTS_CA_BUNDLE"] = _MANAGED_CA_BUNDLE
            cur_ssl_file = (os.environ.get("SSL_CERT_FILE") or "").strip()
            if not cur_ssl_file or cur_ssl_file == prev_managed:
                os.environ["SSL_CERT_FILE"] = _MANAGED_CA_BUNDLE
            _CA_BUNDLE_INITIALIZED = True
            return _MANAGED_CA_BUNDLE
        except Exception:
            _CA_BUNDLE_INITIALIZED = True
            return existing_env or None


def refresh_system_ca_bundle() -> Optional[str]:
    """Re-enumerate Windows certificate stores (e.g. if Watt Toolkit/proxy started mid-session)."""
    return ensure_system_ca_bundle(force_refresh=True)


def is_steam_cdn_host(host: str) -> bool:
    h = (host or "").strip().lower()
    return (
        h.endswith(".steamstatic.com")
        or h.endswith(".akamaihd.net")
        or h.endswith(".eccdnx.com")
    )


def steam_cdn_fallback_urls(url: str) -> List[str]:
    """Return `[url, *alternate_mirrors]` for known Steam community/background CDN assets."""
    raw = (url or "").strip()
    if not raw:
        return []
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    if parsed.scheme.lower() != "https" or not is_steam_cdn_host(host):
        return [raw]

    if path.startswith("/community_assets/") or (
        "/images/items/" in path and not path.startswith("/steamcommunity/public/")
    ):
        mirrors = STEAM_ASSET_CDN_HOSTS
    elif path.startswith("/steamcommunity/public/"):
        mirrors = STEAM_LEGACY_CDN_HOSTS
    else:
        return [raw]

    out = [raw]
    for alt in mirrors:
        if alt == host:
            continue
        alt_url = urlunparse(parsed._replace(netloc=alt))
        if alt_url not in out:
            out.append(alt_url)
    return out


def resolve_proxy(explicit_proxy: Optional[str] = None) -> Optional[str]:
    """Resolve HTTP/HTTPS/SOCKS proxy from explicit arg, env vars, or OS proxy settings."""
    if explicit_proxy is not None:
        val = explicit_proxy.strip()
        if val.lower() in ("none", "direct", "off", "false"):
            return None
        if val:
            return val
    for env_key in (
        "STEAM_SHOWCASE_PROXY",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
    ):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return val
    try:
        sys_proxies = urllib.request.getproxies()
        for k in ("https", "http", "all"):
            val = (sys_proxies.get(k) or "").strip()
            if val:
                return val
    except Exception:
        pass
    return None


def requests_proxies(explicit_proxy: Optional[str] = None) -> Optional[Dict[str, str]]:
    """Build a `requests`-compatible proxies dict when a proxy is configured."""
    ensure_system_ca_bundle()
    proxy = resolve_proxy(explicit_proxy)
    if not proxy:
        return None
    if "://" not in proxy:
        proxy = f"http://{proxy}"
    return {"http": proxy, "https": proxy}


@dataclass
class MediaClip:
    frames: List[Image.Image]  # RGBA PIL images
    durations_ms: List[float]  # Per-frame duration in milliseconds
    source_path: Path
    source_kind: str           # "video", "gif", or "image"
    original_size: Tuple[int, int]

    @property
    def fps(self) -> float:
        total_ms = sum(self.durations_ms)
        if total_ms <= 0 or not self.frames:
            return 15.0
        return len(self.frames) * 1000.0 / total_ms

    @property
    def duration_sec(self) -> float:
        return sum(self.durations_ms) / 1000.0


def find_ffmpeg() -> str:
    """Locate ffmpeg executable from app/shared bin/, PATH, or bundled imageio-ffmpeg."""
    try:
        from .runtime_manager import find_downloaded_ffmpeg

        dl = find_downloaded_ffmpeg()
        if dl is not None:
            return str(dl)
    except Exception:
        pass
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    raise RuntimeError(
        "[FFMPEG_MISSING] 未检测到 FFmpeg 视频与 GIF 引擎。请在工作台右上角「组件」中一键下载 FFmpeg，或运行 `steam-showcase install-component ffmpeg`。"
    )


def find_gifsicle() -> Optional[str]:
    """Locate gifsicle in app bin/, shared ~/.steam-showcase/bin/, or system PATH."""
    app_root = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[2]
    )
    exe_name = "gifsicle.exe" if sys.platform == "win32" else "gifsicle"
    candidates = [
        app_root / "bin" / exe_name,
        Path.home() / ".steam-showcase" / "bin" / exe_name,
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return shutil.which("gifsicle")


def is_url(value: str) -> bool:
    return bool(re.match(r"^https?://", value.strip(), re.IGNORECASE))


def resolve_input_source(
    source: str,
    cache_dir: Path,
    proxy: Optional[str] = None,
) -> Path:
    """Return a local Path, downloading HTTP(S) URLs (e.g., Steam CDN backgrounds) if needed."""
    if not is_url(source):
        p = Path(source.strip().strip("\"'"))
        if not p.exists():
            raise FileNotFoundError(f"找不到输入文件: {p}")
        return p

    import requests  # type: ignore

    cache_dir.mkdir(parents=True, exist_ok=True)
    parsed = urlparse(source)
    ext = Path(parsed.path).suffix.lower()
    if ext not in VIDEO_EXTS | IMAGE_EXTS | GIF_EXTS:
        ext = ".bin"
    digest = hashlib.sha1(source.encode("utf-8")).hexdigest()[:12]
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(parsed.path).stem)[:40] or "download"
    target = cache_dir / f"{stem}_{digest}{ext}"
    if target.exists() and target.stat().st_size > 0:
        return target

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        )
    }
    proxies = requests_proxies(proxy)
    candidates = steam_cdn_fallback_urls(source)
    refreshed_ca = False
    last_err: Optional[BaseException] = None
    saw_ssl_err = False

    for idx, cand_url in enumerate(candidates):
        attempt = 0
        while True:
            attempt += 1
            resp = None
            part_path: Optional[Path] = None
            try:
                resp = requests.get(
                    cand_url,
                    headers=headers,
                    timeout=60,
                    stream=True,
                    proxies=proxies,
                )
                resp.raise_for_status()

                # Refine extension from Content-Type if URL lacked a standard suffix
                final_ext = ext
                if final_ext == ".bin":
                    ctype = resp.headers.get("Content-Type", "").lower()
                    if "webm" in ctype:
                        final_ext = ".webm"
                    elif "mp4" in ctype:
                        final_ext = ".mp4"
                    elif "gif" in ctype:
                        final_ext = ".gif"
                    elif "apng" in ctype:
                        final_ext = ".apng"
                    elif "png" in ctype:
                        final_ext = ".png"
                    elif "jpeg" in ctype or "jpg" in ctype:
                        final_ext = ".jpg"
                    elif "webp" in ctype:
                        final_ext = ".webp"
                final_target = cache_dir / f"{stem}_{digest}{final_ext}"
                part_path = final_target.with_name(f"{final_target.name}.{os.getpid()}.part")
                with open(part_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=131072):
                        if chunk:
                            f.write(chunk)
                os.replace(part_path, final_target)
                return final_target
            except requests.exceptions.SSLError as ssl_exc:
                saw_ssl_err = True
                last_err = ssl_exc
                if part_path is not None:
                    part_path.unlink(missing_ok=True)
                if not refreshed_ca and attempt == 1:
                    refreshed_ca = True
                    if refresh_system_ca_bundle():
                        continue
                if idx + 1 < len(candidates):
                    cur_host = urlparse(cand_url).hostname or cand_url
                    nxt_host = urlparse(candidates[idx + 1]).hostname or candidates[idx + 1]
                    print(
                        f"    [资源下载] 节点 {cur_host} SSL 校验失败，自动切换 Steam 备用节点 {nxt_host}…",
                        flush=True,
                    )
                break
            except requests.exceptions.RequestException as req_exc:
                last_err = req_exc
                if part_path is not None:
                    part_path.unlink(missing_ok=True)
                if idx + 1 < len(candidates):
                    cur_host = urlparse(cand_url).hostname or cand_url
                    nxt_host = urlparse(candidates[idx + 1]).hostname or candidates[idx + 1]
                    print(
                        f"    [资源下载] 节点 {cur_host} 请求异常，自动切换 Steam 备用节点 {nxt_host}…",
                        flush=True,
                    )
                break
            finally:
                close_fn = getattr(resp, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception:
                        pass

    if saw_ssl_err and last_err is not None:
        host = parsed.hostname or source
        raise RuntimeError(
            f"[SSL_CERT_ERROR] SSL 证书校验失败，无法下载资源 ({host})。"
            "常见原因：开启了 Watt Toolkit (Steam++) / 加速器 / 代理或杀毒软件 HTTPS 扫描，或 CDN 节点证书链异常。"
            "建议：① 临时关闭 Steam 加速器/HTTPS 代理后重试；② 用浏览器打开该背景链接另存到本地，再在工作台选择本地背景文件。"
            f" 原始错误: {last_err}"
        ) from last_err
    if last_err is not None:
        raise last_err
    raise RuntimeError(f"无法下载输入资源: {source}")


def parse_ffmpeg_probe_stderr(stderr: str) -> dict:
    """Parse width, height, fps, duration, rotation metadata, and HDR flags from `ffmpeg -i` stderr."""
    duration = 0.0
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if m_dur:
        duration = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))

    width, height, fps = 0, 0, 30.0
    is_hdr = False
    in_video_stream = False
    rotation = 0.0

    for line in stderr.splitlines():
        if "Stream #" in line:
            if "Video:" in line and width == 0:
                in_video_stream = True
                m_res = re.search(r",\s*(\d{2,5})x(\d{2,5})\b", line)
                if m_res:
                    width, height = int(m_res.group(1)), int(m_res.group(2))
                m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", line)
                if not m_fps:
                    m_fps = re.search(r"(\d+(?:\.\d+)?)\s*tbr", line)
                if m_fps:
                    fps = float(m_fps.group(1))
                lower_line = line.lower()
                if any(tok in lower_line for tok in ("bt2020", "smpte2084", "arib-std-b67")):
                    is_hdr = True
            else:
                in_video_stream = False
            continue

        if in_video_stream:
            m_dm = re.search(r"display\s*matrix:\s*rotation\s+of\s+(-?\d+(?:\.\d+)?)\s*degrees", line, re.IGNORECASE)
            if m_dm:
                rotation = float(m_dm.group(1))
            else:
                m_rot = re.search(r"\brotate\s*:\s*(-?\d+(?:\.\d+)?)\b", line, re.IGNORECASE)
                if m_rot:
                    rotation = float(m_rot.group(1))

    # FFmpeg auto-rotates decoded pixels according to displaymatrix/rotate by default,
    # so 90/-90/270/-270 degree vertical phone videos arrive with swapped width & height.
    rot_norm = int(round(abs(rotation))) % 360
    if width > 0 and height > 0 and rot_norm in (90, 270):
        width, height = height, width

    return {
        "width": width,
        "height": height,
        "fps": fps,
        "duration": duration,
        "rotation": rotation,
        "is_hdr": is_hdr,
    }


def probe_video_info(path: Path) -> dict:
    """Extract width, height, fps, duration, rotation, and HDR metadata via ffmpeg -i stderr."""
    ffmpeg = find_ffmpeg()
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    info = parse_ffmpeg_probe_stderr(proc.stderr)
    if info["width"] == 0 or info["height"] == 0:
        raise RuntimeError(f"无法读取视频尺寸: {path}\n{proc.stderr[:600]}")
    return info


def _build_hdr_tonemap_filters() -> List[Optional[str]]:
    """Return ordered HDR -> sRGB tone-mapping FFmpeg filter chains (with safe fallbacks)."""
    return [
        # High-quality Hable tone mapping (requires zscale/libzimg)
        (
            "zscale=t=linear:npl=100,format=gbrpf32le,"
            "zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
            "zscale=t=bt709:m=bt709:r=tv,format=rgba"
        ),
        # Lightweight colorspace fallback if zscale is unavailable
        "colorspace=all=bt709:iall=bt2020:fast=1",
        # Last-resort raw decode
        None,
    ]


def load_video_frames(
    path: Path,
    start: float = 0.0,
    duration: Optional[float] = None,
    fps: Optional[float] = None,
    max_width: Optional[int] = None,
    max_frames: int = 360,
    hdr_tonemap: bool = True,
) -> MediaClip:
    """Decode video frames via FFmpeg into RGBA PIL images (handles vertical rotation & HDR tone mapping)."""
    info = probe_video_info(path)
    src_w, src_h, src_fps = info["width"], info["height"], info["fps"]
    is_hdr = bool(info.get("is_hdr", False))
    target_fps = float(fps) if fps and fps > 0 else min(src_fps, 30.0)

    out_w, out_h = src_w, src_h
    base_vf_pre: List[str] = []
    base_vf_post: List[str] = []
    if fps and fps > 0:
        base_vf_pre.append(f"fps={target_fps:.6g}")
    elif src_fps > 30.0:
        base_vf_pre.append(f"fps={target_fps:.6g}")

    if max_width and src_w > max_width:
        out_w = int(max_width)
        out_h = max(2, int(round(src_h * (out_w / src_w))))
        base_vf_post.append(f"scale={out_w}:{out_h}:flags=lanczos")

    hdr_candidates: List[Optional[str]] = _build_hdr_tonemap_filters() if (is_hdr and hdr_tonemap) else [None]
    proc = None
    last_err: Optional[Exception] = None
    ffmpeg = find_ffmpeg()

    for hdr_filter in hdr_candidates:
        vf_parts = list(base_vf_pre)
        if hdr_filter:
            vf_parts.append(hdr_filter)
        vf_parts.extend(base_vf_post)

        cmd = [ffmpeg, "-v", "error"]
        if start > 0:
            cmd += ["-ss", f"{start:.3f}"]
        cmd += ["-i", str(path)]
        if duration and duration > 0:
            cmd += ["-t", f"{duration:.3f}"]
        if vf_parts:
            cmd += ["-vf", ",".join(vf_parts)]
        if max_frames > 0:
            cmd += ["-vframes", str(max_frames)]
        cmd += ["-f", "rawvideo", "-pix_fmt", "rgba", "-"]

        try:
            proc = subprocess.run(cmd, capture_output=True, check=True)
            if proc.stdout:
                break
        except subprocess.CalledProcessError as exc:
            last_err = exc
            if hdr_filter is None:
                raise
            continue

    if proc is None or not proc.stdout:
        if last_err is not None:
            raise last_err
        raise RuntimeError(f"视频未解码出有效帧: {path}")

    raw = proc.stdout
    frame_bytes = out_w * out_h * 4
    n_frames = len(raw) // frame_bytes
    if n_frames <= 0:
        raise RuntimeError(f"视频未解码出有效帧: {path}")

    arr = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape(n_frames, out_h, out_w, 4)
    frames = [Image.fromarray(arr[i], mode="RGBA") for i in range(n_frames)]
    frame_ms = 1000.0 / target_fps
    return MediaClip(
        frames=frames,
        durations_ms=[frame_ms] * n_frames,
        source_path=path,
        source_kind="video",
        original_size=(src_w, src_h),
    )


def _ensure_gif_readable_bytes(path: Path) -> bytes:
    """If a GIF has Steam's 0x21 patched tail byte, restore 0x3B in memory so PIL decodes cleanly."""
    data = bytearray(path.read_bytes())
    if len(data) > 6 and data[:6] in (b"GIF87a", b"GIF89a") and data[-1] == 0x21:
        data[-1] = 0x3B
    return bytes(data)


def _decode_animated_pil_image(
    im: Image.Image,
    path: Path,
    source_kind: str,
    start: float = 0.0,
    duration: Optional[float] = None,
    fps: Optional[float] = None,
    max_width: Optional[int] = None,
    max_frames: int = 360,
) -> MediaClip:
    """Decode any multi-frame Pillow image (GIF / animated WebP / APNG) into RGBA MediaClip."""
    orig_size = im.size
    frames: List[Image.Image] = []
    durations_ms: List[float] = []
    elapsed_ms = 0.0
    start_ms = max(0.0, start * 1000.0)
    end_ms = (start_ms + duration * 1000.0) if (duration and duration > 0) else float("inf")

    for frame in ImageSequence.Iterator(im):
        d_ms = float(frame.info.get("duration", 100) or 100)
        if d_ms < 20:
            d_ms = 20.0
        if elapsed_ms + d_ms > start_ms and elapsed_ms < end_ms:
            rgba = frame.convert("RGBA").copy()
            if max_width and rgba.width > max_width:
                ratio = max_width / rgba.width
                new_h = max(1, int(round(rgba.height * ratio)))
                rgba = rgba.resize((max_width, new_h), Image.Resampling.LANCZOS)
            frames.append(rgba)
            durations_ms.append(d_ms)
        elapsed_ms += d_ms
        if len(frames) >= max_frames and not fps:
            break

    if not frames:
        raise RuntimeError(f"动图在指定时间范围内没有帧: {path}")

    clip = MediaClip(
        frames=frames,
        durations_ms=durations_ms,
        source_path=path,
        source_kind=source_kind,
        original_size=orig_size,
    )
    if fps and fps > 0 and len(frames) > 1:
        clip = resample_clip_fps(clip, fps, max_frames=max_frames)
    return clip


def load_gif_frames(
    path: Path,
    start: float = 0.0,
    duration: Optional[float] = None,
    fps: Optional[float] = None,
    max_width: Optional[int] = None,
    max_frames: int = 360,
) -> MediaClip:
    """Decode an animated GIF into coalesced RGBA frames, honoring frame durations."""
    raw = _ensure_gif_readable_bytes(path)
    with Image.open(io.BytesIO(raw)) as im:
        return _decode_animated_pil_image(
            im,
            path=path,
            source_kind="gif",
            start=start,
            duration=duration,
            fps=fps,
            max_width=max_width,
            max_frames=max_frames,
        )


def load_media(
    source: str | Path,
    cache_dir: Optional[Path] = None,
    start: float = 0.0,
    duration: Optional[float] = None,
    fps: Optional[float] = None,
    max_width: Optional[int] = None,
    max_frames: int = 360,
    proxy: Optional[str] = None,
) -> MediaClip:
    """Unified loader for local/URL video, animated GIF/WebP/APNG, or static image."""
    path = resolve_input_source(str(source), cache_dir or Path.cwd() / ".cache", proxy=proxy)
    ext = path.suffix.lower()

    if ext in VIDEO_EXTS:
        return load_video_frames(path, start=start, duration=duration, fps=fps, max_width=max_width, max_frames=max_frames)

    if ext in GIF_EXTS:
        return load_gif_frames(path, start=start, duration=duration, fps=fps, max_width=max_width, max_frames=max_frames)

    # Static OR animated WebP / APNG / PNG readable by Pillow
    with Image.open(path) as im:
        n_frames = int(getattr(im, "n_frames", 1) or 1)
        is_anim = bool(getattr(im, "is_animated", False)) or n_frames > 1
        if is_anim:
            kind = "webp" if ext == ".webp" else ("apng" if ext in (".apng", ".png") else "gif")
            return _decode_animated_pil_image(
                im,
                path=path,
                source_kind=kind,
                start=start,
                duration=duration,
                fps=fps,
                max_width=max_width,
                max_frames=max_frames,
            )

        rgba = im.convert("RGBA")
        orig_size = rgba.size
        if max_width and rgba.width > max_width:
            ratio = max_width / rgba.width
            new_h = max(1, int(round(rgba.height * ratio)))
            rgba = rgba.resize((max_width, new_h), Image.Resampling.LANCZOS)
        return MediaClip(
            frames=[rgba.copy()],
            durations_ms=[100.0],
            source_path=path,
            source_kind="image",
            original_size=orig_size,
        )


def apply_loop_mode(
    clip: MediaClip,
    mode: str = "normal",
    crossfade_sec: float = 0.5,
) -> MediaClip:
    """Transform an animated clip for seamless looping (`normal`, `crossfade`, or `pingpong`)."""
    mode = (mode or "normal").strip().lower()
    n = len(clip.frames)
    if mode == "normal" or n <= 2:
        return clip

    if mode == "pingpong":
        rev_frames = [f.copy() for f in reversed(clip.frames[1:-1])]
        rev_durs = list(reversed(clip.durations_ms[1:-1]))
        return MediaClip(
            frames=list(clip.frames) + rev_frames,
            durations_ms=list(clip.durations_ms) + rev_durs,
            source_path=clip.source_path,
            source_kind=clip.source_kind,
            original_size=clip.original_size,
        )

    if mode == "crossfade":
        k = max(2, min(n // 3, int(round(max(0.1, crossfade_sec) * clip.fps))))
        if n - k < 2:
            k = max(1, n // 3)
        out_len = n - k
        out_frames: List[Image.Image] = []
        for i in range(out_len):
            if i < k:
                # Blend tail[i] -> head[i] so wrap from out[out_len-1] to out[0] is continuous
                w = (i + 1) / float(k + 1)
                blended = Image.blend(clip.frames[out_len + i].convert("RGBA"), clip.frames[i].convert("RGBA"), w)
                out_frames.append(blended)
            else:
                out_frames.append(clip.frames[i].copy())
        return MediaClip(
            frames=out_frames,
            durations_ms=list(clip.durations_ms[:out_len]),
            source_path=clip.source_path,
            source_kind=clip.source_kind,
            original_size=clip.original_size,
        )

    raise ValueError(f"不支持的循环模式: {mode}（可选 normal / crossfade / pingpong）")


def find_best_loop_segment(
    source: str | Path,
    target_duration: float = 4.0,
    min_duration: float = 2.0,
    max_duration: float = 6.0,
    scan_fps: float = 4.0,
    max_scan_seconds: float = 90.0,
    cache_dir: Optional[Path] = None,
    proxy: Optional[str] = None,
) -> dict:
    """Scan a video or animated image at low resolution to pick the cleanest seamless loop segment."""
    path = resolve_input_source(str(source), cache_dir or Path.cwd() / ".cache", proxy=proxy)
    ext = path.suffix.lower()

    if ext in VIDEO_EXTS:
        info = probe_video_info(path)
        total_dur = float(info.get("duration") or 0.0)
        if total_dur > 0 and total_dur <= max(min_duration, target_duration) + 0.25:
            return {
                "start": 0.0,
                "duration": round(total_dur, 2),
                "seam_diff": 0.0,
                "analyzed_frames": 0,
            }
        scan_dur = min(total_dur, max_scan_seconds) if total_dur > 0 else max_scan_seconds
        clip = load_video_frames(
            path,
            start=0.0,
            duration=scan_dur,
            fps=scan_fps,
            max_width=96,
            max_frames=int(scan_dur * scan_fps) + 4,
            hdr_tonemap=False,
        )
    else:
        clip = load_media(
            path,
            cache_dir=cache_dir,
            fps=scan_fps,
            max_width=96,
            max_frames=int(max_scan_seconds * scan_fps) + 4,
            proxy=proxy,
        )

    n = len(clip.frames)
    actual_fps = clip.fps if clip.fps > 0 else scan_fps
    if n < 6:
        return {
            "start": 0.0,
            "duration": round(clip.duration_sec, 2),
            "seam_diff": 0.0,
            "analyzed_frames": n,
        }

    thumbs = np.stack(
        [np.asarray(f.convert("RGB").resize((64, 36), Image.Resampling.BILINEAR), dtype=np.float32) for f in clip.frames],
        axis=0,
    )
    # Per-step motion energy to avoid selecting dead/frozen black title cards
    step_motion = np.mean(np.abs(thumbs[1:] - thumbs[:-1]), axis=(1, 2, 3))

    d_min = max(4, int(round(max(min_duration, target_duration * 0.75) * actual_fps)))
    d_max = min(n - 1, max(d_min, int(round(min(max_duration, target_duration * 1.25) * actual_fps))))
    if d_min >= n:
        return {
            "start": 0.0,
            "duration": round(clip.duration_sec, 2),
            "seam_diff": 0.0,
            "analyzed_frames": n,
        }

    best_score = float("inf")
    best_i = 0
    best_d = d_min
    best_seam = 0.0

    for d in range(d_min, d_max + 1):
        # Vectorized L1 seam distance across all start positions for window length d
        diffs = np.mean(np.abs(thumbs[: n - d] - thumbs[d:]), axis=(1, 2, 3))
        # Prefix sum of step_motion for average internal motion of each [i, i+d]
        csum = np.concatenate(([0.0], np.cumsum(step_motion)))
        seg_motion = (csum[d:] - csum[: n - d]) / max(1, d)
        # Penalize nearly frozen segments (< 1.2 avg pixel delta)
        static_penalty = np.where(seg_motion < 1.2, (1.2 - seg_motion) * 18.0, 0.0)
        # Mild preference for staying close to target_duration
        dur_penalty = abs((d / actual_fps) - target_duration) * 0.6
        scores = diffs + static_penalty + dur_penalty
        idx = int(np.argmin(scores))
        if float(scores[idx]) < best_score:
            best_score = float(scores[idx])
            best_i = idx
            best_d = d
            best_seam = float(diffs[idx])

    return {
        "start": round(best_i / actual_fps, 2),
        "duration": round(best_d / actual_fps, 2),
        "seam_diff": round(best_seam, 2),
        "analyzed_frames": n,
    }


def resample_clip_fps(clip: MediaClip, target_fps: float, max_frames: int = 360) -> MediaClip:
    """Resample an animated clip to a target constant FPS while preserving total duration."""
    if len(clip.frames) <= 1:
        return clip
    total_ms = sum(clip.durations_ms)
    if total_ms <= 0:
        return clip
    n_out = max(1, min(max_frames, int(round(total_ms / 1000.0 * target_fps))))
    step_ms = total_ms / n_out

    cum = []
    acc = 0.0
    for d in clip.durations_ms:
        acc += d
        cum.append(acc)

    out_frames: List[Image.Image] = []
    idx = 0
    for k in range(n_out):
        t_ms = (k + 0.5) * step_ms
        while idx < len(cum) - 1 and cum[idx] < t_ms:
            idx += 1
        out_frames.append(clip.frames[idx].copy())

    return MediaClip(
        frames=out_frames,
        durations_ms=[step_ms] * n_out,
        source_path=clip.source_path,
        source_kind=clip.source_kind,
        original_size=clip.original_size,
    )


def resample_clip_to_count(clip: MediaClip, target_count: int) -> List[Image.Image]:
    """Resample a clip's frames smoothly to match exact `target_count` frames (for background loop sync)."""
    n_src = len(clip.frames)
    if n_src == 0:
        raise ValueError("Empty clip")
    if n_src == 1:
        return [clip.frames[0] for _ in range(target_count)]
    if n_src == target_count:
        return list(clip.frames)
    return [clip.frames[(k * n_src) // target_count] for k in range(target_count)]


def _phase_correlation_shift(
    f_ref: np.ndarray, f_cur: np.ndarray, h: int, w: int
) -> Tuple[float, float, float]:
    """Estimate sub-pixel translational shift `(dx, dy)` of `cur` relative to `ref` via 2D FFT phase correlation.

    Returns `(dx, dy, peak_confidence)`. Positive `dx` means `cur` shifted right relative to `ref`.
    """
    cross = f_cur * np.conj(f_ref)
    mag = np.abs(cross)
    r = cross / np.maximum(mag, 1e-8)
    corr = np.fft.irfft2(r, s=(h, w))

    flat_idx = int(np.argmax(corr))
    py, px = divmod(flat_idx, w)
    peak = float(corr[py, px])

    # 3-point parabolic sub-pixel refinement on cyclic FFT grid
    c_l = float(corr[py, (px - 1) % w])
    c_r = float(corr[py, (px + 1) % w])
    denom_x = c_l - 2.0 * peak + c_r
    sub_x = 0.5 * (c_l - c_r) / denom_x if abs(denom_x) > 1e-8 else 0.0
    sub_x = max(-0.5, min(0.5, sub_x))

    c_u = float(corr[(py - 1) % h, px])
    c_d = float(corr[(py + 1) % h, px])
    denom_y = c_u - 2.0 * peak + c_d
    sub_y = 0.5 * (c_u - c_d) / denom_y if abs(denom_y) > 1e-8 else 0.0
    sub_y = max(-0.5, min(0.5, sub_y))

    sx = (px if px <= w // 2 else px - w) + sub_x
    sy = (py if py <= h // 2 else py - h) + sub_y
    return float(sx), float(sy), peak


def stabilize_video_clip(
    clip: MediaClip,
    strength: float = 0.85,
    max_shift_ratio: float = 0.06,
) -> Tuple[MediaClip, Dict[str, float]]:
    """Lock subtle camera shake / micro-drift in animated clips via 2D FFT phase correlation.

    Stabilizing shaky game recordings or hand-held anime camera pans keeps background pixels
    static across frames, slashing GIF `+transdiff` size by 30-50% while improving loop quality.
    Uses a single sub-pixel BICUBIC affine warp + symmetric zoom-in crop so zero black borders appear.
    """
    n = len(clip.frames)
    s = max(0.0, min(1.0, float(strength)))
    if n < 3 or s <= 1e-4:
        return clip, {"applied": 0.0, "max_shift_px": 0.0, "crop_px": 0.0}

    w, h = clip.frames[0].size
    if w < 32 or h < 32:
        return clip, {"applied": 0.0, "max_shift_px": 0.0, "crop_px": 0.0}

    # Downsample to <= 192px analysis grid for ~1.5 ms/frame phase correlation
    scale = min(1.0, 192.0 / float(max(w, h)))
    sw = max(24, int(round(w * scale)) & ~1)
    sh = max(24, int(round(h * scale)) & ~1)
    scale_x = w / float(sw)
    scale_y = h / float(sh)

    win = np.outer(np.hanning(sh), np.hanning(sw)).astype(np.float32)

    def _to_fft(im: Image.Image) -> np.ndarray:
        g = np.asarray(im.convert("L").resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32)
        g = (g - float(g.mean())) * win
        return np.fft.rfft2(g)

    max_dx = max(2.0, w * max_shift_ratio)
    max_dy = max(2.0, h * max_shift_ratio)

    # Lock against frame 0 when consistent; smoothly damp out-of-range scene cuts
    f_ref = _to_fft(clip.frames[0])
    raw_dx = np.zeros(n, dtype=np.float64)
    raw_dy = np.zeros(n, dtype=np.float64)

    for i in range(1, n):
        f_cur = _to_fft(clip.frames[i])
        sx, sy, peak = _phase_correlation_shift(f_ref, f_cur, sh, sw)
        dx = sx * scale_x
        dy = sy * scale_y
        # Ignore low-confidence matches or hard scene cuts exceeding max_shift_ratio
        if peak < 0.045 or abs(dx) > max_dx * 1.4 or abs(dy) > max_dy * 1.4:
            dx = raw_dx[i - 1]
            dy = raw_dy[i - 1]
        raw_dx[i] = max(-max_dx, min(max_dx, dx))
        raw_dy[i] = max(-max_dy, min(max_dy, dy))

    # Center offsets around trajectory median to minimize crop-in zoom loss
    corr_dx = (raw_dx - float(np.median(raw_dx))) * s
    corr_dy = (raw_dy - float(np.median(raw_dy))) * s
    corr_dx = np.clip(corr_dx, -max_dx, max_dx)
    corr_dy = np.clip(corr_dy, -max_dy, max_dy)

    peak_shift = float(max(np.max(np.abs(corr_dx)), np.max(np.abs(corr_dy))))
    if peak_shift < 0.35:
        return clip, {"applied": 0.0, "max_shift_px": round(peak_shift, 2), "crop_px": 0.0}

    # Symmetric uniform zoom-in crop so edges stay 100% free of black borders while keeping aspect ratio
    crop_ratio = max(
        float(np.max(np.abs(corr_dx))) / float(w),
        float(np.max(np.abs(corr_dy))) / float(h),
    )
    crop_ratio = min(max_shift_ratio, crop_ratio + 1.0 / float(min(w, h)))
    inv_zoom = 1.0 - 2.0 * crop_ratio
    if inv_zoom <= 0.7:
        return clip, {"applied": 0.0, "max_shift_px": round(peak_shift, 2), "crop_px": 0.0}

    margin_x = w * crop_ratio
    margin_y = h * crop_ratio
    out_frames: List[Image.Image] = []
    for im, dx, dy in zip(clip.frames, corr_dx, corr_dy):
        # Single-pass sub-pixel BICUBIC affine warp: crop-in + cancel (+dx, +dy) camera drift
        affine = (
            inv_zoom,
            0.0,
            margin_x + float(dx),
            0.0,
            inv_zoom,
            margin_y + float(dy),
        )
        warped = im.convert("RGBA").transform(
            (w, h), Image.Transform.AFFINE, affine, resample=Image.Resampling.BICUBIC
        )
        out_frames.append(warped)

    new_clip = MediaClip(
        frames=out_frames,
        durations_ms=list(clip.durations_ms),
        source_path=clip.source_path,
        source_kind=clip.source_kind,
        original_size=clip.original_size,
    )
    return new_clip, {
        "applied": 1.0,
        "max_shift_px": round(peak_shift, 2),
        "crop_px": round(max(margin_x, margin_y), 1),
    }


def interpolate_clip_fps(
    clip: MediaClip,
    target_fps: float = 24.0,
    max_frames: int = 240,
) -> Tuple[MediaClip, dict]:
    """Lightweight motion-compensated 2x frame interpolation for low-FPS GIF/WebP/video clips.

    Doubles frame rate (up to `target_fps`, capped at `max_frames`) using bidirectional
    phase-correlation shift warping + smooth alpha blending, preserving exact total duration
    and seamless looping without heavy external ML dependencies.
    """
    n = len(clip.frames)
    src_fps = clip.fps
    if n < 2 or src_fps >= target_fps - 0.5:
        return clip, {"applied": False, "src_fps": round(src_fps, 2), "out_fps": round(src_fps, 2)}

    # Choose clean integer subdivision factor (2x for typical 8-15fps clips, 3x only for very choppy <7fps clips)
    factor = 2
    if src_fps <= 7.5 and n * 3 <= max_frames:
        factor = 3
    if n * factor > max_frames:
        return clip, {"applied": False, "src_fps": round(src_fps, 2), "out_fps": round(src_fps, 2)}

    w, h = clip.frames[0].size
    sw, sh = min(w, 128), min(h, 128)
    win = np.outer(np.hanning(sh), np.hanning(sw)).astype(np.float32)
    scale_x = float(w) / float(sw)
    scale_y = float(h) / float(sh)
    max_shift = max(4.0, min(w, h) * 0.08)

    def _fft(im: Image.Image) -> np.ndarray:
        g = np.asarray(im.convert("L").resize((sw, sh), Image.Resampling.BILINEAR), dtype=np.float32)
        return np.fft.rfft2((g - float(g.mean())) * win)

    out_frames: List[Image.Image] = []
    out_durs: List[float] = []
    ffts = [_fft(f) for f in clip.frames]

    for i in range(n):
        f0 = clip.frames[i].convert("RGBA")
        j = (i + 1) % n
        f1 = clip.frames[j].convert("RGBA")
        dur_sub = clip.durations_ms[i] / float(factor)

        out_frames.append(f0)
        out_durs.append(dur_sub)

        # Estimate gentle translation between f0 -> f1; fall back to pure dissolve on hard cuts
        sx, sy, peak = _phase_correlation_shift(ffts[i], ffts[j], sh, sw)
        dx = sx * scale_x
        dy = sy * scale_y
        use_warp = (peak >= 0.06 and abs(dx) <= max_shift and abs(dy) <= max_shift and (abs(dx) > 0.4 or abs(dy) > 0.4))

        for k in range(1, factor):
            t = k / float(factor)
            if use_warp:
                w0 = f0.transform((w, h), Image.Transform.AFFINE, (1, 0, -dx * t, 0, 1, -dy * t), resample=Image.Resampling.BILINEAR)
                w1 = f1.transform((w, h), Image.Transform.AFFINE, (1, 0, dx * (1.0 - t), 0, 1, dy * (1.0 - t)), resample=Image.Resampling.BILINEAR)
                mid = Image.blend(w0, w1, t)
            else:
                mid = Image.blend(f0, f1, t)
            out_frames.append(mid)
            out_durs.append(dur_sub)

    new_clip = MediaClip(
        frames=out_frames,
        durations_ms=out_durs,
        source_path=clip.source_path,
        source_kind=clip.source_kind,
        original_size=clip.original_size,
    )
    return new_clip, {
        "applied": True,
        "factor": factor,
        "src_fps": round(src_fps, 2),
        "out_fps": round(new_clip.fps, 2),
        "frames": len(out_frames),
    }
