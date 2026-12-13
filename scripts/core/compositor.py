"""Compositor: Steam background alignment, frosted glass, foreground cutout/blend, text & slicing."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .media import MediaClip, resample_clip_to_count
from .specs import (
    AVATAR_OFFSET_X_FROM_CENTER,
    AVATAR_OFFSET_Y,
    AVATAR_SIZE,
    STEAM_STANDARD_BG_WIDTH,
    ShowcaseSpec,
    compute_bg_showcase_box,
)


WINDOWS_FONT_CANDIDATES = [
    # Windows
    r"C:\Windows\Fonts\msyhbd.ttc",   # Microsoft YaHei Bold (CJK + Latin)
    r"C:\Windows\Fonts\msyh.ttc",     # Microsoft YaHei
    r"C:\Windows\Fonts\simhei.ttf",   # SimHei
    r"C:\Windows\Fonts\segoeuib.ttf", # Segoe UI Bold
    r"C:\Windows\Fonts\arialbd.ttf",  # Arial Bold
    r"C:\Windows\Fonts\arial.ttf",
    # macOS
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    # Linux
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def load_font(size: int, font_path: Optional[str] = None) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load requested TrueType/OpenType font, falling back to CJK-capable Windows system fonts."""
    candidates = ([font_path] if font_path else []) + WINDOWS_FONT_CANDIDATES
    for fp in candidates:
        if fp and Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=max(8, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


def parse_hex_color(color_str: str, default: Tuple[int, int, int] = (255, 255, 255)) -> Tuple[int, int, int]:
    """Parse '#RRGGBB' or 'R,G,B' into an RGB tuple."""
    s = color_str.strip().lstrip("#")
    if "," in s:
        parts = [int(p.strip()) for p in s.split(",")[:3]]
        return (parts[0], parts[1], parts[2])
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return default


def fit_image_to_canvas(
    img: Image.Image,
    target_w: int,
    target_h: int,
    fit: str = "cover",
    focus_x: float = 0.5,
    focus_y: float = 0.5,
    pad_color: Tuple[int, int, int, int] = (18, 21, 26, 255),
) -> Image.Image:
    """Resize/crop an RGBA image to (target_w, target_h) via cover, contain, or stretch."""
    rgba = img.convert("RGBA")
    src_w, src_h = rgba.size
    if src_w == target_w and src_h == target_h:
        return rgba.copy()

    if fit == "stretch":
        return rgba.resize((target_w, target_h), Image.Resampling.LANCZOS)

    if fit == "contain":
        scale = min(target_w / src_w, target_h / src_h)
        nw = max(1, int(round(src_w * scale)))
        nh = max(1, int(round(src_h * scale)))
        resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (target_w, target_h), pad_color)
        ox = int(round((target_w - nw) * focus_x))
        oy = int(round((target_h - nh) * focus_y))
        canvas.alpha_composite(resized, (ox, oy))
        return canvas

    # Default: cover (scale to fill then crop around focus_x, focus_y)
    scale = max(target_w / src_w, target_h / src_h)
    nw = max(target_w, int(round(src_w * scale)))
    nh = max(target_h, int(round(src_h * scale)))
    resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = int(round((nw - target_w) * max(0.0, min(1.0, focus_x))))
    oy = int(round((nh - target_h) * max(0.0, min(1.0, focus_y))))
    return resized.crop((ox, oy, ox + target_w, oy + target_h))


def _tile_if_repeating(frame: Image.Image) -> Image.Image:
    """Steam 512x512 square backgrounds tile horizontally & vertically."""
    w, h = frame.size
    if w == h and w <= 512:
        tiles_x = max(1, math.ceil(1920 / w))
        tiles_y = max(1, math.ceil(1600 / h))
        canvas = Image.new("RGBA", (w * tiles_x, h * tiles_y), (0, 0, 0, 255))
        for ty in range(tiles_y):
            for tx in range(tiles_x):
                canvas.paste(frame, (tx * w, ty * h))
        return canvas
    return frame


