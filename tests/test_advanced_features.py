"""Unit tests for motion-adaptive GIF delay, cutout light wrap, --json CLI, batch, custom effects hot-load, and MCP server."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mcp_server
import steam_showcase
from core.compositor import composite_foreground_frames
from core.effects import apply_effect_pipeline, discover_user_effects, EffectContext
from core.gif_encoder import compact_motion_adaptive_frames, encode_steam_gif, inspect_gif_binary
from core.media import MediaClip
from core.specs import get_spec


class TestAdvancedFeatures(unittest.TestCase):
    def test_motion_adaptive_merges_static_stretches_preserving_duration(self) -> None:
        # 12 frames: frames 0..5 static, frames 6..8 moving dot, frames 9..11 static
        frames = []
        for i in range(12):
            im = Image.new("RGBA", (120, 90), (24, 30, 44, 255))
            d = ImageDraw.Draw(im)
            cx = 30 if i < 6 else (30 + (i - 5) * 20 if i < 9 else 90)
            d.ellipse([cx - 12, 33, cx + 12, 57], fill=(232, 76, 79, 255))
            frames.append(im)

        kept, delays = compact_motion_adaptive_frames(frames, base_fps=12.0, diff_threshold=5.0, exact_loop_seconds=1.2)
        self.assertLess(len(kept), len(frames))
        self.assertEqual(len(kept), len(delays))
        self.assertEqual(sum(delays), 120)
        self.assertGreater(max(delays), min(delays))

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "vfr.gif"
            res = encode_steam_gif(
                frames,
                out,
                fps=12.0,
                exact_loop_seconds=1.2,
                motion_adaptive=True,
                motion_threshold=5.0,
            )
            info = inspect_gif_binary(out)
            self.assertTrue(res.within_limit)
            self.assertLess(info["frames"], 12)
            self.assertAlmostEqual(info["duration_sec"], 1.2, delta=0.03)
            self.assertEqual(info["tail_byte"], "0x21")

    def test_cutout_light_wrap_and_color_harmonize(self) -> None:
        # Warm bright orange background + neutral gray circular foreground cutout
        bg = Image.new("RGBA", (160, 160), (245, 140, 60, 255))
        fg = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        ImageDraw.Draw(fg).ellipse([10, 10, 90, 90], fill=(120, 120, 120, 255))
        fg_clip = MediaClip(frames=[fg], durations_ms=[100.0], source_path=Path("fg.png"), source_kind="image", original_size=(100, 100))

        plain = composite_foreground_frames([bg], fg_clip, blend="alpha", fg_scale=0.625, light_wrap=0.0, color_harmonize=0.0)[0]
        wrapped = composite_foreground_frames([bg], fg_clip, blend="alpha", fg_scale=0.625, light_wrap=0.5, color_harmonize=0.25)[0]

        p_arr = np.asarray(plain.convert("RGB"), dtype=np.float32)
        w_arr = np.asarray(wrapped.convert("RGB"), dtype=np.float32)
        # Rim pixel near circle edge (~x=80, y=42) must pick up warm orange R>B tint compared to neutral plain
        rim_plain = p_arr[42, 80]
        rim_wrap = w_arr[42, 80]
        self.assertGreater(float(rim_wrap[0] - rim_wrap[2]), float(rim_plain[0] - rim_plain[2]) + 10.0)

    def test_cli_json_output_and_structured_error(self) -> None:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = steam_showcase.main(["info", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out_buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["command"], "info")
        self.assertIn("version", payload["data"])

        # Structured error JSON on missing input file
        out_buf2 = io.StringIO()
        err_buf2 = io.StringIO()
        with contextlib.redirect_stdout(out_buf2), contextlib.redirect_stderr(err_buf2):
            rc2 = steam_showcase.main(["cutout", "nonexistent_12345.png", "--json"])
        self.assertNotEqual(rc2, 0)
        err_payload = json.loads(out_buf2.getvalue())
        self.assertFalse(err_payload["ok"])
        self.assertEqual(err_payload["error_code"], "FILE_NOT_FOUND")

    def test_hot_loaded_custom_effects_discovery_and_execution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fx_dir = Path(td)
            marker = fx_dir / "should_not_execute_on_discover.txt"
            plugin = fx_dir / "tint_test.py"
            plugin.write_text(
                f'''"""Warm test tint plugin."""
from pathlib import Path
Path({str(marker)!r}).write_text("ran")
EFFECT_NAME = "暖色测试"
def apply(frames, ctx):
    return frames
''',
                encoding="utf-8",
            )
            old_env = os.environ.get("STEAM_SHOWCASE_EFFECTS_DIR")
            os.environ["STEAM_SHOWCASE_EFFECTS_DIR"] = str(fx_dir)
            try:
                discovered = discover_user_effects()
                self.assertEqual(len(discovered), 1)
                self.assertEqual(discovered[0]["name"], "暖色测试")
                # AST-based discovery MUST NOT execute the module!
                self.assertFalse(marker.exists())

                # Shorthand ID execution works
                spec = get_spec("featured")
                ctx = EffectContext(width=64, height=64, fps=10.0, duration=0.2, spec=spec)
                frames = [Image.new("RGBA", (64, 64), (20, 30, 40, 255)) for _ in range(2)]
                out = apply_effect_pipeline(frames, [], ctx, custom_effect_paths=["tint_test"])
                self.assertEqual(len(out), 2)
            finally:
                if old_env is None:
                    os.environ.pop("STEAM_SHOWCASE_EFFECTS_DIR", None)
                else:
                    os.environ["STEAM_SHOWCASE_EFFECTS_DIR"] = old_env

    def test_batch_folder_and_overview_html(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            in_dir = Path(td) / "inputs"
            out_dir = Path(td) / "batch_out"
            in_dir.mkdir()
            Image.new("RGB", (320, 240), (70, 95, 130)).save(in_dir / "a.png")
            Image.new("RGB", (320, 240), (140, 80, 95)).save(in_dir / "b.png")

            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = steam_showcase.main(["batch", str(in_dir), "-o", str(out_dir), "-m", "featured", "--static", "--json"])
            self.assertEqual(rc, 0)
            res = json.loads(out_buf.getvalue())
            self.assertTrue(res["ok"])
            self.assertEqual(res["data"]["total"], 2)
            self.assertEqual(res["data"]["succeeded"], 2)
            self.assertTrue((out_dir / "batch_overview.html").exists())
            self.assertTrue((out_dir / "batch_summary.json").exists())

    def test_mcp_server_jsonrpc_protocol(self) -> None:
        init_resp = mcp_server.handle_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
        )
        self.assertIsNotNone(init_resp)
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "steam-showcase-studio")

        # Notification returns None
        notif = mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertIsNone(notif)

        tools_resp = mcp_server.handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
        self.assertIn("build_showcase", tool_names)
        self.assertIn("fetch_steam_bg", tool_names)
        self.assertIn("cutout_anime", tool_names)
        self.assertIn("upload_showcase", tool_names)

        # Call get_environment_info via MCP
        call_resp = mcp_server.handle_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_environment_info", "arguments": {}}}
        )
        self.assertFalse(call_resp["result"]["isError"])
        body = json.loads(call_resp["result"]["content"][0]["text"])
        self.assertTrue(body["ok"])
        self.assertIn("python", body["data"])


if __name__ == "__main__":
    unittest.main()
