#!/usr/bin/env python3
"""Steam Animated Showcase Builder CLI.

Supports:
  - Featured Artwork Showcase (630px wide)
  - Artwork Showcase (506 + 9 + 100 = 615px, 2-piece)
  - Screenshot Showcase (506 + 9 + 100 = 615px, 2-piece)
  - Workshop Showcase (766px or 774px, 5-piece with optional 100px transparent pad + height patch)
  - Steam static/animated profile background seamless fusion + Bresenham loop sync + frosted glass
  - Foreground cutout/blending (alpha / lighten / screen / auto-dark / chroma)
  - Built-in seamless procedural effects + custom Python effect plugins (--custom-effect)
  - Text/subtitle/Steam ID watermark overlay
  - Automatic <5MB GIF compression + 0x3B->0x21 hex patch + offline Steam HTML preview
"""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# Ensure local `core` package imports cleanly regardless of CWD
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from PIL import Image

from core import __version__
from core.batch import run_batch
from core.compositor import (
    composite_foreground_frames,
    extract_avatar_frames,
    extract_bg_showcase_frames,
    fit_image_to_canvas,
    grade_frames,
    normalize_bg_frame_for_steam,
    overlay_text_and_watermark,
    slice_frames_for_showcase,
)
from core.effects import (
    BUILTIN_EFFECTS,
    EffectContext,
    apply_effect_pipeline,
    discover_user_effects,
    resolve_user_effects_dir,
)
from core.gif_encoder import (
    EncodeResult, encode_steam_gif, gif_delays, inspect_gif_binary, patch_gif_file, shared_timeline,
)
from core.points_shop import search_points_shop_backgrounds
from core.upscaler import find_existing_sr_model, upscale_frames
from core.vinyl import VINYL_STYLES, cmd_vinyl
from core.media import (
    VIDEO_EXTS,
    apply_loop_mode,
    find_best_loop_segment,
    find_ffmpeg,
    find_gifsicle,
    interpolate_clip_fps,
    load_media,
    probe_video_info,
    resample_clip_fps,
    resolve_input_source,
    stabilize_video_clip,
)
from core.preview import generate_preview_html, generate_waterfall_overview_html
from core.specs import DEFAULT_TARGET_MB, ShowcaseSpec, get_spec, resolve_calibrated_bg_coords
from core.steam_bg_resolver import is_steam_bg_page_url, resolve_steam_bg_url
from core.uploader import (
    check_steam_session,
    equip_showcase_dir,
    fetch_current_profile_background,
    list_steam_showcase_slots,
    login_steam_account,
    logout_steam_account,
    preflight_steam_upload,
    upload_showcase_dir,
)


def _parse_effect_opts(kv_list: Optional[List[str]], json_str: Optional[str]) -> Dict[str, Any]:
    params: Dict[str, Any] = {}
    if json_str:
        params.update(json.loads(json_str))
    for item in kv_list or []:
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        k, v = k.strip(), v.strip()
        if v.lower() in ("true", "yes", "on"):
            params[k] = True
        elif v.lower() in ("false", "no", "off"):
            params[k] = False
        else:
            try:
                params[k] = int(v) if v.isdigit() or (v.startswith("-") and v[1:].isdigit()) else float(v)
            except ValueError:
                params[k] = v
    return params


def _encode_single_slice(
    slice_name: str,
    slice_frames: List[Image.Image],
    out_dir: Path,
    spec: ShowcaseSpec,
    is_static_export: bool,
    target_fps: float,
    exact_loop_seconds: Optional[float],
    args: argparse.Namespace,
    locked_fps: Optional[float] = None,
    delays=None,
    strict_lock=False,
) -> EncodeResult:
    target_bytes = int(args.target_mb * 1024 * 1024)
    # For non-workshop/non-guide static exports, save lossless 24-bit PNG (fallback JPG if > target_mb)
    if is_static_export and spec.key not in ("workshop", "guide"):
        png_path = out_dir / f"{slice_name}.png"
        im_rgb = slice_frames[0].convert("RGB")
        im_rgb.save(png_path, format="PNG", optimize=True)
        out_path = png_path
        fmt_label = "PNG-24bit"
        if out_path.stat().st_size > target_bytes:
            jpg_path = out_dir / f"{slice_name}.jpg"
            im_rgb.save(jpg_path, format="JPEG", quality=94, optimize=True)
            png_path.unlink(missing_ok=True)
            out_path = jpg_path
            fmt_label = "JPG-94"
        sz = out_path.stat().st_size
        return EncodeResult(
            path=out_path,
            width=im_rgb.width,
            height=im_rgb.height,
            frame_count=1,
            fps=0.0,
            colors=16777216,
            dither=fmt_label,
            size_bytes=sz,
            target_bytes=target_bytes,
            tail_patched=True,
            workshop_height_patched=False,
            used_gifsicle=False,
        )

    gif_path = out_dir / f"{slice_name}.gif"
    return encode_steam_gif(
        slice_frames,
        gif_path,
        fps=target_fps,
        target_mb=args.target_mb,
        max_colors=args.max_colors,
        exact_loop_seconds=exact_loop_seconds,
        patch_tail=not args.no_patch,
        workshop_height_pad=spec.workshop_height_pad if not args.no_workshop_pad else 0,
        motion_adaptive=args.motion_adaptive and delays is None,
        source_delays=delays,
        strict_lock=strict_lock,
        motion_threshold=args.motion_threshold,
        locked_fps=locked_fps,
        dither_mode=getattr(args, "dither", "auto") or "auto",
    )


def _encode_showcase_slices(
    frames: List[Image.Image],
    spec: ShowcaseSpec,
    out_dir: Path,
    is_static_export: bool,
    target_fps: float,
    exact_loop_seconds: Optional[float],
    args: argparse.Namespace,
) -> List[EncodeResult]:
    return _encode_panels([(out_dir, frames)], spec, is_static_export, target_fps, exact_loop_seconds, args)