def normalize_bg_frame_for_steam(
    frame: Image.Image,
    is_animated: bool = False,
    render_width: Optional[int] = None,
) -> Image.Image:
    """Normalize a Steam profile background frame to the exact CSS pixel width Steam renders.

    Valve's live profilev2.css rules:
      - `.profile_animated_background > video { width: 1920px; left: 50%; transform: translateX(-50%); }`
        forces ALL animated `.webm`/`.mp4` backgrounds (even 1280x720, 1600x900, or 2560x1440 files)
        to render at 1920 CSS px wide on <=1920px screens!
      - Static images in Original Size mode (`background-size: auto; background-position: 49.999% 0`)
        render at native 1:1 pixels centered horizontally (unless `render_width` is explicitly requested).
      - Square `<= 512x512` backgrounds tile seamlessly across 1920x1600.
    """
    im = _tile_if_repeating(frame.convert("RGBA"))
    w, h = im.size
    target_w: Optional[int] = None
    if render_width is not None and int(render_width) > 0:
        target_w = int(render_width)
    elif is_animated and w != STEAM_STANDARD_BG_WIDTH:
        target_w = STEAM_STANDARD_BG_WIDTH

    if target_w and w != target_w and w > 0:
        target_h = max(1, int(round(h * (target_w / float(w)))))
        im = im.resize((target_w, target_h), Image.Resampling.LANCZOS)
    return im


def extract_bg_showcase_frames(
    bg_clip: MediaClip,
    spec: ShowcaseSpec,
    target_height: Optional[int] = None,
    bg_x: Optional[int] = None,
    bg_y: Optional[int] = None,
    glass_blur: float = 0.0,
    glass_dark: float = 0.30,
    bg_dx: int = 0,
    bg_dy: int = 0,
    bg_render_width: Optional[int] = None,
) -> Tuple[List[Image.Image], Tuple[int, int, int, int]]:
    """Crop the showcase window from a Steam static or animated profile background.

    Applies Steam CSS width normalization (1920px for animated `.webm`/`.mp4` backgrounds),
    optional frosted glass simulation BEFORE cropping (preventing dark border artifacts),
    and strictly preserves 1:1 aspect ratio without vertical stretching when `target_height > avail_h`.
    """
    is_anim_bg = (bg_clip.source_kind == "video") or (len(bg_clip.frames) > 1)
    sample = normalize_bg_frame_for_steam(
        bg_clip.frames[0], is_animated=is_anim_bg, render_width=bg_render_width
    )
    bg_w, bg_h = sample.size
    x, y, crop_w, avail_h = compute_bg_showcase_box(
        bg_w, bg_h, spec, bg_x=bg_x, bg_y=bg_y, bg_dx=bg_dx, bg_dy=bg_dy
    )

    if spec.key == "workshop":
        scale_ratio = spec.canvas_width / max(1, crop_w)
        if target_height is not None and target_height > 0:
            req_crop_h = max(1, int(round(target_height / scale_ratio)))
            crop_h = min(avail_h, req_crop_h)
        else:
            crop_h = min(avail_h, 800)
        out_w = spec.canvas_width
        # Strictly preserve uniform aspect ratio — never vertically stretch past avail_h!
        out_h = max(1, int(round(crop_h * scale_ratio)))
    else:
        if target_height is not None and target_height > 0:
            crop_h = max(1, min(avail_h, int(target_height)))
        else:
            crop_h = min(avail_h, 800)
        out_w = spec.canvas_width
        # Strictly lock 1:1 pixel height to crop_h (zero vertical stretching!)
        out_h = crop_h

    if target_height is not None and target_height > 0 and out_h < int(target_height):
        print(
            f"      [背景对齐] 请求高度 {int(target_height)}px 超出背景底部可用范围({avail_h}px)，"
            f"已自动锁定为 {out_h}px 以保持与主页背景 1:1 像素对齐（避免拉伸错位）。",
            flush=True,
        )

    out_frames: List[Image.Image] = []
    for raw in bg_clip.frames:
        f = normalize_bg_frame_for_steam(raw, is_animated=is_anim_bg, render_width=bg_render_width)
        if glass_blur > 0:
            f = f.filter(ImageFilter.GaussianBlur(radius=glass_blur))
            if glass_dark > 0:
                arr = np.asarray(f, dtype=np.float32)
                arr[..., :3] *= max(0.0, 1.0 - glass_dark)
                f = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")
        cropped = f.crop((x, y, x + crop_w, y + crop_h))
        if cropped.size != (out_w, out_h):
            cropped = cropped.resize((out_w, out_h), Image.Resampling.LANCZOS)
        out_frames.append(cropped)

    return out_frames, (x, y, crop_w, crop_h)


