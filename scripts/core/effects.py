"""Built-in seamless procedural animation effects + custom effect plugin loader."""

from __future__ import annotations

import ast
import importlib.util
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .compositor import load_font, parse_hex_color
from .specs import ShowcaseSpec


@dataclass
class EffectContext:
    width: int
    height: int
    fps: float
    duration: float
    spec: ShowcaseSpec
    params: Dict[str, Any] = field(default_factory=dict)

    # Convenience helpers exposed to custom effect plugins
    def parse_color(self, hex_str: str, default: Tuple[int, int, int] = (102, 192, 244)) -> Tuple[int, int, int]:
        return parse_hex_color(hex_str, default)

    def load_font(self, size: int, path: Optional[str] = None):
        return load_font(size, path)

    @staticmethod
    def bilinear_sample(img_arr: np.ndarray, map_x: np.ndarray, map_y: np.ndarray, wrap: bool = False) -> np.ndarray:
        """Fast pure-NumPy bilinear remapping for wave/ripple/zoom/warping custom effects."""
        return bilinear_remap(img_arr, map_x, map_y, wrap=wrap)


def bilinear_remap(arr: np.ndarray, map_x: np.ndarray, map_y: np.ndarray, wrap: bool = False) -> np.ndarray:
    """Bilinearly sample an (H, W, C) uint8/float32 array at float coordinates (map_x, map_y)."""
    h, w = arr.shape[:2]
    if wrap:
        mx = np.mod(map_x, w)
        my = np.mod(map_y, h)
        x0 = np.floor(mx).astype(np.int32)
        y0 = np.floor(my).astype(np.int32)
        x1 = (x0 + 1) % w
        y1 = (y0 + 1) % h
    else:
        mx = np.clip(map_x, 0.0, w - 1.001)
        my = np.clip(map_y, 0.0, h - 1.001)
        x0 = np.floor(mx).astype(np.int32)
        y0 = np.floor(my).astype(np.int32)
        x1 = np.minimum(x0 + 1, w - 1)
        y1 = np.minimum(y0 + 1, h - 1)

    dx = (mx - x0)[..., None].astype(np.float32)
    dy = (my - y0)[..., None].astype(np.float32)

    Ia = arr[y0, x0].astype(np.float32)
    Ib = arr[y0, x1].astype(np.float32)
    Ic = arr[y1, x0].astype(np.float32)
    Id = arr[y1, x1].astype(np.float32)

    out = (
        Ia * (1.0 - dx) * (1.0 - dy)
        + Ib * dx * (1.0 - dy)
        + Ic * (1.0 - dx) * dy
        + Id * dx * dy
    )
    return np.clip(out, 0, 255).astype(np.uint8)


def _as_rgba_arrays(frames: List[Image.Image]) -> List[np.ndarray]:
    return [np.asarray(f.convert("RGBA"), dtype=np.uint8) for f in frames]


def _as_pil_images(arrays: List[np.ndarray]) -> List[Image.Image]:
    return [Image.fromarray(a, mode="RGBA") for a in arrays]


# ---------------------------------------------------------------------------
# Built-in Seamless Looping Effects
# ---------------------------------------------------------------------------

