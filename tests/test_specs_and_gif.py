"""Unit tests for Steam showcase specs, Bresenham sync, GIF encoding, and binary hex patches."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.gif_encoder import (
    bresenham_centisecond_delays,
    encode_steam_gif,
    inspect_gif_binary,
    patch_gif_file,
)
from core.specs import get_spec


def _make_animated_frames(width: int, height: int, count: int = 8) -> list[Image.Image]:
    frames = []
    for i in range(count):
        im = Image.new("RGBA", (width, height), (28, 34, 48, 255))
        draw = ImageDraw.Draw(im)
        cx = int((i / max(1, count)) * width)
        draw.ellipse([cx - 18, height // 2 - 18, cx + 18, height // 2 + 18], fill=(232, 76, 79, 255))
        frames.append(im)
    return frames


class TestSpecsAndGif(unittest.TestCase):
    def test_showcase_specs(self) -> None:
        art = get_spec("artwork")
        self.assertEqual(art.canvas_width, 615)
        self.assertEqual(art.gap, 9)
        self.assertEqual([(s.name, s.x, s.width) for s in art.slices], [("artwork_main", 0, 506), ("artwork_side", 515, 100)])

        feat = get_spec("featured")
        self.assertEqual(feat.canvas_width, 630)
        self.assertEqual(len(feat.slices), 1)
        self.assertEqual(feat.slices[0].width, 630)

        ws = get_spec("workshop")
        self.assertEqual(ws.canvas_width, 766)
        self.assertEqual(len(ws.slices), 5)
        self.assertTrue(all(s.width == 150 for s in ws.slices))
        self.assertEqual(ws.workshop_height_pad, 100)

        shot = get_spec("screenshot")
        self.assertEqual(shot.canvas_width, 615)
        self.assertEqual(len(shot.slices), 2)

    def test_bresenham_exact_centisecond_sum(self) -> None:
        delays = bresenham_centisecond_delays(24, 3.33)
        self.assertEqual(len(delays), 24)
        self.assertEqual(sum(delays), 333)
        self.assertLessEqual(max(delays) - min(delays), 1)

    def test_encode_and_hex_patch_roundtrip(self) -> None:
        frames = _make_animated_frames(120, 90, count=8)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "sample.gif"
            res = encode_steam_gif(
                frames,
                out,
                fps=12.0,
                target_mb=4.9,
                exact_loop_seconds=1.0,
                patch_tail=True,
            )
            self.assertTrue(out.exists())
            self.assertTrue(res.within_limit)
            self.assertTrue(res.tail_patched)

            info = inspect_gif_binary(out)
            self.assertEqual(info["width"], 120)
            self.assertEqual(info["height"], 90)
            self.assertEqual(info["tail_byte"], "0x21")
            self.assertTrue(info["steam_patched"])
            self.assertAlmostEqual(info["duration_sec"], 1.0, delta=0.02)

            restored = patch_gif_file(out, mode="restore")
            self.assertEqual(restored["tail_byte"], "0x3B")
            self.assertFalse(restored["steam_patched"])

            repatched = patch_gif_file(out, mode="patch")
            self.assertEqual(repatched["tail_byte"], "0x21")
            self.assertTrue(repatched["steam_patched"])

    def test_workshop_100px_pad_and_logical_height_restore(self) -> None:
        frames = _make_animated_frames(150, 120, count=6)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "workshop_1.gif"
            res = encode_steam_gif(
                frames,
                out,
                fps=10.0,
                target_mb=4.9,
                patch_tail=True,
                workshop_height_pad=100,
            )
            self.assertTrue(res.workshop_height_patched)
            raw = out.read_bytes()
            logical_h = raw[8] | (raw[9] << 8)
            # Logical Screen Height in GIF header must be restored back to original 120px (not 220px)
            self.assertEqual(logical_h, 120)
            self.assertEqual(raw[-1], 0x21)


if __name__ == "__main__":
    unittest.main()