def extract_avatar_frames(
    bg_clip: MediaClip,
    bg_x_override: Optional[int] = None,
    bg_render_width: Optional[int] = None,
) -> List[Image.Image]:
    """Extract the aligned 164x164 Steam avatar from a profile background."""
    is_anim_bg = (bg_clip.source_kind == "video") or (len(bg_clip.frames) > 1)
    sample = normalize_bg_frame_for_steam(
        bg_clip.frames[0], is_animated=is_anim_bg, render_width=bg_render_width
    )
    bg_w, bg_h = sample.size
    ax = (bg_w // 2 + AVATAR_OFFSET_X_FROM_CENTER) if bg_x_override is None else bg_x_override
    ay = AVATAR_OFFSET_Y
    ax = max(0, min(ax, max(0, bg_w - AVATAR_SIZE)))
    ay = max(0, min(ay, max(0, bg_h - AVATAR_SIZE)))
    return [
        normalize_bg_frame_for_steam(f, is_animated=is_anim_bg, render_width=bg_render_width).crop(
            (ax, ay, ax + AVATAR_SIZE, ay + AVATAR_SIZE)
        )
        for f in bg_clip.frames
    ]


def _apply_cutout(
    fg_rgba: Image.Image,
    blend: str,
    threshold: int = 32,
) -> Image.Image:
    """Optional simple dark-background luminance cutout on a foreground frame."""
    if blend == "auto-dark":
        arr = np.asarray(fg_rgba.convert("RGBA"), dtype=np.float32).copy()
        luma = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
        lo = max(1.0, threshold * 0.65)
        hi = max(lo + 8.0, threshold * 1.45)
        mask = np.clip((luma - lo) / (hi - lo), 0.0, 1.0)
        arr[..., 3] = arr[..., 3] * mask
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")
    return fg_rgba.convert("RGBA")


def _apply_light_wrap_and_harmonize(
    bg_im: Image.Image,
    fg_arr: np.ndarray,
    alpha: np.ndarray,
    light_wrap: float = 0.0,
    color_harmonize: float = 0.0,
) -> np.ndarray:
    """Apply subtle ambient edge light wrap (2-4px) & background color temperature harmonization.

    Eliminates the flat 'pasted sticker' look when compositing AI cutouts onto Steam profile backgrounds.
    """
    fg_rgb = fg_arr[..., :3].copy()
    bg_arr = np.asarray(bg_im.convert("RGB"), dtype=np.float32)
    a2d = alpha[..., 0]
    fg_mask = a2d > 0.25

    # 1. Gentle color temperature harmonization toward the background region behind the character
    if color_harmonize > 0.001 and np.any(fg_mask):
        h_strength = max(0.0, min(0.6, float(color_harmonize)))
        bg_region = bg_arr[fg_mask]
        bg_mean = bg_region.mean(axis=0)  # (3,)
        bg_lum = float(np.mean(bg_mean))
        if bg_lum > 10.0:
            # Normalized chromatic tint clamped safely so skin tones stay natural
            tint_gain = np.clip(bg_mean / bg_lum, 0.80, 1.22)
            # Gentle luminance pull toward ambient mood
            fg_lum = float(np.mean(fg_rgb[fg_mask]))
            lum_ratio = np.clip((bg_lum + 55.0) / max(fg_lum + 55.0, 20.0), 0.86, 1.12)
            harmonized = np.clip(fg_rgb * tint_gain * lum_ratio, 0.0, 255.0)
            fg_rgb = fg_rgb * (1.0 - h_strength) + harmonized * h_strength

    # 2. Ambient light wrap (soft 2-4px silhouette rim colored by blurred Steam background)
    if light_wrap > 0.001 and np.any(fg_mask):
        lw = max(0.0, min(1.0, float(light_wrap)))
        alpha_img = Image.fromarray(np.clip(a2d * 255.0, 0, 255).astype(np.uint8), mode="L")
        # Eroded interior alpha via MinFilter(5) + soft blur -> crisp 2-4px interior rim band
        eroded = alpha_img.filter(ImageFilter.MinFilter(size=5)).filter(ImageFilter.GaussianBlur(radius=1.8))
        eroded_arr = np.asarray(eroded, dtype=np.float32) / 255.0
        rim = np.clip(a2d - eroded_arr, 0.0, 1.0)[..., None]

        bg_blur = np.asarray(bg_im.convert("RGB").filter(ImageFilter.GaussianBlur(radius=6.0)), dtype=np.float32)
        # Soft screen-tinted wrap preserves highlight detail without washing out dark linework
        screen_wrap = 255.0 - (255.0 - fg_rgb) * (255.0 - bg_blur) / 255.0
        blended_edge = 0.55 * bg_blur + 0.45 * screen_wrap
        wrap_w = np.clip(rim * lw * 1.35, 0.0, 0.85)
        fg_rgb = fg_rgb * (1.0 - wrap_w) + blended_edge * wrap_w

    return fg_rgb


def trim_foreground_union_bbox(
    frames: List[Image.Image],
    alpha_thresh: int = 20,
    pad_ratio: float = 0.03,
) -> List[Image.Image]:
    """Crop transparent margins using the UNION non-transparent bounding box across all frames.

    Fixes wide horizontal / letterboxed character GIFs shrinking down to tiny subjects after
    AI cutout removes empty side backgrounds, while keeping one shared crop box across every
    frame so character motion stays 100% jitter-free.
    """
    if not frames:
        return frames
    fw0, fh0 = frames[0].size
    min_x, min_y = fw0, fh0
    max_x, max_y = -1, -1

    for im in frames:
        rgba = im.convert("RGBA")
        a = np.asarray(rgba.getchannel("A"), dtype=np.uint8)
        ys, xs = np.nonzero(a >= alpha_thresh)
        if xs.size == 0:
            continue
        x0, x1 = int(xs.min()), int(xs.max())
        y0, y1 = int(ys.min()), int(ys.max())
        if x0 < min_x:
            min_x = x0
        if y0 < min_y:
            min_y = y0
        if x1 > max_x:
            max_x = x1
        if y1 > max_y:
            max_y = y1

    if max_x < min_x or max_y < min_y:
        return frames

    bw = max_x - min_x + 1
    bh = max_y - min_y + 1
    # Skip trimming when subject already spans almost the entire canvas
    if bw >= int(fw0 * 0.92) and bh >= int(fh0 * 0.92):
        return frames

    pad = max(2, int(round(max(bw, bh) * max(0.0, pad_ratio))))
    cx0 = max(0, min_x - pad)
    cy0 = max(0, min_y - pad)
    cx1 = min(fw0, max_x + 1 + pad)
    cy1 = min(fh0, max_y + 1 + pad)
    if cx1 - cx0 < 4 or cy1 - cy0 < 4:
        return frames

    crop_box = (cx0, cy0, cx1, cy1)
    if crop_box == (0, 0, fw0, fh0):
        return frames

    return [im.convert("RGBA").crop(crop_box) for im in frames]


def _bilinear_warp_rgb(arr: np.ndarray, map_x: np.ndarray, map_y: np.ndarray) -> np.ndarray:
    """Fast vectorized bilinear warp of float32 (H, W, 3) image with clamped edge coordinates."""
    h, w = arr.shape[:2]
    x = np.clip(map_x, 0.0, float(w - 1))
    y = np.clip(map_y, 0.0, float(h - 1))
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]
    top = arr[y0, x0] * (1.0 - fx) + arr[y0, x1] * fx
    bot = arr[y1, x0] * (1.0 - fx) + arr[y1, x1] * fx
    return top * (1.0 - fy) + bot * fy


