"""Animated vinyl record covers + Steam Favorite Guide packaging & auto-upload."""

from __future__ import annotations

import html
import json
import math
import shutil
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .gif_encoder import encode_steam_gif, gif_delays
from .media import load_media

VINYL_STYLES = ("clean", "grooves", "tonearm", "pulse")
VINYL_MAX_BYTES = 2 * 1024 * 1024  # Steam Guide branding image hard limit (2,097,152 bytes)
VINYL_TARGET_MB = 1.95
VINYL_PROGRESS_BAR = "━━●━━━━━━━━━━━━━━━━━━━━━━━"


def format_guide_title(title: Optional[str], artist: Optional[str]) -> str:
    """Format the Steam Guide headline shown above the Favorite Guide showcase description."""
    t = (title or "").strip()
    a = (artist or "").strip()
    if t and a:
        return f"{t} - {a}"
    return t or a or "♫"


def player_text(title, artist, lyrics, length):
    """Build Steam Favorite Guide description text (lyrics + monochrome bar + controls).

    Title and artist are placed in the Steam Guide title (`format_guide_title`) rather than
    repeated inside the description, and Braille blanks (U+2800) preserve control spacing
    under Steam's HTML whitespace folding while monochrome glyphs avoid blue emoji boxes.
    """
    _ = (title, artist)
    dur = (length or "").strip() or "03:30"
    sp = "\u2800"
    lyric_lines = [ln.strip() for ln in (lyrics or "").splitlines() if ln.strip()]
    controls = f"◄◄{sp}❚❚{sp}►►{sp * 3}00:00 / {dur}{sp * 2}♪"
    return "\n".join([*lyric_lines, VINYL_PROGRESS_BAR, controls])


def _extract_accent_rgb(im: Image.Image) -> Tuple[int, int, int]:
    """Sample a vivid accent color from the cover artwork for the audio-wave halo."""
    small = im.convert("RGB").resize((48, 48), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32).reshape(-1, 3)
    cmax = arr.max(axis=1)
    cmin = arr.min(axis=1)
    sat = (cmax - cmin) / np.maximum(cmax, 1.0)
    lum = 0.299 * arr[:, 0] + 0.587 * arr[:, 1] + 0.114 * arr[:, 2]
    score = sat * np.clip(lum / 180.0, 0.25, 1.15)
    top_idx = np.argsort(score)[-24:]
    rgb = np.median(arr[top_idx], axis=0)
    # Boost brightness/saturation gently so the neon ring reads crisply against dark Steam UI
    r, g, b = float(rgb[0]), float(rgb[1]), float(rgb[2])
    peak = max(r, g, b, 1.0)
    if peak < 150.0:
        scale = 205.0 / peak
        r, g, b = min(255.0, r * scale), min(255.0, g * scale), min(255.0, b * scale)
    if max(r, g, b) - min(r, g, b) < 28.0:
        return (232, 76, 110)  # tasteful warm coral fallback for monochrome covers
    return (int(round(r)), int(round(g)), int(round(b)))


