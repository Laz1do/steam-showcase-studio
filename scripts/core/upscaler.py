"""2x Anime Super-Resolution (instant offline edge-guided mode + optional 2.4 MB Real-ESRGAN AnimeVideo-v3 ONNX).

Model lookup order (for `mode="ai"`):
  1. `<app_dir>/models/realesr-animevideov3.onnx`
  2. `~/.steam-showcase/models/realesr-animevideov3.onnx`

Download policy:
  - Never silently downloads the model without explicit user opt-in (`--download-ai-model` or interactive confirmation).
  - Supports automatic 2-source mirror fallback (hf-mirror -> HuggingFace) + MD5/SHA256 verification.
"""

from __future__ import annotations

import hashlib
import math
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

from .ai_cutout import is_onnxruntime_available
from .media import requests_proxies

SR_EXPECTED_MD5 = "5d19bb2c6b1cc21010116f387b1bb1c1"
SR_EXPECTED_SHA256 = "00ece3ac21c43ee31459216b5174b2cea0c5325044c5142aeb840f4890e175ff"
SR_MIN_MODEL_BYTES = 2_000_000

SR_MODEL_MIRRORS: List[Tuple[str, str]] = [
    (
        "hf-mirror",
        "https://hf-mirror.com/tidus2102/Real-ESRGAN/resolve/main/RealESR-AnimeVideo-v3_x4.onnx",
    ),
    (
        "huggingface",
        "https://huggingface.co/tidus2102/Real-ESRGAN/resolve/main/RealESR-AnimeVideo-v3_x4.onnx",
    ),
]

SHARED_SR_MODEL_PATH = Path.home() / ".steam-showcase" / "models" / "realesr-animevideov3.onnx"
_APP_ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[2]
)
LOCAL_SR_MODEL_PATH = _APP_ROOT / "models" / "realesr-animevideov3.onnx"

UPSCALE_MODES = ("none", "fast", "ai")
_SR_SESSION_CACHE: Dict[str, object] = {}


def find_existing_sr_model(model_path: Optional[Path] = None) -> Optional[Path]:
    """Return existing valid local Real-ESRGAN AnimeVideo-v3 ONNX path, or None."""
    if model_path is not None:
        p = Path(model_path)
        return p if (p.exists() and p.stat().st_size > SR_MIN_MODEL_BYTES) else None
    for cand in (LOCAL_SR_MODEL_PATH, SHARED_SR_MODEL_PATH):
        if cand.exists() and cand.stat().st_size > SR_MIN_MODEL_BYTES:
            return cand
    return None


def is_sr_model_available(model_path: Optional[Path] = None) -> bool:
    return find_existing_sr_model(model_path) is not None


def _ordered_sr_mirrors(mirror: str = "auto") -> List[Tuple[str, str]]:
    m = (mirror or "auto").strip().lower()
    if m in ("auto", "hf-mirror"):
        return list(SR_MODEL_MIRRORS)
    exact = [item for item in SR_MODEL_MIRRORS if item[0] == m]
    rest = [item for item in SR_MODEL_MIRRORS if item[0] != m]
    return exact + rest


def _download_sr_model(dst: Path, mirror: str = "auto", proxy: Optional[str] = None) -> Path:
    import requests  # type: ignore

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".onnx.part")
    errors: List[str] = []
    proxies = requests_proxies(proxy)

    for name, url in _ordered_sr_mirrors(mirror):
        print(f"[AI超分] 尝试从 [{name}] 下载 realesr-animevideov3.onnx (~2.4 MB)...", flush=True)
        try:
            with requests.get(
                url,
                headers={"User-Agent": "steam-showcase-studio"},
                stream=True,
                allow_redirects=True,
                proxies=proxies,
                timeout=(15, 90),
            ) as resp:
                resp.raise_for_status()
                md5 = hashlib.md5()
                sha256 = hashlib.sha256()
                with open(tmp, "wb") as out:
                    for chunk in resp.iter_content(chunk_size=262144):
                        if not chunk:
                            continue
                        out.write(chunk)
                        md5.update(chunk)
                        sha256.update(chunk)

            if md5.hexdigest().lower() != SR_EXPECTED_MD5 or sha256.hexdigest().lower() != SR_EXPECTED_SHA256:
                tmp.unlink(missing_ok=True)
                raise RuntimeError("模型校验失败（MD5/SHA256 不匹配）")

            tmp.replace(dst)
            print(f"[AI超分] 模型下载并校验成功 ({name}) -> {dst}", flush=True)
            return dst
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            msg = f"{name}: {exc}"
            print(f"  [镜像失败] {msg}", flush=True)
            errors.append(msg)

    raise RuntimeError(
        "所有下载源均失败，无法自动获取 realesr-animevideov3.onnx。\n"
        "失败详情: " + " | ".join(errors) + "\n"
        f"可改用零下载的 `--upscale fast`，或手动放置模型至 {dst}。"
    )