def _apply_bg_parallax_depth(
    bg_im: Image.Image,
    dx: float,
    dy: float,
    strength: float,
    grid_x: np.ndarray,
    grid_y: np.ndarray,
    edge_window: np.ndarray,
) -> np.ndarray:
    """Apply subtle edge-anchored opposite parallax drift + interior DOF blur to Steam background.

    Because `edge_window` decays smoothly to 0.0 on all 4 showcase edges, the showcase border
    remains pixel-locked to the user's outer Steam profile background with zero seam break.
    """
    rgb_sharp = np.asarray(bg_im.convert("RGB"), dtype=np.float32)
    blur_r = max(0.6, 1.45 * strength)
    rgb_dof = np.asarray(
        bg_im.convert("RGB").filter(ImageFilter.GaussianBlur(radius=blur_r)),
        dtype=np.float32,
    )
    # Interior smoothly gains depth-of-field bokeh while borders remain 100% crisp
    w_dof = (edge_window * min(0.85, 0.65 * strength))[..., None]
    bg_mix = rgb_sharp * (1.0 - w_dof) + rgb_dof * w_dof

    if abs(dx) < 1e-3 and abs(dy) < 1e-3:
        return bg_mix

    map_x = grid_x - dx * edge_window
    map_y = grid_y - dy * edge_window
    return _bilinear_warp_rgb(bg_mix, map_x, map_y)


