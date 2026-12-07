"""Unit tests for compositor crop focus, slicing geometry, and procedural effects."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.compositor import fit_image_to_canvas, slice_frames_for_showcase
from core.effects import EffectContext, apply_effect_pipeline
from core.specs import get_spec


class TestCompositorAndEffects(unittest.TestCase):
    def test_focus_x_shifts_horizontal_crop(self) -> None:
        # Left half pure red, right half pure blue (400x100)
        src = Image.new("RGBA", (400, 100), (255, 0, 0, 255))
        for x in range(200, 400):
            for y in range(100):
                src.putpixel((x, y), (0, 0, 255, 255))

        left_crop = fit_image_to_canvas(src, 100, 100, fit="cover", focus_x=0.0, focus_y=0.5)
        right_crop = fit_image_to_canvas(src, 100, 100, fit="cover", focus_x=1.0, focus_y=0.5)

        self.assertGreater(left_crop.getpixel((50, 50))[0], 200)
        self.assertLess(left_crop.getpixel((50, 50))[2], 30)
        self.assertGreater(right_crop.getpixel((50, 50))[2], 200)
        self.assertLess(right_crop.getpixel((50, 50))[0], 30)

    def test_slice_frames_all_modes(self) -> None:
        for mode in ("artwork", "featured", "workshop", "screenshot"):
            spec = get_spec(mode)
            canvas = Image.new("RGBA", (spec.canvas_width, 160), (40, 50, 60, 255))
            sliced = slice_frames_for_showcase([canvas, canvas.copy()], spec)
            self.assertEqual(len(sliced), len(spec.slices))
            for s in spec.slices:
                self.assertIn(s.name, sliced)
                self.assertEqual(len(sliced[s.name]), 2)
                self.assertEqual(sliced[s.name][0].size, (s.width, 160))

    def test_builtin_effects_pipeline(self) -> None:
        spec = get_spec("featured")
        frames = [Image.new("RGBA", (160, 120), (30, 40, 55, 255)) for _ in range(6)]
        ctx = EffectContext(
            width=160,
            height=120,
            fps=12.0,
            duration=0.5,
            spec=spec,
            params={"particles_style": "sakura"},
        )
        out = apply_effect_pipeline(frames, ["breathe", "glow", "particles", "vignette"], ctx)
        self.assertEqual(len(out), 6)
        self.assertTrue(all(f.size == (160, 120) for f in out))


if __name__ == "__main__":
    unittest.main()
