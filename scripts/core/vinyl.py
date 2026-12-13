"""Local animated record covers for the single collected-guide card."""

from __future__ import annotations

import html
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .gif_encoder import encode_steam_gif, gif_delays
from .media import load_media


def player_text(title, artist, lyrics, length):
    return "\n".join(line for line in (
        (title or "").strip(), (artist or "").strip(), (lyrics or "").strip(), "━━●━━━━━━━━━━━━━━━━━━",
        "⏮   Ⅱ   ⏭      00:00 / " + ((length or "").strip() or "03:30") + "     ♫",
    ) if line)


def render_records(covers, size, count, reverse=False):
    """Rotate a full-face cover under a fixed vinyl sheen. Only the outside is transparent."""
    if not covers or not 96 <= size <= 600 or count < 2:
        raise ValueError("Invalid vinyl parameters")
    side = size * 2
    axis = (np.arange(side, dtype=np.float32) + .5 - size) / size
    x, y = axis[None, :], axis[:, None]
    radius = np.hypot(x, y)
    mask = Image.fromarray((radius <= 1).astype(np.uint8) * 255)
    # Keep the center clear and fade the grooves in towards the outer edge.
    outer = np.clip((radius - .55) / .45, 0, 1)
    grooves = outer * (10 + 9 * np.cos(radius * size * np.pi / 2))
    shadow = Image.fromarray(np.where(radius > .989, 165, grooves).astype(np.uint8))
    shine = np.maximum(0, np.cos(2 * (np.arctan2(y, x) + .88))) ** 10
    sheen = Image.fromarray((shine * outer * 60).astype(np.uint8))
    direction = 1 if reverse else -1
    last_source = None
    for i in range(count):
        source = covers[i % len(covers)]
        if source is not last_source:
            artwork = ImageOps.fit(source.convert("RGBA"), (side, side), Image.Resampling.LANCZOS)
            cover = Image.new("RGB", (side, side), "#17181b")
            cover.paste(artwork, mask=artwork.getchannel("A"))
            last_source = source
        frame = cover.rotate(direction * 360 * i / count, resample=Image.Resampling.BICUBIC)
        frame.paste("black", mask=shadow)
        frame.paste("white", mask=sheen)
        frame.putalpha(mask)
        yield frame.resize((size, size), Image.Resampling.LANCZOS)


def cmd_vinyl(args):
    if not (1 <= args.duration <= 15 and 6 <= args.fps <= 30 and 96 <= args.size <= 600):
        raise ValueError("黑胶支持 1–15 秒、6–30 FPS、96–600 px")
    count = min(360, round(args.duration * args.fps))
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cache_dir = out / "_cache"
    print("[1/5] 读取唱片封面", flush=True)
    clip = load_media(args.input, cache_dir=cache_dir, start=args.start, duration=args.duration,
                      fps=count / args.duration, max_width=args.size * 2, max_frames=count, proxy=args.proxy)
    print("[3/5] 生成旋转唱片", flush=True)
    frames = list(render_records(clip.frames, args.size, count, args.reverse))
    print("[4/5] GIF", flush=True)
    res = encode_steam_gif(frames, out / "record.gif", fps=count / args.duration, has_transparency=True,
                           patch_tail=False, exact_loop_seconds=args.duration)
    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)
    expected_cs = max(res.frame_count * 2, round(args.duration * 100))
    if sum(gif_delays(res.path)) != expected_cs:
        raise ValueError("唱片时长校验失败")
    text = player_text(args.title, args.artist, args.lyrics, args.length)
    (out / "player.txt").write_text(text, encoding="utf-8")
    (out / "preview.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Vinyl</title><style>'
        'body{margin:10vh auto;background:#16212e;color:#ddd;max-width:680px;font:16px system-ui}'
        'article{display:flex;gap:22px;background:#111a24;padding:18px;align-items:center}'
        'pre{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7;min-width:0}</style>'
        '<article><img width="164" src="record.gif" alt="Vinyl"><pre>' + html.escape(text) + '</pre></article>',
        encoding="utf-8")
    manifest = {"mode": "vinyl", "style": "full", "player": text, "files": [{
        "name": res.path.name, "width": res.width, "height": res.height, "frames": res.frame_count,
        "fps": res.fps, "colors": res.colors, "size_bytes": res.size_bytes, "size_mb": round(res.size_mb, 3),
        "within_5mb": res.within_limit, "tail_patched": False,
    }]}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    args._json_data = {"out_dir": str(out), "manifest": manifest}
    print(f"[5/5] {res.path} · {res.size_mb:.2f} MB", flush=True)
    if not res.within_limit:
        args._json_data.update(error_code="OVER_5MB", error="请缩小唱片或缩短周期")
        return 1
    return 0
