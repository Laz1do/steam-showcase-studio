"""Unit tests for Steam profile background alignment, CSS width normalization, and live calibration."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import studio
from core.compositor import extract_bg_showcase_frames, normalize_bg_frame_for_steam
from core.gif_encoder import EncodeResult
from core.media import MediaClip
from core.preview import generate_preview_html
from core.specs import compute_bg_showcase_box, get_spec, resolve_calibrated_bg_coords


def _make_coord_gradient_image(w: int, h: int) -> Image.Image:
    """Create a synthetic image whose RGB channels encode normalized (x, y) coordinates."""
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.clip((xs / max(1.0, w - 1.0)) * 255.0, 0, 255).astype(np.uint8)
    g = np.clip((ys / max(1.0, h - 1.0)) * 255.0, 0, 255).astype(np.uint8)
    b = np.full((h, w), 128, dtype=np.uint8)
    a = np.full((h, w), 255, dtype=np.uint8)
    return Image.fromarray(np.stack([r, g, b, a], axis=-1), mode="RGBA")


class TestBgAlignment(unittest.TestCase):
    def test_all_showcase_mode_vertical_offsets_match_live_steam_css(self) -> None:
        self.assertEqual(get_spec("featured").bg_offset_y, 256)
        self.assertEqual(get_spec("featured").inner_offset_y, 16)
        self.assertEqual(get_spec("artwork").bg_offset_y, 256)
        self.assertEqual(get_spec("artwork").inner_offset_y, 16)
        self.assertEqual(get_spec("screenshot").bg_offset_y, 301)
        self.assertEqual(get_spec("screenshot").inner_offset_y, 61)
        self.assertEqual(get_spec("workshop").bg_offset_y, 380)
        self.assertEqual(get_spec("workshop").inner_offset_y, 140)
        self.assertEqual(get_spec("guide").bg_offset_y, 376)
        self.assertEqual(get_spec("guide").inner_offset_y, 136)

    def test_animated_non_1920_bg_normalized_to_1920_before_crop(self) -> None:
        # Steam CSS always forces `.profile_animated_background > video { width: 1920px }` on <=1920 viewports.
        for src_w, src_h in ((1280, 720), (2560, 1440)):
            grad = _make_coord_gradient_image(src_w, src_h)
            clip = MediaClip(
                frames=[grad, grad.copy()],
                durations_ms=[50.0, 50.0],
                source_path=Path("bg.webm"),
                source_kind="video",
                original_size=(src_w, src_h),
            )
            spec = get_spec("featured")
            frames, box = extract_bg_showcase_frames(clip, spec, target_height=800)
            self.assertEqual(box, (495, 256, 630, 800))
            self.assertEqual(frames[0].size, (630, 800))

            # Verify top-left pixel (495, 256) on 1920x1080 matches expected normalized coordinates
            px = frames[0].getpixel((0, 0))
            expected_r = (495.0 / 1919.0) * 255.0
            expected_g = (256.0 / 1079.0) * 255.0
            self.assertAlmostEqual(px[0], expected_r, delta=2.5)
            self.assertAlmostEqual(px[1], expected_g, delta=2.5)

    def test_static_original_size_bg_stays_native_1to1(self) -> None:
        grad = _make_coord_gradient_image(1600, 900)
        clip = MediaClip(
            frames=[grad],
            durations_ms=[100.0],
            source_path=Path("bg.jpg"),
            source_kind="image",
            original_size=(1600, 900),
        )
        spec = get_spec("featured")
        frames, box = extract_bg_showcase_frames(clip, spec, target_height=500)
        # 1600 // 2 - 465 = 335
        self.assertEqual(box, (335, 256, 630, 500))
        self.assertEqual(frames[0].size, (630, 500))

        # Explicit render_width scales static background when requested (e.g. matching 1920 viewport)
        norm = normalize_bg_frame_for_steam(grad, is_animated=False, render_width=1920)
        self.assertEqual(norm.size, (1920, 1080))

    def test_target_height_exceeding_avail_h_never_stretches_vertically(self) -> None:
        # 1920x1080 with screenshot mode (y=301) has avail_h = 1080 - 301 = 779px.
        # Requesting target_height=900 must clamp to 779px instead of vertically stretching 779 -> 900!
        grad = _make_coord_gradient_image(1920, 1080)
        clip = MediaClip(
            frames=[grad],
            durations_ms=[100.0],
            source_path=Path("bg.jpg"),
            source_kind="image",
            original_size=(1920, 1080),
        )
        spec = get_spec("screenshot")
        frames, box = extract_bg_showcase_frames(clip, spec, target_height=900)
        self.assertEqual(box, (495, 301, 615, 779))
        self.assertEqual(frames[0].size, (615, 779))

        # Verify bottom row corresponds to bg y=1079 (1:1 aspect ratio, zero distortion)
        top_px = frames[0].getpixel((10, 0))
        bot_px = frames[0].getpixel((10, 778))
        self.assertAlmostEqual(top_px[1], (301.0 / 1079.0) * 255.0, delta=1.5)
        self.assertAlmostEqual(bot_px[1], 255.0, delta=1.5)

    def test_workshop_clamps_uniformly_without_distortion(self) -> None:
        # 1920x1080 with workshop mode (y=380) -> avail_h = 700px on 626px display width.
        # Scale ratio = 766 / 626 = 1.22364; max uniform output height = round(700 * 766 / 626) = 857px.
        grad = _make_coord_gradient_image(1920, 1080)
        clip = MediaClip(
            frames=[grad],
            durations_ms=[100.0],
            source_path=Path("bg.jpg"),
            source_kind="image",
            original_size=(1920, 1080),
        )
        spec = get_spec("workshop")
        frames, box = extract_bg_showcase_frames(clip, spec, target_height=1200)
        self.assertEqual(box, (496, 380, 626, 700))
        self.assertEqual(frames[0].size, (766, round(700 * 766 / 626)))

    def test_bg_dx_and_bg_dy_nudge(self) -> None:
        spec = get_spec("featured")
        box = compute_bg_showcase_box(1920, 1080, spec, bg_dx=12, bg_dy=-14)
        self.assertEqual(box, (507, 242, 630, 838))

    def test_live_calibration_compensates_tall_header_and_slot_position(self) -> None:
        spec_feat = get_spec("featured")
        # User has a tall bio making profile_header_bg = 280px (+56px) -> content_top_rel = 296px
        meta_tall = {
            "bg_kind": "animated_webm",
            "is_full_width_bg": False,
            "header_height": 280,
            "content_top_rel": 296,
            "slots": [],
        }
        cal = resolve_calibrated_bg_coords(spec_feat, meta_tall, bg_height_px=1080)
        self.assertEqual(cal["header_delta"], 56)
        self.assertEqual(cal["bg_y"], 312)  # 296 + 16
        self.assertEqual(cal["effective_y"], 312)
        self.assertEqual(cal["warnings"], [])

        # Existing slot #2 explicitly targeted
        meta_slots = {
            "bg_kind": "static_image",
            "is_full_width_bg": True,
            "header_height": 224,
            "content_top_rel": 240,
            "slots": [
                {"slot": 1, "mode_guess": "other", "top_rel_y": 240, "height": 280, "first_img_rel_x": None, "first_img_rel_y": None},
                {"slot": 2, "mode_guess": "featured", "top_rel_y": 532, "height": 420, "first_img_rel_x": 495, "first_img_rel_y": 548},
            ],
        }
        cal2 = resolve_calibrated_bg_coords(spec_feat, meta_slots, equip_slot=2, bg_dy=-4, bg_height_px=1080)
        self.assertEqual(cal2["bg_x"], 495)
        self.assertEqual(cal2["bg_y"], 548)
        self.assertEqual(cal2["effective_y"], 544)
        self.assertEqual(cal2["calibration_source"], "live_slot_2_img")
        self.assertTrue(any("全屏" in w and "原始尺寸" in w for w in cal2["warnings"]))

    def test_studio_payload_forwards_bg_alignment_args(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_path = Path(td) / "char.png"
            Image.new("RGBA", (200, 200), (255, 100, 100, 255)).save(img_path)
            studio.register_allowed_file(img_path)
            argv, _ = studio.build_cli_argv_from_payload({
                "input_path": str(img_path),
                "mode": "featured",
                "cutout": "ai",
                "bg_source": "auto",
                "bg_dx": "5",
                "bg_dy": "-14",
                "bg_render_width": "1920",
                "deploy": "local",
            })
            self.assertIn("--bg-dx", argv)
            self.assertEqual(argv[argv.index("--bg-dx") + 1], "5")
            self.assertIn("--bg-dy", argv)
            self.assertEqual(argv[argv.index("--bg-dy") + 1], "-14")
            self.assertIn("--bg-render-width", argv)
            self.assertEqual(argv[argv.index("--bg-render-width") + 1], "1920")

    def test_preview_html_matches_myart_vs_screenshot_and_shows_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            dummy_gif = out / "featured_artwork.gif"
            dummy_gif.write_bytes(b"GIF89a")
            res = [
                EncodeResult(
                    path=dummy_gif,
                    width=630,
                    height=800,
                    frame_count=1,
                    fps=0.0,
                    colors=256,
                    dither="PNG-24bit",
                    size_bytes=1024,
                    target_bytes=5_000_000,
                    tail_patched=True,
                    workshop_height_patched=False,
                    used_gifsicle=False,
                )
            ]
            html_path = generate_preview_html(
                out_dir=out,
                spec=get_spec("featured"),
                results=res,
                extra_meta={
                    "bg_calibration": {
                        "header_height": 270,
                        "warnings": ["全屏模式提醒测试"],
                    }
                },
            )
            txt = html_path.read_text(encoding="utf-8")
            self.assertIn("height: 270px;", txt)
            self.assertIn("showcase-box myart", txt)
            self.assertNotIn('<div class="showcase-header">', txt)
            self.assertIn("全屏模式提醒测试", txt)


if __name__ == "__main__":
    unittest.main()
