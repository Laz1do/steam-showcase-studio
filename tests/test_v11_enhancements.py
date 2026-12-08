"""Unit tests for media decode (rotation/HDR/WebP), seamless loops, FPS lock, Guide & Waterfall, BG resolver, proxy & preflight."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import steam_showcase
from core.gif_encoder import encode_steam_gif, inspect_gif_binary
from core.media import (
    MediaClip,
    apply_loop_mode,
    find_best_loop_segment,
    load_media,
    parse_ffmpeg_probe_stderr,
    resolve_proxy,
)
from core.specs import get_spec
from core.steam_bg_resolver import (
    extract_cdn_media_from_html,
    extract_points_shop_defid,
    is_steam_bg_page_url,
    parse_market_listing_html,
    parse_points_shop_api_response,
)
from core.uploader import SHOWCASE_TYPE_IDS, _parse_steam_login_secure_cookie, preflight_steam_upload


class TestMediaDecodeAndLoops(unittest.TestCase):
    def test_rotation_metadata_swaps_dimensions_and_detects_hdr(self) -> None:
        # Vertical iPhone video (1920x1080 coded with -90 deg displaymatrix + HDR HLG)
        stderr_vertical_hdr = (
            "Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'iphone.mov':\n"
            "  Duration: 00:00:08.50, start: 0.000000, bitrate: 14000 kb/s\n"
            "  Stream #0:0[0x1](und): Video: hevc (Main 10), yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67), "
            "1920x1080, 60 fps, 60 tbr\n"
            "    Side data:\n"
            "      displaymatrix: rotation of -90.00 degrees\n"
        )
        info = parse_ffmpeg_probe_stderr(stderr_vertical_hdr)
        self.assertEqual((info["width"], info["height"]), (1080, 1920))
        self.assertAlmostEqual(info["fps"], 60.0)
        self.assertAlmostEqual(info["duration"], 8.5)
        self.assertTrue(info["is_hdr"])

        # 10-bit SDR anime (bt709) must NOT trigger HDR tone mapping, and 180 deg must NOT swap W/H
        stderr_sdr10 = (
            "  Duration: 00:01:30.00\n"
            "  Stream #0:0: Video: h264 (High 10), yuv420p10le(tv, bt709), 1920x1080, 23.98 fps\n"
            "      rotate          : 180\n"
        )
        info2 = parse_ffmpeg_probe_stderr(stderr_sdr10)
        self.assertEqual((info2["width"], info2["height"]), (1920, 1080))
        self.assertFalse(info2["is_hdr"])

        # FFmpeg 8+ prints two-word "Display Matrix: rotation of 90.00 degrees"
        stderr_ff8 = (
            "  Duration: 00:00:03.00\n"
            "  Stream #0:0[0x1](und): Video: h264 (High), yuv420p(progressive), 640x360, 30 fps\n"
            "    Side data:\n"
            "      Display Matrix: rotation of 90.00 degrees\n"
        )
        info3 = parse_ffmpeg_probe_stderr(stderr_ff8)
        self.assertEqual((info3["width"], info3["height"]), (360, 640))
        self.assertEqual(info3["rotation"], 90.0)

    def test_animated_webp_multiframe_decode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            webp_path = Path(td) / "anim.webp"
            frames = [
                Image.new("RGBA", (120, 80), (40 + i * 40, 80, 140, 255))
                for i in range(4)
            ]
            frames[0].save(
                webp_path,
                format="WEBP",
                save_all=True,
                append_images=frames[1:],
                duration=80,
                loop=0,
            )
            clip = load_media(webp_path)
            self.assertEqual(clip.source_kind, "webp")
            self.assertEqual(len(clip.frames), 4)
            self.assertEqual(clip.original_size, (120, 80))

    def test_loop_modes_crossfade_and_pingpong(self) -> None:
        frames = [
            Image.new("RGBA", (64, 48), (i * 25, 100, 255 - i * 25, 255))
            for i in range(10)
        ]
        clip = MediaClip(
            frames=frames,
            durations_ms=[100.0] * 10,
            source_path=Path("clip.gif"),
            source_kind="gif",
            original_size=(64, 48),
        )

        pp = apply_loop_mode(clip, mode="pingpong")
        # 10 forward + 8 interior reversed = 18 frames
        self.assertEqual(len(pp.frames), 18)
        self.assertEqual(pp.frames[10].getpixel((5, 5)), frames[8].getpixel((5, 5)))
        self.assertEqual(pp.frames[-1].getpixel((5, 5)), frames[1].getpixel((5, 5)))

        cf = apply_loop_mode(clip, mode="crossfade", crossfade_sec=0.3)
        self.assertEqual(len(cf.frames), 7)
        # First frame must be blended between tail (frame 7) and head (frame 0)
        p0 = cf.frames[0].getpixel((5, 5))[0]
        self.assertGreater(p0, 0)
        self.assertLess(p0, frames[7].getpixel((5, 5))[0])

    def test_auto_loop_finder_on_periodic_gif(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            gif_path = Path(td) / "periodic.gif"
            # Build 24 frames (4.8s @ 5fps) where frames 4..16 form a clean sine wave loop
            frames = []
            for i in range(24):
                im = Image.new("RGB", (96, 64), (20, 28, 42))
                d = ImageDraw.Draw(im)
                phase = (i - 4) % 12
                cx = 16 + int(abs(6 - phase) * 10)
                d.ellipse([cx - 8, 22, cx + 8, 42], fill=(232, 76, 79))
                frames.append(im)
            frames[0].save(gif_path, save_all=True, append_images=frames[1:], duration=200, loop=0)

            res = find_best_loop_segment(gif_path, target_duration=2.4, min_duration=1.6, max_duration=3.2, scan_fps=5.0)
            self.assertGreater(res["analyzed_frames"], 10)
            self.assertGreaterEqual(res["duration"], 1.6)
            self.assertLessEqual(res["seam_diff"], 2.0)


class TestGuideWaterfallParallelAndResolver(unittest.TestCase):
    def test_guide_showcase_spec_and_build(self) -> None:
        spec = get_spec("guide")
        self.assertEqual(spec.canvas_width, 612)
        self.assertEqual(len(spec.slices), 4)
        self.assertEqual(spec.workshop_height_pad, 100)
        self.assertIn("file_type", spec.console_js)
        self.assertIn("9", spec.console_js)
        self.assertEqual(SHOWCASE_TYPE_IDS["guide"], "16")

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "banner.png"
            out_dir = Path(td) / "out_guide"
            Image.new("RGB", (612, 240), (65, 95, 140)).save(src)

            out_buf, err_buf = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = steam_showcase.main(["build", "-m", "guide", "-i", str(src), "--static", "-o", str(out_dir), "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(out_buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(len(payload["data"]["manifest"]["files"]), 4)
            info = inspect_gif_binary(out_dir / "guide_1.gif")
            self.assertEqual((info["width"], info["height"]), (150, 240))
            self.assertEqual(info["tail_byte"], "0x21")

    def test_waterfall_two_rows_and_locked_fps_parallel_encode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # 1) Waterfall 2-row static build
            tall = Path(td) / "tall.png"
            wf_out = Path(td) / "wf_out"
            Image.new("RGB", (615, 900), (88, 120, 155)).save(tall)
            out_buf, err_buf = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = steam_showcase.main([
                    "build", "-m", "artwork", "-i", str(tall), "--static",
                    "--waterfall-rows", "2", "--waterfall-gap", "66",
                    "-o", str(wf_out), "--json",
                ])
            self.assertEqual(rc, 0)
            wf_data = json.loads(out_buf.getvalue())["data"]
            self.assertEqual(wf_data["manifest"]["waterfall_rows"], 2)
            self.assertEqual(len(wf_data["manifest"]["rows"]), 2)
            self.assertTrue((wf_out / "row_1" / "artwork_main.png").exists())
            self.assertTrue((wf_out / "row_2" / "artwork_side.png").exists())
            self.assertTrue((wf_out / "preview.html").exists())

            # 2) Locked FPS encode verification
            frames = [Image.new("RGBA", (100, 100), (i * 20, 60, 120, 255)) for i in range(8)]
            g_out = Path(td) / "locked.gif"
            enc = encode_steam_gif(frames, g_out, fps=16.0, locked_fps=12.0)
            self.assertTrue(enc.within_limit)
            self.assertAlmostEqual(enc.fps, 12.0, delta=0.5)

    def test_steam_bg_resolver_parsers(self) -> None:
        ps_url = "https://store.steampowered.com/points/shop/c/backgrounds/reward/298123"
        mkt_url = "https://steamcommunity.com/market/listings/753/12345-Neon%20City"
        self.assertTrue(is_steam_bg_page_url(ps_url))
        self.assertTrue(is_steam_bg_page_url(mkt_url))
        self.assertFalse(is_steam_bg_page_url("https://shared.fastly.steamstatic.com/foo.webm"))
        self.assertEqual(extract_points_shop_defid(ps_url), 298123)

        api_payload = {
            "response": {
                "definitions": [
                    {
                        "appid": 1245620,
                        "name": "Starlight Drift",
                        "community_item_data": {
                            "item_movie_webm": "abc123.webm",
                            "item_image_large": "abc123.jpg",
                        },
                    }
                ]
            }
        }
        parsed = parse_points_shop_api_response(api_payload)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["bg_kind"], "animated_webm")
        self.assertIn("/1245620/abc123.webm", parsed["bg_url"])

        market_html = (
            '<script>var g_rgAssets = {"753":{"6":{"1":{'
            '"market_name":"Neon Night","market_fee_app":570,'
            '"actions":[{"name":"View Full Size","link":"https://cdn.akamai.steamstatic.com/steamcommunity/public/images/items/570/neon.jpg"}]'
            '}}}};</script>'
        )
        mkt_parsed = parse_market_listing_html(market_html)
        self.assertIsNotNone(mkt_parsed)
        self.assertEqual(mkt_parsed["bg_kind"], "static_image")
        self.assertTrue(mkt_parsed["bg_url"].endswith("/570/neon.jpg"))

        fallback = extract_cdn_media_from_html(
            r'{"movie":"https:\/\/shared.fastly.steamstatic.com\/community_assets\/images\/items\/730\/loop.webm"}'
        )
        self.assertIsNotNone(fallback)
        self.assertEqual(fallback["bg_kind"], "animated_webm")

    def test_proxy_resolution_and_offline_preflight(self) -> None:
        self.assertEqual(resolve_proxy("http://127.0.0.1:7890"), "http://127.0.0.1:7890")
        self.assertIsNone(resolve_proxy("none"))

        old = os.environ.get("STEAM_SHOWCASE_PROXY")
        os.environ["STEAM_SHOWCASE_PROXY"] = "http://127.0.0.1:10809"
        try:
            self.assertEqual(resolve_proxy(None), "http://127.0.0.1:10809")
        finally:
            if old is None:
                os.environ.pop("STEAM_SHOWCASE_PROXY", None)
            else:
                os.environ["STEAM_SHOWCASE_PROXY"] = old

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            img = out_dir / "featured_artwork.png"
            Image.new("RGB", (64, 64), (10, 20, 30)).save(img)
            (out_dir / "manifest.json").write_text(
                json.dumps({"mode": "featured", "files": [{"name": "featured_artwork.png"}]}),
                encoding="utf-8",
            )
            ok_pf = preflight_steam_upload(out_dir=out_dir, check_network=False)
            self.assertTrue(ok_pf["ok"])

            # Simulate missing file error
            img.unlink()
            bad_pf = preflight_steam_upload(out_dir=out_dir, check_network=False)
            self.assertFalse(bad_pf["ok"])
            self.assertTrue(bad_pf["errors"])

    def test_steam_login_secure_cookie_parser(self) -> None:
        self.assertIsNone(_parse_steam_login_secure_cookie([]))
        self.assertIsNone(_parse_steam_login_secure_cookie([{"domain": "steamcommunity.com", "name": "steamLoginSecure", "value": "short"}]))
        sid = _parse_steam_login_secure_cookie([
            {"domain": "store.steampowered.com", "name": "steamLoginSecure", "value": "11111111111111111%7C%7Cstore_token_1234567890"},
            {"domain": "steamcommunity.com", "name": "steamLoginSecure", "value": "76561199256696188%7C%7Ccommunity_token_1234567890"},
        ])
        self.assertEqual(sid, "76561199256696188")


if __name__ == "__main__":
    unittest.main()
