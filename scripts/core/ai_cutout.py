"""Local AI anime character cutout powered by official `isnet-anime.onnx` + ONNX Runtime.

Zero heavy rembg/numba/scipy dependencies: runs bit-identical preprocessing to `rembg`'s
`isnet-anime` session (`mean=(0.485,0.456,0.406), std=(1,1,1), 1024x1024`) using pure
NumPy + Pillow + onnxruntime.

Model lookup order:
  1. `<skill_dir>/models/isnet-anime.onnx`
  2. `~/.steam-showcase/models/isnet-anime.onnx`

Download policy:
  - Never silently downloads the 176 MB model in non-interactive AI agent runs without
    explicit user opt-in (`--download-ai-model` or interactive confirmation).
  - Supports automatic 3-source mirror fallback (hf-mirror -> gh-proxy -> GitHub) + MD5 check.
"""

from __future__ import annotations

import hashlib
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
                headers={"User-Agent": "steam-showcase-skill"},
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
    path = ensure_model(model_path=model_path, allow_download=allow_download, mirror=mirror)
    key = str(path.resolve())
    if key in _SESSION_CACHE:
        return _SESSION_CACHE[key]
    try:
        import onnxruntime as ort  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "未安装 onnxruntime，无法启用 AI 抠图。请运行: python -m pip install onnxruntime"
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


def predict_anime_mask(
    img: Image.Image,
    model_path: Optional[Path] = None,
    feather: float = 0.6,
    threshold_cut: float = 0.0,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
) -> Image.Image:
    """Predict a soft foreground alpha mask (mode 'L', same size as `img`) using `isnet-anime`."""
    sess = _get_session(model_path=model_path, allow_download=allow_download, mirror=mirror)
    input_name = sess.get_inputs()[0].name

    im = img.convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS)
    pixels = np.asarray(im)
    max_val = max(float(pixels.max()), 1e-6)
    levels = np.arange(256, dtype=np.float64) / max_val
    tensor = np.empty((1, 3, 1024, 1024), dtype=np.float32)
    for c, m in enumerate((0.485, 0.456, 0.406)):
        lookup = (levels - m).astype(np.float32)
        tensor[0, c] = lookup[pixels[:, :, c]]

    pred = sess.run(None, {input_name: tensor})[0][:, 0, :, :]
    ma, mi = float(np.max(pred)), float(np.min(pred))
    pred = (pred - mi) / max(ma - mi, 1e-6)
    pred = np.squeeze(pred)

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
    feather: float = 0.5,
    threshold_cut: float = 0.05,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
) -> Image.Image:
    """Return RGBA image with anime character cleanly extracted onto transparent background."""
    rgba = img.convert("RGBA")
    mask = predict_anime_mask(
        rgba,
        model_path=model_path,
        feather=feather,
        threshold_cut=threshold_cut,
        allow_download=allow_download,
        mirror=mirror,
    )
    orig_a = np.asarray(rgba.getchannel("A"), dtype=np.float32) / 255.0
    pred_a = np.asarray(mask, dtype=np.float32) / 255.0
    combined_a = Image.fromarray((orig_a * pred_a * 255.0).clip(0, 255).astype(np.uint8), mode="L")
    out = rgba.copy()
    out.putalpha(combined_a)
    return out


def cutout_anime_frames(
    frames: List[Image.Image],
    model_path: Optional[Path] = None,
    static_mask: bool = False,
    feather: float = 0.5,
    allow_download: Optional[bool] = None,
    mirror: str = "auto",
) -> List[Image.Image]:
    """Run anime AI cutout across 1 or many frames with clear progress reporting."""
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
            feather=feather,
            threshold_cut=0.05,
            allow_download=allow_download,
            mirror=mirror,
        )
        pred_a = np.asarray(mask, dtype=np.float32) / 255.0
        out: List[Image.Image] = []
        for f in frames:
            rgba = f.convert("RGBA")
            orig_a = np.asarray(rgba.getchannel("A"), dtype=np.float32) / 255.0
            a_im = Image.fromarray((orig_a * pred_a * 255.0).clip(0, 255).astype(np.uint8), mode="L")
            res = rgba.copy()
            res.putalpha(a_im)
            out.append(res)
        if total > 1:
            print(f"[AI抠图] 进度 {total}/{total}", flush=True)
        return out

    print(
        f"[AI抠图] 开始逐帧推理，共 {total} 帧（如前景主体位置固定，可选「首帧抠图复用」提速数十倍）...",
        flush=True,
    )
    step = 1 if total <= 15 else max(2, min(5, total // 12))
    results: List[Image.Image] = []
    for idx, f in enumerate(frames, 1):
        results.append(
            cutout_anime_image(
                f,
                model_path=model_path,
                feather=feather,
                allow_download=allow_download,
                mirror=mirror,
            )
        )
        if idx == 1 or idx == total or idx % step == 0:
            print(f"[AI抠图] 进度 {idx}/{total}", flush=True)
    return results