def composite_foreground_frames(
    bg_frames: List[Image.Image],
    fg_clip: MediaClip,
    blend: str = "alpha",
    fg_scale: float = 1.0,
    fg_x: float = 0.5,
    fg_y: float = 0.5,
    fg_opacity: float = 1.0,
    cutout_threshold: int = 32,
    allow_ai_download: Optional[bool] = None,
    ai_mirror: str = "auto",
    light_wrap: float = 0.0,
    color_harmonize: float = 0.0,
    cutout_clean: float = 0.35,
    cutout_choke: float = 0.0,
    temporal_smooth: float = 0.65,
    trim_fg: bool = True,
    parallax_3d: float = 0.0,
) -> List[Image.Image]:
    """Composite a static or animated foreground over showcase background frames.

    Supported `blend` modes:
      - alpha: standard RGBA alpha compositing
      - lighten / screen: bright-on-dark blend
      - auto-dark: luminance dark-background cutout
      - ai: local `isnet-anime` neural network cutout (per-frame for animated fg, once for static fg)
      - ai-static: `isnet-anime` mask predicted once on frame 0 and reused across all frames
    """
    n = len(bg_frames)
    cw, ch = bg_frames[0].size
    fg_seq = resample_clip_to_count(fg_clip, n)

    # Run neural anime cutout ONCE before frame scaling/compositing if requested
    if blend in ("ai", "ai-static"):
        from .ai_cutout import cutout_anime_frames

        if len(fg_clip.frames) == 1:
            cut_single = cutout_anime_frames(
                [fg_clip.frames[0]],
                static_mask=True,
                allow_download=allow_ai_download,
                mirror=ai_mirror,
                clean_strength=cutout_clean,
                edge_choke=cutout_choke,
                temporal_smooth=0.0,
            )[0]
            if trim_fg:
                cut_single = trim_foreground_union_bbox([cut_single])[0]
            fg_seq = [cut_single for _ in range(n)]
        else:
            fg_seq = cutout_anime_frames(
                fg_seq,
                static_mask=(blend == "ai-static"),
                allow_download=allow_ai_download,
                mirror=ai_mirror,
                clean_strength=cutout_clean,
                edge_choke=cutout_choke,
                temporal_smooth=0.0 if blend == "ai-static" else temporal_smooth,
            )
            if trim_fg:
                orig_sz = fg_seq[0].size
                fg_seq = trim_foreground_union_bbox(fg_seq)
                if fg_seq[0].size != orig_sz:
                    print(
                        f"[AI抠图] 自动紧裁主体画幅: {orig_sz[0]}x{orig_sz[1]} -> {fg_seq[0].size[0]}x{fg_seq[0].size[1]}",
                        flush=True,
                    )

    # Compute scaled foreground size (fg_scale=1.0 fits cleanly inside canvas width/height)
    fw0, fh0 = fg_seq[0].size
    base_fit = min(cw / fw0, ch / fh0)
    tw = max(1, int(round(fw0 * base_fit * fg_scale)))
    th = max(1, int(round(fh0 * base_fit * fg_scale)))

    # Placement: fg_x, fg_y in [0..1] align within canvas (0.5, 0.5 = centered)
    ox = int(round((cw - tw) * fg_x))
    oy = int(round((ch - th) * fg_y))

    p3d = max(0.0, min(1.0, float(parallax_3d)))
    use_p3d = p3d > 1e-3 and n >= 2
    grid_x = grid_y = edge_window = None
    if use_p3d:
        ys_g, xs_g = np.mgrid[0:ch, 0:cw].astype(np.float32)
        grid_x, grid_y = xs_g, ys_g
        u = xs_g / max(1.0, float(cw - 1))
        v = ys_g / max(1.0, float(ch - 1))
        edge_window = np.power(
            np.clip(np.sin(math.pi * u) * np.sin(math.pi * v), 0.0, 1.0),
            0.55,
        ).astype(np.float32)

    out: List[Image.Image] = []
    for idx, (bg_im, fg_im) in enumerate(zip(bg_frames, fg_seq)):
        fg_src = fg_im.convert("RGBA")
        if blend == "auto-dark":
            fg_src = _apply_cutout(fg_src, blend, cutout_threshold)

        if use_p3d:
            assert grid_x is not None and grid_y is not None and edge_window is not None
            phase = 2.0 * math.pi * (idx / float(n))
            cam_x = math.sin(phase)
            cam_y = 0.48 * math.cos(phase)

            amp_fg_x = max(3.0, min(14.0, cw * 0.015)) * p3d
            amp_fg_y = max(2.0, min(9.0, ch * 0.011)) * p3d
            fg_dx = cam_x * amp_fg_x
            fg_dy = cam_y * amp_fg_y
            fg_zoom = 1.0 + 0.014 * p3d * math.sin(phase)

            # Edge-anchored opposite background drift + subtle interior DOF bokeh
            bg_dx = -fg_dx * 0.52
            bg_dy = -fg_dy * 0.52
            bg_rgb = _apply_bg_parallax_depth(
                bg_im, bg_dx, bg_dy, p3d, grid_x, grid_y, edge_window
            )

            # Single-pass sub-pixel BICUBIC placement for silky floating foreground
            cur_tw = max(1.0, tw * fg_zoom)
            cur_th = max(1.0, th * fg_zoom)
            cx_fg = ox + tw * 0.5 + fg_dx
            cy_fg = oy + th * 0.5 + fg_dy
            inv_sx = fw0 / cur_tw
            inv_sy = fh0 / cur_th
            affine = (
                inv_sx,
                0.0,
                fw0 * 0.5 - cx_fg * inv_sx,
                0.0,
                inv_sy,
                fh0 * 0.5 - cy_fg * inv_sy,
            )
            fg_layer = fg_src.transform(
                (cw, ch), Image.Transform.AFFINE, affine, resample=Image.Resampling.BICUBIC
            )
            fg_arr = np.asarray(fg_layer, dtype=np.float32)
            alpha = (fg_arr[..., 3:4] / 255.0) * max(0.0, min(1.0, fg_opacity))

            # Floating soft drop-shadow behind subject shifting opposite foreground motion
            sh_dx = -fg_dx * 0.85
            sh_dy = max(4.0, 7.0 * p3d) - fg_dy * 0.85
            sh_affine = (1.0, 0.0, -sh_dx, 0.0, 1.0, -sh_dy)
            sh_alpha = (
                fg_layer.getchannel("A")
                .transform((cw, ch), Image.Transform.AFFINE, sh_affine, resample=Image.Resampling.BILINEAR)
                .filter(ImageFilter.GaussianBlur(radius=max(5.0, 11.0 * p3d)))
            )
            sh_arr = (np.asarray(sh_alpha, dtype=np.float32) / 255.0)[..., None]
            bg_rgb = bg_rgb * (1.0 - 0.28 * p3d * sh_arr)
            bg_for_wrap = Image.fromarray(np.clip(bg_rgb, 0, 255).astype(np.uint8), mode="RGB")
        else:
            fg_resized = fg_src.resize((tw, th), Image.Resampling.LANCZOS)
            fg_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            fg_layer.paste(fg_resized, (ox, oy))
            bg_rgb = np.asarray(bg_im.convert("RGB"), dtype=np.float32)
            fg_arr = np.asarray(fg_layer, dtype=np.float32)
            alpha = (fg_arr[..., 3:4] / 255.0) * max(0.0, min(1.0, fg_opacity))
            bg_for_wrap = bg_im

        if (light_wrap > 0 or color_harmonize > 0) and blend not in ("lighten", "screen"):
            fg_rgb = _apply_light_wrap_and_harmonize(
                bg_for_wrap, fg_arr, alpha, light_wrap=light_wrap, color_harmonize=color_harmonize
            )
        else:
            fg_rgb = fg_arr[..., :3]

        if blend == "lighten":
            # Black disappears; brighter pixels shine over animated background
            blended_rgb = np.maximum(bg_rgb, fg_rgb)
            rgb = bg_rgb * (1.0 - alpha) + blended_rgb * alpha
        elif blend == "screen":
            screened = 255.0 - (255.0 - bg_rgb) * (255.0 - fg_rgb) / 255.0
            rgb = bg_rgb * (1.0 - alpha) + screened * alpha
        else:
            # alpha / auto-dark / ai / ai-static
            rgb = bg_rgb * (1.0 - alpha) + fg_rgb * alpha

        res = np.concatenate([np.clip(rgb, 0, 255), np.full((ch, cw, 1), 255.0)], axis=-1).astype(np.uint8)
        out.append(Image.fromarray(res, mode="RGBA"))

    return out