def fx_breathe(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Subtle breathing scale + vertical float (seamless sin loop)."""
    scale_amp = float(ctx.params.get("breathe_scale", 0.016))
    float_px = float(ctx.params.get("breathe_float", 3.0))
    cycles = float(ctx.params.get("breathe_cycles", 1.0))

    h, w = ctx.height, ctx.width
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.52
    n = len(frames)

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        theta = 2.0 * math.pi * cycles * (i / max(1, n))
        s = 1.0 + scale_amp * (0.5 + 0.5 * math.sin(theta - math.pi / 2))
        dy = float_px * math.sin(theta)
        mx = (xx - cx) / s + cx
        my = (yy - cy - dy) / s + cy
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        out.append(Image.fromarray(bilinear_remap(arr, mx, my, wrap=False), mode="RGBA"))
    return out


def fx_glow(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Pulsing neon bloom on bright details (eyes, edges, highlights)."""
    threshold = float(ctx.params.get("glow_threshold", 175.0))
    intensity = float(ctx.params.get("glow_intensity", 0.85))
    radius = float(ctx.params.get("glow_radius", 8.0))
    tint = parse_hex_color(str(ctx.params.get("glow_color", "#9b6bff")), (155, 107, 255))
    cycles = float(ctx.params.get("glow_cycles", 2.0))
    tint_arr = np.array(tint, dtype=np.float32).reshape(1, 1, 3) / 255.0

    n = len(frames)
    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        arr = np.asarray(f.convert("RGBA"), dtype=np.float32)
        luma = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
        mask = np.clip((luma - threshold) / max(1.0, 255.0 - threshold), 0.0, 1.0)
        bloom_rgb = (arr[..., :3] * 0.65 + 255.0 * tint_arr * 0.35) * mask[..., None]
        bloom_im = Image.fromarray(np.clip(bloom_rgb, 0, 255).astype(np.uint8), mode="RGB")
        bloom_blur = np.asarray(bloom_im.filter(ImageFilter.GaussianBlur(radius=radius)), dtype=np.float32)

        pulse = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(2.0 * math.pi * cycles * (i / max(1, n))))
        gain = intensity * pulse
        rgb = np.clip(arr[..., :3] + bloom_blur * gain, 0, 255)
        res = np.concatenate([rgb, arr[..., 3:4]], axis=-1).astype(np.uint8)
        out.append(Image.fromarray(res, mode="RGBA"))
    return out


