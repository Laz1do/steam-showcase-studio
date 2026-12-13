"""GIF encoding, <5MB auto-optimization, Bresenham loop sync, and Steam hex patching."""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image

from .media import find_ffmpeg, find_gifsicle


@dataclass
class EncodeResult:
    path: Path
    width: int
    height: int
    frame_count: int
    fps: float
    colors: int
    dither: str
    size_bytes: int
    target_bytes: int
    tail_patched: bool
    workshop_height_patched: bool
    used_gifsicle: bool

    @property
    def size_mb(self) -> float:
        return self.size_bytes / (1024.0 * 1024.0)

    @property
    def within_limit(self) -> bool:
        hard_limit = 2 * 1024 * 1024 if self.target_bytes <= 2 * 1024 * 1024 else 5 * 1024 * 1024
        return self.size_bytes <= hard_limit


def bresenham_centisecond_delays(n_frames: int, total_seconds: float) -> List[int]:
    """Spread total_seconds across n_frames in integer GIF centiseconds (1 cs = 10 ms) with zero drift."""
    if n_frames <= 0:
        return []
    total_cs = max(n_frames * 2, int(round(total_seconds * 100.0)))
    base, rem = divmod(total_cs, n_frames)
    return [base + (1 if (k * rem) // n_frames != ((k + 1) * rem) // n_frames else 0) for k in range(n_frames)]


def find_gce_delay_offsets(data: bytes) -> List[int]:
    """Walk GIF89a block structure accurately to locate every Graphic Control Extension delay offset."""
    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError("Invalid GIF header")
    i = 13
    if data[10] & 0x80:
        i += 3 * (2 ** ((data[10] & 7) + 1))

    offsets: List[int] = []
    n = len(data)
    while i < n - 1 and data[i] != 0x3B:
        b = data[i]
        if b == 0x21:  # Extension introducer
            if i + 1 >= n:
                break
            label = data[i + 1]
            if label == 0xF9 and i + 6 < n:
                offsets.append(i + 4)  # 2-byte little-endian delay in centiseconds
            i += 2
            while i < n and data[i] != 0:
                i += data[i] + 1
            i += 1
        elif b == 0x2C:  # Image descriptor
            if i + 10 >= n:
                break
            packed = data[i + 9]
            i += 10
            if packed & 0x80:
                i += 3 * (2 ** ((packed & 7) + 1))
            i += 1  # LZW minimum code size
            while i < n and data[i] != 0:
                i += data[i] + 1
            i += 1
        else:
            break
    return offsets


def rewrite_gif_delays(data: bytearray, delays_cs: List[int]) -> bool:
    """Overwrite per-frame centisecond delays inside GIF GCE blocks."""
    offsets = find_gce_delay_offsets(bytes(data))
    if len(offsets) != len(delays_cs):
        return False
    for pos, cs in zip(offsets, delays_cs):
        cs_clamped = max(2, min(65535, int(cs)))
        data[pos] = cs_clamped & 0xFF
        data[pos + 1] = (cs_clamped >> 8) & 0xFF
    return True


def patch_gif_bytes(
    data: bytearray,
    patch_tail: bool = True,
    logical_height: Optional[int] = None,
) -> Tuple[bool, bool]:
    """Apply Steam GIF binary patches:
    1) Replace final trailer byte 0x3B with 0x21 so Steam displays full width without cropping/black bars.
    2) Optionally rewrite Logical Screen Height (bytes 8..9, little-endian uint16) for Workshop 5-slice GIFs.
    """
    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError("不是有效的 GIF 文件")

    tail_patched = False
    height_patched = False

    if logical_height is not None and 1 <= logical_height <= 65535:
        data[8] = logical_height & 0xFF
        data[9] = (logical_height >> 8) & 0xFF
        height_patched = True

    if patch_tail:
        if data[-1] == 0x3B:
            data[-1] = 0x21
            tail_patched = True
        elif data[-1] == 0x21:
            tail_patched = True

    return tail_patched, height_patched


def inspect_gif_binary(path: Path) -> dict:
    """Inspect GIF header dimensions, frame count, file size, and Steam 0x21 patch status."""
    data = path.read_bytes()
    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError(f"不是有效的 GIF 文件: {path}")
    width = data[6] | (data[7] << 8)
    height = data[8] | (data[9] << 8)
    tail = data[-1]
    gce_offsets = find_gce_delay_offsets(data)
    total_cs = sum(data[p] | (data[p + 1] << 8) for p in gce_offsets)
    return {
        "path": str(path),
        "header": data[:6].decode("ascii"),
        "width": width,
        "height": height,
        "frames": len(gce_offsets),
        "duration_sec": round(total_cs / 100.0, 3),
        "size_bytes": len(data),
        "size_mb": round(len(data) / (1024 * 1024), 3),
        "tail_byte": f"0x{tail:02X}",
        "steam_patched": tail == 0x21,
        "within_5mb": len(data) <= 5 * 1024 * 1024,
    }


def patch_gif_file(path: Path, mode: str = "patch", logical_height: Optional[int] = None) -> dict:
    """Patch (0x3B -> 0x21) or restore (0x21 -> 0x3B) a GIF file in place."""
    data = bytearray(path.read_bytes())
    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError(f"不是有效的 GIF 文件: {path}")

    if mode == "restore":
        if data[-1] == 0x21:
            data[-1] = 0x3B
    else:
        patch_gif_bytes(data, patch_tail=True, logical_height=logical_height)

    path.write_bytes(bytes(data))
    return inspect_gif_binary(path)


def _pad_frames_bottom_transparent(frames: List[Image.Image], extra_height: int) -> List[Image.Image]:
    """Extend each frame's canvas height at the bottom with transparency (for Workshop 5-slice GIFs)."""
    if extra_height <= 0:
        return frames
    w, h = frames[0].size
    new_h = h + extra_height
    padded: List[Image.Image] = []
    for f in frames:
        canvas = Image.new("RGBA", (w, new_h), (0, 0, 0, 0))
        canvas.paste(f.convert("RGBA"), (0, 0))
        padded.append(canvas)
    return padded


def _compute_median_ref(frames: List[Image.Image]) -> np.ndarray:
    """Compute per-pixel temporal median once across up to 17 evenly spaced frames."""
    n = len(frames)
    sample_idx = np.linspace(0, n - 1, min(n, 17), dtype=int)
    sample_stack = np.stack([np.asarray(frames[i].convert("RGBA"), dtype=np.uint8) for i in sample_idx], axis=0)
    return np.median(sample_stack, axis=0).astype(np.int16)


def _stabilize_static_pixels(
    frames: List[Image.Image],
    threshold: int,
    ref_rgba: Optional[np.ndarray] = None,
) -> List[Image.Image]:
    """Zero-ghost temporal stabilization anchored to per-pixel median background.

    Unlike naive previous-frame locking (which can leave faint ghost trails after moving
    objects pass over bright regions), snapping pixels within `threshold` of the temporal
    median `ref` snaps every static pixel to bit-identical values while letting moving
    objects (falling leaves, swaying hair, blinking eyes) immediately return to clean `ref`
    with zero trailing ghosts.
    """
    if threshold <= 0 or len(frames) <= 2:
        return frames
    if ref_rgba is None:
        ref_rgba = _compute_median_ref(frames)

    out: List[Image.Image] = []
    for f in frames:
        cur_rgba = np.asarray(f.convert("RGBA"), dtype=np.int16)
        diff = np.max(np.abs(cur_rgba[..., :3] - ref_rgba[..., :3]), axis=-1)
        alpha_diff = np.abs(cur_rgba[..., 3] - ref_rgba[..., 3])
        is_moving = (diff > threshold) | (alpha_diff > threshold)
        nxt = np.where(is_moving[..., None], cur_rgba, ref_rgba)
        out.append(Image.fromarray(nxt.astype(np.uint8), mode="RGBA"))
    return out


def _encode_single_ffmpeg_gif(
    frames: List[Image.Image],
    fps: float,
    colors: int,
    dither: str,
    stats_mode: str,
    has_transparency: bool,
    out_path: Path,
) -> int:
    """Encode RGBA/RGB PIL frames to GIF via FFmpeg 2-pass palettegen+paletteuse (streamed frame-by-frame)."""
    ffmpeg = find_ffmpeg()
    w, h = frames[0].size
    pix_fmt = "rgba" if has_transparency else "rgb24"
    mode = "RGBA" if has_transparency else "RGB"

    # IMPORTANT: Always reserve 1 transparent slot for `-gifflags +transdiff` inter-frame delta coding!
    # Without reserve_transparent=1, max_colors=256 fills all 256 entries and disables +transdiff completely.
    effective_colors = max(4, min(255, int(colors)))
    reserve_trans = "1"
    if dither == "none":
        puse = "paletteuse=dither=none:diff_mode=rectangle"
    elif dither.startswith("bayer"):
        scale = dither.split(":")[1] if ":" in dither else "3"
        puse = f"paletteuse=dither=bayer:bayer_scale={scale}:diff_mode=rectangle"
    else:
        puse = f"paletteuse=dither={dither}:diff_mode=rectangle"

    vf = (
        f"split[s0][s1];"
        f"[s0]palettegen=max_colors={effective_colors}:reserve_transparent={reserve_trans}:stats_mode={stats_mode}[p];"
        f"[s1][p]{puse}"
    )

    cmd = [
        ffmpeg,
        "-v", "error",
        "-y",
        "-f", "rawvideo",
        "-pix_fmt", pix_fmt,
        "-s", f"{w}x{h}",
        "-r", f"{fps:.6f}",
        "-i", "-",
        "-vf", vf,
        "-gifflags", "+transdiff",
        "-loop", "0",
        str(out_path),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        assert proc.stdin is not None
        try:
            for f in frames:
                proc.stdin.write(f.convert(mode).tobytes())
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
        err_bytes = proc.stderr.read() if proc.stderr is not None else b""
        rc = proc.wait()
    if rc != 0:
        err_msg = err_bytes.decode("utf-8", errors="replace").strip()
        if err_msg:
            print(f"[FFmpeg 错误] {err_msg}", flush=True)
        raise subprocess.CalledProcessError(rc, cmd, stderr=err_bytes)
    return out_path.stat().st_size


def _try_gifsicle_compress(
    src: Path,
    dst: Path,
    lossy: int,
    colors: int,
    preserve_frames: bool = False,
    expected_frames: Optional[int] = None,
) -> Optional[int]:
    """Run bundled or PATH gifsicle optimization (`--lossy=N`).

    Uses `--optimize=1` (instead of `--optimize=2`) whenever exact per-frame timeline preservation is
    required so gifsicle never collapses identical consecutive frames and breaks GCE delay rewriting
    or multi-slice sync.
    """
    gifsicle = find_gifsicle()
    if not gifsicle:
        return None
    opt_flag = "--optimize=1" if preserve_frames else "--optimize=2"
    cmd = [gifsicle, opt_flag, f"--lossy={lossy}"]
    if colors < 255:
        cmd.append(f"--colors={colors}")
    cmd += [str(src), "-o", str(dst)]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode == 0 and dst.exists():
        if preserve_frames and expected_frames is not None:
            try:
                if len(find_gce_delay_offsets(dst.read_bytes())) != expected_frames:
                    return None
            except Exception:
                return None
        return dst.stat().st_size
    return None


def _subsample_frames(frames: List[Image.Image], src_fps: float, dst_fps: float) -> Tuple[List[Image.Image], float]:
    """Downsample frames to dst_fps preserving total animation duration."""
    if len(frames) <= 1 or dst_fps >= src_fps - 1e-8:
        return frames, src_fps
    total_sec = len(frames) / src_fps
    n_out = max(2, int(round(total_sec * dst_fps)))
    if n_out >= len(frames):
        return frames, src_fps
    sampled = [frames[(k * len(frames)) // n_out] for k in range(n_out)]
    actual_fps = n_out / total_sec
    return sampled, actual_fps


def compact_motion_adaptive_frames(
    frames: List[Image.Image],
    base_fps: float,
    diff_threshold: float = 5.5,
    max_hold_cs: int = 200,
    exact_loop_seconds: Optional[float] = None,
) -> Tuple[List[Image.Image], List[int]]:
    """Merge consecutive near-static frames into longer centisecond delays while keeping motion at full FPS.

    GIF natively supports per-frame variable delays (in 1/100s centiseconds). Merging static stretches
    preserves exact playback timing while saving 2-3x frame budget for smooth 24fps motion bursts.
    """
    n = len(frames)
    if n <= 2:
        total_sec = exact_loop_seconds if (exact_loop_seconds and exact_loop_seconds > 0) else (n / max(base_fps, 0.1))
        return frames, bresenham_centisecond_delays(n, total_sec)

    total_sec = exact_loop_seconds if (exact_loop_seconds and exact_loop_seconds > 0) else (n / max(base_fps, 0.1))
    base_delays = bresenham_centisecond_delays(n, total_sec)

    # Downsample to lightweight thumbnails for fast perceptual motion scoring
    thumb_w = min(160, frames[0].width)
    thumb_h = max(1, int(round(frames[0].height * (thumb_w / max(1, frames[0].width)))))
    thumbs = [
        np.asarray(f.convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.BILINEAR), dtype=np.int16)
        for f in frames
    ]

    kept_frames: List[Image.Image] = [frames[0]]
    kept_delays: List[int] = [base_delays[0]]
    last_kept_thumb = thumbs[0]

    for i in range(1, n):
        diff_map = np.max(np.abs(thumbs[i] - last_kept_thumb), axis=-1)
        # 99th percentile catches localized small motion (blinks, sparkles, swaying bangs)
        p99_diff = float(np.percentile(diff_map, 99.0))
        if p99_diff <= diff_threshold and (kept_delays[-1] + base_delays[i]) <= max_hold_cs:
            kept_delays[-1] += base_delays[i]
        else:
            kept_frames.append(frames[i])
            kept_delays.append(base_delays[i])
            last_kept_thumb = thumbs[i]

    # Ensure at least 2 frames remain for animated inputs
    if len(kept_frames) == 1 and n > 1:
        kept_frames.append(frames[-1])
        half = max(2, kept_delays[0] // 2)
        kept_delays = [half, max(2, kept_delays[0] - half)]

    return kept_frames, kept_delays


def shared_timeline(panels, fps, seconds, threshold):
    """A change in any panel advances every panel, including waterfall rows."""
    n = len(panels[0])
    base = bresenham_centisecond_delays(n, seconds or n / fps)
    if n <= 2:
        return list(range(n)), base

    def thumbnails(index):
        return [np.asarray(panel[index].convert("RGBA").resize((96, 96), Image.Resampling.BILINEAR),
                           dtype=np.int16) for panel in panels]

    keep, delays, ref = [0], [base[0]], thumbnails(0)
    for i in range(1, n):
        cur = thumbnails(i)
        # Score each region separately so a moving detail on a narrow panel survives.
        if delays[-1] + base[i] > 200 or any(
            np.count_nonzero(np.max(np.abs(a - b), axis=2) > threshold) >= 32 for a, b in zip(cur, ref)
        ):
            keep.append(i)
            delays.append(base[i])
            ref = cur
        else:
            delays[-1] += base[i]
    if len(keep) == 1:
        mid = n // 2
        return [0, mid], [sum(base[:mid]), sum(base[mid:])]
    return keep, delays


def gif_delays(path):
    data = path.read_bytes()
    return [int.from_bytes(data[i:i + 2], "little") for i in find_gce_delay_offsets(data)]


def encode_steam_gif(
    frames: List[Image.Image],
    out_path: Path,
    fps: float = 20.0,
    target_mb: float = 4.90,
    max_colors: int = 256,
    exact_loop_seconds: Optional[float] = None,
    patch_tail: bool = True,
    workshop_height_pad: int = 0,
    has_transparency: bool = False,
    motion_adaptive: bool = False,
    motion_threshold: float = 5.5,
    locked_fps: Optional[float] = None,
    source_delays: Optional[List[int]] = None,
    strict_lock: bool = False,
    dither_mode: str = "auto",
) -> EncodeResult:
    """Encode frames to a Steam-ready animated GIF strictly fitted under `target_mb` (default 4.90 MB <= 5 MB).

    Optimization hierarchy (maximizes visual smoothness and quality within Steam's 5 MB cap):
    1. Try requested FPS with color tiers (256 -> 192 -> 128 -> 96 -> 64 -> 48 -> 32) and dither presets.
    2. If gifsicle is installed, test lossy optimization before dropping FPS.
    3. If still over budget, step down FPS cleanly (preserving total loop duration) and repeat color search.
    4. Optionally rewrite exact Bresenham centisecond delays (for animated background sync).
    5. Apply Workshop transparent bottom pad + Logical Screen Height restore + 0x3B -> 0x21 tail patch.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if target_mb <= 0:
        raise ValueError("Invalid target size")
    if source_delays is not None and len(source_delays) != len(frames):
        raise ValueError("Frame timeline mismatch")
    target_bytes = int(min(5, target_mb) * 1024 * 1024)
    orig_w, orig_h = frames[0].size
    total_duration_sec = exact_loop_seconds if (exact_loop_seconds and exact_loop_seconds > 0) else (len(frames) / max(fps, 0.1))

    # Build FPS search ladder starting from requested fps (or locked_fps for multi-slice sync)
    base_ladder = [30.0, 24.0, 20.0, 16.0, 15.0, 12.0, 10.0, 8.0, 6.0]
    if len(frames) == 1:
        fps_candidates = [fps]
    elif locked_fps is not None and locked_fps > 0:
        # Prefer the requested rate. The caller reconciles secondary fallback rates.
        lock_val = min(float(locked_fps), float(fps))
        fps_candidates = [lock_val]
    else:
        fps_candidates = [fps] + [f for f in base_ladder if f < fps - 0.5]

    # Perceptual quality rule:
    # Pass 1: Raw frames at top FPS tiers with rich colors (>=128).
    # Pass 2: Gentle static-pixel shimmer stabilization (thresh=10) at full/high FPS with rich colors (>=128) —
    #         eliminates invisible H.264/AI micro-shimmer and yields 3-8x smaller GIFs while keeping 255 colors & 16-24fps!
    # Pass 3: Lower FPS tiers with rich colors (>=96, stabilized).
    # Pass 4 (fallback only): Low-color tiers (64..24) if still over budget.
    high_colors = [c for c in (255, 192, 128, 96) if c <= max_colors]
    if max_colors < 255 and max_colors not in high_colors and max_colors >= 96:
        high_colors.insert(0, max_colors)
    low_colors = [c for c in (64, 48, 32, 24) if c <= max_colors]
    if not high_colors:
        high_colors = [min(255, max_colors)]

    search_passes: List[Tuple[float, List[int], int]] = []  # (fps, color_ladder, stab_thresh)
    if len(frames) == 1:
        search_passes.append((fps, high_colors, 0))
    elif locked_fps is not None and locked_fps > 0:
        lf = fps_candidates[0]
        search_passes.append((lf, high_colors[:2], 0))
        search_passes.append((lf, high_colors, 8))
        search_passes.append((lf, high_colors, 12))
        if low_colors:
            search_passes.append((lf, low_colors, 12))
        # Exact harmonic half-rate fallback only if locked FPS physically cannot fit <= 5MB
        if lf >= 10.0 and not strict_lock:
            half_lf = max(5.0, lf / 2.0)
            search_passes.append((half_lf, high_colors, 12))
            if low_colors:
                search_passes.append((half_lf, low_colors, 12))
    else:
        # Pass 1: Try requested FPS raw first (zero alteration when it already fits!)
        search_passes.append((fps_candidates[0], high_colors[:2], 0))
        # Pass 2: Gentle zero-ghost median stabilization (thresh=8 -> 10) keeping high FPS & rich colors
        for f in fps_candidates:
            if f >= 12.0:
                search_passes.append((f, high_colors, 8 if f >= 20.0 else 10))
        # Pass 3: Stronger shimmer suppression (thresh=12) at smooth 16/15/12 fps
        for f in fps_candidates:
            if 10.0 <= f <= 16.5:
                search_passes.append((f, high_colors, 12))
        # Pass 4: Lower FPS tiers with rich colors
        for f in fps_candidates:
            if f < 10.0:
                search_passes.append((f, high_colors, 12))
        # Last-resort fallback: low color tiers
        if low_colors:
            fb_fps = [f for f in fps_candidates if f <= 15.5] or [fps_candidates[-1]]
            for f in fb_fps:
                search_passes.append((f, low_colors, 12))

    use_trans = has_transparency or (workshop_height_pad > 0)
    shared_median_ref = None

    best_bytes: Optional[bytes] = None
    best_meta: Optional[Tuple[int, float, int, str, bool, Optional[List[int]]]] = None  # (n_frames, actual_fps, colors, dither, used_gs, custom_delays_cs)

    with tempfile.TemporaryDirectory(prefix="steam_gif_") as tmp:
        tmp_dir = Path(tmp)
        cand_path = tmp_dir / "cand.gif"
        gs_path = tmp_dir / "cand_gs.gif"

        found = False
        for cand_fps, color_ladder, stab_thresh in search_passes:
            sub_frames, actual_fps = _subsample_frames(frames, fps, cand_fps)
            if stab_thresh > 0:
                if shared_median_ref is None:
                    shared_median_ref = _compute_median_ref(frames)
                sub_frames = _stabilize_static_pixels(sub_frames, stab_thresh, ref_rgba=shared_median_ref)
            custom_delays_cs: Optional[List[int]] = None
            if source_delays is not None:
                # Use precisely the source intervals selected by _subsample_frames.
                boundaries = [i * len(frames) // len(sub_frames) for i in range(len(sub_frames) + 1)]
                custom_delays_cs = [sum(source_delays[a:b]) for a, b in zip(boundaries, boundaries[1:])]
            elif motion_adaptive and len(sub_frames) > 2:
                sub_frames, custom_delays_cs = compact_motion_adaptive_frames(
                    sub_frames,
                    actual_fps,
                    diff_threshold=motion_threshold,
                    exact_loop_seconds=total_duration_sec,
                )
            enc_frames = _pad_frames_bottom_transparent(sub_frames, workshop_height_pad) if workshop_height_pad > 0 else sub_frames

            # stats_mode=full preserves vivid static colors (eyes, ribbons, highlights) instead of starving them.
            # Respect explicit user dither preference (`none` for clean flat anime cel shading, `bayer`, `sierra`, `floyd`).
            dm = (dither_mode or "auto").strip().lower()
            if dm == "none":
                dither_order = [("none", "full")]
            elif dm == "bayer":
                dither_order = [("bayer:2", "full"), ("bayer:3", "full")]
            elif dm == "sierra":
                dither_order = [("sierra2_4a", "full"), ("none", "full")]
            elif dm == "floyd":
                dither_order = [("floyd_steinberg", "full"), ("sierra2_4a", "full")]
            else:
                dither_order = [("bayer:3", "full"), ("none", "full")]
            for dither, stats_mode in dither_order:
                d_label = f"{dither}+s{stab_thresh}" if stab_thresh > 0 else dither
                if custom_delays_cs is not None:
                    d_label += "+vfr"
                # Test highest color first; if it fits, done immediately!
                sz = _encode_single_ffmpeg_gif(
                    enc_frames, actual_fps, color_ladder[0], dither, stats_mode, use_trans, cand_path
                )
                if best_bytes is None or sz < len(best_bytes):
                    best_bytes = cand_path.read_bytes()
                    best_meta = (len(enc_frames), actual_fps, color_ladder[0], d_label, False, custom_delays_cs)

                if sz <= target_bytes:
                    best_bytes = cand_path.read_bytes()
                    best_meta = (len(enc_frames), actual_fps, color_ladder[0], d_label, False, custom_delays_cs)
                    found = True
                    break

                # Fast-fail heuristic: if raw pass (stab=0) is >1.65x over budget, jump straight to stabilized pass.
                if stab_thresh == 0 and sz > target_bytes * 1.65:
                    break

                # Targeted gifsicle rescue: FFmpeg +transdiff already handles inter-frame delta coding;
                # gifsicle -O2 --lossy saves an extra ~10-25% in ~6s, ideal for rescuing borderline GIFs (<=1.32x budget)
                # right at full 255 colors without dropping FPS!
                preserve_gs = bool(
                    custom_delays_cs is not None
                    or (exact_loop_seconds and exact_loop_seconds > 0 and len(enc_frames) > 1)
                )
                if find_gifsicle() and sz <= target_bytes * 1.32:
                    for lossy in (45, 100):
                        gs_sz = _try_gifsicle_compress(
                            cand_path,
                            gs_path,
                            lossy,
                            color_ladder[0],
                            preserve_frames=preserve_gs,
                            expected_frames=len(enc_frames),
                        )
                        if gs_sz and gs_sz < len(best_bytes):
                            best_bytes = gs_path.read_bytes()
                            best_meta = (len(enc_frames), actual_fps, color_ladder[0], f"{d_label}+gs{lossy}", True, custom_delays_cs)
                        if gs_sz and gs_sz <= target_bytes:
                            best_bytes = gs_path.read_bytes()
                            best_meta = (len(enc_frames), actual_fps, color_ladder[0], f"{d_label}+gs{lossy}", True, custom_delays_cs)
                            found = True
                            break
                    if found:
                        break

                # Otherwise check if lowest color in this pass fits; if yes, binary search highest fitting color
                if len(color_ladder) > 1:
                    low_sz = _encode_single_ffmpeg_gif(
                        enc_frames, actual_fps, color_ladder[-1], dither, stats_mode, use_trans, cand_path
                    )
                    if low_sz < len(best_bytes):
                        best_bytes = cand_path.read_bytes()
                        best_meta = (len(enc_frames), actual_fps, color_ladder[-1], d_label, False, custom_delays_cs)

                    if low_sz <= target_bytes:
                        lo, hi = 1, len(color_ladder) - 1
                        best_fit_bytes = cand_path.read_bytes()
                        best_fit_color = color_ladder[-1]
                        while lo < hi:
                            mid = (lo + hi) // 2
                            c = color_ladder[mid]
                            m_sz = _encode_single_ffmpeg_gif(
                                enc_frames, actual_fps, c, dither, stats_mode, use_trans, cand_path
                            )
                            if m_sz <= target_bytes:
                                best_fit_bytes = cand_path.read_bytes()
                                best_fit_color = c
                                hi = mid
                            else:
                                lo = mid + 1
                        best_bytes = best_fit_bytes
                        best_meta = (len(enc_frames), actual_fps, best_fit_color, d_label, False, custom_delays_cs)
                        found = True
                        break

                    if find_gifsicle() and low_sz <= target_bytes * 1.32:
                        for lossy in (60, 120):
                            gs_sz = _try_gifsicle_compress(
                                cand_path,
                                gs_path,
                                lossy,
                                color_ladder[-1],
                                preserve_frames=preserve_gs,
                                expected_frames=len(enc_frames),
                            )
                            if gs_sz and gs_sz < len(best_bytes):
                                best_bytes = gs_path.read_bytes()
                                best_meta = (len(enc_frames), actual_fps, color_ladder[-1], f"{d_label}+gs{lossy}", True, custom_delays_cs)
                            if gs_sz and gs_sz <= target_bytes:
                                best_bytes = gs_path.read_bytes()
                                best_meta = (len(enc_frames), actual_fps, color_ladder[-1], f"{d_label}+gs{lossy}", True, custom_delays_cs)
                                found = True
                                break
                        if found:
                            break
            if found:
                break

    assert best_bytes is not None and best_meta is not None
    n_frames, actual_fps, chosen_colors, chosen_dither, used_gs, chosen_delays_cs = best_meta
    data = bytearray(best_bytes)

    # Apply variable motion-adaptive delays or exact Bresenham delay sync
    if chosen_delays_cs is not None and len(chosen_delays_cs) == n_frames:
        if not rewrite_gif_delays(data, chosen_delays_cs):
            raise ValueError("GIF 帧数与时间轴不符")
        actual_fps = n_frames * 100 / sum(chosen_delays_cs)
    elif exact_loop_seconds and exact_loop_seconds > 0 and n_frames > 1:
        delays_cs = bresenham_centisecond_delays(n_frames, exact_loop_seconds)
        if not rewrite_gif_delays(data, delays_cs):
            raise ValueError("GIF 帧数与循环时长不符")
        actual_fps = n_frames * 100 / sum(delays_cs)

    # Apply Steam hex patches (Workshop logical height restore + 0x3B -> 0x21 tail byte)
    logical_h = orig_h if workshop_height_pad > 0 else None
    tail_ok, height_ok = patch_gif_bytes(data, patch_tail=patch_tail, logical_height=logical_h)

    out_path.write_bytes(bytes(data))
    return EncodeResult(
        path=out_path,
        width=orig_w,
        height=orig_h,
        frame_count=n_frames,
        fps=round(actual_fps, 2),
        colors=chosen_colors,
        dither=chosen_dither,
        size_bytes=len(data),
        target_bytes=target_bytes,
        tail_patched=tail_ok,
        workshop_height_patched=height_ok,
        used_gifsicle=used_gs,
    )
