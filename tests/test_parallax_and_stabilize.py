"""Tests for 3D depth parallax (#1), FFT video stabilization (#8), and clean removal of Agent/MCP files."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import steam_showcase
import studio
from core.compositor import composite_foreground_frames
from core.gif_encoder import encode_steam_gif, inspect_gif_binary
from core.media import MediaClip, stabilize_video_clip


def _make_textured_scene(w: int, h: int, pad: int = 24) -> Image.Image:
    """Create a rich, high-detail background scene so phase correlation has strong texture."""
    rng = np.random.default_rng(42)
    full_w, full_h = w + pad * 2, h + pad * 2
    base = np.zeros((full_h, full_w, 3), dtype=np.uint8)
    # Smooth gradient + geometric landmarks + crisp texture
    xs = np.linspace(30, 120, full_w, dtype=np.uint8)[None, :]
    ys = np.linspace(40, 150, full_h, dtype=np.uint8)[:, None]
    base[..., 0] = xs
    base[..., 1] = ys
    base[..., 2] = 110
    im = Image.fromarray(base, mode="RGB")
    d = ImageDraw.Draw(im)
    for gx in range(16, full_w, 32):
        d.line([(gx, 0), (gx, full_h)], fill=(180, 195, 220), width=2)
    for gy in range(16, full_h, 32):
        d.line([(0, gy), (full_w, gy)], fill=(170, 185, 210), width=2)
    for _ in range(40):
        x0 = int(rng.integers(10, full_w - 30))
        y0 = int(rng.integers(10, full_h - 30))
        r = int(rng.integers(6, 18))
        col = tuple(int(c) for c in rng.integers(60, 240, size=3))
        d.ellipse([x0, y0, x0 + r, y0 + r], fill=col)
    return im


class TestParallaxAndStabilize(unittest.TestCase):
    def test_parallax_3d_moves_subject_and_locks_steam_borders(self) -> None:
        w, h = 240, 200
        bg = _make_textured_scene(w, h, pad=0).convert("RGBA")
        fg = Image.new("RGBA", (80, 100), (0, 0, 0, 0))
        ImageDraw.Draw(fg).rounded_rectangle([8, 8, 72, 92], radius=12, fill=(235, 50, 60, 255))
        fg_clip = MediaClip(
            frames=[fg],
            durations_ms=[100.0],
            source_path=Path("char.png"),
            source_kind="image",
            original_size=(80, 100),
        )

        frames = composite_foreground_frames(
            [bg.copy() for _ in range(8)],
            fg_clip,
            blend="alpha",
            fg_scale=0.5,
            parallax_3d=0.8,
        )
        self.assertEqual(len(frames), 8)

        # Subject centroid must clearly shift between frame 0 (sin=0) and frame 2 (sin=1)
        def red_centroid_x(im: Image.Image) -> float:
            arr = np.asarray(im.convert("RGB"), dtype=np.float32)
            mask = (arr[..., 0] > 200) & (arr[..., 1] < 80) & (arr[..., 2] < 80)
            xs = np.nonzero(mask)[1]
            return float(xs.mean())

        cx0 = red_centroid_x(frames[0])
        cx2 = red_centroid_x(frames[2])
        cx6 = red_centroid_x(frames[6])
        self.assertGreater(cx2 - cx0, 2.0)
        self.assertLess(cx6 - cx0, -2.0)

        # All 4 outer showcase borders stay pixel-locked to original Steam BG (0 seam mismatch)
        bg_arr = np.asarray(bg.convert("RGB"), dtype=np.float32)
        for fr in frames:
            arr = np.asarray(fr.convert("RGB"), dtype=np.float32)
            self.assertLessEqual(float(np.max(np.abs(arr[0, :] - bg_arr[0, :]))), 1.5)
            self.assertLessEqual(float(np.max(np.abs(arr[-1, :] - bg_arr[-1, :]))), 1.5)
            self.assertLessEqual(float(np.max(np.abs(arr[:, 0] - bg_arr[:, 0]))), 1.5)
            self.assertLessEqual(float(np.max(np.abs(arr[:, -1] - bg_arr[:, -1]))), 1.5)

    def test_parallax_3d_static_inputs_auto_synthesize_animated_showcase(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            bg_p = td_p / "steam_bg.png"
            fg_p = td_p / "char.png"
            out_dir = td_p / "out_p3d"

            _make_textured_scene(1920, 1080, pad=0).save(bg_p)
            fg = Image.new("RGBA", (200, 260), (0, 0, 0, 0))
            ImageDraw.Draw(fg).ellipse([30, 30, 170, 230], fill=(232, 76, 79, 255))
            fg.save(fg_p)

            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = steam_showcase.main(
                    [
                        "build",
                        "-m",
                        "featured",
                        "--bg",
                        str(bg_p),
                        "--fg",
                        str(fg_p),
                        "--blend",
                        "alpha",
                        "--no-auto-glass",
                        "--parallax-3d",
                        "--duration",
                        "1.0",
                        "--fps",
                        "8",
                        "--height",
                        "240",
                        "-o",
                        str(out_dir),
                    ]
                )
            self.assertEqual(rc, 0, msg=err_buf.getvalue())
            gif_p = out_dir / "featured_artwork.gif"
            self.assertTrue(gif_p.exists())
            info = inspect_gif_binary(gif_p)
            self.assertEqual(info["frames"], 8)
            self.assertEqual(info["tail_byte"], "0x21")

    def test_stabilize_video_clip_cancels_shake_and_shrinks_gif(self) -> None:
        w, h, pad = 240, 180, 24
        master = _make_textured_scene(w, h, pad=pad)
        shifts = [(0, 0), (5, -3), (-4, 4), (6, 2), (-5, -4), (4, -2), (-3, 5), (2, -1)]
        shaky_frames = []
        for dx, dy in shifts:
            # Frame shifted by (+dx, +dy) means cropping master at (pad - dx, pad - dy)
            crop = master.crop((pad - dx, pad - dy, pad - dx + w, pad - dy + h)).convert("RGBA")
            shaky_frames.append(crop)

        shaky_clip = MediaClip(
            frames=shaky_frames,
            durations_ms=[100.0] * len(shaky_frames),
            source_path=Path("shaky.mp4"),
            source_kind="video",
            original_size=(w, h),
        )

        stab_clip, stats = stabilize_video_clip(shaky_clip, strength=1.0)
        self.assertEqual(stats["applied"], 1.0)
        self.assertGreaterEqual(stats["max_shift_px"], 4.0)
        self.assertEqual(len(stab_clip.frames), len(shaky_frames))
        self.assertEqual(stab_clip.frames[0].size, (w, h))

        def mean_interframe_diff(seq):
            arrs = [np.asarray(f.convert("RGB"), dtype=np.float32)[20:-20, 20:-20] for f in seq]
            return float(np.mean([np.mean(np.abs(arrs[i] - arrs[0])) for i in range(1, len(arrs))]))

        diff_shaky = mean_interframe_diff(shaky_clip.frames)
        diff_stab = mean_interframe_diff(stab_clip.frames)
        self.assertLess(diff_stab, diff_shaky * 0.35)

        # Verify no black border artifacts on corners
        corner_min = min(float(np.asarray(f.convert("RGB"))[0, 0].mean()) for f in stab_clip.frames)
        self.assertGreater(corner_min, 20.0)

        # Verify GIF file size drops noticeably thanks to locked static background pixels
        with tempfile.TemporaryDirectory() as td:
            p_shaky = Path(td) / "shaky.gif"
            p_stab = Path(td) / "stab.gif"
            encode_steam_gif(shaky_clip.frames, p_shaky, fps=10.0)
            encode_steam_gif(stab_clip.frames, p_stab, fps=10.0)
            self.assertLess(p_stab.stat().st_size, p_shaky.stat().st_size * 0.75)

    def test_stabilize_skips_steady_clip(self) -> None:
        im = _make_textured_scene(160, 120, pad=0).convert("RGBA")
        steady = MediaClip(
            frames=[im.copy() for _ in range(5)],
            durations_ms=[100.0] * 5,
            source_path=Path("steady.mp4"),
            source_kind="video",
            original_size=(160, 120),
        )
        out_clip, stats = stabilize_video_clip(steady, strength=0.85)
        self.assertEqual(stats["applied"], 0.0)
        self.assertIs(out_clip, steady)

    def test_cli_studio_wiring_and_agent_cleanup(self) -> None:
        parser = steam_showcase.build_parser()
        args = parser.parse_args(["build", "-i", "clip.mp4", "-o", "out", "--parallax-3d", "--stabilize"])
        self.assertAlmostEqual(args.parallax_3d, 0.55)
        self.assertAlmostEqual(args.stabilize, 0.85)

        args2 = parser.parse_args(["build", "-i", "clip.mp4", "-o", "out", "--parallax-3d", "0.8", "--stabilize", "0.6"])
        self.assertAlmostEqual(args2.parallax_3d, 0.8)
        self.assertAlmostEqual(args2.stabilize, 0.6)

        with tempfile.TemporaryDirectory() as td:
            img_p = Path(td) / "demo.png"
            Image.new("RGB", (64, 64), (80, 100, 120)).save(img_p)
            studio.register_allowed_file(img_p)
            argv, _ = studio.build_cli_argv_from_payload(
                {
                    "input_path": str(img_p),
                    "mode": "artwork",
                    "cutout": "ai",
                    "parallax_3d": True,
                    "stabilize": True,
                }
            )
            self.assertIn("--parallax-3d", argv)
            self.assertIn("--stabilize", argv)

        # Agent/MCP files cleanly removed
        self.assertFalse((REPO_ROOT / "SKILL.md").exists())
        self.assertFalse((REPO_ROOT / "SKILL_EN.md").exists())
        self.assertFalse((REPO_ROOT / "scripts" / "mcp_server.py").exists())


if __name__ == "__main__":
    unittest.main()