def fx_particles(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Drifting glowing particles (stardust / embers / snow / sakura), mathematically seamless."""
    count = int(ctx.params.get("particles_count", 42))
    style = str(ctx.params.get("particles_style", "stardust")).lower()  # stardust|embers|snow|sakura
    seed = int(ctx.params.get("seed", 42))
    custom_color = ctx.params.get("particles_color")

    palette_map = {
        "stardust": [(120, 210, 255), (185, 145, 255), (255, 255, 255)],
        "embers": [(255, 110, 40), (255, 185, 65), (255, 70, 30)],
        "snow": [(235, 245, 255), (255, 255, 255), (200, 225, 255)],
        "sakura": [(255, 182, 205), (255, 215, 228), (245, 145, 178)],
    }
    colors = [parse_hex_color(str(custom_color))] if custom_color else palette_map.get(style, palette_map["stardust"])

    rng = np.random.default_rng(seed)
    w, h = ctx.width, ctx.height
    n = len(frames)

    # Integer wrap cycles guarantee frame N == frame 0 cleanly!
    x0 = rng.uniform(0, w, count)
    y0 = rng.uniform(0, h, count)
    r_size = rng.uniform(1.6, 4.8 if style != "sakura" else 6.0, count)
    # Embers rise; snow/sakura fall; stardust floats upward slowly
    vy_cycles = rng.choice([-1, -2] if style in ("embers", "stardust") else [1, 2], size=count)
    vx_cycles = rng.choice([-1, 0, 1], size=count, p=[0.25, 0.5, 0.25])
    sway_amp = rng.uniform(6.0, 26.0, count)
    sway_phase = rng.uniform(0, 2 * math.pi, count)
    twinkle_phase = rng.uniform(0, 2 * math.pi, count)
    twinkle_freq = rng.choice([1, 2, 3], size=count)
    p_colors = [colors[int(k)] for k in rng.integers(0, len(colors), count)]

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        t = i / max(1, n)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        for k in range(count):
            px = (x0[k] + vx_cycles[k] * w * t + sway_amp[k] * math.sin(2 * math.pi * t + sway_phase[k])) % w
            py = (y0[k] + vy_cycles[k] * h * t) % h
            tw = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(2 * math.pi * twinkle_freq[k] * t + twinkle_phase[k]))
            alpha = int(round(215 * tw))
            rr = r_size[k]
            c = p_colors[k]
            if style == "sakura":
                draw.ellipse((px - rr, py - rr * 0.6, px + rr, py + rr * 0.6), fill=(*c, alpha))
            else:
                # Outer soft halo + crisp core
                draw.ellipse((px - rr * 1.9, py - rr * 1.9, px + rr * 1.9, py + rr * 1.9), fill=(*c, alpha // 3))
                draw.ellipse((px - rr, py - rr, px + rr, py + rr), fill=(*c, alpha))

        soft = layer.filter(ImageFilter.GaussianBlur(radius=1.2))
        combined = Image.alpha_composite(f.convert("RGBA"), soft)
        out.append(combined)
    return out


def fx_rain(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Slanted translucent rain streaks with depth layers (seamless loop)."""
    count = int(ctx.params.get("rain_count", 95))
    wind_dx = float(ctx.params.get("rain_wind", -0.22))  # slant ratio
    seed = int(ctx.params.get("seed", 101))
    rng = np.random.default_rng(seed)
    w, h = ctx.width, ctx.height
    n = len(frames)

    x0 = rng.uniform(0, w, count)
    y0 = rng.uniform(0, h, count)
    depth = rng.uniform(0.45, 1.0, count)
    length = 14.0 + depth * 26.0
    cycles = rng.choice([2, 3, 4], size=count)

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        t = i / max(1, n)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        for k in range(count):
            dy_total = cycles[k] * h * t
            dx_total = dy_total * wind_dx
            px = (x0[k] + dx_total) % w
            py = (y0[k] + dy_total) % h
            lx = length[k] * wind_dx
            ly = length[k]
            alpha = int(round(70 + 110 * depth[k]))
            width = 1 if depth[k] < 0.78 else 2
            draw.line((px, py, px + lx, py + ly), fill=(210, 232, 255, alpha), width=width)
        out.append(Image.alpha_composite(f.convert("RGBA"), layer))
    return out


def fx_wind(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Traveling wave horizontal sway (hair/foliage/cloak swaying in wind)."""
    amp = float(ctx.params.get("wind_amp", 7.0))
    wavelength = float(ctx.params.get("wind_wavelength", 220.0))
    cycles = float(ctx.params.get("wind_cycles", 1.0))
    pin_bottom = bool(ctx.params.get("wind_pin_bottom", False))

    h, w = ctx.height, ctx.width
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    weight = (1.0 - yy / max(1.0, h - 1.0)) ** 1.3 if pin_bottom else np.ones_like(yy)
    n = len(frames)

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        phase = 2.0 * math.pi * cycles * (i / max(1, n))
        disp_x = amp * weight * np.sin(2.0 * math.pi * yy / max(20.0, wavelength) - phase)
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        out.append(Image.fromarray(bilinear_remap(arr, xx - disp_x, yy, wrap=False), mode="RGBA"))
    return out


def fx_ripple(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Expanding concentric water ripples with refraction (seamless periodic wave)."""
    amp = float(ctx.params.get("ripple_amp", 5.5))
    wavelength = float(ctx.params.get("ripple_wavelength", 42.0))
    cx_ratio = float(ctx.params.get("ripple_x", 0.5))
    cy_ratio = float(ctx.params.get("ripple_y", 0.55))
    cycles = float(ctx.params.get("ripple_cycles", 2.0))

    h, w = ctx.height, ctx.width
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * cx_ratio, h * cy_ratio
    dx = xx - cx
    dy = yy - cy
    dist = np.sqrt(dx * dx + dy * dy) + 1e-5
    decay = np.exp(-dist / (max(w, h) * 0.45))
    ux, uy = dx / dist, dy / dist
    n = len(frames)

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        phase = 2.0 * math.pi * cycles * (i / max(1, n))
        wave = amp * decay * np.sin(2.0 * math.pi * dist / max(10.0, wavelength) - phase)
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        out.append(Image.fromarray(bilinear_remap(arr, xx - ux * wave, yy - uy * wave, wrap=False), mode="RGBA"))
    return out


def fx_scroll(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Seamless infinite wrap scrolling (dir=left|right|up|down)."""
    direction = str(ctx.params.get("scroll_dir", "left")).lower()
    h, w = ctx.height, ctx.width
    n = len(frames)

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        t = i / max(1, n)
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        if direction == "right":
            shifted = np.roll(arr, int(round(t * w)), axis=1)
        elif direction == "up":
            shifted = np.roll(arr, -int(round(t * h)), axis=0)
        elif direction == "down":
            shifted = np.roll(arr, int(round(t * h)), axis=0)
        else:
            shifted = np.roll(arr, -int(round(t * w)), axis=1)
        out.append(Image.fromarray(shifted, mode="RGBA"))
    return out


def fx_glitch(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Periodic cyberpunk glitch bursts (RGB split + horizontal slice shifts + scanlines)."""
    intensity = float(ctx.params.get("glitch_intensity", 1.0))
    scanlines = bool(ctx.params.get("glitch_scanlines", True))
    seed = int(ctx.params.get("seed", 77))
    rng = np.random.default_rng(seed)

    h = ctx.height
    n = len(frames)
    scan_mask = np.ones((h, 1, 1), dtype=np.float32)
    if scanlines:
        scan_mask[::3, 0, 0] = 0.88

    # Choose ~20% of frames as burst frames
    burst_frames = set(range(max(1, n // 5), max(2, n // 5 + max(2, n // 12))))
    burst_frames |= set(range(max(1, (n * 7) // 10), max(2, (n * 7) // 10 + max(2, n // 14))))

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        arr = np.asarray(f.convert("RGBA"), dtype=np.float32)
        if i in burst_frames:
            shift = max(2, int(round(6 * intensity)))
            r = np.roll(arr[..., 0], shift, axis=1)
            b = np.roll(arr[..., 2], -shift, axis=1)
            arr[..., 0] = r
            arr[..., 2] = b
            for _ in range(max(3, int(round(6 * intensity)))):
                y0 = int(rng.integers(0, max(1, h - 18)))
                bh = int(rng.integers(4, min(28, max(5, h - y0))))
                dx = int(rng.integers(-int(18 * intensity), int(18 * intensity) + 1))
                arr[y0 : y0 + bh] = np.roll(arr[y0 : y0 + bh], dx, axis=1)
        arr[..., :3] *= scan_mask
        out.append(Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA"))
    return out


def fx_kenburns(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Smooth cinematic zoom + subtle pan (ping-pong cosine curve for seamless loop)."""
    zoom = float(ctx.params.get("kb_zoom", 1.08))
    pan_x = float(ctx.params.get("kb_pan_x", 12.0))
    pan_y = float(ctx.params.get("kb_pan_y", 8.0))

    h, w = ctx.height, ctx.width
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.5
    n = len(frames)

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        # Smooth 0 -> 1 -> 0 wave
        u = 0.5 - 0.5 * math.cos(2.0 * math.pi * (i / max(1, n)))
        s = 1.0 + (zoom - 1.0) * u
        dx = pan_x * (u - 0.5)
        dy = pan_y * (u - 0.5)
        mx = (xx - cx) / s + cx + dx
        my = (yy - cy) / s + cy + dy
        arr = np.asarray(f.convert("RGBA"), dtype=np.uint8)
        out.append(Image.fromarray(bilinear_remap(arr, mx, my, wrap=False), mode="RGBA"))
    return out


def fx_frame(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Animated glowing neon sweep border around each showcase panel (great for hiding seams)."""
    color1 = parse_hex_color(str(ctx.params.get("frame_color", "#66c0f4")), (102, 192, 244))
    color2 = parse_hex_color(str(ctx.params.get("frame_color2", "#b36bff")), (179, 107, 255))
    thickness = max(1, int(ctx.params.get("frame_width", 2)))

    w, h = ctx.width, ctx.height
    n = len(frames)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    angles = np.arctan2(yy - h * 0.5, xx - w * 0.5)

    # Border mask per slice so 2-piece and 5-piece showcases each get a crisp glowing edge
    # Scale slice coordinates proportionally when rendering reduced-resolution draft previews
    sx = (w / float(ctx.spec.canvas_width)) if ctx.spec.canvas_width > 0 else 1.0
    mask = np.zeros((h, w), dtype=np.float32)
    for s in ctx.spec.slices:
        x0 = max(0, min(w, int(round(s.x * sx))))
        x1 = max(x0, min(w, int(round((s.x + s.width) * sx))))
        if x1 <= x0:
            continue
        mask[:thickness, x0:x1] = 1.0
        mask[h - thickness :, x0:x1] = 1.0
        mask[:, x0 : min(x1, x0 + thickness)] = 1.0
        mask[:, max(x0, x1 - thickness) : x1] = 1.0

    c1 = np.array(color1, dtype=np.float32).reshape(1, 1, 3)
    c2 = np.array(color2, dtype=np.float32).reshape(1, 1, 3)

    out: List[Image.Image] = []
    for i, f in enumerate(frames):
        phase = 2.0 * math.pi * (i / max(1, n))
        sweep = 0.5 + 0.5 * np.sin(angles * 2.0 - phase)
        rgb_border = c1 * sweep[..., None] + c2 * (1.0 - sweep[..., None])
        alpha = (mask * (0.45 + 0.55 * sweep) * 255.0).astype(np.uint8)
        border_rgba = np.concatenate([np.clip(rgb_border, 0, 255).astype(np.uint8), alpha[..., None]], axis=-1)
        b_im = Image.fromarray(border_rgba, mode="RGBA")
        b_glow = b_im.filter(ImageFilter.GaussianBlur(radius=3.5))
        combined = Image.alpha_composite(f.convert("RGBA"), b_glow)
        combined = Image.alpha_composite(combined, b_im)
        out.append(combined)
    return out


def fx_vignette(frames: List[Image.Image], ctx: EffectContext) -> List[Image.Image]:
    """Cinematic vignette + optional mood color grade (none|violet|cyber|warm|ice)."""
    strength = float(ctx.params.get("vignette_strength", 0.45))
    mood = str(ctx.params.get("mood", "none")).lower()

    h, w = ctx.height, ctx.width
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / max(1.0, w - 1.0)) * 2.0 - 1.0
    ny = (yy / max(1.0, h - 1.0)) * 2.0 - 1.0
    r2 = np.clip(nx * nx + ny * ny, 0.0, 2.0)
    vig = np.clip(1.0 - strength * 0.55 * r2, 0.25, 1.0)[..., None]

    mood_mul = {
        "none": np.array([1.0, 1.0, 1.0], dtype=np.float32),
        "violet": np.array([1.06, 0.92, 1.15], dtype=np.float32),
        "cyber": np.array([0.92, 1.06, 1.14], dtype=np.float32),
        "warm": np.array([1.10, 1.02, 0.90], dtype=np.float32),
        "ice": np.array([0.88, 1.04, 1.16], dtype=np.float32),
    }.get(mood, np.array([1.0, 1.0, 1.0], dtype=np.float32)).reshape(1, 1, 3)

    out: List[Image.Image] = []
    for f in frames:
        arr = np.asarray(f.convert("RGBA"), dtype=np.float32)
        arr[..., :3] = np.clip(arr[..., :3] * mood_mul * vig, 0, 255)
        out.append(Image.fromarray(arr.astype(np.uint8), mode="RGBA"))
    return out


BUILTIN_EFFECTS: Dict[str, Callable[[List[Image.Image], EffectContext], List[Image.Image]]] = {
    "breathe": fx_breathe,
    "glow": fx_glow,
    "particles": fx_particles,
    "rain": fx_rain,
    "wind": fx_wind,
    "ripple": fx_ripple,
    "scroll": fx_scroll,
    "glitch": fx_glitch,
    "kenburns": fx_kenburns,
    "frame": fx_frame,
    "vignette": fx_vignette,
}


USER_EFFECTS_DIR = Path.home() / ".steam-showcase" / "effects"


def resolve_user_effects_dir(effects_dir: Optional[Path] = None) -> Path:
    if effects_dir is not None:
        return Path(effects_dir).resolve()
    env_dir = os.environ.get("STEAM_SHOWCASE_EFFECTS_DIR", "").strip()
    if env_dir:
        return Path(env_dir).resolve()
    return USER_EFFECTS_DIR.resolve()


def _parse_effect_meta_safely(script_path: Path) -> Optional[Dict[str, str]]:
    """Inspect a Python effect plugin via AST without executing untrusted code."""
    try:
        source = script_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(script_path))
    except Exception:
        return None

    has_apply = any(
        isinstance(node, ast.FunctionDef) and node.name == "apply"
        for node in tree.body
    )
    if not has_apply:
        return None

    label = script_path.stem.replace("_", " ")
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "EFFECT_NAME":
                    if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                        cand = node.value.value.strip()
                        if cand:
                            label = cand

    doc = (ast.get_docstring(tree) or "").strip().splitlines()[0] if ast.get_docstring(tree) else ""
    return {
        "id": script_path.stem,
        "name": label,
        "desc": doc or f"自定义特效插件 ({script_path.name})",
        "path": str(script_path.resolve()),
    }


def discover_user_effects(effects_dir: Optional[Path] = None) -> List[Dict[str, str]]:
    """Hot-discover valid custom Python effects under `~/.steam-showcase/effects/`."""
    d = resolve_user_effects_dir(effects_dir)
    if not d.exists() or not d.is_dir():
        return []
    found: List[Dict[str, str]] = []
    for p in sorted(d.glob("*.py")):
        if p.name.startswith("_"):
            continue
        meta = _parse_effect_meta_safely(p)
        if meta:
            found.append(meta)
    return found


def load_custom_effect(script_path: str | Path) -> Callable[[List[Image.Image], EffectContext], List[Image.Image]]:
    """Dynamically load a user/agent-authored custom effect script implementing `apply(frames, ctx)`."""
    p = Path(script_path)
    if not p.exists():
        # Allow shorthand plugin ID lookup in ~/.steam-showcase/effects/<id>.py
        user_dir = resolve_user_effects_dir()
        cand = user_dir / (p.name if p.suffix == ".py" else f"{p.name}.py")
        if cand.exists():
            p = cand
        else:
            raise FileNotFoundError(f"找不到自定义特效脚本: {script_path}")

    spec = importlib.util.spec_from_file_location(f"steam_custom_fx_{p.stem}", str(p))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载自定义特效模块: {p}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    fn = getattr(mod, "apply", None)
    if not callable(fn):
        raise RuntimeError(f"自定义特效脚本 {p} 必须导出 `apply(frames, ctx)` 函数")
    return fn


def apply_effect_pipeline(
    frames: List[Image.Image],
    effect_names: List[str],
    ctx: EffectContext,
    custom_effect_paths: Optional[List[str]] = None,
) -> List[Image.Image]:
    """Run built-in effects in order, then any custom effect plugin scripts."""
    cur = frames
    for name in effect_names:
        key = name.strip().lower()
        if not key:
            continue
        if key not in BUILTIN_EFFECTS:
            raise ValueError(f"未知内置特效 '{key}'。可用特效: {', '.join(BUILTIN_EFFECTS)}")
        cur = BUILTIN_EFFECTS[key](cur, ctx)

    for script_path in custom_effect_paths or []:
        fn = load_custom_effect(script_path)
        result = fn(cur, ctx)
        if not isinstance(result, list) or not result:
            raise RuntimeError(f"自定义特效 {script_path} 必须返回非空帧列表")
        # Accept either PIL.Image or uint8 numpy arrays from custom plugins
        normalized: List[Image.Image] = []
        for item in result:
            if isinstance(item, Image.Image):
                normalized.append(item.convert("RGBA"))
            elif isinstance(item, np.ndarray):
                normalized.append(Image.fromarray(item.astype(np.uint8), mode="RGBA"))
            else:
                raise TypeError(f"自定义特效返回了不支持的帧类型: {type(item)}")
        cur = normalized

    return cur