def ensure_sr_model(
    model_path: Optional[Path] = None,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
    proxy: Optional[str] = None,
) -> Path:
    """Ensure `realesr-animevideov3.onnx` exists locally, asking user permission before downloading if missing."""
    existing = find_existing_sr_model(model_path)
    if existing is not None:
        return existing

    dst = Path(model_path) if model_path is not None else SHARED_SR_MODEL_PATH
    if allow_download is False:
        raise RuntimeError(
            f"[SR_MODEL_NOT_DOWNLOADED] 本地未找到 AI 动漫超分模型 ({dst}) 且已禁止自动下载。\n"
            "可追加 `--download-ai-model` 允许下载（仅 ~2.4 MB），或改用离线 `--upscale fast`。"
        )
    if allow_download is None:
        if sys.stdin is not None and sys.stdin.isatty():
            print(f"\n未检测到本地 AI 动漫超分模型 realesr-animevideov3.onnx（仅约 2.4 MB，保存路径: {dst}）。")
            choice = input("是否现在下载？[y/N]: ").strip().lower()
            if choice not in ("y", "yes", "1"):
                raise RuntimeError("用户选择不下载超分模型，可改用 `--upscale fast`。")
        else:
            raise RuntimeError(
                f"[NEED_USER_CONFIRM] 未检测到本地 AI 动漫超分模型 realesr-animevideov3.onnx（约 2.4 MB，路径: {dst}）。\n"
                "请追加 `--download-ai-model` 同意下载，或改用零下载 `--upscale fast`。"
            )
    return _download_sr_model(dst, mirror=mirror, proxy=proxy)


def _get_sr_session(model_path: Path):
    key = str(model_path.resolve())
    if key in _SR_SESSION_CACHE:
        return _SR_SESSION_CACHE[key]
    try:
        import onnxruntime as ort  # type: ignore
    except ImportError as exc:
        raise RuntimeError("未安装 onnxruntime，无法运行 AI 动漫超分（可改用 `--upscale fast`）。") from exc
    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    sess = ort.InferenceSession(key, sess_options=opts, providers=["CPUExecutionProvider"])
    _SR_SESSION_CACHE[key] = sess
    return sess


def upscale_image_fast(im: Image.Image, scale: float = 2.0, max_width: int = 1600) -> Image.Image:
    """Zero-download crisp anime 2x upscaler: Lanczos + edge-guided halo-free line-art sharpening."""
    rgba = im.convert("RGBA")
    w, h = rgba.size
    eff_scale = min(float(scale), max_width / max(1.0, float(w)))
    if eff_scale <= 1.05:
        return rgba
    nw = max(2, int(round(w * eff_scale)))
    nh = max(2, int(round(h * eff_scale)))
    up = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
    rgb = up.convert("RGB")
    alpha = up.getchannel("A")

    # Edge-weighted unsharp mask: sharpens ink lines crisply while keeping flat cel areas smooth
    blur = rgb.filter(ImageFilter.GaussianBlur(radius=1.15))
    arr = np.asarray(rgb, dtype=np.float32)
    b_arr = np.asarray(blur, dtype=np.float32)
    detail = arr - b_arr
    # Suppress micro-noise (< 3.5) and clamp strong overshoots so anime line art has zero white halos
    mag = np.max(np.abs(detail), axis=-1, keepdims=True)
    gate = np.clip((mag - 3.5) / 14.0, 0.0, 1.0)
    sharpened = np.clip(arr + detail * (0.68 * gate), 0.0, 255.0).astype(np.uint8)
    out = Image.fromarray(sharpened, mode="RGB").convert("RGBA")
    out.putalpha(alpha)
    return out