def _encode_panels(rows, spec, is_static_export, target_fps, exact_loop_seconds, args):
    tasks = []
    for folder, row in rows:
        folder.mkdir(parents=True, exist_ok=True)
        sliced = slice_frames_for_showcase(row, spec)
        tasks.extend((folder, part.name, sliced[part.name]) for part in spec.slices)

    sync = len(tasks) > 1 and not is_static_export and not args.no_lock_fps
    delays = None
    if sync:
        seconds = exact_loop_seconds or len(tasks[0][2]) / target_fps
        exact_loop_seconds = seconds
        # GIF decoders clamp delays under 2 cs. Thin high-FPS sources once before scoring.
        limit = max(2, round(seconds * 100) // 2)
        if len(tasks[0][2]) > limit:
            tasks = [(folder, name, [images[k * len(images) // limit] for k in range(limit)])
                     for folder, name, images in tasks]
        if args.motion_adaptive:
            keep, delays = shared_timeline([t[2] for t in tasks], target_fps, seconds, args.motion_threshold)
            tasks = [(folder, name, [images[i] for i in keep]) for folder, name, images in tasks]
        target_fps = len(tasks[0][2]) / seconds

    def encode(index, lock=None, strict=False):
        folder, name, images = tasks[index]
        return _encode_single_slice(name, images, folder, spec, is_static_export, target_fps,
                                    exact_loop_seconds, args, lock, delays, strict)

    with ThreadPoolExecutor(max_workers=min(4, len(tasks))) as pool:
        if sync:
            main = max(range(len(tasks)), key=lambda i: tasks[i][2][0].width)
            first = encode(main)
            lock = first.frame_count / seconds
            results = list(pool.map(lambda i: first if i == main else encode(i, lock), range(len(tasks))))
            # A busier secondary panel can require a lower rate. Re-sample from
            # original indices at the common count, never from compressed GIFs.
            count = min(r.frame_count for r in results)
            while True:
                retry = [i for i, r in enumerate(results) if r.frame_count != count]
                for i, result in zip(retry, pool.map(lambda i: encode(i, count / seconds, True), retry)):
                    results[i] = result
                if all(r.size_bytes <= r.target_bytes for r in results) or count <= 2 or count / seconds <= 5:
                    break
                count = max(2, count // 2)
            timeline = gif_delays(results[0].path)
            expected_cs = max(count * 2, round(seconds * 100))
            if len(timeline) != count or sum(timeline) != expected_cs or any(
                gif_delays(r.path) != timeline for r in results[1:]
            ):
                raise ValueError("导出失败：切片时间轴不一致，请降低帧率。")
        else:
            results = list(pool.map(encode, range(len(tasks))))
    for res in results:
        if res.fps == 0.0 and res.frame_count == 1:
            print(f"  -> {res.path.name}: {res.width}x{res.height}, 静态 {res.dither}, {res.size_mb:.2f} MB [OK]")
        else:
            limit_lbl = "OVER 2MB!" if spec.key == "guide" else "OVER 5MB!"
            status = "OK" if res.within_limit else limit_lbl
            print(
                f"  -> {res.path.name}: {res.width}x{res.height}, {res.frame_count}帧 @ {res.fps}fps, "
                f"{res.colors}色, {res.size_mb:.2f} MB [{status}], tail={'0x21' if res.tail_patched else '0x3B'}"
            )
    return results


def cmd_build(args: argparse.Namespace) -> int:
    if not args.input and not args.bg:
        print("错误：必须提供 --input（主素材）或 --bg（Steam 个人资料背景）至少一项。", file=sys.stderr)
        return 2

    out_dir = Path(args.output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = out_dir / "_cache"

    if args.draft:
        args.fps = min(args.fps or 6, 6)
        args.duration = min(args.duration or 3, 3)
        args.max_frames = min(args.max_frames, 18)
        args.with_avatar = args.upload = args.auto_equip = False

    spec = get_spec(
        args.mode,
        artwork_gap=args.gap,
        workshop_width=args.workshop_width,
        workshop_pad=args.workshop_pad,
    )
    if spec.key == "guide":
        # Steam official Guide branding image hard limit is 2 MB (2,097,152 bytes)
        args.target_mb = min(float(args.target_mb), 1.95)

    effect_names = [] if args.static else [e.strip() for e in (args.effect or "").split(",") if e.strip()]
    custom_effects = [] if args.static else (args.custom_effect or [])
    effect_params = _parse_effect_opts(args.effect_opt, args.effect_json)
    eff_p3d = 0.0 if args.static else max(0.0, min(1.0, float(args.parallax_3d or 0.0)))
    eff_stab = 0.0 if args.static else max(0.0, min(1.0, float(args.stabilize or 0.0)))
    wants_animation = (not args.static) and bool(
        effect_names
        or custom_effects
        or eff_p3d > 0.0
        or (args.title and args.text_style in ("glow", "typewriter", "fade", "glitch"))
    )
    decode_max_frames = 1 if args.static else args.max_frames
    eff_start = float(args.start or 0.0)
    eff_duration = args.duration
    loop_info: Optional[dict] = None

    bg_preview_rel: Optional[str] = None
    bg_is_video = False
    avatar_preview_rel: Optional[str] = None
    exact_loop_seconds: Optional[float] = None
    bg_crop_info = None
    bg_calibration: Optional[dict] = None

    # ------------------------------------------------------------------
    # Path 1: Steam Background Seamless Alignment / Fusion (--bg)
    # ------------------------------------------------------------------
    auto_bg_meta = None
    if args.bg:
        bg_source = args.bg.strip()
        eff_glass = args.glass
        eff_glass_dark = args.glass_dark

        if bg_source.lower() == "auto" or bg_source.lower().startswith("auto:"):
            prof_url = bg_source[5:].strip() if bg_source.lower().startswith("auto:") else None
            print("[1/5] 自动探测你当前 Steam 主页背景与游戏主题参数...")
            auto_bg_meta = fetch_current_profile_background(profile_url=prof_url, proxy=args.proxy)
            if not auto_bg_meta.get("bg_url"):
                print("错误：当前 Steam 个人主页未检测到自定义背景（请先装备背景或手动传入 --bg 链接/文件）。", file=sys.stderr)
                return 2
            bg_source = auto_bg_meta["bg_url"]
            print(
                f"      已读取主页({auto_bg_meta.get('persona_name')}): "
                f"{auto_bg_meta['bg_kind']} | blur={auto_bg_meta['glass_blur']}px, dark={auto_bg_meta['glass_dark']}"
            )
            if not args.no_auto_glass and eff_glass <= 0 and auto_bg_meta["glass_blur"] > 0:
                eff_glass = auto_bg_meta["glass_blur"]
                eff_glass_dark = auto_bg_meta["glass_dark"] or eff_glass_dark
                print(f"      已自动匹配游戏主题磨砂玻璃: --glass {eff_glass} --glass-dark {eff_glass_dark}")
        elif is_steam_bg_page_url(bg_source):
            print(f"[1/5] 解析 Steam 商店/市场背景页面链接: {bg_source}")
            resolved_bg = resolve_steam_bg_url(bg_source, proxy=args.proxy)
            bg_source = resolved_bg["bg_url"]
            print(f"      已提取高清背景直链 ({resolved_bg['bg_kind']}): {bg_source}")

        print(f"[1/5] 加载 Steam 背景: {bg_source}")
        bg_clip = load_media(
            bg_source,
            cache_dir=cache_dir,
            start=eff_start,
            duration=eff_duration,
            fps=args.fps,
            max_frames=decode_max_frames,
            proxy=args.proxy,
        )
        if not args.static and len(bg_clip.frames) > 2 and args.loop_mode != "normal":
            bg_clip = apply_loop_mode(bg_clip, mode=args.loop_mode, crossfade_sec=args.crossfade_sec)

        # Copy background into output folder for preview.html
        bg_ext = bg_clip.source_path.suffix.lower()
        bg_copy = out_dir / f"_preview_bg{bg_ext}"
        if not args.draft and bg_clip.source_path.resolve() != bg_copy.resolve():
            shutil.copy2(bg_clip.source_path, bg_copy)
        bg_preview_rel = bg_copy.name
        bg_is_video = bg_ext in VIDEO_EXTS

        # If background is animated (WebM/MP4/GIF), record exact loop duration for Bresenham sync
        if len(bg_clip.frames) > 1:
            exact_loop_seconds = bg_clip.duration_sec
            target_fps = bg_clip.fps
        else:
            # Static background: synthesize frames if effects or animated foreground are present
            target_fps = float(args.fps or 15.0)

        # Live-calibrate showcase alignment from Steam profile telemetry (header height, target slot, full-width check)
        is_anim_bg = (bg_clip.source_kind == "video") or (len(bg_clip.frames) > 1)
        norm_bg0 = normalize_bg_frame_for_steam(
            bg_clip.frames[0], is_animated=is_anim_bg, render_width=args.bg_render_width
        )
        bg_calibration = resolve_calibrated_bg_coords(
            spec,
            auto_bg_meta,
            equip_slot=args.equip_slot,
            bg_x=args.bg_x,
            bg_y=args.bg_y,
            bg_dx=args.bg_dx,
            bg_dy=args.bg_dy,
            bg_height_px=norm_bg0.height,
        )
        if args.draft:
            profile = norm_bg0.convert("RGB")
            profile.thumbnail((960, 720), Image.Resampling.LANCZOS)
            profile.save(out_dir / "profile.webp", quality=80)
        if auto_bg_meta:
            hdr_h = bg_calibration["header_height"]
            hdr_d = bg_calibration["header_delta"]
            cal_src = bg_calibration["calibration_source"]
            print(
                f"      [背景对齐校准] 主页头部高度={hdr_h}px (偏移 {hdr_d:+d}px) | "
                f"目标槽位=#{bg_calibration['target_slot'] or 1} | 裁切起点 Y={bg_calibration['effective_y']}px ({cal_src})"
            )
        if norm_bg0.size != bg_clip.frames[0].size:
            print(
                f"      [背景规范缩放] 原始背景 {bg_clip.frames[0].width}x{bg_clip.frames[0].height} -> "
                f"Steam 渲染尺度 {norm_bg0.width}x{norm_bg0.height}（保证 1:1 无缝对齐）"
            )
        for warn_msg in bg_calibration.get("warnings") or []:
            print(f"      [对齐提醒] {warn_msg}")

        frames, bg_crop_info = extract_bg_showcase_frames(
            bg_clip,
            spec,
            target_height=args.height,
            bg_x=bg_calibration["bg_x"],
            bg_y=bg_calibration["bg_y"],
            glass_blur=eff_glass,
            glass_dark=eff_glass_dark,
            bg_dx=args.bg_dx,
            bg_dy=args.bg_dy,
            bg_render_width=args.bg_render_width,
        )

        # Optional aligned 164x164 avatar export
        if args.with_avatar:
            av_frames = extract_avatar_frames(bg_clip, bg_render_width=args.bg_render_width)
            if len(av_frames) == 1:
                av_path = out_dir / "avatar.png"
                av_frames[0].save(av_path)
            else:
                av_path = out_dir / "avatar.gif"
                encode_steam_gif(
                    av_frames,
                    av_path,
                    fps=bg_clip.fps,
                    target_mb=2.0,
                    exact_loop_seconds=exact_loop_seconds,
                    patch_tail=False,
                )
            avatar_preview_rel = av_path.name

        # Composite optional foreground (--fg or --input) over the aligned background
        fg_source = args.fg or args.input
        if fg_source:
            fg_start = 0.0 if (args.bg and args.fg) else eff_start
            fg_dur = eff_duration
            if args.auto_loop and not args.static and len(frames) == 1:
                loop_info = find_best_loop_segment(
                    fg_source,
                    target_duration=eff_duration or 4.0,
                    cache_dir=cache_dir,
                    proxy=args.proxy,
                )
                fg_start = loop_info["start"]
                fg_dur = loop_info["duration"]
                print(
                    f"      [自动循环] 锁定前景最佳无缝区间: {fg_start:.2f}s ~ {fg_start + fg_dur:.2f}s "
                    f"(首尾帧差={loop_info['seam_diff']})"
                )
            print(f"[2/5] 加载并合成前景素材: {fg_source} (blend={args.blend})")
            fg_clip = load_media(
                fg_source,
                cache_dir=cache_dir,
                start=fg_start,
                duration=fg_dur,
                fps=args.fps,
                max_width=512 if args.draft else max(spec.canvas_width * 2, 1280),
                max_frames=decode_max_frames,
                proxy=args.proxy,
            )
            if not args.static and len(fg_clip.frames) >= 2 and getattr(args, "smooth_interp", False) and not args.draft:
                fg_clip, ip_info = interpolate_clip_fps(fg_clip, target_fps=min(24.0, float(args.fps or 24.0)), max_frames=args.max_frames)
                if ip_info.get("applied"):
                    print(f"      [流畅补帧] 前景 {ip_info['src_fps']}fps -> {ip_info['out_fps']}fps ({ip_info['frames']} 帧)")
            upscale_mode = getattr(args, "upscale", "none") or "none"
            if upscale_mode != "none":
                eff_up = "fast" if (args.draft and upscale_mode == "ai") else upscale_mode
                up_frames = upscale_frames(
                    fg_clip.frames,
                    mode=eff_up,
                    allow_download=True if args.download_ai_model else (False if args.no_download_ai_model else None),
                    mirror=args.ai_mirror,
                    proxy=args.proxy,
                )
                if up_frames and up_frames[0].size != fg_clip.frames[0].size:
                    print(f"      [画质超分] 前景 {fg_clip.frames[0].size[0]}x{fg_clip.frames[0].size[1]} -> {up_frames[0].size[0]}x{up_frames[0].size[1]} ({eff_up})")
                    fg_clip.frames = up_frames
            b_val = float(getattr(args, "brightness", 0.0) or 0.0)
            c_val = float(getattr(args, "contrast", 0.0) or 0.0)
            s_val = float(getattr(args, "saturation", 0.0) or 0.0)
            t_val = float(getattr(args, "temperature", 0.0) or 0.0)
            if any(abs(v) > 1e-4 for v in (b_val, c_val, s_val, t_val)):
                fg_clip.frames = grade_frames(fg_clip.frames, brightness=b_val, contrast=c_val, saturation=s_val, temperature=t_val)
            if not args.static and len(fg_clip.frames) >= 3 and eff_stab > 0.0:
                fg_clip, stab_info = stabilize_video_clip(fg_clip, strength=eff_stab)
                if stab_info["applied"] > 0:
                    print(
                        f"      [前景稳像] 已锁定轻微抖动 (最大偏移={stab_info['max_shift_px']}px, 裁边={stab_info['crop_px']}px)"
                    )
            if not args.static and len(fg_clip.frames) > 2 and args.loop_mode != "normal":
                fg_clip = apply_loop_mode(fg_clip, mode=args.loop_mode, crossfade_sec=args.crossfade_sec)
            # Expand static bg to match animated fg or requested effect loop
            if len(frames) == 1 and len(fg_clip.frames) > 1:
                frames = [frames[0].copy() for _ in range(len(fg_clip.frames))]
                target_fps = fg_clip.fps
            elif len(frames) == 1 and wants_animation:
                n_syn = max(8, int(round((eff_duration or 4.0) * target_fps)))
                frames = [frames[0].copy() for _ in range(n_syn)]
            eff_lw = 0.0 if args.no_light_wrap else (
                args.light_wrap if args.light_wrap is not None else (0.32 if args.blend in ("ai", "ai-static") else 0.0)
            )
            eff_hm = 0.0 if args.no_light_wrap else (
                args.color_harmonize if args.color_harmonize is not None else (0.16 if args.blend in ("ai", "ai-static") else 0.0)
            )
            frames = composite_foreground_frames(
                frames,
                fg_clip,
                blend=args.blend,
                fg_scale=args.fg_scale,
                fg_x=args.fg_x,
                fg_y=args.fg_y,
                fg_opacity=args.fg_opacity,
                cutout_threshold=args.cutout_threshold,
                allow_ai_download=True if args.download_ai_model else (False if args.no_download_ai_model else None),
                ai_mirror=args.ai_mirror,
                light_wrap=eff_lw,
                color_harmonize=eff_hm,
                cutout_clean=args.cutout_clean,
                cutout_choke=args.cutout_choke,
                temporal_smooth=0.0 if args.no_temporal_smooth else 0.65,
                trim_fg=not args.no_trim_fg,
                parallax_3d=eff_p3d,
            )
        elif len(frames) == 1 and wants_animation:
            n_syn = max(8, int(round((eff_duration or 4.0) * target_fps)))
            frames = [frames[0].copy() for _ in range(n_syn)]

    # ------------------------------------------------------------------
    # Path 2: Standalone Video / GIF / Static Image (--input)
    # ------------------------------------------------------------------
    else:
        if args.auto_loop and not args.static:
            print(f"[1/5] 自动扫描最佳无缝循环片段: {args.input}")
            loop_info = find_best_loop_segment(
                args.input,
                target_duration=eff_duration or 4.0,
                cache_dir=cache_dir,
                proxy=args.proxy,
            )
            eff_start = loop_info["start"]
            eff_duration = loop_info["duration"]
            print(
                f"      [自动循环] 选定黄金区间: {eff_start:.2f}s ~ {eff_start + eff_duration:.2f}s "
                f"(首尾帧差={loop_info['seam_diff']}, 扫描={loop_info['analyzed_frames']}帧)"
            )
        print(f"[1/5] 加载主素材: {args.input}")
        clip = load_media(
            args.input,
            cache_dir=cache_dir,
            start=eff_start,
            duration=eff_duration,
            fps=args.fps,
            max_width=512 if args.draft else max(spec.canvas_width * 2, 1280),
            max_frames=decode_max_frames,
            proxy=args.proxy,
        )
        if not args.static and len(clip.frames) >= 2 and getattr(args, "smooth_interp", False) and not args.draft:
            clip, ip_info = interpolate_clip_fps(clip, target_fps=min(24.0, float(args.fps or 24.0)), max_frames=args.max_frames)
            if ip_info.get("applied"):
                print(f"      [流畅补帧] {ip_info['src_fps']}fps -> {ip_info['out_fps']}fps ({ip_info['frames']} 帧)")
        upscale_mode = getattr(args, "upscale", "none") or "none"
        if upscale_mode != "none":
            eff_up = "fast" if (args.draft and upscale_mode == "ai") else upscale_mode
            up_frames = upscale_frames(
                clip.frames,
                mode=eff_up,
                allow_download=True if args.download_ai_model else (False if args.no_download_ai_model else None),
                mirror=args.ai_mirror,
                proxy=args.proxy,
            )
            if up_frames and up_frames[0].size != clip.frames[0].size:
                print(f"      [画质超分] {clip.frames[0].size[0]}x{clip.frames[0].size[1]} -> {up_frames[0].size[0]}x{up_frames[0].size[1]} ({eff_up})")
                clip.frames = up_frames
        b_val = float(getattr(args, "brightness", 0.0) or 0.0)
        c_val = float(getattr(args, "contrast", 0.0) or 0.0)
        s_val = float(getattr(args, "saturation", 0.0) or 0.0)
        t_val = float(getattr(args, "temperature", 0.0) or 0.0)
        if any(abs(v) > 1e-4 for v in (b_val, c_val, s_val, t_val)):
            clip.frames = grade_frames(clip.frames, brightness=b_val, contrast=c_val, saturation=s_val, temperature=t_val)
        if not args.static and len(clip.frames) >= 3 and eff_stab > 0.0:
            clip, stab_info = stabilize_video_clip(clip, strength=eff_stab)
            if stab_info["applied"] > 0:
                print(
                    f"      [视频稳像] 已锁定轻微抖动 (最大偏移={stab_info['max_shift_px']}px, 裁边={stab_info['crop_px']}px)"
                )
        if not args.static and len(clip.frames) > 2 and args.loop_mode != "normal":
            clip = apply_loop_mode(clip, mode=args.loop_mode, crossfade_sec=args.crossfade_sec)

        src_w, src_h = clip.frames[0].size
        target_w = spec.canvas_width
        if args.height and args.height > 0:
            target_h = int(args.height)
        else:
            target_h = max(1, int(round(src_h * (target_w / src_w))))

        if len(clip.frames) == 1:
            target_fps = float(args.fps or 16.0)
            n_frames = max(8, int(round((eff_duration or 4.0) * target_fps))) if wants_animation else 1
            base_im = fit_image_to_canvas(
                clip.frames[0],
                target_w,
                target_h,
                fit=args.fit,
                focus_x=args.focus_x,
                focus_y=args.focus_y,
            )
            frames = [base_im.copy() for _ in range(n_frames)]
        else:
            if args.fps and args.fps > 0 and clip.source_kind in ("gif", "webp", "apng"):
                clip = resample_clip_fps(clip, args.fps, max_frames=args.max_frames)
            target_fps = clip.fps
            frames = [
                fit_image_to_canvas(
                    f,
                    target_w,
                    target_h,
                    fit=args.fit,
                    focus_x=args.focus_x,
                    focus_y=args.focus_y,
                )
                for f in clip.frames
            ]

        # Optional secondary foreground overlay (--fg)
        if args.fg:
            print(f"[2/5] 叠加前景素材: {args.fg} (blend={args.blend})")
            fg_clip = load_media(
                args.fg,
                cache_dir=cache_dir,
                max_width=512 if args.draft else max(spec.canvas_width * 2, 1280),
                max_frames=args.max_frames,
                proxy=args.proxy,
            )
            if len(frames) == 1 and len(fg_clip.frames) > 1:
                frames = [frames[0].copy() for _ in range(len(fg_clip.frames))]
                target_fps = fg_clip.fps
            eff_lw = 0.0 if args.no_light_wrap else (
                args.light_wrap if args.light_wrap is not None else (0.32 if args.blend in ("ai", "ai-static") else 0.0)
            )
            eff_hm = 0.0 if args.no_light_wrap else (
                args.color_harmonize if args.color_harmonize is not None else (0.16 if args.blend in ("ai", "ai-static") else 0.0)
            )
            frames = composite_foreground_frames(
                frames,
                fg_clip,
                blend=args.blend,
                fg_scale=args.fg_scale,
                fg_x=args.fg_x,
                fg_y=args.fg_y,
                fg_opacity=args.fg_opacity,
                cutout_threshold=args.cutout_threshold,
                allow_ai_download=True if args.download_ai_model else (False if args.no_download_ai_model else None),
                ai_mirror=args.ai_mirror,
                light_wrap=eff_lw,
                color_harmonize=eff_hm,
                cutout_clean=args.cutout_clean,
                cutout_choke=args.cutout_choke,
                temporal_smooth=0.0 if args.no_temporal_smooth else 0.65,
                trim_fg=not args.no_trim_fg,
                parallax_3d=eff_p3d,
            )

    # ------------------------------------------------------------------
    # Step 3: Procedural & Custom Effects + Text / Watermark
    # ------------------------------------------------------------------
    cw, ch = frames[0].size
    if args.draft:
        for frame in frames:
            frame.thumbnail((400, 480), Image.Resampling.LANCZOS)
        cw, ch = frames[0].size
    if effect_names or custom_effects:
        print(f"[3/5] 应用动态特效: builtin={effect_names}, custom={custom_effects}")
        ctx = EffectContext(
            width=cw,
            height=ch,
            fps=target_fps,
            duration=len(frames) / max(0.1, target_fps),
            spec=spec,
            params=effect_params,
        )
        frames = apply_effect_pipeline(frames, effect_names, ctx, custom_effects)
    else:
        print("[3/5] 无额外特效，跳过特效渲染")

    if args.title or args.subtitle or args.watermark:
        frames = overlay_text_and_watermark(
            frames,
            title=args.title,
            subtitle=args.subtitle,
            watermark=args.watermark,
            text_style=args.text_style,
            text_pos=args.text_pos,
            text_color=args.text_color,
            glow_color=args.glow_color,
            font_path=args.font,
            title_size=args.title_size,
            spec=spec,
        )

    # ------------------------------------------------------------------
    # Step 4: Slice + Static PNG or Auto <5MB Parallel GIF Encoding + Hex Patching
    # ------------------------------------------------------------------
    is_static_export = args.static or (len(frames) == 1)
    if is_static_export and len(frames) > 1:
        frames = [frames[0]]
    wf_rows = max(1, int(args.waterfall_rows or 1))
    wf_gap = max(0, int(args.waterfall_gap if args.waterfall_gap is not None else 66))

    # Always enforce exact centisecond loop sync across multi-piece showcases so panels never drift!
    if exact_loop_seconds is None and (len(spec.slices) > 1 or wf_rows > 1) and len(frames) > 1:
        exact_loop_seconds = len(frames) / max(0.1, target_fps)

    if args.draft:
        # Local proxy only. No external side effects, including upload and equip.
        frames = frames[:18]
        gaps = [[100 * (part.x + part.width) / spec.canvas_width, 100 * spec.gap / spec.canvas_width]
                for part in spec.slices[:-1]]
        frames[0].save(out_dir / "draft.webp", save_all=True, append_images=frames[1:],
                       duration=round(1000 / max(target_fps, 1)), loop=0, quality=88)
        manifest = {"mode": spec.key, "draft": True, "gaps": gaps,
                    "files": [{"name": "draft.webp", "width": frames[0].width, "height": frames[0].height}]}
        if args.bg:
            manifest["profile"] = "profile.webp"
        (out_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        if cache_dir.exists():
            shutil.rmtree(cache_dir, ignore_errors=True)
        args._json_data = manifest
        return 0

    if wf_rows > 1:
        if ch <= wf_gap * (wf_rows - 1) + wf_rows * 24:
            raise ValueError(
                f"画布高度 ({ch}px) 不足以切分为 {wf_rows} 排瀑布流（间距 {wf_gap}px），请提高 --height 或使用更高竖图。"
            )
        row_h = (ch - wf_gap * (wf_rows - 1)) // wf_rows
        print(
            f"[4/5] 多展柜瀑布流切片 ({wf_rows} 排 × 每排 {cw}x{row_h}px, 间距扣除={wf_gap}px, "
            f"模式={spec.key}, 上限={args.target_mb:.2f} MB)..."
        )
        all_results: List[EncodeResult] = []
        row_summaries: List[dict] = []
        rows = []
        for r_idx in range(wf_rows):
            y0 = r_idx * (row_h + wf_gap)
            row_frames = [f.crop((0, y0, cw, y0 + row_h)) for f in frames]
            subdir = f"row_{r_idx + 1}"
            row_dir = out_dir / subdir
            print(f"  [第 {r_idx + 1}/{wf_rows} 排 -> {subdir}/] Y={y0}..{y0 + row_h}")
            rows.append((row_dir, row_frames))
        encoded = _encode_panels(rows, spec, is_static_export, target_fps, exact_loop_seconds, args)
        for r_idx, (row_dir, _) in enumerate(rows):
            subdir = row_dir.name
            pieces = len(spec.slices)
            row_res = encoded[r_idx * pieces:(r_idx + 1) * pieces]
            generate_preview_html(
                out_dir=row_dir,
                spec=spec,
                results=row_res,
                profile_name=args.profile_name,
                extra_meta={"waterfall_row": r_idx + 1, "waterfall_rows": wf_rows, "waterfall_gap": wf_gap},
            )
            row_mf = json.loads((row_dir / "manifest.json").read_text(encoding="utf-8"))
            row_summaries.append({"row_index": r_idx + 1, "subdir": subdir, "files": row_mf["files"]})
            all_results.extend(row_res)

        preview_path = generate_waterfall_overview_html(
            out_dir=out_dir,
            spec=spec,
            rows=row_summaries,
            gap_px=wf_gap,
            profile_name=args.profile_name,
        )
        root_manifest = {
            "mode": spec.key,
            "title": f"{spec.title_zh} · {wf_rows}排瀑布流",
            "canvas_width": spec.canvas_width,
            "gap": spec.gap,
            "waterfall_rows": wf_rows,
            "waterfall_gap": wf_gap,
            "rows": row_summaries,
            "files": [
                {**f, "name": f"{row['subdir']}/{f['name']}"}
                for row in row_summaries
                for f in row["files"]
            ],
            "extra": {"loop_mode": args.loop_mode, "auto_loop": loop_info},
        }
        (out_dir / "manifest.json").write_text(json.dumps(root_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[5/5] 完成！{wf_rows} 排瀑布流预览页已生成: {preview_path}")
        if cache_dir.exists():
            shutil.rmtree(cache_dir, ignore_errors=True)
        args._json_data = {
            "out_dir": str(out_dir),
            "preview_html": str(preview_path),
            "manifest": root_manifest,
        }
        return 0 if all(r.within_limit for r in all_results) else 1

    print(
        f"[4/5] 切片与输出 (模式={spec.key}, {'静态高清' if is_static_export else '动态GIF'}, "
        f"画布={cw}x{ch}, 上限={args.target_mb:.2f} MB)..."
    )
    results = _encode_showcase_slices(
        frames, spec, out_dir, is_static_export, target_fps, exact_loop_seconds, args
    )

    # ------------------------------------------------------------------
    # Step 5: Offline Steam Preview HTML + Upload Cheatsheet
    # ------------------------------------------------------------------
    preview_path = generate_preview_html(
        out_dir=out_dir,
        spec=spec,
        results=results,
        bg_rel_path=bg_preview_rel,
        bg_is_video=bg_is_video,
        avatar_rel_path=avatar_preview_rel,
        profile_name=args.profile_name,
        extra_meta={
            "bg_crop": bg_crop_info,
            "bg_calibration": bg_calibration,
            "effects": effect_names,
            "custom_effects": custom_effects,
            "loop_mode": args.loop_mode,
            "auto_loop": loop_info,
        },
    )
    print(f"[5/5] 完成！预览页已生成: {preview_path}")
    print(f"      上传指引与代码: {out_dir / 'upload_guide.txt'}")
    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)

    uploaded_items = None
    equipped_res = None
    if any(not r.within_limit for r in results):
        print("警告：有切片仍超过 5 MB，建议缩短 --duration、降低 --height 或手动调低 --fps。", file=sys.stderr)
        args._json_data = {
            "out_dir": str(out_dir),
            "preview_html": str(preview_path),
            "manifest": json.loads((out_dir / "manifest.json").read_text(encoding="utf-8")),
            "error_code": "OVER_5MB",
            "error": "有切片仍超过 Steam 5 MB 上限",
        }
        return 1

    if args.upload or args.auto_equip:
        print("\n[自动上传] 开始拉起 Microsoft Edge 自动上传全部切片到 Steam...")
        uploaded_items = upload_showcase_dir(
            out_dir=out_dir,
            mode=spec.key,
            blank_title=not args.keep_title,
            custom_title=args.upload_title,
            open_showcase_editor=not args.auto_equip,
            keep_open_sec=0 if args.auto_equip else args.keep_open,
            auto_equip=args.auto_equip,
            equip_slot=args.equip_slot,
            proxy=args.proxy,
        )
        eq_path = out_dir / "equipped_result.json"
        if eq_path.exists():
            equipped_res = json.loads(eq_path.read_text(encoding="utf-8"))

    args._json_data = {
        "out_dir": str(out_dir),
        "preview_html": str(preview_path),
        "manifest": json.loads((out_dir / "manifest.json").read_text(encoding="utf-8")),
        "uploaded": uploaded_items,
        "equipped": equipped_res,
    }
    return 0


def cmd_batch(args: argparse.Namespace) -> int:
    defaults: Dict[str, Any] = {
        "mode": args.mode,
        "static": args.static,
        "blend": args.blend,
        "bg": args.bg,
        "start": args.start if args.start else None,
        "duration": args.duration,
        "loop_mode": args.loop_mode,
        "auto_loop": args.auto_loop,
        "fps": args.fps,
        "height": args.height,
        "effect": args.effect or None,
        "custom_effect": args.custom_effect,
        "motion_adaptive": args.motion_adaptive,
        "light_wrap": args.light_wrap,
        "color_harmonize": args.color_harmonize,
        "no_light_wrap": args.no_light_wrap,
        "cutout_clean": args.cutout_clean,
        "cutout_choke": args.cutout_choke,
        "no_trim_fg": args.no_trim_fg,
        "no_temporal_smooth": args.no_temporal_smooth,
        "parallax_3d": args.parallax_3d,
        "stabilize": args.stabilize,
        "target_mb": args.target_mb,
    }
    summary = run_batch(
        source=Path(args.source),
        out_root=Path(args.output),
        defaults=defaults,
        run_single_build=lambda sub_argv: main(sub_argv),
    )
    args._json_data = summary
    return 0 if summary["failed"] == 0 else 1


def cmd_upload(args: argparse.Namespace) -> int:
    if args.preflight:
        pf = preflight_steam_upload(out_dir=Path(args.dir), proxy=args.proxy)
        if not pf["ok"]:
            args._json_data = pf
            if not args.json:
                print(json.dumps(pf, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1
    items = upload_showcase_dir(
        out_dir=Path(args.dir),
        mode=args.mode,
        blank_title=not args.keep_title,
        custom_title=args.upload_title,
        open_showcase_editor=not args.no_editor and not args.auto_equip,
        keep_open_sec=0 if args.auto_equip else args.keep_open,
        headless=True if args.headless else None,
        resume=args.resume,
        auto_equip=args.auto_equip,
        equip_slot=args.equip_slot,
        proxy=args.proxy,
    )
    eq_path = Path(args.dir).resolve() / "equipped_result.json"
    args._json_data = {
        "dir": str(Path(args.dir).resolve()),
        "items": items,
        "equipped": json.loads(eq_path.read_text(encoding="utf-8")) if eq_path.exists() else None,
    }
    return 0


def cmd_equip(args: argparse.Namespace) -> int:
    res = equip_showcase_dir(
        out_dir=Path(args.dir),
        mode=args.mode,
        equip_slot=args.equip_slot,
        dry_run=args.dry_run,
        proxy=args.proxy,
    )
    args._json_data = res
    if not args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_fetch_bg(args: argparse.Namespace) -> int:
    if args.profile_url and is_steam_bg_page_url(args.profile_url):
        info = resolve_steam_bg_url(args.profile_url, proxy=args.proxy)
    else:
        info = fetch_current_profile_background(profile_url=args.profile_url, proxy=args.proxy)
    if args.out and info.get("bg_url"):
        dst_dir = Path(args.out).resolve()
        saved = resolve_input_source(info["bg_url"], dst_dir, proxy=args.proxy)
        info["downloaded_path"] = str(saved)
    args._json_data = info
    if not args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    out_dir = Path(args.dir) if args.dir else None
    res = preflight_steam_upload(
        out_dir=out_dir,
        proxy=args.proxy,
        check_network=not args.no_network,
    )
    args._json_data = res
    if not args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_slots(args: argparse.Namespace) -> int:
    res = list_steam_showcase_slots(proxy=args.proxy)
    args._json_data = res
    if not args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_cutout(args: argparse.Namespace) -> int:
    from core.ai_cutout import cutout_anime_image

    src = Path(args.input).resolve()
    if not src.exists():
        raise FileNotFoundError(f"找不到图片: {src}")
    out_path = Path(args.output).resolve() if args.output else src.with_name(f"{src.stem}_cutout.png")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    allow_dl = True if args.download_ai_model else (False if args.no_download_ai_model else None)
    with Image.open(src) as im:
        res = cutout_anime_image(
            im,
            feather=args.feather,
            threshold_cut=args.threshold,
            allow_download=allow_dl,
            mirror=args.ai_mirror,
            clean_strength=args.clean,
            edge_choke=args.choke,
        )
        res.save(out_path)
    args._json_data = {
        "input": str(src),
        "output": str(out_path),
        "width": res.width,
        "height": res.height,
    }
    print(f"AI 动漫抠图完成: {out_path} ({res.width}x{res.height})")
    return 0


def cmd_download_model(args: argparse.Namespace) -> int:
    if getattr(args, "sr", False):
        from core.upscaler import ensure_sr_model

        path = ensure_sr_model(allow_download=True, mirror=args.mirror, proxy=args.proxy)
        args._json_data = {"sr_model_path": str(path)}
        print(f"AI 超分模型已就绪: {path}")
        return 0
    from core.ai_cutout import ensure_model

    path = ensure_model(allow_download=True, mirror=args.mirror)
    args._json_data = {"model_path": str(path)}
    print(f"模型已就绪: {path}")
    return 0


def cmd_points_shop(args: argparse.Namespace) -> int:
    res = search_points_shop_backgrounds(
        query=args.query,
        bg_type=args.type,
        lang=args.lang,
        limit=args.limit,
        proxy=args.proxy,
    )
    args._json_data = res
    if not args.json:
        print(f"Steam 点数商店背景 (关键词='{res['query']}', 类型={res['type']}, 共 {len(res['items'])} 项):")
        for item in res["items"]:
            tag = "动态" if item["animated"] else "静态"
            print(f"  - [{tag}] {item['title']} ({item['game_name']}, {item['point_cost']} 点) -> {item['bg_url']}")
    return 0


def cmd_check_login(args: argparse.Namespace) -> int:
    res = check_steam_session(proxy=args.proxy)
    args._json_data = res
    if not args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_login(args: argparse.Namespace) -> int:
    res = login_steam_account(force_relogin=args.force, proxy=args.proxy)
    args._json_data = res
    if not args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_logout(args: argparse.Namespace) -> int:
    res = logout_steam_account()
    args._json_data = res
    if not args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_patch(args: argparse.Namespace) -> int:
    entries = []
    for raw in args.files:
        p = Path(raw)
        if not p.exists():
            print(f"跳过不存在的文件: {p}", file=sys.stderr)
            continue
        if args.action == "inspect":
            info = inspect_gif_binary(p)
        else:
            info = patch_gif_file(p, mode=args.action, logical_height=args.height)
        entries.append(info)
        if not args.json:
            print(json.dumps(info, ensure_ascii=False))
    args._json_data = {"action": args.action, "files": entries}
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    from core.ai_cutout import find_existing_model, is_onnxruntime_available
    from core.runtime_manager import (
        ensure_runtime_paths,
        get_all_components_status,
        is_playwright_available,
    )

    ensure_runtime_paths()
    ai_rt = is_onnxruntime_available()
    pw_ok = is_playwright_available()
    model_p = find_existing_model()
    sr_model_p = find_existing_sr_model()
    env_info: Dict[str, Any] = {
        "version": __version__,
        "edition": "full" if ai_rt else "lite",
        "ai_runtime": ai_rt,
        "playwright": pw_ok,
        "python": sys.version.split()[0],
        "ffmpeg": None,
        "gifsicle": find_gifsicle(),
        "ai_model": str(model_p) if model_p else None,
        "sr_model": str(sr_model_p) if sr_model_p else None,
        "components": get_all_components_status(),
        "effects_dir": str(resolve_user_effects_dir()),
        "user_effects": discover_user_effects(),
    }
    try:
        env_info["ffmpeg"] = find_ffmpeg()
    except Exception as e:
        env_info["ffmpeg_error"] = str(e)

    if args.file:
        p = Path(args.file)
        if p.suffix.lower() == ".gif":
            env_info["media"] = inspect_gif_binary(p)
        elif p.suffix.lower() in VIDEO_EXTS:
            env_info["media"] = probe_video_info(p)
        else:
            with Image.open(p) as im:
                env_info["media"] = {"width": im.width, "height": im.height, "mode": im.mode, "format": im.format}
    args._json_data = env_info
    if not args.json:
        print(json.dumps(env_info, ensure_ascii=False, indent=2))
    return 0


def cmd_list_effects(args: argparse.Namespace) -> int:
    builtin_list = [
        {"id": name, "doc": (fn.__doc__ or "").strip().splitlines()[0]}
        for name, fn in BUILTIN_EFFECTS.items()
    ]
    user_list = discover_user_effects()
    args._json_data = {
        "builtin": builtin_list,
        "user_effects": user_list,
        "effects_dir": str(resolve_user_effects_dir()),
    }
    if not args.json:
        print("内置无缝循环动态特效 (--effect 支持逗号串联多个):")
        for item in builtin_list:
            print(f"  - {item['id']:10s}: {item['doc']}")
        if user_list:
            print(f"\n用户热加载特效目录 ({resolve_user_effects_dir()}):")
            for u in user_list:
                print(f"  - {u['id']:14s}: {u['name']} — {u['desc']}")
        print("\n自定义特效插件: 将 *.py 放入 ~/.steam-showcase/effects/ 自动热加载，或使用 --custom-effect <路径>。")
    return 0


def _classify_error(exc: BaseException) -> Tuple[str, str]:
    msg = str(exc)
    if "[NEED_USER_CONFIRM]" in msg:
        return "NEED_USER_CONFIRM", msg
    if "[FFMPEG_MISSING]" in msg:
        return "FFMPEG_MISSING", msg
    if "[PLAYWRIGHT_MISSING]" in msg:
        return "PLAYWRIGHT_MISSING", msg
    if "[SCREENSHOT_WEB_BLOCKED]" in msg:
        return "SCREENSHOT_WEB_BLOCKED", msg
    if "[WORKSHOP_WEB_BLOCKED]" in msg:
        return "WORKSHOP_WEB_BLOCKED", msg
    if "[AI_RUNTIME_UNAVAILABLE]" in msg:
        return "AI_RUNTIME_UNAVAILABLE", msg
    if "[MODEL_NOT_DOWNLOADED]" in msg or "[SR_MODEL_NOT_DOWNLOADED]" in msg:
        return "MODEL_NOT_DOWNLOADED", msg
    if "[SSL_CERT_ERROR]" in msg or "CERTIFICATE_VERIFY_FAILED" in msg:
        return "SSL_CERT_ERROR", msg
    if isinstance(exc, FileNotFoundError):
        return "FILE_NOT_FOUND", msg
    if isinstance(exc, ValueError):
        return "INVALID_ARGUMENT", msg
    if "登录" in msg and ("过期" in msg or "未保存" in msg or "尚未登录" in msg):
        return "LOGIN_REQUIRED", msg
    if isinstance(exc, TimeoutError):
        return "TIMEOUT", msg
    return "RUNTIME_ERROR", msg


def cmd_list_guides(args: argparse.Namespace) -> int:
    from core.uploader import list_steam_guides

    items = list_steam_guides(appid=args.appid, proxy=args.proxy, headless=True, limit=args.limit)
    args._json_data = {"appid": args.appid, "count": len(items), "items": items}
    if not items:
        print("当前 Steam 账号暂无已发布指南。")
        return 0
    print(f"共找到 {len(items)} 条 Steam 指南 (appid={args.appid}):")
    for it in items:
        print(f"  - [{it['id']}] {it['title']}  ->  {it['url']}")
    return 0


def cmd_delete_guide(args: argparse.Namespace) -> int:
    from core.uploader import delete_steam_guide

    results = []
    for gid in args.ids:
        res = delete_steam_guide(guide_id=gid, appid=args.appid, proxy=args.proxy, headless=True)
        results.append(res)
        tag = "已不存在" if res.get("already_deleted") else "已删除 ✓"
        print(f"  [{gid}] {tag} ({res['url']})")
    args._json_data = {"deleted": results}
    return 0


def cmd_components(args: argparse.Namespace) -> int:
    from core.runtime_manager import get_all_components_status

    items = get_all_components_status()
    args._json_data = {"components": items}
    if not args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    return 0


def cmd_install_component(args: argparse.Namespace) -> int:
    from core.runtime_manager import install_component

    def _cb(pct: int, msg: str) -> None:
        print(f"[{pct:3d}%] {msg}", flush=True)

    status = install_component(
        args.component,
        mirror=args.mirror,
        proxy=args.proxy,
        progress_cb=_cb,
    )
    args._json_data = status
    if not args.json:
        print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="输出严格结构化 JSON（供外部脚本解析）")
    common.add_argument("--proxy", default=None,
                        help="可选：HTTP/SOCKS 代理地址（如 http://127.0.0.1:7890；留空自动继承系统代理，传 none 强制直连）")

    p = argparse.ArgumentParser(description="Steam 动态展柜全自动定制工具")
    p.add_argument("--json", action="store_true", default=False,
                   help="输出严格结构化 JSON（供外部脚本解析）")
    p.add_argument("--version", action="version", version=f"steam-showcase-studio {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    v = sub.add_parser("vinyl", parents=[common], help="旋转黑胶唱片 GIF + 播放器文案（支持一键上传装柜至收藏的指南）")
    v.add_argument("-i", "--input", required=True)
    v.add_argument("-o", "--output", required=True)
    v.add_argument("--size", type=int, default=300)
    v.add_argument("--duration", type=float, default=6)
    v.add_argument("--fps", type=float, default=20)
    v.add_argument("--start", type=float, default=0)
    v.add_argument("--reverse", action="store_true")
    v.add_argument("--vinyl-style", choices=list(VINYL_STYLES), default="clean",
                   help="唱片质感样式: clean(纯净全图) / grooves(黑胶纹路) / tonearm(唱针黑胶) / pulse(声波光环)")
    v.add_argument("--dither", choices=["auto", "none", "bayer", "sierra", "floyd"], default="auto",
                   help="GIF 抖动算法（none 适合动漫平涂无麻点）")
    v.add_argument("--brightness", type=float, default=0.0, help="亮度微调 -50~50")
    v.add_argument("--contrast", type=float, default=0.0, help="对比度微调 -50~50")
    v.add_argument("--saturation", type=float, default=0.0, help="饱和度微调 -50~50")
    v.add_argument("--temperature", type=float, default=0.0, help="色温微调 -50(冷)~50(暖)")
    v.add_argument("--upload", action="store_true", help="生成后自动上传为 Steam 指南并收藏")
    v.add_argument("--auto-equip", action="store_true", help="上传并收藏后自动装进「收藏的指南」展柜")
    v.add_argument("--equip-slot", type=int, default=None, help="指定装配槽位（1 起算）")
    v.add_argument("--headless", action="store_true", help="静默无头上传")
    for key in ("title", "artist", "lyrics", "length"):
        v.add_argument("--" + key, default="")
    v.set_defaults(func=cmd_vinyl)

    # build
    b = sub.add_parser("build", parents=[common], help="制作 Steam 动态展柜（切图/融合/特效/压制<5MB/修补/预览）")
    b.add_argument("-m", "--mode", choices=["featured", "artwork", "screenshot", "workshop", "guide"], default="featured",
                   help="展柜类型: featured(630px) / artwork(506+9+100) / screenshot / workshop(766px 5格) / guide(612px 4格)")
    b.add_argument("-i", "--input", help="主素材路径或 URL（视频/GIF/WebP/APNG/静态图）")
    b.add_argument("--bg", help="Steam 个人资料背景（支持 auto、点数商店链接、社区市场链接、直链 URL 或本地文件）")
    b.add_argument("--fg", help="前景叠加素材路径或 URL（透明立绘/黑底角色/动图）")
    b.add_argument("-o", "--output", required=True, help="输出目录")

    # Timing & sizing
    b.add_argument("--static", action="store_true", help="导出静态展柜（非动态；艺术/精选输出无损 24-bit PNG）")
    b.add_argument("--start", type=float, default=0.0, help="视频/GIF 起始时间（秒）")
    b.add_argument("--duration", type=float, default=None, help="截取时长或静态图动效循环时长（秒）")
    b.add_argument("--loop-mode", choices=["normal", "crossfade", "pingpong"], default="normal",
                   help="循环无缝处理模式: normal(默认) / crossfade(首尾叠化无缝) / pingpong(往返无缝)")
    b.add_argument("--crossfade-sec", type=float, default=0.5, help="crossfade 首尾叠化时长（秒，默认 0.5）")
    b.add_argument("--auto-loop", action="store_true", help="自动扫描长视频并锁定首尾最相近的黄金无缝循环片段")
    b.add_argument("--fps", type=float, default=None, help="目标帧率（默认视频保留<=30fps，动效16fps）")
    b.add_argument("--max-frames", type=int, default=300, help="解码最大帧数上限")
    b.add_argument("--height", type=int, default=None, help="展柜高度（像素，不填则按原图比例或背景高度）")
    b.add_argument("--fit", choices=["cover", "contain", "stretch"], default="cover", help="素材缩放填充策略")
    b.add_argument("--focus-x", type=float, default=0.5, help="cover 裁剪水平焦点 0.0(左)~1.0(右)")
    b.add_argument("--focus-y", type=float, default=0.5, help="cover 裁剪垂直焦点 0.0(上)~1.0(下)")
    b.add_argument("--gap", type=int, default=None, help="双联展柜缝隙像素（默认 9px，旧素材可设 8px）")
    b.add_argument("--workshop-width", type=int, choices=[766, 774], default=766, help="创意工坊画布总宽")
    b.add_argument("--workshop-pad", type=int, default=None, help="创意工坊/指南底部透明防裁切高度（默认 100px）")
    b.add_argument("--no-workshop-pad", action="store_true", help="禁用 100px 底部透明填充")
    b.add_argument("--waterfall-rows", type=int, default=1, help="多展柜垂直瀑布流排数（>=2 时自动竖向切分为多组展柜）")
    b.add_argument("--waterfall-gap", type=int, default=66, help="多展柜瀑布流每排之间扣除的 Steam 标题栏与间距像素（默认 66px）")

    # Background fusion options
    b.add_argument("--bg-x", type=int, default=None, help="手动指定背景裁切起点 X（默认 1920 图为 495）")
    b.add_argument("--bg-y", type=int, default=None, help="手动指定背景裁切起点 Y（默认按展柜类型自动计算）")
    b.add_argument("--bg-dx", type=int, default=0, help="背景对齐水平微调像素（在自动校准基础上叠加，正值向右）")
    b.add_argument("--bg-dy", type=int, default=0, help="背景对齐垂直微调像素（在自动校准基础上叠加，正值向下）")
    b.add_argument("--bg-render-width", type=int, default=None,
                   help="可选：按指定 Steam 渲染宽度(px)缩放背景（动态视频背景默认自动按 Steam 1920px 规范对齐）")
    b.add_argument("--glass", type=float, default=0.0, help="模拟游戏主题磨砂玻璃模糊半径（--bg auto 时自动检测）")
    b.add_argument("--glass-dark", type=float, default=0.30, help="磨砂玻璃暗化系数（默认 0.30）")
    b.add_argument("--no-auto-glass", action="store_true", help="--bg auto 时不自动套用主页游戏主题磨砂玻璃")
    b.add_argument("--with-avatar", action="store_true", help="从背景同步裁出对齐的 164x164 头像")

    # Foreground cutout & placement + Light Wrap & Color Harmonization
    b.add_argument("--blend", choices=["alpha", "lighten", "screen", "auto-dark", "ai", "ai-static"], default="alpha",
                   help="前景混合/抠图方式（推荐 ai / ai-static 做动漫 AI 精准抠图）")
    b.add_argument("--fg-scale", type=float, default=1.0, help="前景缩放比例")
    b.add_argument("--fg-x", type=float, default=0.5, help="前景水平位置 0.0~1.0")
    b.add_argument("--fg-y", type=float, default=0.5, help="前景垂直位置 0.0~1.0")
    b.add_argument("--fg-opacity", type=float, default=1.0, help="前景不透明度 0.0~1.0")
    b.add_argument("--cutout-threshold", type=int, default=32, help="auto-dark 暗底抠图亮度阈值")
    b.add_argument("--light-wrap", type=float, default=None,
                   help="抠图边缘环境光包裹强度 0.0~1.0（AI 抠图默认自动 0.32，消除贴纸感）")
    b.add_argument("--color-harmonize", type=float, default=None,
                   help="前景环境色温融合强度 0.0~0.6（AI 抠图默认自动 0.16）")
    b.add_argument("--no-light-wrap", action="store_true", help="禁用 AI 抠图自动边缘环境光融合与色温匹配")
    b.add_argument("--cutout-clean", type=float, default=0.35,
                   help="AI 抠图发丝/手臂残底净化与边缘消白边强度 0.0~1.0（默认 0.35，0 关闭）")
    b.add_argument("--cutout-choke", type=float, default=0.0,
                   help="AI 抠图边缘微收像素 -2.0~2.0（正值向内收边消残留）")
    b.add_argument("--no-trim-fg", action="store_true",
                   help="禁用 AI 抠图后全帧主体联合包围盒自动紧裁（宽图默认自动紧裁防人物缩小）")
    b.add_argument("--no-temporal-smooth", action="store_true",
                   help="禁用多帧 AI 抠图时序抗闪烁滤波")
    b.add_argument("--parallax-3d", nargs="?", const=0.55, default=0.0, type=float,
                   help="破框 3D 视差景深动效强度 0.0~1.0（人物与背景反向微幅视差 + 景深虚化 + 悬浮投影，默认 0.55）")
    b.add_argument("--stabilize", nargs="?", const=0.85, default=0.0, type=float,
                   help="视频轻微稳像 / 背景锁定强度 0.0~1.0（消除轻微运镜抖动，显著减少 GIF 体积，默认 0.85）")
    b.add_argument("--upscale", choices=["none", "fast", "ai"], default="none",
                   help="低清素材 2x 动漫超分: none(关闭) / fast(离线极速锐化) / ai(2.4MB Real-ESRGAN ONNX)")
    b.add_argument("--smooth-interp", action="store_true",
                   help="低帧率动图/视频轻量运动补偿补帧（平滑提升至 <=24fps）")
    b.add_argument("--brightness", type=float, default=0.0, help="前景/画面亮度微调 -50~50")
    b.add_argument("--contrast", type=float, default=0.0, help="前景/画面对比度微调 -50~50")
    b.add_argument("--saturation", type=float, default=0.0, help="前景/画面饱和度微调 -50~50")
    b.add_argument("--temperature", type=float, default=0.0, help="前景/画面色温微调 -50(冷)~50(暖)")
    b.add_argument("--dither", choices=["auto", "none", "bayer", "sierra", "floyd"], default="auto",
                   help="GIF 抖动算法: auto(默认) / none(二次元平涂零麻点) / bayer(锐利网格) / sierra / floyd(渐变平滑)")
    b.add_argument("--download-ai-model", action="store_true", help="本地缺少 AI 模型时允许自动下载（国内镜像兜底）")
    b.add_argument("--no-download-ai-model", action="store_true", help="禁止自动下载 AI 抠图模型")
    b.add_argument("--ai-mirror", choices=["auto", "hf-mirror", "gh-proxy", "github"], default="auto",
                   help="AI 模型下载源（默认 auto: hf-mirror → gh-proxy → GitHub）")

    # Effects & custom effects
    b.add_argument("--effect", default="", help="内置特效列表，逗号分隔，如 breathe,particles,glow,frame")
    b.add_argument("--effect-opt", action="append", help="特效键值参数，如 --effect-opt particles_style=sakura")
    b.add_argument("--effect-json", help="特效参数 JSON 字符串")
    b.add_argument("--custom-effect", action="append", help="自定义特效 Python 脚本路径或热加载插件名（可多次传入串联）")

    # Text & watermark
    b.add_argument("--title", help="主标题文字（支持中英文）")
    b.add_argument("--subtitle", help="副标题文字")
    b.add_argument("--watermark", help="底部/侧栏 Steam ID 水印")
    b.add_argument("--text-style", choices=["static", "glow", "typewriter", "fade", "glitch"], default="glow")
    b.add_argument("--text-pos", choices=["top", "center", "bottom", "bottom-left", "bottom-right"], default="bottom")
    b.add_argument("--text-color", default="#ffffff", help="主文字颜色 HEX")
    b.add_argument("--glow-color", default="#66c0f4", help="文字辉光颜色 HEX")
    b.add_argument("--font", help="自定义 TTF/TTC/OTF 字体文件路径")
    b.add_argument("--title-size", type=int, default=None, help="主标题字号（像素）")
    b.add_argument("--profile-name", default="Steam Player", help="预览页中显示的昵称")

    # Encoding & patching
    b.add_argument("--draft", action="store_true", help=argparse.SUPPRESS)
    b.add_argument("--target-mb", type=float, default=DEFAULT_TARGET_MB, help="单文件目标上限 MB（默认 4.90 <= 5.0）")
    b.add_argument("--max-colors", type=int, default=256, help="最大调色盘色数 24~256")
    b.add_argument("--motion-adaptive", action="store_true",
                   help="开启运动自适应变帧延迟（静止段合并为长延迟帧，动作段保留高帧率）")
    b.add_argument("--motion-threshold", type=float, default=5.5, help="运动自适应静止帧合并阈值（默认 5.5）")
    b.add_argument("--no-lock-fps", action="store_true",
                   help="禁用多切片统一帧率锁（默认先压制主片并锁定其余切片同帧率防接缝错拍）")
    b.add_argument("--no-patch", action="store_true", help="跳过 GIF 尾字节 0x3B->0x21 修补")
    b.add_argument("--upload", action="store_true", help="生成完毕后自动拉起 Edge 零 F12 批量上传到 Steam")
    b.add_argument("--auto-equip", action="store_true", help="上传完成后自动装进 Steam 展柜并保存（真正 0 点击！）")
    b.add_argument("--equip-slot", type=int, default=None, help="指定装配到第几个展柜槽位（1 起算，默认自动复用同类型槽位或首个空位）")
    b.add_argument("--upload-title", default=None, help="上传到 Steam 时使用的作品标题（默认空白隐藏标题）")
    b.add_argument("--keep-title", action="store_true", help="不使用空白标题脚本")
    b.add_argument("--keep-open", type=int, default=180, help="上传完成后展柜编辑页保持打开秒数（默认 180）")
    b.set_defaults(func=cmd_build)

    # batch
    bt = sub.add_parser("batch", parents=[common], help="批量处理整个素材文件夹或 batch.json 并生成统一总览页")
    bt.add_argument("source", help="素材文件夹路径或 batch.json 配置文件路径")
    bt.add_argument("-o", "--output", required=True, help="批量总输出目录")
    bt.add_argument("-m", "--mode", choices=["featured", "artwork", "screenshot", "workshop", "guide"], default="artwork")
    bt.add_argument("--static", action="store_true")
    bt.add_argument("--bg", default=None)
    bt.add_argument("--blend", choices=["alpha", "lighten", "screen", "auto-dark", "ai", "ai-static"], default=None)
    bt.add_argument("--start", type=float, default=0.0)
    bt.add_argument("--duration", type=float, default=None)
    bt.add_argument("--loop-mode", choices=["normal", "crossfade", "pingpong"], default="normal")
    bt.add_argument("--auto-loop", action="store_true")
    bt.add_argument("--fps", type=float, default=None)
    bt.add_argument("--height", type=int, default=None)
    bt.add_argument("--effect", default="")
    bt.add_argument("--custom-effect", action="append")
    bt.add_argument("--motion-adaptive", action="store_true")
    bt.add_argument("--light-wrap", type=float, default=None)
    bt.add_argument("--color-harmonize", type=float, default=None)
    bt.add_argument("--no-light-wrap", action="store_true")
    bt.add_argument("--cutout-clean", type=float, default=None)
    bt.add_argument("--cutout-choke", type=float, default=None)
    bt.add_argument("--no-trim-fg", action="store_true")
    bt.add_argument("--no-temporal-smooth", action="store_true")
    bt.add_argument("--parallax-3d", nargs="?", const=0.55, default=0.0, type=float)
    bt.add_argument("--stabilize", nargs="?", const=0.85, default=0.0, type=float)
    bt.add_argument("--target-mb", type=float, default=DEFAULT_TARGET_MB)
    bt.set_defaults(func=cmd_batch)

    # upload
    up = sub.add_parser("upload", parents=[common], help="零 F12 全自动批量上传已生成的展柜目录到 Steam（Edge 持久登录）")
    up.add_argument("dir", help="包含 manifest.json / GIF 切片的输出目录")
    up.add_argument("-m", "--mode", choices=["featured", "artwork", "screenshot", "workshop", "guide", "vinyl"], default=None,
                    help="覆盖 manifest.json 中的展柜类型")
    up.add_argument("--upload-title", default=None, help="自定义作品标题（默认空白隐藏标题）")
    up.add_argument("--keep-title", action="store_true", help="不使用空白标题脚本")
    up.add_argument("--resume", action="store_true", help="按上传账号和文件哈希恢复已上传记录")
    up.add_argument("--no-editor", action="store_true", help="上传完后不自动打开 Steam 展柜编辑页")
    up.add_argument("--keep-open", type=int, default=180, help="上传完后浏览器窗口保持打开秒数（默认 180）")
    up.add_argument("--headless", action="store_true", help="强制静默无头模式上传（需已保存登录态）")
    up.add_argument("--auto-equip", action="store_true", help="上传完后自动装进 Steam 展柜并保存")
    up.add_argument("--equip-slot", type=int, default=None, help="指定装配到第几个展柜槽位（1 起算）")
    up.add_argument("--preflight", action="store_true", help="上传前先执行连通性、登录态、槽位与 5MB 体积预检")
    up.set_defaults(func=cmd_upload)

    # equip
    eq = sub.add_parser("equip", parents=[common], help="将 uploaded_items.json 中已上传的作品自动装进 Steam 展柜并保存")
    eq.add_argument("dir", help="包含 uploaded_items.json 的输出目录")
    eq.add_argument("-m", "--mode", choices=["featured", "artwork", "screenshot", "workshop", "guide", "vinyl"], default=None)
    eq.add_argument("--equip-slot", type=int, default=None, help="指定装配到第几个展柜槽位（1 起算，默认复用同类型或首个空位）")
    eq.add_argument("--dry-run", action="store_true", help="仅探测目标展柜槽位，不写入也不保存")
    eq.set_defaults(func=cmd_equip)

    # preflight & slots
    pf = sub.add_parser("preflight", parents=[common], help="上传前环境与切片体检（代理/Steam连通性/登录态/槽位/体积<=5MB）")
    pf.add_argument("dir", nargs="?", default=None, help="可选：待上传的展柜输出目录")
    pf.add_argument("--no-network", action="store_true", help="仅离线检查本地文件，不检测 Steam 网络连通性")
    pf.set_defaults(func=cmd_preflight)

    sl = sub.add_parser("slots", parents=[common], help="列出当前登录 Steam 账号的所有展柜槽位及已装配类型")
    sl.set_defaults(func=cmd_slots)

    # fetch-bg
    fb = sub.add_parser("fetch-bg", parents=[common], help="自动探测并可选下载你当前 Steam 主页的动态/静态背景与磨砂玻璃参数")
    fb.add_argument("profile_url", nargs="?", default=None, help="可选：Steam 主页链接（默认读取当前登录账号）")
    fb.add_argument("-o", "--out", default=None, help="可选：顺便把背景文件下载到该目录")
    fb.set_defaults(func=cmd_fetch_bg)

    # cutout
    co = sub.add_parser("cutout", parents=[common], help="使用本地 isnet-anime AI 模型对动漫角色图片一键抠图导出透明 PNG")
    co.add_argument("input", help="输入图片路径")
    co.add_argument("-o", "--output", default=None, help="输出透明 PNG 路径")
    co.add_argument("--feather", type=float, default=0.45, help="边缘羽化像素（默认 0.45）")
    co.add_argument("--threshold", type=float, default=0.05, help="关闭净化时的背景雾化裁除阈值（默认 0.05）")
    co.add_argument("--clean", type=float, default=0.35, help="残底净化与边缘消白边强度 0.0~1.0（默认 0.35）")
    co.add_argument("--choke", type=float, default=0.0, help="边缘微收像素 -2.0~2.0（默认 0.0）")
    co.add_argument("--download-ai-model", action="store_true", help="缺失模型时允许自动下载")
    co.add_argument("--no-download-ai-model", action="store_true", help="禁止自动下载模型")
    co.add_argument("--ai-mirror", choices=["auto", "hf-mirror", "gh-proxy", "github"], default="auto")
    co.set_defaults(func=cmd_cutout)

    # download-model
    dm = sub.add_parser("download-model", parents=[common], help="主动下载 AI 动漫抠图 / 2x 超分 ONNX 模型（国内镜像兜底 + 校验）")
    dm.add_argument("--sr", action="store_true", help="下载 2.4MB RealESR-AnimeVideo-v3 2x 超分模型而非抠图模型")
    dm.add_argument("--mirror", choices=["auto", "hf-mirror", "gh-proxy", "github", "huggingface"], default="auto",
                    help="下载源（默认 auto: 优先国内镜像）")
    dm.set_defaults(func=cmd_download_model)

    # points-shop
    ps = sub.add_parser("points-shop", parents=[common], help="搜索 Steam 点数商店个人资料动态/静态背景直链")
    ps.add_argument("-q", "--query", default="", help="游戏名或背景关键词（留空返回热门精选）")
    ps.add_argument("--type", choices=["all", "animated", "static"], default="all", help="筛选动态或静态背景")
    ps.add_argument("--lang", choices=["zh", "en", "ja", "ru"], default="zh", help="返回标题语言")
    ps.add_argument("--limit", type=int, default=24, help="最大返回条数（默认 24）")
    ps.set_defaults(func=cmd_points_shop)

    # check-login
    cl = sub.add_parser("check-login", parents=[common], help="静默检查本地 Steam 登录态是否有效")
    cl.set_defaults(func=cmd_check_login)

    # login / logout
    lg = sub.add_parser("login", parents=[common], help="弹出 Edge 窗口登录或切换 Steam 账号并保存本地登录态")
    lg.add_argument("--force", action="store_true", help="先清除旧登录态再重新登录（用于切换账号）")
    lg.set_defaults(func=cmd_login)

    lo = sub.add_parser("logout", parents=[common], help="退出当前 Steam 账号并清理本地登录缓存")
    lo.set_defaults(func=cmd_logout)

    # patch
    pt = sub.add_parser("patch", parents=[common], help="检查、修补(0x3B->0x21)或还原(0x21->0x3B) GIF 尾字节")
    pt.add_argument("action", choices=["inspect", "patch", "restore"])
    pt.add_argument("files", nargs="+", help="一个或多个 GIF 文件路径")
    pt.add_argument("--height", type=int, default=None, help="可选：重写 GIF 逻辑屏高度（像素）")
    pt.set_defaults(func=cmd_patch)

    # info
    inf = sub.add_parser("info", parents=[common], help="检查本机环境或媒体文件规格")
    inf.add_argument("file", nargs="?", help="可选：待检测的视频/GIF/图片路径")
    inf.set_defaults(func=cmd_info)

    # list-effects
    le = sub.add_parser("list-effects", parents=[common], help="列出所有内置动态特效与用户热加载插件")
    le.set_defaults(func=cmd_list_effects)

    # components / install-component
    cp = sub.add_parser("components", parents=[common], help="查看 FFmpeg / Playwright / ONNX Runtime / AI 模型组件状态")
    cp.set_defaults(func=cmd_components)

    ic = sub.add_parser("install-component", parents=[common], help="在软件内按需下载并热加载运行组件（支持国内镜像加速 + SHA256 校验）")
    ic.add_argument("component", choices=["ffmpeg", "playwright", "onnxruntime", "ai_cutout", "ai_upscale"], help="待下载组件 ID")
    ic.add_argument("--mirror", choices=["auto", "aliyun", "tsinghua", "pypi"], default="auto", help="PyPI 镜像源（默认 auto: 阿里云 -> 清华 -> 官方）")
    ic.set_defaults(func=cmd_install_component)

    lg = sub.add_parser("list-guides", parents=[common], help="列出当前登录 Steam 账号在网页版已发布的指南（含黑胶展柜指南）")
    lg.add_argument("--appid", default="753", help="Steam 指南 AppID（默认 753 = Steam 通用指南）")
    lg.add_argument("--limit", type=int, default=30, help="最多显示条数（默认 30）")
    lg.set_defaults(func=cmd_list_guides)

    dg = sub.add_parser("delete-guide", parents=[common], help="通过网页版 Steam 官方接口彻底删除冗余指南并自动取消收藏")
    dg.add_argument("ids", nargs="+", help="要删除的 Steam 指南 ID（filedetails/?id=<数字>）")
    dg.add_argument("--appid", default="753", help="Steam 指南 AppID（默认 753）")
    dg.set_defaults(func=cmd_delete_guide)

    return p


def main(argv: Optional[List[str]] = None) -> int:
    try:
        from core.media import ensure_system_ca_bundle

        ensure_system_ca_bundle()
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    want_json = bool(getattr(args, "json", False))
    args._json_data = None

    if not want_json:
        return int(args.func(args))

    # In --json mode, send all human progress logs to stderr so stdout stays 100% pure JSON
    try:
        with contextlib.redirect_stdout(sys.stderr):
            rc = int(args.func(args))
        payload: Dict[str, Any] = {
            "ok": rc == 0,
            "command": args.command,
            "version": __version__,
            "data": args._json_data,
        }
        if rc != 0:
            d = args._json_data if isinstance(args._json_data, dict) else {}
            payload["error_code"] = d.get("error_code", "COMMAND_FAILED")
            payload["error"] = d.get("error", f"Command exited with status {rc}")
        print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
        return rc
    except Exception as exc:
        code, msg = _classify_error(exc)
        err_payload = {
            "ok": False,
            "command": args.command,
            "version": __version__,
            "error_code": code,
            "error": msg,
        }
        print(json.dumps(err_payload, ensure_ascii=False, indent=2), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
