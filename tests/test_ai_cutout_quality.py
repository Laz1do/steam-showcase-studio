"""Tests for AI cutout quality upgrades:
1. Aspect-ratio-preserving letterbox inference (wide/tall GIF anti-squash)
2. Union alpha bounding-box auto-trim (wide foreground anti-shrink without motion jitter)
3. GIF 256-color dither detection & edge-preserving mask denoise
4. Local background-similarity hair/arm pocket cleanup + edge choke + color decontamination
5. Motion-adaptive temporal alpha stabilization (kills 1-frame flicker without ghosting fast limbs)
6. CLI & Studio payload wiring for the new cutout refinement parameters.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import steam_showcase
import studio
from core.ai_cutout import (
    _denoise_for_mask,
    _is_palette_dithered,
    _letterbox_to_square,
    predict_anime_mask,
    refine_cutout_rgba,
    stabilize_alpha_sequence,
)
from core.compositor import composite_foreground_frames, trim_foreground_union_bbox
from core.media import MediaClip


class _DummyInput:
    name = "input"


class _FakeSession:
    """Minimal mock ONNX session that records input tensor shape and echoes a centered band."""

    def __init__(self) -> None:
        self.last_tensor: np.ndarray | None = None

    def get_inputs(self):
        return [_DummyInput()]

    def run(self, _outputs, feed):
        tensor = feed["input"]
        self.last_tensor = tensor.copy()
        # Predict foreground wherever normalized R channel is clearly brighter than border
        r = tensor[:, 0:1, :, :]
        return [(r > 0.1).astype(np.float32)]


class TestAiCutoutQuality(unittest.TestCase):
    def test_letterbox_preserves_aspect_and_unpads_cleanly(self) -> None:
        # Wide 1200x300 banner with distinct sky-blue border & bright red subject in center
        wide = Image.new("RGB", (1200, 300), (20, 40, 80))
        ImageDraw.Draw(wide).rectangle([520, 40, 680, 260], fill=(245, 40, 40))

        sq, box = _letterbox_to_square(wide, target_size=1024)
        self.assertEqual(sq.size, (1024, 1024))
        pad_l, pad_t, cw, ch = box
        self.assertEqual((pad_l, cw, ch), (0, 1024, 256))
        self.assertEqual(pad_t, 384)
        # Edge-replicated top pad must match border color (not black 0,0,0)
        self.assertEqual(sq.getpixel((10, 10)), (20, 40, 80))

        # Tall 300x1200 portrait
        tall = Image.new("RGB", (300, 1200), (30, 50, 70))
        sq_t, box_t = _letterbox_to_square(tall, target_size=1024)
        self.assertEqual(sq_t.size, (1024, 1024))
        self.assertEqual(box_t, (384, 0, 256, 1024))

        # End-to-end predict_anime_mask with fake ONNX session unpads back to (1200, 300)
        fake = _FakeSession()
        with mock.patch("core.ai_cutout._get_session", return_value=fake):
            mask = predict_anime_mask(wide, feather=0.0, letterbox=True, denoise="off")
        self.assertEqual(mask.size, (1200, 300))
        # Center of red subject is foreground; far left border is background
        self.assertGreater(mask.getpixel((600, 150)), 220)
        self.assertLess(mask.getpixel((50, 150)), 20)

    def test_gif_dither_detection_and_mask_denoise(self) -> None:
        # 2-color dithered checkerboard (like a noisy 256-color GIF)
        arr = np.zeros((160, 160, 3), dtype=np.uint8)
        arr[::2, ::2] = (230, 230, 230)
        arr[1::2, 1::2] = (230, 230, 230)
        arr[::2, 1::2] = (170, 170, 170)
        arr[1::2, ::2] = (170, 170, 170)
        dithered = Image.fromarray(arr, mode="RGB")
        self.assertTrue(_is_palette_dithered(dithered))

        cleaned = _denoise_for_mask(dithered, denoise="auto")
        # Checkerboard variance drops sharply after median-blended denoise
        self.assertLess(float(np.std(np.asarray(cleaned, dtype=np.float32))), float(np.std(arr.astype(np.float32))))

        # Rich truecolor gradient (> 512 unique colors) must NOT be altered in auto mode
        gx = np.linspace(0, 255, 160, dtype=np.uint8)[None, :]
        gy = np.linspace(0, 255, 160, dtype=np.uint8)[:, None]
        grad = np.stack(
            [np.broadcast_to(gx, (160, 160)), np.broadcast_to(gy, (160, 160)), np.full((160, 160), 128, dtype=np.uint8)],
            axis=-1,
        )
        truecolor = Image.fromarray(grad, mode="RGB")
        self.assertFalse(_is_palette_dithered(truecolor))
        untouched = _denoise_for_mask(truecolor, denoise="auto")
        self.assertTrue(np.array_equal(np.asarray(untouched), grad))

    def test_refine_cutout_clears_arm_gap_pocket_and_decontaminates_white_halo(self) -> None:
        h, w = 200, 200
        # Bright white background (250, 250, 250)
        rgb = np.full((h, w, 3), 250, dtype=np.uint8)
        alpha = np.zeros((h, w), dtype=np.float32)

        # Solid royal-blue character torso/hair body
        rgb[50:150, 60:140] = (30, 80, 200)
        alpha[50:150, 60:140] = 1.0

        # Trapped white background pocket (armpit/hair gap) with dirty partial alpha=0.45
        rgb[85:115, 122:136] = (250, 250, 250)
        alpha[85:115, 122:136] = 0.45

        # Valid semi-transparent blue hair strand extending out into background (alpha=0.55)
        rgb[60:90, 52:58] = (30, 80, 200)
        alpha[60:90, 52:58] = 0.55

        # 2px white-contaminated halo right along top edge (alpha=0.48, blended 50/50 white+blue)
        rgb[48:50, 70:130] = (140, 165, 225)
        alpha[48:50, 70:130] = 0.48

        rgba = Image.fromarray(np.concatenate([rgb, np.full((h, w, 1), 255, dtype=np.uint8)], axis=-1), mode="RGBA")
        refined = refine_cutout_rgba(rgba, alpha, clean_strength=0.65, edge_choke=0.0, feather=0.35)
        out = np.asarray(refined, dtype=np.float32)

        # 1. Opaque interior RGB stays exact & opaque
        self.assertGreater(float(out[100, 90, 3]), 250.0)
        self.assertLess(abs(float(out[100, 90, 0]) - 30.0), 2.0)
        self.assertLess(abs(float(out[100, 90, 2]) - 200.0), 2.0)

        # 2. Trapped white pocket inside arm/hair gap is aggressively cleared
        pocket_alpha = float(out[95:105, 126:132, 3].mean()) / 255.0
        self.assertLess(pocket_alpha, 0.12)

        # 3. Valid blue hair strand survives cleanly
        hair_alpha = float(out[70:80, 54:57, 3].mean()) / 255.0
        self.assertGreater(hair_alpha, 0.35)

        # 4. White-contaminated top halo gets decontaminated toward blue (R drops well below 140)
        halo_r = float(out[49, 80:120, 0].mean())
        self.assertLess(halo_r, 115.0)

    def test_temporal_alpha_stabilization_kills_flicker_without_ghosting_fast_motion(self) -> None:
        h, w = 80, 80
        frames_rgb = [np.full((h, w, 3), 25, dtype=np.float32) for _ in range(5)]
        alphas = [np.zeros((h, w), dtype=np.float32) for _ in range(5)]

        # Region A (static background RGB across all 5 frames): rogue 1-frame mask glitch on frame 2
        alphas[2][10:30, 10:30] = 0.85

        # Region B (fast-swinging arm ONLY present on frame 2 with distinct warm color)
        frames_rgb[2][45:70, 45:70] = (235.0, 185.0, 165.0)
        alphas[2][45:70, 45:70] = 1.0

        stab = stabilize_alpha_sequence(frames_rgb, alphas, strength=0.8)
        # Region A rogue glitch suppressed strongly
        self.assertLess(float(stab[2][15:25, 15:25].mean()), 0.25)
        # Region B fast-moving arm remains sharp & opaque (zero ghosting)
        self.assertGreater(float(stab[2][50:65, 50:65].mean()), 0.92)
        # Adjacent frames do NOT gain ghosting in Region B
        self.assertLess(float(stab[1][50:65, 50:65].mean()), 0.05)
        self.assertLess(float(stab[3][50:65, 50:65].mean()), 0.05)

    def test_union_bbox_auto_trim_wide_gif_keeps_motion_and_enlarges_subject(self) -> None:
        # 3-frame wide 1000x400 cutout where character occupies x=420..520 -> x=450..550 -> x=480..580
        frames = []
        for dx in (0, 30, 60):
            im = Image.new("RGBA", (1000, 400), (0, 0, 0, 0))
            ImageDraw.Draw(im).rectangle([420 + dx, 40, 520 + dx, 360], fill=(220, 90, 110, 255))
            frames.append(im)

        trimmed = trim_foreground_union_bbox(frames)
        # All 3 frames share one tight union width (~160 + padding << 1000)
        self.assertEqual(len({f.size for f in trimmed}), 1)
        self.assertLess(trimmed[0].width, 220)
        self.assertGreaterEqual(trimmed[0].height, 320)

        # Verify relative +60px motion between frame 0 and frame 2 is preserved intact
        x0 = int(np.nonzero(np.asarray(trimmed[0])[..., 3] > 200)[1].min())
        x2 = int(np.nonzero(np.asarray(trimmed[2])[..., 3] > 200)[1].min())
        self.assertEqual(x2 - x0, 60)

        # End-to-end composite_foreground_frames: trimmed wide subject fills showcase much better
        bg = [Image.new("RGBA", (615, 506), (20, 24, 34, 255)) for _ in range(3)]
        fg_clip = MediaClip(
            frames=frames,
            durations_ms=[100.0] * 3,
            source_path=Path("wide.gif"),
            source_kind="gif",
            original_size=(1000, 400),
        )
        with mock.patch("core.ai_cutout.cutout_anime_frames", side_effect=lambda seq, **_kw: seq):
            comp_trimmed = composite_foreground_frames(bg, fg_clip, blend="ai", fg_scale=0.96, trim_fg=True)
            comp_untrimmed = composite_foreground_frames(bg, fg_clip, blend="ai", fg_scale=0.96, trim_fg=False)

        # Measure how many non-background reddish subject pixels appear on showcase
        red_trimmed = int((np.asarray(comp_trimmed[0])[..., 0] > 150).sum())
        red_untrimmed = int((np.asarray(comp_untrimmed[0])[..., 0] > 150).sum())
        self.assertGreater(red_trimmed, red_untrimmed * 3)

    def test_cli_and_studio_forward_new_cutout_flags(self) -> None:
        parser = steam_showcase.build_parser()
        args = parser.parse_args(
            [
                "build",
                "-i",
                "x.gif",
                "-o",
                "out",
                "--blend",
                "ai",
                "--cutout-clean",
                "0.7",
                "--cutout-choke",
                "0.5",
                "--no-trim-fg",
                "--no-temporal-smooth",
            ]
        )
        self.assertAlmostEqual(args.cutout_clean, 0.7)
        self.assertAlmostEqual(args.cutout_choke, 0.5)
        self.assertTrue(args.no_trim_fg)
        self.assertTrue(args.no_temporal_smooth)

        with tempfile.TemporaryDirectory() as td:
            img_p = Path(td) / "demo.png"
            Image.new("RGB", (64, 64), (100, 120, 140)).save(img_p)
            studio.register_allowed_file(img_p)
            argv, _ = studio.build_cli_argv_from_payload(
                {
                    "input_path": str(img_p),
                    "mode": "artwork",
                    "cutout": "ai",
                    "cutout_clean": 0.65,
                    "cutout_choke": 0.35,
                    "no_trim_fg": True,
                    "no_temporal_smooth": True,
                }
            )
            self.assertIn("--cutout-clean", argv)
            self.assertIn("0.65", argv)
            self.assertIn("--cutout-choke", argv)
            self.assertIn("0.35", argv)
            self.assertIn("--no-trim-fg", argv)
            self.assertIn("--no-temporal-smooth", argv)


if __name__ == "__main__":
    unittest.main()