def _build_tonearm_overlay(side: int) -> Image.Image:
    """Render a crisp 2x anti-aliased metallic turntable tonearm resting on the top-right of the record."""
    layer = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    shadow_layer = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    s = float(side)

    px, py = s * 0.875, s * 0.135  # pivot center
    elbow_x, elbow_y = s * 0.845, s * 0.445
    tip_x, tip_y = s * 0.725, s * 0.615
    arm_w = max(4, int(round(s * 0.022)))

    # Soft cast shadow underneath the arm
    sd = ImageDraw.Draw(shadow_layer)
    sh_dx, sh_dy = s * 0.012, s * 0.018
    sd.line([(px + sh_dx, py + sh_dy), (elbow_x + sh_dx, elbow_y + sh_dy), (tip_x + sh_dx, tip_y + sh_dy)],
            fill=(0, 0, 0, 125), width=arm_w + 4, joint="curve")
    piv_r = s * 0.068
    sd.ellipse([px - piv_r + sh_dx, py - piv_r + sh_dy, px + piv_r + sh_dx, py + piv_r + sh_dy], fill=(0, 0, 0, 130))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(2.0, s * 0.012)))
    layer.alpha_composite(shadow_layer)

    d = ImageDraw.Draw(layer)
    # Pivot mount base (matte obsidian ring + brushed silver hub)
    d.ellipse([px - piv_r, py - piv_r, px + piv_r, py + piv_r],
              fill=(24, 27, 34, 250), outline=(140, 150, 168, 220), width=max(2, int(round(s * 0.005))))
    inner_r = piv_r * 0.62
    d.ellipse([px - inner_r, py - inner_r, px + inner_r, py + inner_r],
              fill=(212, 220, 232, 255), outline=(92, 102, 118, 255), width=max(1, int(round(s * 0.004))))
    screw_r = piv_r * 0.24
    d.ellipse([px - screw_r, py - screw_r, px + screw_r, py + screw_r], fill=(42, 46, 56, 255))

    # Metallic tonearm tube (base + crisp highlight)
    d.line([(px, py), (elbow_x, elbow_y), (tip_x, tip_y)], fill=(198, 206, 218, 255), width=arm_w, joint="curve")
    d.line([(px - 1, py - 1), (elbow_x - 1, elbow_y - 1), (tip_x - 1, tip_y - 1)],
           fill=(244, 248, 255, 220), width=max(2, arm_w // 3), joint="curve")

    # Angled cartridge / headshell resting on the grooves
    ang = math.atan2(tip_y - elbow_y, tip_x - elbow_x)
    ca, sa = math.cos(ang), math.sin(ang)
    hw, hh = s * 0.044, s * 0.025
    pts = []
    for lx, ly in ((-hw * 0.35, -hh), (hw, -hh * 0.85), (hw, hh * 0.85), (-hw * 0.35, hh)):
        pts.append((tip_x + lx * ca - ly * sa, tip_y + lx * sa + ly * ca))
    d.polygon(pts, fill=(30, 34, 42, 255), outline=(228, 234, 244, 235))
    # Subtle coral stylus accent dot
    dot_x, dot_y = tip_x + hw * 0.45 * ca, tip_y + hw * 0.45 * sa
    dot_r = max(2.0, s * 0.008)
    d.ellipse([dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r], fill=(232, 76, 79, 255))
    return layer


def render_records(covers, size, count, reverse=False, style="clean"):
    """Rotate a full-face cover under a fixed vinyl sheen. Only the outside is transparent.

    Styles:
      - clean:   default full-face spinning vinyl cover with subtle sheen.
      - grooves: deeper pressed-LP concentric grooves, dual specular sheen & beveled dark rim.
      - tonearm: grooves + stationary brushed-metal turntable tonearm resting on the spinning disc.
      - pulse:   grooves + seamless animated audio-wave breathing neon ring around the outer rim.
    """
    if not covers or not 96 <= size <= 600 or count < 2:
        raise ValueError("Invalid vinyl parameters")
    style = (style or "clean").strip().lower()
    if style not in VINYL_STYLES:
        raise ValueError(f"不支持的黑胶样式: {style}（可选: {', '.join(VINYL_STYLES)}）")

    side = size * 2
    axis = (np.arange(side, dtype=np.float32) + .5 - size) / size
    x, y = axis[None, :], axis[:, None]
    radius = np.hypot(x, y)
    angle = np.arctan2(y, x)

    disc_r = 0.88 if style == "pulse" else 1.0
    norm_r = radius / disc_r
    mask = Image.fromarray((norm_r <= 1.0).astype(np.uint8) * 255)

    if style == "clean":
        outer = np.clip((norm_r - .55) / .45, 0, 1)
        grooves = outer * (10 + 9 * np.cos(norm_r * size * np.pi / 2))
        shadow = Image.fromarray(np.where(norm_r > .989, 165, grooves).astype(np.uint8))
        shine = np.maximum(0, np.cos(2 * (angle + .88))) ** 10
        sheen = Image.fromarray((shine * outer * 60).astype(np.uint8))
    else:
        # Pressed studio LP micro-grooves + crisp beveled vinyl rim + dual warm specular sweep
        outer = np.clip((norm_r - .38) / .62, 0, 1)
        fine = 16 + 15 * np.cos(norm_r * size * np.pi * 0.85) + 6 * np.cos(norm_r * size * np.pi * 0.28)
        grooves = outer * np.clip(fine, 0, 55)
        rim = np.where(norm_r > .972, 195, np.where(norm_r > .948, grooves + 42, grooves))
        shadow = Image.fromarray(np.clip(rim, 0, 215).astype(np.uint8))
        shine_a = np.maximum(0, np.cos(2 * (angle + .84))) ** 10
        shine_b = np.maximum(0, np.cos(2 * (angle - .68))) ** 14
        sheen = Image.fromarray(np.clip((shine_a * 88 + shine_b * 34) * np.clip((norm_r - .25) / .75, 0, 1), 0, 120).astype(np.uint8))

    tonearm_overlay = _build_tonearm_overlay(side) if style == "tonearm" else None
    accent_rgb = _extract_accent_rgb(covers[0]) if style == "pulse" else (232, 76, 110)

    direction = 1 if reverse else -1
    last_source = None
    cover = None
    for i in range(count):
        source = covers[i % len(covers)]
        if source is not last_source:
            artwork = ImageOps.fit(source.convert("RGBA"), (side, side), Image.Resampling.LANCZOS)
            cover = Image.new("RGB", (side, side), "#17181b")
            cover.paste(artwork, mask=artwork.getchannel("A"))
            if style == "pulse":
                # Scale artwork cleanly inside the inset disc so none of the subject gets clipped by the halo ring
                inner_px = max(2, int(round(side * disc_r)))
                inner_art = cover.resize((inner_px, inner_px), Image.Resampling.LANCZOS)
                padded = Image.new("RGB", (side, side), "#17181b")
                off = (side - inner_px) // 2
                padded.paste(inner_art, (off, off))
                cover = padded
            last_source = source

        frame = cover.rotate(direction * 360 * i / count, resample=Image.Resampling.BICUBIC)
        frame.paste("black", mask=shadow)
        frame.paste("white", mask=sheen)
        frame.putalpha(mask)

        if style == "pulse":
            phase = 2.0 * math.pi * i / count
            # Seamless harmonic audio-wave outer halo (strictly 0 outside radius 0.995 -> transparent corners)
            wave = (
                0.022 * np.sin(8.0 * angle + phase * 2.0)
                + 0.014 * np.cos(14.0 * angle - phase * 3.0)
                + 0.012 * math.sin(phase)
            )
            ring_r = 0.915 + wave
            dist = np.abs(radius - ring_r)
            halo_alpha = np.exp(-((dist / 0.028) ** 2)) * 185.0
            halo_alpha = np.where((radius >= disc_r - 0.01) & (radius <= 0.995), halo_alpha, 0.0)
            # Crisp thin inner rim highlight
            rim_hi = np.exp(-(((radius - disc_r) / 0.010) ** 2)) * 140.0
            halo_alpha = np.clip(halo_alpha + np.where(radius <= 0.995, rim_hi, 0.0), 0, 230).astype(np.uint8)
            halo = Image.new("RGBA", (side, side), (*accent_rgb, 0))
            halo.putalpha(Image.fromarray(halo_alpha, mode="L"))
            # Composite halo under/around the disc cleanly while keeping outer corners strictly alpha=0
            base = Image.new("RGBA", (side, side), (0, 0, 0, 0))
            base.alpha_composite(halo)
            base.alpha_composite(frame)
            frame = base
        elif tonearm_overlay is not None:
            frame.alpha_composite(tonearm_overlay)

        yield frame.resize((size, size), Image.Resampling.LANCZOS)


def cmd_vinyl(args):
    if not (1 <= args.duration <= 15 and 6 <= args.fps <= 30 and 96 <= args.size <= 600):
        raise ValueError("黑胶支持 1–15 秒、6–30 FPS、96–600 px")
    style = getattr(args, "vinyl_style", "clean") or "clean"
    if style not in VINYL_STYLES:
        raise ValueError(f"不支持的黑胶样式: {style}")

    count = min(360, round(args.duration * args.fps))
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cache_dir = out / "_cache"
    print("[1/5] 读取唱片封面", flush=True)
    clip = load_media(args.input, cache_dir=cache_dir, start=args.start, duration=args.duration,
                      fps=count / args.duration, max_width=args.size * 2, max_frames=count, proxy=args.proxy)

    frames_in = clip.frames
    # Optional color grading (shared with Feature 5)
    b_val = float(getattr(args, "brightness", 0.0) or 0.0)
    c_val = float(getattr(args, "contrast", 0.0) or 0.0)
    s_val = float(getattr(args, "saturation", 0.0) or 0.0)
    t_val = float(getattr(args, "temperature", 0.0) or 0.0)
    if any(abs(v) > 1e-4 for v in (b_val, c_val, s_val, t_val)):
        from .compositor import grade_frames
        frames_in = grade_frames(frames_in, brightness=b_val, contrast=c_val, saturation=s_val, temperature=t_val)

    print(f"[3/5] 生成旋转唱片 (style={style})", flush=True)
    frames = list(render_records(frames_in, args.size, count, args.reverse, style=style))
    print("[4/5] GIF (<=2MB Steam 指南封面规范)", flush=True)
    dither_mode = getattr(args, "dither", "sierra") or "sierra"
    res = encode_steam_gif(frames, out / "record.gif", fps=count / args.duration, target_mb=VINYL_TARGET_MB,
                           has_transparency=True, patch_tail=False, exact_loop_seconds=args.duration,
                           dither_mode=dither_mode)
    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)
    expected_cs = max(res.frame_count * 2, round(args.duration * 100))
    if sum(gif_delays(res.path)) != expected_cs:
        raise ValueError("唱片时长校验失败")

    within_2mb = res.size_bytes <= VINYL_MAX_BYTES
    text = player_text(args.title, args.artist, args.lyrics, args.length)
    guide_title = format_guide_title(args.title, args.artist)
    (out / "player.txt").write_text(text, encoding="utf-8")
    (out / "preview.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Vinyl Showcase Preview</title><style>'
        'body{margin:8vh auto;background:#16202d;color:#c6d4df;max-width:652px;font:13px/1.55 Arial,"Motiva Sans",system-ui,sans-serif;padding:0 16px}'
        '.hdr{background:rgba(255,255,255,.06);padding:8px 12px;font-size:15px;color:#fff;border-radius:4px 4px 0 0}'
        'article{display:flex;gap:14px;background:rgba(0,0,0,.35);padding:14px;align-items:flex-start;border-radius:0 0 4px 4px}'
        '.disc{width:160px;height:160px;flex:none;background:rgba(0,0,0,.32);display:block;object-fit:contain}'
        '.col{flex:1;min-width:0;max-width:430px}'
        '.title{font-size:24px;font-weight:300;color:#fff;line-height:1.22;overflow:hidden;text-overflow:ellipsis}'
        '.author{color:#8f98a0;font-size:12px;margin:2px 0 8px}'
        '.meta{display:flex;justify-content:space-between;align-items:center;color:#8f98a0;font-size:12px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid rgba(255,255,255,.06)}'
        '.desc{white-space:normal;overflow-wrap:anywhere;color:#acb2b8;font-size:13px;line-height:1.65}'
        '</style>'
        '<div class="hdr">收藏的指南 / Favorite Guide</div>'
        '<article><img class="disc" src="record.gif" alt="Vinyl">'
        '<div class="col">'
        '<div class="title">' + html.escape(guide_title) + '</div>'
        '<div class="author">创建者 - Steam</div>'
        '<div class="meta"><span>Steam</span><span>☆☆☆☆☆ 0 个评分</span></div>'
        '<div class="desc">' + html.escape(text) + '</div>'
        '</div></article>',
        encoding="utf-8")
    manifest = {
        "mode": "vinyl",
        "style": "full",
        "vinyl_style": style,
        "guide_title": guide_title,
        "song_title": (args.title or "").strip(),
        "artist": (args.artist or "").strip(),
        "guide_appid": "753",
        "max_mb": 2.0,
        "player": text,
        "files": [{
            "name": res.path.name, "width": res.width, "height": res.height, "frames": res.frame_count,
            "fps": res.fps, "colors": res.colors, "size_bytes": res.size_bytes, "size_mb": round(res.size_mb, 3),
            "within_2mb": within_2mb, "within_5mb": within_2mb, "tail_patched": False,
        }],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    args._json_data = {"out_dir": str(out), "manifest": manifest}
    print(f"[5/5] {res.path} · {res.size_mb:.2f} MB", flush=True)
    if not within_2mb:
        args._json_data.update(error_code="OVER_2MB", error="Steam 指南封面不能超过 2 MB，请缩小唱片尺寸或降低帧率")
        return 1

    if getattr(args, "upload", False) or getattr(args, "auto_equip", False):
        from .uploader import upload_showcase_dir
        uploaded = upload_showcase_dir(
            out_dir=out,
            mode="vinyl",
            blank_title=False,
            custom_title=guide_title,
            open_showcase_editor=not getattr(args, "auto_equip", False),
            headless=True if getattr(args, "headless", False) else None,
            auto_equip=bool(getattr(args, "auto_equip", False)),
            equip_slot=getattr(args, "equip_slot", None),
            proxy=getattr(args, "proxy", None),
        )
        args._json_data["uploaded"] = uploaded
    return 0
