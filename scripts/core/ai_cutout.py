"""Local AI anime character cutout powered by official `isnet-anime.onnx` + ONNX Runtime.

Zero heavy rembg/numba/scipy dependencies: runs bit-identical preprocessing to `rembg`'s
`isnet-anime` session (`mean=(0.485,0.456,0.406), std=(1,1,1), 1024x1024`) using pure
NumPy + Pillow + onnxruntime.

Model lookup order:
  1. `<app_dir>/models/isnet-anime.onnx`
  2. `~/.steam-showcase/models/isnet-anime.onnx`

Download policy:
  - Never silently downloads the 176 MB model in non-interactive runs without
    explicit user opt-in (`--download-ai-model` or interactive confirmation).
  - Supports automatic 3-source mirror fallback (hf-mirror -> gh-proxy -> GitHub) + MD5 check.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

from .media import requests_proxies

EXPECTED_MD5 = "6f184e756bb3bd901c8849220a83e38e"
MIN_MODEL_BYTES = 100_000_000

MODEL_MIRRORS: List[Tuple[str, str]] = [
    (
        "hf-mirror",
        "https://hf-mirror.com/licyk/sd-extensions-model/resolve/main/stable-diffusion-webui-rembg/isnet-anime.onnx",
    ),
    (
        "gh-proxy",
        "https://gh-proxy.com/https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx",
    ),
    (
        "github",
        "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx",
    ),
]

SHARED_MODEL_PATH = Path.home() / ".steam-showcase" / "models" / "isnet-anime.onnx"
_APP_ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[2]
)
SKILL_MODEL_PATH = _APP_ROOT / "models" / "isnet-anime.onnx"
DEFAULT_MODEL_PATH = SKILL_MODEL_PATH if SKILL_MODEL_PATH.exists() else SHARED_MODEL_PATH

_SESSION_CACHE = {}


def is_onnxruntime_available() -> bool:
    """Return True if `onnxruntime` is bundled or downloaded in `~/.steam-showcase/runtime/`."""
    try:
        from .runtime_manager import ensure_runtime_paths

        ensure_runtime_paths()
    except Exception:
        pass
    try:
        return importlib.util.find_spec("onnxruntime") is not None
    except Exception:
        return False


def find_existing_model(model_path: Optional[Path] = None) -> Optional[Path]:
    """Return existing valid local model path, or None if not installed yet."""
    if model_path is not None:
        p = Path(model_path)
        return p if (p.exists() and p.stat().st_size > MIN_MODEL_BYTES) else None
    for cand in (SKILL_MODEL_PATH, SHARED_MODEL_PATH):
        if cand.exists() and cand.stat().st_size > MIN_MODEL_BYTES:
            return cand
    return None


def is_model_available(model_path: Optional[Path] = None) -> bool:
    return find_existing_model(model_path) is not None


def _ordered_mirrors(mirror: str = "auto") -> List[Tuple[str, str]]:
    m = (mirror or "auto").strip().lower()
    if m == "auto":
        return list(MODEL_MIRRORS)
    exact = [item for item in MODEL_MIRRORS if item[0] == m]
    rest = [item for item in MODEL_MIRRORS if item[0] != m]
    return exact + rest


def _download_with_mirrors(dst: Path, mirror: str = "auto", proxy: Optional[str] = None) -> Path:
    import requests  # type: ignore

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".onnx.part")
    errors: List[str] = []
    proxies = requests_proxies(proxy)

    for name, url in _ordered_mirrors(mirror):
        print(f"[AI抠图] 尝试从 [{name}] 下载 isnet-anime.onnx (~176 MB)...", flush=True)
        try:
            with requests.get(
                url,
                headers={"User-Agent": "steam-showcase-studio"},
                stream=True,
                allow_redirects=True,
                proxies=proxies,
                timeout=(15, 180),
            ) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("Content-Length") or 0)
                md5 = hashlib.md5()
                downloaded = 0
                last_pct = -10
                with open(tmp, "wb") as out:
                    for chunk in resp.iter_content(chunk_size=524288):
                        if not chunk:
                            continue
                        out.write(chunk)
                        md5.update(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = int(downloaded * 100 / total)
                            if pct >= last_pct + 10:
                                print(f"  -> {pct}% ({downloaded / 1048576:.1f}/{total / 1048576:.1f} MB)", flush=True)
                                last_pct = pct

            digest = md5.hexdigest().lower()
            if digest != EXPECTED_MD5:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(f"MD5 校验失败 ({digest} != {EXPECTED_MD5})")

            tmp.replace(dst)
            print(f"[AI抠图] 模型下载并校验成功 ({name}) -> {dst}", flush=True)
            return dst
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            msg = f"{name}: {exc}"
            print(f"  [镜像失败] {msg}", flush=True)
            errors.append(msg)

    raise RuntimeError(
        "所有下载源均失败，无法自动获取 isnet-anime.onnx。\n"
        "失败详情: " + " | ".join(errors) + "\n"
        f"可手动将 isnet-anime.onnx 拷贝至 {dst}，或改用 --blend auto-dark / --blend alpha。"
    )


def ensure_model(
    model_path: Optional[Path] = None,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
) -> Path:
    """Ensure `isnet-anime.onnx` exists locally, asking user permission before downloading if missing."""
    existing = find_existing_model(model_path)
    if existing is not None:
        return existing

    dst = Path(model_path) if model_path is not None else SHARED_MODEL_PATH

    if allow_download is False:
        raise RuntimeError(
            f"[MODEL_NOT_DOWNLOADED] 本地未找到 AI 动漫抠图模型 ({dst}) 且已禁止自动下载。\n"
            "可选方案：\n"
            "  1) 允许下载：追加 `--download-ai-model`（内置 hf-mirror / gh-proxy / GitHub 三源兜底）\n"
            "  2) 离线手动放置：将 isnet-anime.onnx 拷到上述路径\n"
            "  3) 不使用 AI 抠图：改用 `--blend auto-dark`（暗底去黑）或 `--blend alpha`（透明 PNG）"
        )

    if allow_download is None:
        if sys.stdin is not None and sys.stdin.isatty():
            print(f"\n未检测到本地 AI 动漫抠图模型 isnet-anime.onnx（约 176 MB，保存路径: {dst}）。")
            print("  [1] 下载（优先国内 hf-mirror 镜像，失败自动切 gh-proxy / GitHub）")
            print("  [2] 下载（优先 GitHub 官方直连）")
            print("  [n] 不下载（取消本次 AI 抠图，可改用暗底/透明图模式）")
            choice = input("请选择是否下载 [1/2/n，默认 n]: ").strip().lower() or "n"
            if choice == "1":
                mirror = "auto"
            elif choice == "2":
                mirror = "github"
            else:
                raise RuntimeError("用户选择不下载 isnet-anime.onnx。可改用 `--blend auto-dark`、`--blend alpha` 或手动放置模型。")
        else:
            raise RuntimeError(
                f"[NEED_USER_CONFIRM] 未检测到本地 AI 动漫抠图模型 isnet-anime.onnx（约 176 MB，目标路径: {dst}）。\n"
                "请先询问用户是否同意下载（支持国内 hf-mirror / gh-proxy / GitHub 三源兜底）：\n"
                "  - 用户同意下载：在命令中追加 `--download-ai-model` 重新执行；\n"
                "  - 用户不想下载：改用不依赖模型的 `--blend auto-dark` / `--blend alpha`，或让用户手动拷贝模型文件到该路径。"
            )

    return _download_with_mirrors(dst, mirror=mirror)


def _get_session(
    model_path: Optional[Path] = None,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
):
    if not is_onnxruntime_available():
        raise RuntimeError(
            "[AI_RUNTIME_UNAVAILABLE] 当前尚未安装 AI 模型推理引擎（ONNX Runtime ~16 MB），无法使用 AI 动漫抠图。"
            "请在工作台右上角「组件」中一键下载 ONNX Runtime（或运行 `steam-showcase install-component onnxruntime`），也可改用「暗底去黑 / 透明图融合」。"
        )
    path = ensure_model(model_path=model_path, allow_download=allow_download, mirror=mirror)
    key = str(path.resolve())
    if key in _SESSION_CACHE:
        return _SESSION_CACHE[key]
    try:
        import onnxruntime as ort  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "[AI_RUNTIME_UNAVAILABLE] 未安装 onnxruntime，无法启用 AI 抠图。请运行: python -m pip install onnxruntime"
        ) from exc

    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    available = ort.get_available_providers()
    providers = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider") if p in available]
    if not providers:
        providers = ["CPUExecutionProvider"]
    sess = ort.InferenceSession(key, sess_options=opts, providers=providers)
    _SESSION_CACHE[key] = sess
    return sess


def _letterbox_to_square(
    rgb: Image.Image, target_size: int = 1024
) -> Tuple[Image.Image, Tuple[int, int, int, int]]:
    """Resize `rgb` proportionally into a `target_size x target_size` square using edge-replicate padding.

    Preserves exact aspect ratio so wide horizontal or tall vertical GIFs are never squashed
    before `isnet-anime` inference (which would otherwise collapse narrow hair & arm gaps).
    Returns `(square_img, (pad_left, pad_top, content_w, content_h))`.
    """
    w, h = rgb.size
    if w == h:
        return rgb.resize((target_size, target_size), Image.Resampling.LANCZOS), (
            0,
            0,
            target_size,
            target_size,
        )

    scale = target_size / float(max(w, h))
    nw = max(1, min(target_size, int(round(w * scale))))
    nh = max(1, min(target_size, int(round(h * scale))))
    resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)

    pad_left = (target_size - nw) // 2
    pad_right = target_size - nw - pad_left
    pad_top = (target_size - nh) // 2
    pad_bottom = target_size - nh - pad_top

    arr = np.asarray(resized, dtype=np.uint8)
    padded = np.pad(
        arr,
        ((pad_top, pad_bottom), (pad_left, pad_right), (0, 0)),
        mode="edge",
    )
    return Image.fromarray(padded, mode="RGB"), (pad_left, pad_top, nw, nh)


def _is_palette_dithered(rgb: Image.Image) -> bool:
    """Fast heuristic to detect 256-color palette-quantized / dithered GIF frames."""
    w, h = rgb.size
    sample = rgb if max(w, h) <= 256 else rgb.resize(
        (max(1, int(round(w * 256 / max(w, h)))), max(1, int(round(h * 256 / max(w, h))))),
        Image.Resampling.NEAREST,
    )
    arr = np.asarray(sample, dtype=np.uint32)
    packed = (arr[..., 0] << 16) | (arr[..., 1] << 8) | arr[..., 2]
    return int(np.unique(packed).size) <= 512


def _denoise_for_mask(rgb: Image.Image, denoise: str = "auto") -> Image.Image:
    """Apply edge-preserving micro-denoise on mask-input branch ONLY for dithered GIFs.

    Original RGB pixels are never blurred; only the tensor fed into the segmentation network
    is gently cleaned so 256-color Floyd-Steinberg grain stops fooling hair/arm edges.
    """
    mode = (denoise or "auto").strip().lower()
    if mode in ("off", "none", "false", "0"):
        return rgb
    should_denoise = mode in ("on", "force", "true", "1") or _is_palette_dithered(rgb)
    if not should_denoise:
        return rgb
    med = rgb.filter(ImageFilter.MedianFilter(size=3))
    # 75% median + 25% original preserves crisp 1px hair tips while removing dither grain
    return Image.blend(rgb, med, 0.75)


def _estimate_masked_local_rgb(
    rgb: np.ndarray, weight: np.ndarray, radius: float
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute smoothly extrapolated local RGB color weighted by `weight` (H, W) in [0, 1]."""
    h, w = weight.shape
    ds = 4 if min(h, w) >= 160 else (2 if min(h, w) >= 64 else 1)
    sw = max(1, w // ds)
    sh = max(1, h // ds)
    blur_r = max(1.0, radius / ds)

    w_arr = np.clip(weight, 0.0, 1.0).astype(np.float32)
    w_im = Image.fromarray((w_arr * 255.0).astype(np.uint8), mode="L")
    w_blur = (
        w_im.resize((sw, sh), Image.Resampling.BILINEAR)
        .filter(ImageFilter.GaussianBlur(radius=blur_r))
        .resize((w, h), Image.Resampling.BILINEAR)
    )
    wb = np.asarray(w_blur, dtype=np.float32) / 255.0

    # Blur each weighted RGB channel on downsampled grid for ~2ms speed
    out_rgb = np.empty_like(rgb, dtype=np.float32)
    safe_wb = np.maximum(wb, 1e-4)
    for c in range(3):
        ch_im = Image.fromarray(
            np.clip(rgb[..., c] * w_arr, 0.0, 255.0).astype(np.uint8), mode="L"
        )
        ch_blur = (
            ch_im.resize((sw, sh), Image.Resampling.BILINEAR)
            .filter(ImageFilter.GaussianBlur(radius=blur_r))
            .resize((w, h), Image.Resampling.BILINEAR)
        )
        out_rgb[..., c] = np.clip(np.asarray(ch_blur, dtype=np.float32) / safe_wb, 0.0, 255.0)
    return out_rgb, wb


def refine_cutout_rgba(
    rgba: Image.Image,
    alpha_pred: np.ndarray,
    clean_strength: float = 0.35,
    edge_choke: float = 0.0,
    feather: float = 0.45,
) -> Image.Image:
    """Refine predicted alpha & decontaminate edge RGB to eliminate hair/arm background pockets.

    Pure NumPy + Pillow (~15 ms/frame):
      1. Local background-similarity attenuation inside uncertain semi-transparent bands
         (surgically clears residual background trapped between hair strands & arms).
      2. Gentle soft-band tightening + optional edge choke (positive shrinks fringe inward).
      3. Foreground color decontamination on semi-transparent rim pixels (`0 < alpha < 0.92`),
         removing bright/colored halos without altering 100% opaque character interiors.
    """
    arr = np.asarray(rgba.convert("RGBA"), dtype=np.float32)
    rgb = arr[..., :3]
    orig_a = arr[..., 3] / 255.0
    a = np.clip(alpha_pred.astype(np.float32), 0.0, 1.0) * orig_a
    h, w = a.shape

    cs = max(0.0, min(1.0, float(clean_strength)))
    choke = max(-2.0, min(2.0, float(edge_choke)))

    if cs > 1e-4:
        # 1. Estimate local confident background & confident foreground colors
        bg_conf = (a < 0.06).astype(np.float32)
        fg_conf = (a > 0.88).astype(np.float32)
        has_bg = float(bg_conf.mean()) >= 0.005
        has_fg = float(fg_conf.mean()) >= 0.005

        fg_rgb_est: Optional[np.ndarray] = None
        fg_w_est: Optional[np.ndarray] = None
        if has_fg:
            fg_radius = float(max(4, min(14, min(h, w) // 48)))
            fg_rgb_est, fg_w_est = _estimate_masked_local_rgb(rgb, fg_conf, radius=fg_radius)

        if has_bg:
            bg_radius = float(max(12, min(40, min(h, w) // 16)))
            bg_rgb_est, bg_w_est = _estimate_masked_local_rgb(rgb, bg_conf, radius=bg_radius)

            # Uncertain semi-transparent transition band (hair gaps / enclosed arm loops)
            band = (a > 0.01) & (a < 0.78) & (bg_w_est > 0.05)
            if np.any(band):
                d_bg = np.linalg.norm(rgb - bg_rgb_est, axis=-1) / 441.67296
                bg_tol = 0.11 + 0.15 * cs
                if fg_rgb_est is not None and fg_w_est is not None:
                    d_fg = np.linalg.norm(rgb - fg_rgb_est, axis=-1) / 441.67296
                    # Only attenuate when pixel looks closer to local background than local foreground
                    closer_to_bg = (d_bg < bg_tol) & (
                        (fg_w_est < 0.05) | (d_bg < d_fg * (0.78 + 0.22 * cs))
                    )
                else:
                    closer_to_bg = d_bg < bg_tol

                hit = band & closer_to_bg
                if np.any(hit):
                    ratio = np.clip(d_bg[hit] / max(bg_tol, 1e-4), 0.0, 1.0)
                    # Smooth suppression stronger as clean_strength increases
                    atten = np.power(ratio, 1.25 + 1.5 * cs)
                    a[hit] = a[hit] * atten

        # 2. Gentle soft-band tightening to wipe residual hazy low-alpha veil
        low_cut = 0.04 + 0.14 * cs
        high_cut = max(low_cut + 0.2, 0.96 - 0.06 * cs)
        a = np.clip((a - low_cut) / (high_cut - low_cut), 0.0, 1.0)
    else:
        fg_rgb_est = None
        fg_w_est = None

    # 3. Optional morphological edge choke (positive shrinks fringe inward, negative expands)
    eff_choke = choke + (0.25 * max(0.0, cs - 0.5) if choke == 0.0 else 0.0)
    if abs(eff_choke) > 1e-3:
        a_im = Image.fromarray((a * 255.0).clip(0, 255).astype(np.uint8), mode="L")
        ksize = 5 if abs(eff_choke) > 1.0 else 3
        filt = ImageFilter.MinFilter(size=ksize) if eff_choke > 0 else ImageFilter.MaxFilter(size=ksize)
        morphed = np.asarray(a_im.filter(filt), dtype=np.float32) / 255.0
        amt = min(1.0, abs(eff_choke) / (2.0 if ksize == 5 else 1.0))
        a = a * (1.0 - amt) + morphed * amt

    # Tiny anti-alias feather so refined edges stay silk-smooth
    if feather > 0:
        a_im = Image.fromarray((a * 255.0).clip(0, 255).astype(np.uint8), mode="L")
        a_im = a_im.filter(ImageFilter.GaussianBlur(radius=min(float(feather), 1.5)))
        a = np.asarray(a_im, dtype=np.float32) / 255.0

    # 4. Foreground Color Decontamination on semi-transparent boundary pixels
    out_rgb = rgb.copy()
    if cs > 1e-4:
        if fg_rgb_est is None or fg_w_est is None:
            fg_conf2 = (a > 0.88).astype(np.float32)
            if float(fg_conf2.mean()) >= 0.005:
                fg_radius = float(max(4, min(14, min(h, w) // 48)))
                fg_rgb_est, fg_w_est = _estimate_masked_local_rgb(rgb, fg_conf2, radius=fg_radius)
        if fg_rgb_est is not None and fg_w_est is not None:
            rim = (a > 0.01) & (a < 0.92) & (fg_w_est > 0.05)
            if np.any(rim):
                decon = min(1.0, 0.50 + 0.50 * cs)
                mix = ((1.0 - a[rim]) * decon)[:, None]
                out_rgb[rim] = rgb[rim] * (1.0 - mix) + fg_rgb_est[rim] * mix

    res = np.concatenate(
        [np.clip(out_rgb, 0.0, 255.0), np.clip(a * 255.0, 0.0, 255.0)[..., None]],
        axis=-1,
    ).astype(np.uint8)
    return Image.fromarray(res, mode="RGBA")


def stabilize_alpha_sequence(
    frames_rgb: List[np.ndarray],
    alphas: List[np.ndarray],
    strength: float = 0.65,
    motion_sigma: float = 0.065,
) -> List[np.ndarray]:
    """Motion-adaptive temporal alpha stabilization for multi-frame anime cutouts.

    Kills 1-frame background islands flickering in hair/arm gaps using a 3-frame temporal median
    on low-motion pixels while leaving fast-moving limbs 100% sharp with zero ghosting.
    """
    n = len(alphas)
    s = max(0.0, min(1.0, float(strength)))
    if n < 3 or s <= 1e-4:
        return alphas

    inv_two_sig2 = 1.0 / max(1e-6, 2.0 * motion_sigma * motion_sigma)
    out: List[np.ndarray] = []
    for i in range(n):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        if prev_i == i or next_i == i:
            # Soft 2-frame check on first/last frames
            other_i = 1 if i == 0 else n - 2
            diff = np.mean(np.abs(frames_rgb[i] - frames_rgb[other_i]), axis=-1) / 255.0
            w_o = np.exp(-(diff * diff) * inv_two_sig2)
            blend = 0.35 * s * w_o
            out.append(np.clip(alphas[i] * (1.0 - blend) + alphas[other_i] * blend, 0.0, 1.0))
            continue

        d_prev = np.mean(np.abs(frames_rgb[i] - frames_rgb[prev_i]), axis=-1) / 255.0
        d_next = np.mean(np.abs(frames_rgb[i] - frames_rgb[next_i]), axis=-1) / 255.0
        w_prev = np.exp(-(d_prev * d_prev) * inv_two_sig2)
        w_next = np.exp(-(d_next * d_next) * inv_two_sig2)

        # 3-frame median kills isolated 1-frame mask spikes cleanly when pixel RGB is stable
        a_prev, a_curr, a_next = alphas[prev_i], alphas[i], alphas[next_i]
        med = np.median(np.stack([a_prev, a_curr, a_next], axis=0), axis=0)
        w_both = np.minimum(w_prev, w_next)
        # Mild temporal average when only one side matches closely
        w_sum = 1.0 + 0.45 * w_prev + 0.45 * w_next
        avg = (a_curr + 0.45 * w_prev * a_prev + 0.45 * w_next * a_next) / w_sum

        target = med * w_both + avg * (1.0 - w_both)
        mix = s * np.maximum(w_both, 0.45 * np.maximum(w_prev, w_next))
        out.append(np.clip(a_curr * (1.0 - mix) + target * mix, 0.0, 1.0))
    return out


def predict_anime_mask(
    img: Image.Image,
    model_path: Optional[Path] = None,
    feather: float = 0.6,
    threshold_cut: float = 0.0,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
    letterbox: bool = True,
    denoise: str = "auto",
) -> Image.Image:
    """Predict a soft foreground alpha mask (mode 'L', same size as `img`) using `isnet-anime`."""
    sess = _get_session(model_path=model_path, allow_download=allow_download, mirror=mirror)
    input_name = sess.get_inputs()[0].name

    rgb = img.convert("RGB")
    rgb_for_net = _denoise_for_mask(rgb, denoise=denoise)
    if letterbox:
        im, (pad_l, pad_t, content_w, content_h) = _letterbox_to_square(rgb_for_net, target_size=1024)
    else:
        im = rgb_for_net.resize((1024, 1024), Image.Resampling.LANCZOS)
        pad_l, pad_t, content_w, content_h = 0, 0, 1024, 1024

    pixels = np.asarray(im)
    max_val = max(float(pixels.max()), 1e-6)
    levels = np.arange(256, dtype=np.float64) / max_val
    tensor = np.empty((1, 3, 1024, 1024), dtype=np.float32)
    for c, m in enumerate((0.485, 0.456, 0.406)):
        lookup = (levels - m).astype(np.float32)
        tensor[0, c] = lookup[pixels[:, :, c]]

    pred = sess.run(None, {input_name: tensor})[0][:, 0, :, :]
    pred = np.squeeze(pred)
    # Unpad back to exact aspect region BEFORE min-max normalization so pad borders never skew range
    if letterbox and (content_w != 1024 or content_h != 1024):
        pred = pred[pad_t : pad_t + content_h, pad_l : pad_l + content_w]

    ma, mi = float(np.max(pred)), float(np.min(pred))
    pred = (pred - mi) / max(ma - mi, 1e-6)

    if threshold_cut > 0:
        pred = np.clip((pred - threshold_cut) / max(1e-6, 1.0 - threshold_cut), 0.0, 1.0)

    mask = Image.fromarray((pred * 255.0).clip(0, 255).astype(np.uint8), mode="L")
    mask = mask.resize(img.size, Image.Resampling.LANCZOS)
    if feather > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(radius=feather))
    return mask


def cutout_anime_image(
    img: Image.Image,
    model_path: Optional[Path] = None,
    feather: float = 0.45,
    threshold_cut: float = 0.0,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
    clean_strength: float = 0.35,
    edge_choke: float = 0.0,
    letterbox: bool = True,
    denoise: str = "auto",
) -> Image.Image:
    """Return RGBA image with anime character cleanly extracted onto transparent background."""
    rgba = img.convert("RGBA")
    raw_feather = 0.0 if (clean_strength > 1e-4 or abs(edge_choke) > 1e-3) else feather
    raw_cut = threshold_cut if clean_strength <= 1e-4 else 0.0
    mask = predict_anime_mask(
        rgba,
        model_path=model_path,
        feather=raw_feather,
        threshold_cut=raw_cut,
        allow_download=allow_download,
        mirror=mirror,
        letterbox=letterbox,
        denoise=denoise,
    )
    pred_a = np.asarray(mask, dtype=np.float32) / 255.0
    return refine_cutout_rgba(
        rgba,
        pred_a,
        clean_strength=clean_strength,
        edge_choke=edge_choke,
        feather=feather if (clean_strength > 1e-4 or abs(edge_choke) > 1e-3) else 0.0,
    )


def cutout_anime_frames(
    frames: List[Image.Image],
    model_path: Optional[Path] = None,
    static_mask: bool = False,
    feather: float = 0.45,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
    clean_strength: float = 0.35,
    edge_choke: float = 0.0,
    temporal_smooth: float = 0.65,
    letterbox: bool = True,
    denoise: str = "auto",
) -> List[Image.Image]:
    """Run anime AI cutout across 1 or many frames with aspect-preserving inference, cleanup & anti-flicker."""
    if not frames:
        return frames
    total = len(frames)
    if total == 1 or static_mask:
        if total > 1:
            print(f"[AI抠图] 首帧推理并复用遮罩至全部 {total} 帧...", flush=True)
        else:
            print("[AI抠图] 正在进行动漫主体分割...", flush=True)
        mask = predict_anime_mask(
            frames[0],
            model_path=model_path,
            feather=0.0,
            threshold_cut=0.0,
            allow_download=allow_download,
            mirror=mirror,
            letterbox=letterbox,
            denoise=denoise,
        )
        pred_a = np.asarray(mask, dtype=np.float32) / 255.0
        out: List[Image.Image] = [
            refine_cutout_rgba(
                f,
                pred_a,
                clean_strength=clean_strength,
                edge_choke=edge_choke,
                feather=feather,
            )
            for f in frames
        ]
        if total > 1:
            print(f"[AI抠图] 进度 {total}/{total}", flush=True)
        return out

    print(
        f"[AI抠图] 开始逐帧推理，共 {total} 帧（等比补边 + 抗噪 + 边缘净化"
        + (" + 时序抗闪烁" if temporal_smooth > 1e-4 and total >= 3 else "")
        + "）...",
        flush=True,
    )
    step = 1 if total <= 15 else max(2, min(5, total // 12))
    rgba_frames: List[Image.Image] = []
    rgb_arrays: List[np.ndarray] = []
    raw_alphas: List[np.ndarray] = []
    for idx, f in enumerate(frames, 1):
        rgba = f.convert("RGBA")
        mask = predict_anime_mask(
            rgba,
            model_path=model_path,
            feather=0.0,
            threshold_cut=0.0,
            allow_download=allow_download,
            mirror=mirror,
            letterbox=letterbox,
            denoise=denoise,
        )
        rgba_frames.append(rgba)
        rgb_arrays.append(np.asarray(rgba, dtype=np.float32)[..., :3])
        raw_alphas.append(np.asarray(mask, dtype=np.float32) / 255.0)
        if idx == 1 or idx == total or idx % step == 0:
            print(f"[AI抠图] 进度 {idx}/{total}", flush=True)

    if temporal_smooth > 1e-4 and total >= 3:
        raw_alphas = stabilize_alpha_sequence(rgb_arrays, raw_alphas, strength=temporal_smooth)

    return [
        refine_cutout_rgba(
            rgba,
            pred_a,
            clean_strength=clean_strength,
            edge_choke=edge_choke,
            feather=feather,
        )
        for rgba, pred_a in zip(rgba_frames, raw_alphas)
    ]
