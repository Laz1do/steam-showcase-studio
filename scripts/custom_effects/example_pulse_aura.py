"""Example custom dynamic effect plugin for Steam Showcase Skill.

Demonstrates how to write a bespoke, seamlessly looping procedural animation
(here: neon music-spectrum visualizer bars along the bottom + subtle energy pulse)
and plug it into `steam_showcase.py --custom-effect`.

Usage:
    python scripts/steam_showcase.py build -i art.png -m featured -o out_dir ^
        --duration 3.5 --fps 16 --effect breathe ^
        --custom-effect scripts/custom_effects/example_pulse_aura.py ^
        --effect-opt bar_count=32 --effect-opt bar_color=#66c0f4
"""

from __future__ import annotations

import math
from typing import List

from PIL import Image, ImageDraw, ImageFilter


def apply(frames: List[Image.Image], ctx) -> List[Image.Image]:
    """Add seamless looping cyber audio-spectrum bars along the bottom edge."""
    w, h = ctx.width, ctx.height
    n = len(frames)

    bar_count = int(ctx.params.get("bar_count", 28))
    max_bar_h = int(ctx.params.get("bar_height", max(26, int(h * 0.11))))
    color_a = ctx.parse_color(str(ctx.params.get("bar_color", "#66c0f4")), (102, 192, 244))
    color_b = ctx.parse_color(str(ctx.params.get("bar_color2", "#c77dff")), (199, 125, 255))

    margin_x = 18
    usable_w = max(40, w - margin_x * 2)
    step = usable_w / max(1, bar_count)
    bar_w = max(2, int(step * 0.58))
    base_y = h - 10

    out: List[Image.Image] = []
    for idx, frame in enumerate(frames):
        t = idx / max(1, n)
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)

        for k in range(bar_count):
            u = k / max(1, bar_count - 1)
            # Sum integer harmonics of 2*pi*t so frame N matches frame 0 seamlessly
            wave = (
                0.45 * math.sin(2.0 * math.pi * (t * 2.0 + u * 2.2))
                + 0.35 * math.sin(2.0 * math.pi * (t * 3.0 - u * 3.7))
                + 0.20 * math.cos(2.0 * math.pi * (t * 1.0 + u * 5.0))
            )
            env = 0.35 + 0.65 * math.sin(math.pi * u)  # Taller in middle, softer at edges
            norm = max(0.08, min(1.0, (0.5 + 0.5 * wave) * env))
            bh = max(4, int(round(norm * max_bar_h)))

            x0 = int(round(margin_x + k * step))
            x1 = x0 + bar_w
            y0 = base_y - bh
            y1 = base_y

            r = int(round(color_a[0] * (1 - u) + color_b[0] * u))
            g = int(round(color_a[1] * (1 - u) + color_b[1] * u))
            b = int(round(color_a[2] * (1 - u) + color_b[2] * u))

            draw.rounded_rectangle((x0, y0, x1, y1), radius=2, fill=(r, g, b, 215))

        glow = layer.filter(ImageFilter.GaussianBlur(radius=4.0))
        merged = Image.alpha_composite(frame.convert("RGBA"), glow)
        merged = Image.alpha_composite(merged, layer)
        out.append(merged)

    return out