def overlay_text_and_watermark(
    frames: List[Image.Image],
    title: Optional[str] = None,
    subtitle: Optional[str] = None,
    watermark: Optional[str] = None,
    text_style: str = "glow",
    text_pos: str = "bottom",
    text_color: str = "#ffffff",
    glow_color: str = "#66c0f4",
    font_path: Optional[str] = None,
    title_size: Optional[int] = None,
    spec: Optional[ShowcaseSpec] = None,
) -> List[Image.Image]:
    """Render title, subtitle, and subtle Steam ID watermark onto showcase frames."""
    if not title and not subtitle and not watermark:
        return frames

    n = len(frames)
    w, h = frames[0].size
    t_rgb = parse_hex_color(text_color, (255, 255, 255))
    g_rgb = parse_hex_color(glow_color, (102, 192, 244))

    # For 2-piece artwork showcase, center primary text inside the 506px main column rather than across the 9px gap
    sx = (w / float(spec.canvas_width)) if (spec and spec.canvas_width > 0) else 1.0
    text_box_w = int(round(spec.slices[0].width * sx)) if (spec and spec.key in ("artwork", "screenshot")) else w
    t_size = title_size or max(20, int(round(text_box_w * 0.068)))
    sub_size = max(14, int(round(t_size * 0.52)))
    wm_size = max(11, int(round(w * 0.020)))

    f_title = load_font(t_size, font_path)
    f_sub = load_font(sub_size, font_path)
    f_wm = load_font(wm_size, font_path)

    out: List[Image.Image] = []
    for idx, frame in enumerate(frames):
        phase = idx / max(1, n)
        pulse = 0.5 + 0.5 * math.sin(2.0 * math.pi * phase)

        canvas = frame.convert("RGBA")
        txt_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d_txt = ImageDraw.Draw(txt_layer)
        d_glow = ImageDraw.Draw(glow_layer)

        # Determine displayed title string (for typewriter effect)
        shown_title = title or ""
        if title and text_style == "typewriter" and n > 1:
            # Reveal over first 60% of loop, hold 35%, blink cursor
            progress = min(1.0, phase / 0.60)
            chars = max(1, int(round(len(title) * progress)))
            cursor = "_" if (idx % max(2, n // 8) < max(1, n // 16)) else " "
            shown_title = title[:chars] + (cursor if progress < 0.98 else "")

        opacity_scale = 1.0
        if text_style == "fade":
            opacity_scale = 0.55 + 0.45 * pulse

        alpha_main = int(round(245 * opacity_scale))
        alpha_sub = int(round(210 * opacity_scale))
        alpha_glow = int(round((110 + 110 * pulse) * opacity_scale)) if text_style == "glow" else int(round(120 * opacity_scale))

        if shown_title or subtitle:
            # Measure block height
            lines: List[Tuple[str, ImageFont.ImageFont, int]] = []
            if shown_title:
                lines.append((shown_title, f_title, alpha_main))
            if subtitle:
                lines.append((subtitle, f_sub, alpha_sub))

            bboxes = [d_txt.textbbox((0, 0), s, font=fnt) for s, fnt, _ in lines]
            heights = [b[3] - b[1] for b in bboxes]
            widths = [b[2] - b[0] for b in bboxes]
            line_gap = max(6, int(t_size * 0.28))
            total_h = sum(heights) + line_gap * max(0, len(lines) - 1)

            margin_x = 24
            margin_y = max(28, int(h * 0.06))
            if text_pos == "top":
                cur_y = margin_y
            elif text_pos == "center":
                cur_y = (h - total_h) // 2
            else:  # bottom / bottom-left / bottom-right
                cur_y = h - total_h - margin_y - (18 if watermark else 0)

            for (s, fnt, a_val), tw, th in zip(lines, widths, heights):
                if text_pos == "bottom-left":
                    tx = margin_x
                elif text_pos == "bottom-right":
                    tx = max(margin_x, text_box_w - tw - margin_x)
                else:
                    tx = (text_box_w - tw) // 2

                # Soft shadow / glow
                if text_style == "glitch" and (idx % max(5, n // 4) == 0):
                    d_txt.text((tx - 3, cur_y), s, font=fnt, fill=(255, 50, 120, alpha_main))
                    d_txt.text((tx + 3, cur_y), s, font=fnt, fill=(40, 230, 255, alpha_main))
                else:
                    d_glow.text((tx, cur_y), s, font=fnt, fill=(*g_rgb, alpha_glow))
                    # Dark crisp outline for readability over bright scenes
                    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 2)):
                        d_txt.text((tx + dx, cur_y + dy), s, font=fnt, fill=(0, 0, 0, int(a_val * 0.72)))

                d_txt.text((tx, cur_y), s, font=fnt, fill=(*t_rgb, a_val))
                cur_y += th + line_gap

        if watermark:
            wb = d_txt.textbbox((0, 0), watermark, font=f_wm)
            ww, wh = wb[2] - wb[0], wb[3] - wb[1]
            wx = max(10, (text_box_w - ww) // 2)
            wy = h - wh - 10
            d_txt.text((wx + 1, wy + 1), watermark, font=f_wm, fill=(0, 0, 0, 150))
            d_txt.text((wx, wy), watermark, font=f_wm, fill=(235, 240, 250, 170))

            # Optional vertical watermark on 100px side panel for 2-piece showcases
            if spec and spec.key in ("artwork", "screenshot") and len(spec.slices) >= 2:
                side = spec.slices[1]
                side_x = int(round(side.x * sx))
                side_w = max(1, int(round(side.width * sx)))
                wm_img = Image.new("RGBA", (ww + 8, wh + 8), (0, 0, 0, 0))
                dw = ImageDraw.Draw(wm_img)
                dw.text((5, 5), watermark, font=f_wm, fill=(0, 0, 0, 130))
                dw.text((4, 4), watermark, font=f_wm, fill=(235, 240, 250, 150))
                rot = wm_img.rotate(90, expand=True)
                rx = max(0, min(w - rot.width, side_x + (side_w - rot.width) // 2))
                ry = max(12, h - rot.height - 14)
                txt_layer.alpha_composite(rot, (rx, ry))

        if text_style in ("glow", "fade", "typewriter", "static"):
            glow_blur = glow_layer.filter(ImageFilter.GaussianBlur(radius=6 if text_style == "glow" else 3))
            canvas = Image.alpha_composite(canvas, glow_blur)
        canvas = Image.alpha_composite(canvas, txt_layer)
        out.append(canvas)

    return out


def slice_frames_for_showcase(frames: List[Image.Image], spec: ShowcaseSpec) -> Dict[str, List[Image.Image]]:
    """Slice full-canvas frames into the exact Steam showcase pieces defined in `spec`."""
    cw, ch = frames[0].size
    if cw != spec.canvas_width:
        raise ValueError(f"画布宽度 {cw}px 与展柜 {spec.key} 所需宽度 {spec.canvas_width}px 不一致")

    result: Dict[str, List[Image.Image]] = {s.name: [] for s in spec.slices}
    for f in frames:
        for s in spec.slices:
            result[s.name].append(f.crop((s.x, 0, s.x + s.width, ch)))
    return result


def grade_frames(
    frames: List[Image.Image],
    brightness: float = 0.0,
    contrast: float = 0.0,
    saturation: float = 0.0,
    temperature: float = 0.0,
) -> List[Image.Image]:
    """Alpha-preserving color grading (`-50..+50` per channel) for foreground/showcase tone matching."""
    b = max(-50.0, min(50.0, float(brightness or 0.0)))
    c = max(-50.0, min(50.0, float(contrast or 0.0)))
    s = max(-50.0, min(50.0, float(saturation or 0.0)))
    t = max(-50.0, min(50.0, float(temperature or 0.0)))
    if not frames or (abs(b) < 1e-4 and abs(c) < 1e-4 and abs(s) < 1e-4 and abs(t) < 1e-4):
        return frames

    b_shift = b * 1.4  # -70..+70 luminance offset
    c_gain = 1.0 + (c / 65.0)  # ~0.23..1.77 contrast multiplier
    s_gain = max(0.0, 1.0 + (s / 50.0))  # 0.0 (grayscale)..2.0 (vivid)
    # Warm (+t) boosts R and reduces B; Cool (-t) boosts B and reduces R
    r_gain = 1.0 + (t / 140.0)
    g_gain = 1.0 + (t / 420.0)
    b_gain = 1.0 - (t / 130.0)

    cache: Dict[int, Image.Image] = {}
    out: List[Image.Image] = []
    for f in frames:
        fid = id(f)
        if fid in cache:
            out.append(cache[fid])
            continue
        rgba = f.convert("RGBA")
        arr = np.asarray(rgba, dtype=np.float32)
        rgb = arr[..., :3]
        if abs(b) >= 1e-4:
            rgb = rgb + b_shift
        if abs(c) >= 1e-4:
            rgb = (rgb - 127.5) * c_gain + 127.5
        if abs(s) >= 1e-4:
            lum = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2])[..., None]
            rgb = lum + (rgb - lum) * s_gain
        if abs(t) >= 1e-4:
            rgb = np.stack([rgb[..., 0] * r_gain, rgb[..., 1] * g_gain, rgb[..., 2] * b_gain], axis=-1)
        res = np.empty_like(arr, dtype=np.uint8)
        res[..., :3] = np.clip(rgb, 0.0, 255.0).astype(np.uint8)
        res[..., 3] = arr[..., 3].astype(np.uint8)
        graded = Image.fromarray(res, mode="RGBA")
        cache[fid] = graded
        out.append(graded)
    return out