def _infer_sr_tiled(sess, rgb_arr: np.ndarray, tile_size: int = 192, tile_pad: int = 16) -> np.ndarray:
    """Run 4x Real-ESRGAN AnimeVideo-v3 ONNX over an HxWx3 uint8 array with overlap tiling."""
    h, w, _ = rgb_arr.shape
    scale = 4
    inp_name = sess.get_inputs()[0].name
    out_name = sess.get_outputs()[0].name

    if h <= tile_size and w <= tile_size:
        x = (rgb_arr.astype(np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
        y = sess.run([out_name], {inp_name: x})[0][0]
        return np.clip(np.round(y.transpose(1, 2, 0) * 255.0), 0, 255).astype(np.uint8)

    out = np.zeros((h * scale, w * scale, 3), dtype=np.uint8)
    tiles_x = math.ceil(w / tile_size)
    tiles_y = math.ceil(h / tile_size)

    for ty in range(tiles_y):
        for tx in range(tiles_x):
            ofs_x = tx * tile_size
            ofs_y = ty * tile_size
            in_x0 = max(ofs_x - tile_pad, 0)
            in_x1 = min(ofs_x + tile_size + tile_pad, w)
            in_y0 = max(ofs_y - tile_pad, 0)
            in_y1 = min(ofs_y + tile_size + tile_pad, h)

            tile = rgb_arr[in_y0:in_y1, in_x0:in_x1, :]
            x = (tile.astype(np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
            y = sess.run([out_name], {inp_name: x})[0][0]
            y_u8 = np.clip(np.round(y.transpose(1, 2, 0) * 255.0), 0, 255).astype(np.uint8)

            # Crop valid inner region from padded 4x tile
            crop_x0 = (ofs_x - in_x0) * scale
            crop_y0 = (ofs_y - in_y0) * scale
            valid_w = min(tile_size, w - ofs_x) * scale
            valid_h = min(tile_size, h - ofs_y) * scale
            out[ofs_y * scale : ofs_y * scale + valid_h, ofs_x * scale : ofs_x * scale + valid_w, :] = (
                y_u8[crop_y0 : crop_y0 + valid_h, crop_x0 : crop_x0 + valid_w, :]
            )
    return out


def upscale_image_ai(
    im: Image.Image,
    scale: float = 2.0,
    max_width: int = 1600,
    model_path: Optional[Path] = None,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
    proxy: Optional[str] = None,
) -> Image.Image:
    """Neural 2x anime super-resolution powered by 2.4 MB RealESR-AnimeVideo-v3 ONNX."""
    rgba = im.convert("RGBA")
    w, h = rgba.size
    eff_scale = min(float(scale), max_width / max(1.0, float(w)))
    if eff_scale <= 1.05:
        return rgba

    if not is_onnxruntime_available():
        raise RuntimeError(
            "[AI_RUNTIME_UNAVAILABLE] 当前版本不含 AI 模型推理引擎（Lite 轻量版或未安装 onnxruntime），无法运行 AI 动漫超分。"
            "可改用零下载的离线 `--upscale fast`（2× 快速锐化），或下载完整版 SteamShowcaseStudio-win64.exe。"
        )
    resolved = ensure_sr_model(model_path=model_path, allow_download=allow_download, mirror=mirror, proxy=proxy)
    sess = _get_sr_session(resolved)

    # Cap neural pre-input width at 720px so CPU inference stays fast & crisp
    src_rgb = rgba.convert("RGB")
    if w > 720:
        r = 720.0 / w
        src_rgb = src_rgb.resize((720, max(2, int(round(h * r)))), Image.Resampling.LANCZOS)

    sr4x_arr = _infer_sr_tiled(sess, np.asarray(src_rgb, dtype=np.uint8))
    nw = max(2, int(round(w * eff_scale)))
    nh = max(2, int(round(h * eff_scale)))
    out_rgb = Image.fromarray(sr4x_arr, mode="RGB").resize((nw, nh), Image.Resampling.LANCZOS)
    out = out_rgb.convert("RGBA")
    out.putalpha(rgba.getchannel("A").resize((nw, nh), Image.Resampling.LANCZOS))
    return out


def upscale_frames(
    frames: List[Image.Image],
    mode: str = "none",
    scale: float = 2.0,
    max_width: int = 1600,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
    proxy: Optional[str] = None,
) -> List[Image.Image]:
    """Upscale a sequence of PIL RGBA frames (`none` | `fast` | `ai`), deduplicating identical object frames."""
    m = (mode or "none").strip().lower()
    if m == "none" or not frames:
        return frames
    if m not in ("fast", "ai"):
        raise ValueError(f"不支持的超分模式: {mode}（可选: none, fast, ai）")

    w0, h0 = frames[0].size
    if w0 >= max_width:
        return frames

    if m == "ai":
        if not is_onnxruntime_available():
            raise RuntimeError(
                "[AI_RUNTIME_UNAVAILABLE] 当前版本不含 AI 模型推理引擎（Lite 轻量版或未安装 onnxruntime），无法运行 AI 动漫超分。"
                "可改用零下载的离线 `--upscale fast`（2× 快速锐化），或下载完整版 SteamShowcaseStudio-win64.exe。"
            )
        ensure_sr_model(allow_download=allow_download, mirror=mirror, proxy=proxy)

    cache: Dict[int, Image.Image] = {}
    out: List[Image.Image] = []
    n = len(frames)
    for idx, f in enumerate(frames):
        fid = id(f)
        if fid in cache:
            out.append(cache[fid])
            continue
        if m == "ai":
            if n > 1 and (idx == 0 or (idx + 1) % max(1, n // 4) == 0 or idx + 1 == n):
                print(f"[AI超分] 进度 {idx + 1}/{n}", flush=True)
            up = upscale_image_ai(f, scale=scale, max_width=max_width, allow_download=allow_download, mirror=mirror, proxy=proxy)
        else:
            up = upscale_image_fast(f, scale=scale, max_width=max_width)
        cache[fid] = up
        out.append(up)
    return out
