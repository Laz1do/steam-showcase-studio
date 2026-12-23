"""Tests for Feature 1 (vinyl styles & auto-upload), Feature 5 (upscale/interp/grade/dither),
and Feature 6 (Steam Points Shop background search & try-on)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import steam_showcase as cli
import studio
from core import compositor, gif_encoder, media, points_shop, uploader, upscaler, vinyl


class TestV110Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.art_path = self.tmp / "art.png"
        im = Image.new("RGBA", (120, 120), (45, 85, 160, 255))
        draw = ImageDraw.Draw(im)
        draw.rectangle((30, 20, 90, 95), fill=(235, 110, 90, 255))
        draw.ellipse((45, 35, 75, 65), fill=(245, 240, 220, 255))
        im.save(self.art_path)
        self.art = im

    # --- Feature 1: Vinyl styles + Favorite Guide auto-upload/equip ---
    def test_vinyl_styles_grooves_tonearm_and_pulse(self):
        clean_f = list(vinyl.render_records([self.art], 120, 4, style="clean"))
        grooves_f = list(vinyl.render_records([self.art], 120, 4, style="grooves"))
        tonearm_f = list(vinyl.render_records([self.art], 120, 4, style="tonearm"))
        pulse_f = list(vinyl.render_records([self.art], 120, 4, style="pulse"))

        # Distinct visual output across styles
        self.assertNotEqual(clean_f[0].tobytes(), grooves_f[0].tobytes())
        self.assertNotEqual(grooves_f[0].tobytes(), tonearm_f[0].tobytes())
        self.assertNotEqual(grooves_f[0].tobytes(), pulse_f[0].tobytes())

        # Outer top-left corner stays strictly transparent across all styles
        for seq in (clean_f, grooves_f, tonearm_f, pulse_f):
            self.assertEqual(seq[0].getpixel((0, 0))[3], 0)
            self.assertEqual(seq[0].getpixel((60, 60))[3], 255)

        # Tonearm pivot sits in upper-right corner (non-transparent pixel where grooves is transparent)
        self.assertEqual(grooves_f[0].getpixel((105, 16))[3], 0)
        self.assertGreater(tonearm_f[0].getpixel((105, 16))[3], 180)

        # Pulse ring animates around outer rim across frames
        self.assertNotEqual(pulse_f[0].tobytes(), pulse_f[1].tobytes())

    def test_vinyl_auto_upload_and_favorite_guide_equip(self):
        out = self.tmp / "vinyl_out"
        rc = cli.main([
            "vinyl", "-i", str(self.art_path), "-o", str(out),
            "--size", "120", "--duration", "1", "--fps", "8",
            "--vinyl-style", "pulse", "--title", "Night Sakura", "--artist", "Lo-Fi",
        ])
        self.assertEqual(rc, 0)
        mf = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(mf["vinyl_style"], "pulse")
        self.assertEqual(mf["guide_title"], "Night Sakura - Lo-Fi")
        self.assertEqual(mf["guide_appid"], "753")
        self.assertEqual(mf["max_mb"], 2.0)
        self.assertTrue(mf["files"][0]["within_2mb"])
        self.assertEqual(uploader.SHOWCASE_TYPE_IDS["vinyl"], "15")
        # Issue #2: guide description must NOT duplicate song title or artist, and uses monochrome glyphs + U+2800 spacing
        player_txt = (out / "player.txt").read_text(encoding="utf-8")
        self.assertNotIn("Night Sakura", player_txt)
        self.assertNotIn("Lo-Fi", player_txt)
        self.assertNotIn("⏮", player_txt)
        self.assertNotIn("⏭", player_txt)
        self.assertIn("\u2800", player_txt)
        self.assertIn("◄◄", player_txt)
        prev_html = (out / "preview.html").read_text(encoding="utf-8")
        self.assertIn("Night Sakura - Lo-Fi", prev_html)
        self.assertIn("white-space:normal", prev_html)

        browser = MagicMock()
        with (
            patch.object(uploader, "_ensure_playwright", return_value=MagicMock()),
            patch.object(uploader, "_launch_persistent_edge", return_value=browser),
            patch.object(uploader, "_get_steam_login_cookie_id", return_value="steam123"),
            patch.object(uploader, "_extract_steam_identity", return_value={}),
            patch.object(uploader, "_capture_error_screenshot"),
            patch.object(uploader, "_upload_single_file") as mock_art_up,
            patch.object(uploader, "_upload_vinyl_guide", return_value={"file": "record.gif", "id": "999001", "appid": "753", "url": "https://steamcommunity.com/sharedfiles/filedetails/?id=999001"}) as mock_guide_up,
            patch.object(uploader, "_equip_on_page", return_value={"slot_number": 1, "cfg_key": "15_0", "item_ids": ["999001"]}) as mock_eq,
        ):
            uploaded = uploader.upload_showcase_dir(out, headless=True, auto_equip=True, equip_slot=1)
            self.assertEqual(len(uploaded), 1)
            # Must route to real Steam Guide creator (editguide/?appid=753), NEVER edititem/767/3 Artwork!
            mock_art_up.assert_not_called()
            mock_guide_up.assert_called_once()
            self.assertEqual(mock_guide_up.call_args.kwargs["custom_title"], "Night Sakura - Lo-Fi")
            self.assertNotIn("Night Sakura", mock_guide_up.call_args.kwargs["description"])
            self.assertIn("◄◄", mock_guide_up.call_args.kwargs["description"])
            self.assertEqual(mock_eq.call_args.kwargs["mode"], "vinyl")
            self.assertEqual(mock_eq.call_args.kwargs["item_ids"], ["999001"])

        # Verify >2MB vinyl record is rejected cleanly before upload AND by preflight
        big_dir = self.tmp / "vinyl_big"
        big_dir.mkdir()
        (big_dir / "record.gif").write_bytes(b"GIF89a" + b"\x00" * (2 * 1024 * 1024 + 64))
        (big_dir / "manifest.json").write_text(json.dumps({"mode": "vinyl", "files": [{"name": "record.gif"}]}))
        with self.assertRaises(ValueError) as ctx:
            uploader.upload_showcase_dir(big_dir, headless=True)
        self.assertIn("2MB", str(ctx.exception))
        pf = uploader.preflight_steam_upload(out_dir=big_dir, check_network=False)
        self.assertFalse(pf["ok"])
        self.assertTrue(any("2 MB" in e for e in pf["errors"]))
        # Verify official Steam Guide subsection endpoint is used (never guessed savesubsection)
        src_up = Path(uploader.__file__).read_text(encoding="utf-8")
        self.assertIn("sharedfiles/setguidesubsection", src_up)
        self.assertNotIn("sharedfiles/savesubsection", src_up)

        # Verify _equip_on_page sets BOTH publishedfileid AND appid="753" for Favorite Guide (type 15)
        fake_page = MagicMock()
        fake_page.url = uploader.SHOWCASE_EDIT_URL
        eval_calls = []

        def fake_eval(script, arg=None):
            eval_calls.append((script, arg))
            if len(eval_calls) == 1:
                return [{"idx": 0, "id": "showcase_0_select", "value": "15", "purchaseid": "0", "label": "收藏的指南", "hasTargetOption": True}]
            if len(eval_calls) == 2:
                return "0"
            if len(eval_calls) == 3:
                return {"rgShowcaseConfig[15_0][0][publishedfileid]": "999001", "rgShowcaseConfig[15_0][0][appid]": "753"}
            return {"profileUrl": "https://steamcommunity.com/my/", "foundIds": ["999001"], "allPresent": True}

        fake_page.evaluate.side_effect = fake_eval
        eq_res = uploader._equip_on_page(fake_page, mode="vinyl", item_ids=["999001"])
        self.assertEqual(eq_res["cfg_key"], "15_0")
        write_arg = eval_calls[2][1]
        self.assertEqual(write_arg["slotValues"], {0: "999001"})
        self.assertEqual(write_arg["extraFields"], {"rgShowcaseConfig[15_0][0][appid]": "753"})

    # --- Feature 5: 2x Anime Upscale + Frame Interpolation + Color Grading + GIF Dither ---
    def test_fast_upscaler_preserves_alpha_and_doubles_resolution(self):
        small = Image.new("RGBA", (100, 80), (0, 0, 0, 0))
        ImageDraw.Draw(small).rectangle((20, 15, 80, 65), fill=(210, 90, 120, 255))
        up = upscaler.upscale_frames([small], mode="fast")[0]
        self.assertEqual(up.size, (200, 160))
        self.assertEqual(up.getpixel((0, 0))[3], 0)
        self.assertEqual(up.getpixel((100, 80))[3], 255)

    def test_ai_upscaler_consent_and_tiled_stitch(self):
        with patch.object(upscaler, "find_existing_sr_model", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                upscaler.ensure_sr_model(allow_download=False)
            self.assertIn("SR_MODEL_NOT_DOWNLOADED", str(ctx.exception))

        # Mock a 4x ONNX session to verify tiled stitching on an image larger than tile_size
        fake_sess = MagicMock()
        fake_inp = MagicMock()
        fake_inp.name = "input"
        fake_out = MagicMock()
        fake_out.name = "output"
        fake_sess.get_inputs.return_value = [fake_inp]
        fake_sess.get_outputs.return_value = [fake_out]

        def fake_run(_outs, feed):
            x = feed["input"]  # (1, 3, H, W)
            return [np.repeat(np.repeat(x, 4, axis=2), 4, axis=3)]

        fake_sess.run.side_effect = fake_run
        arr = np.full((60, 80, 3), 128, dtype=np.uint8)
        stitched = upscaler._infer_sr_tiled(fake_sess, arr, tile_size=32, tile_pad=8)
        self.assertEqual(stitched.shape, (240, 320, 3))
        self.assertTrue(np.all(stitched == 128))

    def test_lightweight_frame_interpolation(self):
        f0 = Image.new("RGBA", (64, 64), (20, 40, 80, 255))
        ImageDraw.Draw(f0).rectangle((10, 20, 26, 36), fill=(255, 255, 255, 255))
        f1 = Image.new("RGBA", (64, 64), (20, 40, 80, 255))
        ImageDraw.Draw(f1).rectangle((16, 20, 32, 36), fill=(255, 255, 255, 255))
        clip = media.MediaClip(frames=[f0, f1, f0, f1], durations_ms=[125.0] * 4, source_path=self.art_path, source_kind="gif", original_size=(64, 64))
        out_clip, info = media.interpolate_clip_fps(clip, target_fps=24.0)
        self.assertTrue(info["applied"])
        self.assertEqual(len(out_clip.frames), 8)
        self.assertAlmostEqual(sum(out_clip.durations_ms), sum(clip.durations_ms), places=2)

        # Already 24fps clip is left untouched
        fast_clip = media.MediaClip(frames=[f0] * 6, durations_ms=[40.0] * 6, source_path=self.art_path, source_kind="gif", original_size=(64, 64))
        _, fast_info = media.interpolate_clip_fps(fast_clip, target_fps=24.0)
        self.assertFalse(fast_info["applied"])

    def test_color_grading_and_gif_dither_modes(self):
        src = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
        ImageDraw.Draw(src).rectangle((10, 10, 30, 30), fill=(180, 90, 60, 255))

        # Desaturate (-50 -> pure grayscale), alpha preserved
        gray = compositor.grade_frames([src], saturation=-50)[0]
        r, g, b, a = gray.getpixel((20, 20))
        self.assertEqual(a, 255)
        self.assertEqual(gray.getpixel((0, 0))[3], 0)
        self.assertLessEqual(max(abs(r - g), abs(g - b)), 2)

        # Warm temperature boosts red relative to blue; cool does the reverse
        warm = compositor.grade_frames([src], temperature=40)[0].getpixel((20, 20))
        cool = compositor.grade_frames([src], temperature=-40)[0].getpixel((20, 20))
        self.assertGreater(warm[0] - warm[2], cool[0] - cool[2])

        # GIF dither mode propagation
        frames = [Image.new("RGB", (48, 48), (i * 30, 90, 150)) for i in range(4)]
        res_none = gif_encoder.encode_steam_gif(frames, self.tmp / "none.gif", fps=8, dither_mode="none")
        res_floyd = gif_encoder.encode_steam_gif(frames, self.tmp / "floyd.gif", fps=8, dither_mode="floyd")
        self.assertIn("none", res_none.dither)
        self.assertIn("floyd_steinberg", res_floyd.dither)

    def test_build_cli_with_upscale_grade_and_dither(self):
        out = self.tmp / "built"
        rc = cli.main([
            "build", "-m", "featured", "-i", str(self.art_path), "-o", str(out),
            "--duration", "1", "--fps", "8", "--effect", "breathe",
            "--upscale", "fast", "--brightness", "10", "--temperature", "15", "--dither", "none",
        ])
        self.assertEqual(rc, 0)
        self.assertTrue((out / "featured_artwork.gif").is_file())
        mf = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("none", mf["files"][0]["dither"])

    # --- Feature 6: Steam Points Shop Search & Try-On ---
    def test_points_shop_normalization_and_search_merge(self):
        sample_anim = {
            "appid": 1091500,
            "defid": 121148,
            "community_item_class": 3,
            "point_cost": "2000",
            "active": True,
            "community_item_data": {
                "item_title": "消费主义",
                "item_image_large": "thumb.jpg",
                "item_movie_webm": "bg.webm",
                "animated": True,
            },
        }
        sample_static = {
            "appid": 367520,
            "defid": 77777,
            "community_item_class": 3,
            "point_cost": "500",
            "active": True,
            "community_item_data": {
                "item_title": "Dirtmouth",
                "item_image_large": "static.jpg",
                "animated": False,
            },
        }
        sample_avatar = {
            "appid": 1091500,
            "defid": 99999,
            "community_item_class": 11,  # avatar frame -> must be filtered out!
            "point_cost": "1000",
            "active": True,
            "community_item_data": {"item_title": "Frame", "item_image_large": "a.png"},
        }

        norm_a = points_shop.normalize_reward_definition(sample_anim)
        self.assertIsNotNone(norm_a)
        self.assertTrue(norm_a["animated"])
        self.assertTrue(norm_a["bg_url"].endswith("/1091500/bg.webm"))
        self.assertEqual(norm_a["shop_url"], "https://store.steampowered.com/points/shop/reward/121148")
        self.assertIsNone(points_shop.normalize_reward_definition(sample_avatar))

        with (
            patch.object(points_shop, "_query_reward_items", side_effect=[[sample_static, sample_avatar], [sample_anim, sample_static]]),
            patch.object(points_shop, "_search_store_appids", return_value={1091500: "赛博朋克 2077"}),
        ):
            res_all = points_shop.search_points_shop_backgrounds(query="赛博朋克", bg_type="all", lang="zh", use_cache=False)
            self.assertEqual(len(res_all["items"]), 2)
            # Animated sorted first in 'all' view
            self.assertTrue(res_all["items"][0]["animated"])
            self.assertEqual(res_all["items"][0]["game_name"], "赛博朋克 2077")

        with (
            patch.object(points_shop, "_query_reward_items", return_value=[sample_anim, sample_static]),
            patch.object(points_shop, "_search_store_appids", return_value={}),
        ):
            res_anim = points_shop.search_points_shop_backgrounds(query="test", bg_type="animated", use_cache=False)
            self.assertEqual([x["defid"] for x in res_anim["items"]], [121148])

    def test_studio_payload_forwards_quality_and_grade_flags(self):
        studio.register_allowed_file(self.art_path)
        argv, _ = studio.build_cli_argv_from_payload({
            "input_path": str(self.art_path),
            "mode": "artwork",
            "upscale": "ai",
            "download_ai_model": True,
            "smooth_interp": True,
            "dither": "none",
            "brightness": 12,
            "contrast": -5,
            "saturation": 18,
            "temperature": -10,
            "deploy": "local",
        })
        parsed = cli.build_parser().parse_args(argv)
        self.assertEqual(parsed.upscale, "ai")
        self.assertTrue(parsed.download_ai_model)
        self.assertTrue(parsed.smooth_interp)
        self.assertEqual(parsed.dither, "none")
        self.assertEqual(parsed.brightness, 12.0)
        self.assertEqual(parsed.contrast, -5.0)
        self.assertEqual(parsed.saturation, 18.0)
        self.assertEqual(parsed.temperature, -10.0)

    def test_points_shop_thumb_proxy_blocks_ssrf(self):
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer
        import threading

        srv = ThreadingHTTPServer(("127.0.0.1", 0), studio.StudioHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            for bad in (
                "http://127.0.0.1/secret",
                "https://evil.example.com/images/items/10/a.jpg",
                "https://shared.fastly.steamstatic.com/not_items/a.jpg",
            ):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/steam/points-shop/thumb?url={bad}",
                    headers={"Host": f"127.0.0.1:{port}"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(ctx.exception.code, 403)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_lite_edition_packaging_and_runtime_guards(self):
        import build_windows_exe
        from core import ai_cutout

        full_cmd, full_name = build_windows_exe.build_pyinstaller_cmd("full", self.tmp / "app.ico")
        lite_cmd, lite_name = build_windows_exe.build_pyinstaller_cmd("lite", self.tmp / "app.ico")
        self.assertEqual(full_name, "SteamShowcaseStudio-win64")
        self.assertEqual(lite_name, "SteamShowcaseStudio-win64-lite")
        self.assertIn("onnxruntime", full_cmd)
        self.assertEqual(full_cmd[full_cmd.index("onnxruntime") - 1], "--collect-all")
        self.assertIn("playwright", full_cmd)
        self.assertIn("imageio_ffmpeg", full_cmd)

        # Ultra-slim Lite (<100MB) excludes onnxruntime, playwright, and imageio_ffmpeg (all downloadable in-app)
        for heavy in ("onnxruntime", "playwright", "imageio_ffmpeg"):
            self.assertIn(heavy, lite_cmd)
            self.assertEqual(lite_cmd[lite_cmd.index(heavy) - 1], "--exclude-module")
        self.assertIn("core.runtime_manager", lite_cmd)
        self.assertIn("asyncio", lite_cmd)
        self.assertLessEqual(build_windows_exe.LITE_MAX_SIZE_MB, 100.0)

        # When onnxruntime is absent (Lite build), cutout & AI upscaler fail fast BEFORE downloading any model
        with (
            patch.object(ai_cutout, "is_onnxruntime_available", return_value=False),
            patch.object(ai_cutout, "ensure_model") as mock_dl_cut,
            patch.object(upscaler, "is_onnxruntime_available", return_value=False),
            patch.object(upscaler, "ensure_sr_model") as mock_dl_sr,
        ):
            with self.assertRaises(RuntimeError) as e1:
                ai_cutout._get_session(allow_download=True)
            self.assertIn("AI_RUNTIME_UNAVAILABLE", str(e1.exception))
            mock_dl_cut.assert_not_called()

            with self.assertRaises(RuntimeError) as e2:
                upscaler.upscale_frames([self.art], mode="ai", allow_download=True)
            self.assertIn("AI_RUNTIME_UNAVAILABLE", str(e2.exception))
            mock_dl_sr.assert_not_called()

    def test_runtime_manager_wheel_selection_and_safe_extract(self):
        import zipfile
        from core import runtime_manager as rm

        # PEP 503 HTML parsing skips yanked entries, ignores pre-releases, and sorts numerically (1.66.0 > 1.9.2)
        html = """
        <a href="playwright-1.9.2-py3-none-win_amd64.whl#sha256=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa">playwright-1.9.2-py3-none-win_amd64.whl</a>
        <a href="playwright-1.66.0-py3-none-win_amd64.whl#sha256=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb">playwright-1.66.0-py3-none-win_amd64.whl</a>
        <a href="playwright-2.0.0rc1-py3-none-win_amd64.whl">playwright-2.0.0rc1-py3-none-win_amd64.whl</a>
        <a href="playwright-9.9.9-py3-none-win_amd64.whl" data-yanked="">playwright-9.9.9-py3-none-win_amd64.whl</a>
        """
        parser = rm._SimpleLinkParser()
        parser.feed(html)
        with patch.object(rm, "_platform_wheel_tags", return_value=["win_amd64", "any"]):
            picked = rm._select_best_wheel(parser.links, "https://mirrors.aliyun.com/pypi/simple/playwright/", 3, 11)
        self.assertIsNotNone(picked)
        self.assertEqual(picked[1], "playwright-1.66.0-py3-none-win_amd64.whl")
        self.assertEqual(picked[2], "b" * 64)

        # Requires-Dist parser filters extra-only deps & honors version constraint
        deps = rm._parse_required_deps(
            [
                "greenlet<4.0.0,>=3.1.1",
                "numpy>=1.21.6",
                'sympy; extra == "symbolic"',
                'tomli; python_version < "3.8"',
            ],
            skip={"numpy"},
        )
        self.assertEqual(len(deps), 1)
        self.assertEqual(deps[0][0], "greenlet")
        self.assertTrue(deps[0][1]((3, 5, 6, 0, 0)))
        self.assertFalse(deps[0][1]((4, 0, 0, 0, 0)))

        # Zip-Slip path traversal is blocked
        bad_whl = self.tmp / "evil.whl"
        with zipfile.ZipFile(bad_whl, "w") as zf:
            zf.writestr("../escape.txt", "pwn")
        with self.assertRaises(RuntimeError):
            rm._extract_wheel_safe(bad_whl, self.tmp / "extract_out")

        # Safe extraction returns METADATA Requires-Dist
        good_whl = self.tmp / "good-1.0.0-py3-none-any.whl"
        with zipfile.ZipFile(good_whl, "w") as zf:
            zf.writestr("good/__init__.py", "X = 42\n")
            zf.writestr("good-1.0.0.dist-info/METADATA", "Name: good\nRequires-Dist: flatbuffers\n")
        reqs = rm._extract_wheel_safe(good_whl, self.tmp / "good_out")
        self.assertTrue((self.tmp / "good_out" / "good" / "__init__.py").is_file())
        self.assertEqual(reqs, ["flatbuffers"])

    def test_studio_components_api_and_csrf(self):
        import json
        import threading
        import time
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer

        import studio

        srv = ThreadingHTTPServer(("127.0.0.1", 0), studio.StudioHandler)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/components", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            ids = [c["id"] for c in data["components"]]
            self.assertEqual(ids, ["ffmpeg", "playwright", "onnxruntime", "ai_cutout", "ai_upscale"])

            # POST /api/components/install without CSRF token -> 403
            req_no_tok = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/components/install",
                data=json.dumps({"component": "ffmpeg"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_no_tok, timeout=5)
            self.assertEqual(ctx.exception.code, 403)

            # POST with valid token + mocked install_component -> background task finishes cleanly
            fake_status = {"id": "onnxruntime", "installed": True, "source": "downloaded", "download_mb": 16}
            with patch.object(studio, "install_component", return_value=fake_status):
                req_ok = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/components/install",
                    data=json.dumps({"component": "onnxruntime", "mirror": "aliyun"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Studio-Token": studio.STUDIO_TOKEN},
                    method="POST",
                )
                with urllib.request.urlopen(req_ok, timeout=5) as resp:
                    start_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(start_data["ok"])
                tid = start_data["task_id"]

                final = None
                for _ in range(30):
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/components/task?id={tid}", timeout=5) as r2:
                        final = json.loads(r2.read().decode("utf-8"))
                    if final["task"]["status"] in ("done", "error"):
                        break
                    time.sleep(0.05)
                self.assertEqual(final["task"]["status"], "done")
                self.assertEqual(final["task"]["result"]["id"], "onnxruntime")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_guide_official_upload_and_screenshot_workshop_guards(self):
        import json
        from core import steam_screenshots, uploader

        # 1. _upload_single_file strictly refuses non-artwork modes (prevents wg_hmac mis-uploads)
        for bad_mode in ("screenshot", "workshop", "guide", "vinyl"):
            with self.assertRaises(ValueError):
                uploader._upload_single_file(None, self.art, mode=bad_mode)

        # 2. Workshop web auto-upload is blocked cleanly in both upload_showcase_dir & preflight
        ws_dir = self.tmp / "ws_out"
        ws_dir.mkdir()
        (ws_dir / "workshop_1.gif").write_bytes(b"GIF89a" + b"\x00" * 128)
        (ws_dir / "manifest.json").write_text(
            json.dumps({"mode": "workshop", "files": [{"name": "workshop_1.gif"}]}),
            encoding="utf-8",
        )
        with self.assertRaises(RuntimeError) as e_ws:
            uploader.upload_showcase_dir(ws_dir, headless=True)
        self.assertIn("WORKSHOP_WEB_BLOCKED", str(e_ws.exception))
        pf_ws = uploader.preflight_steam_upload(out_dir=ws_dir, check_network=False)
        self.assertFalse(pf_ws["ok"])
        self.assertTrue(any("WORKSHOP_WEB_BLOCKED" in err for err in pf_ws["errors"]))

        # 3. Animated GIF screenshot is blocked cleanly BEFORE touching Steam
        ss_gif_dir = self.tmp / "ss_gif_out"
        ss_gif_dir.mkdir()
        (ss_gif_dir / "screenshot_main.gif").write_bytes(b"GIF89a" + b"\x00" * 128)
        (ss_gif_dir / "manifest.json").write_text(
            json.dumps({"mode": "screenshot", "files": [{"name": "screenshot_main.gif"}]}),
            encoding="utf-8",
        )
        with self.assertRaises(RuntimeError) as e_ss:
            uploader.upload_showcase_dir(ss_gif_dir, headless=True)
        self.assertIn("SCREENSHOT_WEB_BLOCKED", str(e_ss.exception))
        pf_ss = uploader.preflight_steam_upload(out_dir=ss_gif_dir, check_network=False)
        self.assertFalse(pf_ss["ok"])
        self.assertTrue(any("SCREENSHOT_WEB_BLOCKED" in err for err in pf_ss["errors"]))

        # 4. Static PNG screenshot imports cleanly into local Steam screenshots.vdf (preserving existing entries!)
        fake_steam = self.tmp / "FakeSteam"
        acct_760 = fake_steam / "userdata" / "1296430460" / "760"
        acct_760.mkdir(parents=True)
        orig_vdf = (
            '"screenshots"\n{\n\t"1144200"\n\t{\n\t\t"0"\n\t\t{\n'
            '\t\t\t"type"\t\t"1"\n\t\t\t"filename"\t\t"1144200/screenshots/existing.jpg"\n'
            '\t\t\t"gameid"\t\t"1144200"\n\t\t}\n\t}\n\t"shortcutnames"\n\t{\n\t}\n}\n'
        )
        (acct_760 / "screenshots.vdf").write_text(orig_vdf, encoding="utf-8")

        ss_png_dir = self.tmp / "ss_png_out"
        ss_png_dir.mkdir()
        p_main = ss_png_dir / "screenshot_main.png"
        p_side = ss_png_dir / "screenshot_side.png"
        Image.new("RGBA", (506, 300), (60, 120, 210, 255)).save(p_main)
        Image.new("RGBA", (100, 300), (210, 90, 120, 255)).save(p_side)
        (ss_png_dir / "manifest.json").write_text(
            json.dumps({
                "mode": "screenshot",
                "files": [{"name": "screenshot_main.png"}, {"name": "screenshot_side.png"}],
            }),
            encoding="utf-8",
        )
        with (
            patch.object(steam_screenshots, "find_steam_install_dir", return_value=fake_steam),
            patch.object(
                uploader,
                "read_cached_steam_session",
                return_value={"profile_url": "https://steamcommunity.com/profiles/76561199256696188/"},
            ),
        ):
            res_items = uploader.upload_showcase_dir(ss_png_dir, headless=True, auto_equip=True)
        self.assertEqual(len(res_items), 2)
        self.assertTrue((ss_png_dir / "screenshot_import.json").is_file())
        self.assertTrue((acct_760 / "screenshots.vdf.bak").is_file())
        parsed_vdf = steam_screenshots.parse_vdf((acct_760 / "screenshots.vdf").read_text(encoding="utf-8"))
        app_map = parsed_vdf["screenshots"]["1144200"]
        self.assertIn("0", app_map)  # Existing entry preserved!
        self.assertIn("1", app_map)
        self.assertIn("2", app_map)
        self.assertEqual(app_map["1"]["width"], "506")
        self.assertEqual(app_map["2"]["width"], "100")
        self.assertTrue((acct_760 / "remote" / app_map["1"]["filename"]).is_file())
        self.assertTrue((acct_760 / "remote" / app_map["1"]["thumbnail"]).is_file())

        # 5. 4-panel Guide Showcase routes to official _upload_steam_guide (auto_favorite=False, <=2MB)
        #    and equips type=16 with BOTH [publishedfileid] AND [appid]="753"
        g_dir = self.tmp / "guide_out"
        g_dir.mkdir()
        g_files = []
        for idx in range(1, 5):
            fn = f"guide_{idx}.gif"
            (g_dir / fn).write_bytes(b"GIF89a" + bytes([idx]) * 128)
            g_files.append({"name": fn})
        (g_dir / "manifest.json").write_text(
            json.dumps({"mode": "guide", "files": g_files}),
            encoding="utf-8",
        )

        written_fields = {}

        class _FakeGuidePage:
            url = "https://steamcommunity.com/my/edit/showcases"
            def goto(self, *a, **k): pass
            def wait_for_timeout(self, *a, **k): pass
            def screenshot(self, *a, **k): pass
            def locator(self, *a, **k):
                class _L:
                    first = property(lambda self: self)
                    def scroll_into_view_if_needed(self): pass
                    def click(self): pass
                return _L()
            def evaluate(self, script, arg=None):
                if "profile_showcase" in str(arg):
                    return [{"idx": 0, "id": "showcase_0_select", "value": "16", "purchaseid": "0", "label": "我的指南", "hasTargetOption": True}]
                if isinstance(arg, int):
                    return "0"
                if isinstance(arg, dict) and "slotValues" in arg:
                    for k, v in arg["slotValues"].items():
                        written_fields[f"rgShowcaseConfig[{arg['cfgKey']}][{k}][publishedfileid]"] = v
                    written_fields.update(arg.get("extraFields") or {})
                    return written_fields
                if isinstance(arg, list):
                    return {"profileUrl": "https://steamcommunity.com/my/", "foundIds": arg, "allPresent": True}
                return {}

        class _FakeGuideCtx:
            pages = [_FakeGuidePage()]
            def close(self): pass
            def cookies(self, *a, **k): return []

        class _FakePW:
            def __enter__(self): return self
            def __exit__(self, *a): return False

        guide_ids = iter(["881", "882", "883", "884"])
        with (
            patch.object(uploader, "_ensure_playwright", return_value=_FakePW),
            patch.object(uploader, "_launch_persistent_edge", return_value=_FakeGuideCtx()),
            patch.object(uploader, "_get_steam_login_cookie_id", return_value="76561198000000001"),
            patch.object(uploader, "_extract_steam_identity", return_value={}),
            patch.object(uploader, "_upload_single_file") as mock_art_up,
            patch.object(
                uploader,
                "_upload_steam_guide",
                side_effect=lambda *a, **k: {"file": k["gif_path"].name, "id": next(guide_ids), "appid": "753", "url": "https://steamcommunity.com/sharedfiles/filedetails/?id=881"},
            ) as mock_guide_up,
        ):
            uploaded = uploader.upload_showcase_dir(g_dir, headless=True, auto_equip=True, equip_slot=1)
        mock_art_up.assert_not_called()
        self.assertEqual(mock_guide_up.call_count, 4)
        self.assertTrue(all(c.kwargs.get("auto_favorite") is False for c in mock_guide_up.call_args_list))
        self.assertEqual([x["id"] for x in uploaded], ["881", "882", "883", "884"])
        for slot_i, gid in enumerate(["881", "882", "883", "884"]):
            self.assertEqual(written_fields.get(f"rgShowcaseConfig[16_0][{slot_i}][publishedfileid]"), gid)
            self.assertEqual(written_fields.get(f"rgShowcaseConfig[16_0][{slot_i}][appid]"), "753")

        # 6. Guide > 2 MB fails both upload_showcase_dir and preflight
        big_g = self.tmp / "big_guide"
        big_g.mkdir()
        (big_g / "guide_1.gif").write_bytes(b"\x00" * (2 * 1024 * 1024 + 512))
        (big_g / "manifest.json").write_text(json.dumps({"mode": "guide", "files": [{"name": "guide_1.gif"}]}), encoding="utf-8")
        with self.assertRaises(ValueError):
            uploader.upload_showcase_dir(big_g, headless=True)
        pf_big_g = uploader.preflight_steam_upload(out_dir=big_g, check_network=False)
        self.assertFalse(pf_big_g["ok"])
        self.assertTrue(any("2 MB" in e for e in pf_big_g["errors"]))

    def test_issue1_and_issue2_vinyl_formatting_and_guide_delete_flow(self):
        import threading
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer
        import studio

        # Issue #2: title formatting & non-duplicated description
        self.assertEqual(vinyl.format_guide_title("Maple Leaf", "JayChou"), "Maple Leaf - JayChou")
        self.assertEqual(vinyl.format_guide_title("Maple Leaf", ""), "Maple Leaf")
        self.assertEqual(vinyl.format_guide_title("", "JayChou"), "JayChou")
        self.assertEqual(vinyl.format_guide_title("", ""), "♫")
        desc = vinyl.player_text("Maple Leaf", "JayChou", "Line A\n\nLine B", "4:35")
        self.assertNotIn("Maple Leaf", desc)
        self.assertNotIn("JayChou", desc)
        self.assertIn("Line A", desc)
        self.assertIn("Line B", desc)
        self.assertIn("00:00 / 4:35", desc)
        self.assertNotIn("⏮", desc)
        self.assertNotIn("⏭", desc)

        # Issue #1: uploader.delete_steam_guide validation, unfavorite + delete + verify
        with self.assertRaises(ValueError):
            uploader.delete_steam_guide("not-a-number")

        fake_page = MagicMock()
        fake_page.url = "https://steamcommunity.com/sharedfiles/filedetails/?id=3456789012"
        fake_page.evaluate.side_effect = [
            {
                "sid": "sess_abc",
                "hasDeleteForm": True,
                "ownerCtrl": True,
                "formAction": "https://steamcommunity.com/sharedfiles/delete",
                "formFields": {"sessionid": "sess_abc", "id": "3456789012", "appid": "753"},
                "hasTitle": True,
                "errorText": "",
                "isFavorited": True,
            },
            200,
            {"status": 200, "ok": True, "url": "https://steamcommunity.com/my/myworkshopfiles/"},
            {"hasDel": False, "hasTitle": False, "hasErrorMsg": True},
        ]
        fake_ctx = MagicMock()
        fake_ctx.pages = [fake_page]
        with (
            patch.object(uploader, "_ensure_playwright", return_value=MagicMock()),
            patch.object(uploader, "_launch_persistent_edge", return_value=fake_ctx),
        ):
            res = uploader.delete_steam_guide("3456789012", headless=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["deleted"])
        self.assertFalse(res["already_deleted"])
        self.assertEqual(res["delete_status"], 200)

        # Issue #1: Studio API /api/steam/guides + CSRF-protected /api/steam/guides/delete + local record sync
        job_dir = self.tmp / "steam_vinyl_hist"
        job_dir.mkdir()
        (job_dir / "manifest.json").write_text(
            json.dumps({"mode": "vinyl", "guide_title": "Maple Leaf - JayChou", "guide_appid": "753", "files": [{"name": "record.gif"}]}),
            encoding="utf-8",
        )
        (job_dir / "uploaded_items.json").write_text(
            json.dumps({
                "mode": "vinyl",
                "items": [{"file": "record.gif", "id": "3456789012", "appid": "753", "url": "https://steamcommunity.com/sharedfiles/filedetails/?id=3456789012"}],
            }),
            encoding="utf-8",
        )
        fake_job = {
            "id": "job123456789",
            "name": "Maple Leaf",
            "out_dir": str(job_dir),
            "status": "done",
            "manifest": json.loads((job_dir / "manifest.json").read_text(encoding="utf-8")),
            "uploaded": json.loads((job_dir / "uploaded_items.json").read_text(encoding="utf-8")),
        }

        server = ThreadingHTTPServer(("127.0.0.1", 0), studio.StudioHandler)
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            with (
                patch.dict(studio.JOBS, {"job123456789": fake_job}, clear=False),
                patch.object(studio, "_save_history"),
                patch.object(studio, "is_playwright_available", return_value=True),
                patch.object(studio, "delete_steam_guide", return_value={"ok": True, "deleted": True, "id": "3456789012"}) as m_del,
            ):
                with urllib.request.urlopen(f"{base}/api/steam/guides", timeout=5) as r1:
                    d1 = json.loads(r1.read().decode("utf-8"))
                self.assertTrue(d1["ok"])
                self.assertTrue(any(it["id"] == "3456789012" and it["title"] == "Maple Leaf - JayChou" for it in d1["items"]))

                req_bad = urllib.request.Request(
                    f"{base}/api/steam/guides/delete",
                    data=json.dumps({"id": "3456789012"}).encode("utf-8"),
                    method="POST",
                    headers={"Content-Type": "application/json"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_403:
                    urllib.request.urlopen(req_bad, timeout=5)
                self.assertEqual(ctx_403.exception.code, 403)

                req_ok = urllib.request.Request(
                    f"{base}/api/steam/guides/delete",
                    data=json.dumps({"id": "3456789012", "appid": "753"}).encode("utf-8"),
                    method="POST",
                    headers={"Content-Type": "application/json", "X-Studio-Token": studio.STUDIO_TOKEN},
                )
                with urllib.request.urlopen(req_ok, timeout=5) as r2:
                    d2 = json.loads(r2.read().decode("utf-8"))
                self.assertTrue(d2["deleted"])
                m_del.assert_called_once_with(guide_id="3456789012", appid="753", headless=True)

                with urllib.request.urlopen(f"{base}/api/steam/guides", timeout=5) as r3:
                    d3 = json.loads(r3.read().decode("utf-8"))
                self.assertFalse(any(it["id"] == "3456789012" for it in d3["items"]))
                saved_rec = json.loads((job_dir / "uploaded_items.json").read_text(encoding="utf-8"))
                self.assertTrue(saved_rec["items"][0]["deleted"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
