"""Regression tests for shared clocks, local previews, record rendering and recovery."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_windows_exe
import steam_showcase as cli
import studio
from core import batch, uploader, vinyl
from core.gif_encoder import encode_steam_gif, gif_delays, shared_timeline


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cover = self.folder / "cover.png"
        self.art = Image.new("RGB", (200, 200), "#373355")
        ImageDraw.Draw(self.art).rectangle((85, 14, 106, 75), fill="orange")
        self.art.save(self.cover)

    def test_windows_build_arguments_and_tools(self):
        with (patch.object(build_windows_exe, "generate_app_icon", return_value=self.folder / "demo.ico"),
              patch.object(build_windows_exe, "DIST_DIR", self.folder),
              patch.object(build_windows_exe.subprocess, "run") as run):
            with self.assertRaises(FileNotFoundError):
                build_windows_exe.main()
        args = run.call_args.args[0]
        self.assertEqual(args[args.index("core.vinyl")-1], "--hidden-import")
        self.assertEqual(args[args.index("core.upscaler")-1], "--hidden-import")
        self.assertEqual(args[args.index("core.points_shop")-1], "--hidden-import")
        data = [args[i+1] for i, arg in enumerate(args) if arg == "--add-data"]
        self.assertTrue(any("studio_tools.js" in arg for arg in data))
        self.assertTrue(any("studio_ui.html" in arg for arg in data))

    def test_line_across_gap_keeps_identical_gce_delays(self):
        frames = []
        for i in range(12):
            f = Image.new("RGBA", (615, 200), "black")
            ImageDraw.Draw(f).rectangle((475, 10+i*14, 555, 14+i*14), fill="white")
            frames.append(f)
        args = cli.build_parser().parse_args(["build", "-i", str(self.cover), "-o", str(self.folder), "--motion-adaptive"])
        results = cli._encode_showcase_slices(frames, cli.get_spec("artwork"), self.folder, False, 12, 1, args)
        timelines = [gif_delays(result.path) for result in results]
        self.assertEqual(timelines[0], timelines[1])
        self.assertEqual(len(timelines[0]), 12)
        self.assertEqual(sum(timelines[0]), 100)

    def test_stationary_intervals_and_resampling(self):
        a, b = self.art, Image.new("RGB", self.art.size, "red")
        keep, delays = shared_timeline([[a]*10, [a]*4 + [b]*2 + [a]*4], 10, 1, 5.5)
        self.assertEqual(keep, [0, 4, 6])
        self.assertEqual(delays, [40, 20, 40])
        res = encode_steam_gif([a, b, a], self.folder / "test.gif", fps=3,
                               locked_fps=2, source_delays=delays, exact_loop_seconds=1)
        self.assertEqual(gif_delays(res.path), [40, 60])
        self.assertEqual(res.fps, 2)

    def test_waterfall_uses_one_clock(self):
        rows = [(self.folder / "one", [self.art.resize((615, 64))]*8),
                (self.folder / "two", [Image.new("RGB", (615, 64), (i*30, 50, 50)) for i in range(8)])]
        args = cli.build_parser().parse_args(["build", "-o", str(self.folder), "--motion-adaptive"])
        results = cli._encode_panels(rows, cli.get_spec("artwork"), False, 8, 1, args)
        self.assertEqual(len(results), 4)
        self.assertEqual({tuple(gif_delays(r.path)) for r in results}, {(12, 13)*4})

    def test_legacy_settings_do_not_forward_compression(self):
        studio.register_allowed_file(self.cover)
        for mode in ("artwork", "vinyl"):
            payload = {"input_path": str(self.cover), "mode": mode, "compression": "quality"}
            argv, _ = studio.build_cli_argv_from_payload(payload)
            self.assertNotIn("--compression", argv)
            self.assertFalse(hasattr(cli.build_parser().parse_args(argv), "compression"))
        argv = batch._build_item_argv({"input": str(self.cover), "compression": "smooth"}, self.folder)
        self.assertNotIn("--compression", argv)

    def test_gif_keeps_size_limit(self):
        frames = [Image.new("RGB", (48, 48), (i * 25, 60, 80)) for i in range(10)]
        res = encode_steam_gif(frames, self.folder / "output.gif", fps=10)
        self.assertTrue(res.within_limit)
        with self.assertRaises(ValueError):
            encode_steam_gif(frames, self.folder / "bad.gif", target_mb=0)

    def test_preview_is_local_and_bounded(self):
        target = self.folder / "preview"
        with patch.object(cli, "upload_showcase_dir") as upload:
            result = cli.main(["build", "-m", "artwork", "-i", str(self.cover), "-o", str(target),
                               "--duration", "2", "--fps", "6", "--effect", "breathe", "--draft", "--upload"])
            upload.assert_not_called()
        self.assertEqual(result, 0)
        with Image.open(target / "draft.webp") as image:
            self.assertLessEqual(image.width, 400)
            self.assertGreater(image.n_frames, 1)
        data = json.loads((target / "manifest.json").read_text(encoding="utf8"))
        self.assertTrue(data["draft"])
        self.assertNotIn("estimates", data)
        self.assertEqual(len(data["gaps"]), 1)
        self.assertFalse(list(target.glob("*.gif")))

    def test_vinyl_full_cover_direction_and_mask(self):
        output = list(vinyl.render_records([self.art], 100, 4))
        reverse = list(vinyl.render_records([self.art], 100, 4, reverse=True))
        self.assertNotEqual(output[0].tobytes(), output[1].tobytes())
        self.assertEqual(output[1].tobytes(), reverse[-1].tobytes())
        for frame in output:
            self.assertEqual(frame.getpixel((0, 0))[3], 0)
            self.assertEqual(frame.getpixel((50, 50)), (55, 51, 85, 255))
            self.assertGreater(frame.getpixel((96, 50))[2], 60)
        self.assertGreater(output[0].getpixel((48, 10))[0], 200)

    def test_vinyl_transparent_cover_has_solid_center(self):
        cover = Image.new("RGBA", (80, 120), (0, 0, 0, 0))
        frame = next(vinyl.render_records([cover], 151, 2))
        self.assertEqual(frame.getpixel((75, 75))[3], 255)
        self.assertEqual(frame.getpixel((0, 0))[3], 0)

    def test_vinyl_animated_cover_text_and_transparency(self):
        src = self.folder / "animated.gif"
        self.art.save(src, save_all=True, append_images=[Image.new("RGB", self.art.size, "red")], duration=500, loop=0)
        target = self.folder / "result"
        self.assertEqual(cli.main(["vinyl", "-i", str(src), "-o", str(target), "--size", "150",
                                   "--duration", "1", "--fps", "10",
                                   "--title", "<script>", "--lyrics", "测试"]), 0)
        gif = target / "record.gif"
        self.assertEqual(gif.read_bytes()[-1], 0x3B)
        self.assertEqual(gif_delays(gif), [10]*10)
        with Image.open(gif) as im:
            for i in range(10):
                im.seek(i)
                rgba = im.convert("RGBA")
                self.assertEqual(rgba.getpixel((0, 0))[3], 0)
                self.assertEqual(rgba.getpixel((75, 75))[3], 255)
                # Each source frame lasts 500 ms, or five frames at 10 FPS.
                for x in (75, 142):
                    red, _, blue, alpha = rgba.getpixel((x, 75))
                    self.assertEqual(alpha, 255)
                    if i < 5:
                        self.assertGreater(blue, red)
                    else:
                        self.assertGreater(red, 190)
        self.assertIn("测试", (target / "player.txt").read_text(encoding="utf8"))
        self.assertNotIn("<script>", (target / "preview.html").read_text(encoding="utf8"))
        # Draft previews remain strictly blocked from upload, while vinyl now supports Favorite Guide upload
        draft_dir = self.folder / "draft_only"
        draft_dir.mkdir()
        (draft_dir / "draft.webp").write_bytes(b"RIFF")
        (draft_dir / "manifest.json").write_text(json.dumps({"mode": "artwork", "draft": True, "files": [{"name": "draft.webp"}]}))
        with self.assertRaises(ValueError):
            uploader.upload_showcase_dir(draft_dir)

    def test_vinyl_ui_forwards_style_and_deploy_options(self):
        studio.register_allowed_file(self.cover)
        args, _ = studio.build_cli_argv_from_payload({
            "input_path": str(self.cover),
            "mode": "vinyl",
            "deploy": "auto-equip",
            "equip_slot": 2,
            "vinyl_style": "tonearm",
            "title": "--upload",
            "style": "full",
        })
        self.assertEqual(args[0], "vinyl")
        self.assertFalse(any(a.startswith("--style") for a in args))
        self.assertIn("--upload", args)
        self.assertIn("--auto-equip", args)
        parsed = cli.build_parser().parse_args(args)
        self.assertEqual(parsed.title, "--upload")
        self.assertEqual(parsed.vinyl_style, "tonearm")
        self.assertEqual(parsed.equip_slot, 2)
        with self.assertRaises(ValueError):
            studio.build_cli_argv_from_payload({"input_path": str(self.cover), "mode": "../bad"})

    def test_upload_checkpoint_resume_and_account_guard(self):
        (self.folder / "side.png").write_bytes(self.cover.read_bytes())
        (self.folder / "manifest.json").write_text(json.dumps({"mode": "artwork",
            "files": [{"name": "cover.png"}, {"name": "side.png"}]}))
        browser = MagicMock()
        first = {"file": "cover.png", "id": "101"}
        second = {"file": "side.png", "id": "102"}
        with (patch.object(uploader, "_ensure_playwright", return_value=MagicMock()),
              patch.object(uploader, "_launch_persistent_edge", return_value=browser),
              patch.object(uploader, "_get_steam_login_cookie_id", return_value="aaa") as account,
              patch.object(uploader, "_extract_steam_identity", return_value={}),
              patch.object(uploader, "_capture_error_screenshot"),
              patch.object(uploader, "_upload_single_file", side_effect=[first, TimeoutError(), second]) as send):
            with self.assertRaises(TimeoutError):
                uploader.upload_showcase_dir(self.folder, headless=True)
            pending = self.folder / "upload_pending.json"
            self.assertEqual(json.loads(pending.read_text())["items"], [first])
            account.return_value = "bbb"
            with self.assertRaises(ValueError):
                uploader.upload_showcase_dir(self.folder, headless=True, resume=True)
            account.return_value = "aaa"
            self.assertEqual(uploader.upload_showcase_dir(self.folder, headless=True, resume=True), [first, second])
            self.assertFalse(pending.exists())
            self.assertEqual(send.call_count, 3)
            self.assertEqual(send.call_args.kwargs["gif_path"].name, "side.png")
            with patch.object(uploader, "_equip_on_page", return_value={"slot_number": 1}):
                uploader.equip_showcase_dir(self.folder)
            self.assertEqual(send.call_count, 3)
            self.cover.write_bytes(b"modified")
            with self.assertRaises(ValueError):
                uploader.upload_showcase_dir(self.folder, headless=True, resume=True)

    def test_recovery_routes_and_draft_arguments(self):
        studio.register_allowed_file(self.cover)
        worker = MagicMock()
        queue_stub = MagicMock()
        queue_stub.qsize.return_value = 0
        with (patch.object(studio, "WORKER", worker), patch.object(studio, "WORK", queue_stub),
              patch.object(studio, "JOBS", {}), patch.object(studio, "COMMANDS", {})):
            for key, partial in (("equip", False), ("upload", True)):
                studio.JOBS[key] = {"id": key, "status": "error", "name": "demo",
                                    "out_dir": str(self.folder / key), "deploy": "auto-equip",
                                    "slot": 2, "manifest": {"mode": "artwork"},
                                    "uploaded": None if partial else {"items": [{"id": "10"}]},
                                    "partial": {"items": [{"id": "10"}]} if partial else None}
                task = studio.enqueue({}, retry=key)
                argv = studio.COMMANDS[task["job_id"]]
                self.assertEqual(argv[0], key)
                self.assertEqual("--resume" in argv, partial)
                self.assertEqual(cli.build_parser().parse_args(argv).equip_slot, 2)
                self.assertTrue(studio._cli_uses_steam_edge(argv))
            task = studio.enqueue({"input_path": str(self.cover), "duration": 20, "fps": 30,
                                   "deploy": "auto-equip", "mode": "guide"}, draft=True)
            argv = studio.COMMANDS[task["job_id"]]
            args = cli.build_parser().parse_args(argv)
            self.assertFalse(args.upload or args.auto_equip)
            self.assertTrue(args.draft)
            self.assertEqual((args.duration, args.fps, args.max_frames), (3, 6, 18))

    def test_queue_counts_active_drafts_and_skips_cancelled_jobs(self):
        jobs = {
            "render": {"status": "running", "draft": True},
            "cancelled": {"status": "cancelled", "draft": True},
            "previous": {"status": "queued", "draft": False},
            "waiting": {"status": "queued", "progress": 0, "draft": False},
            "later": {"status": "queued", "draft": True},
        }
        with patch.object(studio, "JOBS", jobs):
            current = studio._job_snapshot("waiting")
            self.assertEqual((current["progress"], current["ahead"], current["previews_ahead"]), (0, 2, 1))
            self.assertNotIn("ahead", jobs["waiting"])
            jobs["render"]["status"] = "done"
            self.assertTrue(studio.cancel_build_job("previous"))
            self.assertEqual(studio._job_snapshot("waiting")["ahead"], 0)

    def test_expired_cancelled_draft_does_not_stop_worker(self):
        queue = MagicMock()
        queue.get.side_effect = ["evicted", "next", StopIteration]
        job = {"status": "queued", "out_dir": str(self.folder), "deploy": "local", "draft": False}
        with (patch.object(studio, "WORK", queue), patch.object(studio, "JOBS", {"next": job}),
              patch.object(studio, "COMMANDS", {"next": ["build"]}), patch.object(studio, "_save_history"),
              patch.object(studio, "run_build_job") as run):
            with self.assertRaises(StopIteration):
                studio._worker()
            self.assertEqual(queue.task_done.call_count, 2)
            self.assertEqual(run.call_args.args[0], "next")

    def test_queue_cancellation_retry_and_history(self):
        start, release = threading.Event(), threading.Event()
        studio.register_allowed_file(self.cover)
        payload = {"input_path": str(self.cover), "deploy": "local", "is_static": True}
        original = studio.run_build_job

        def blocked(*args):
            start.set()
            release.wait(5)
            original(*args)

        with (patch.object(studio, "HISTORY", self.folder / "history.json"),
              patch.object(studio, "JOBS", {}), patch.object(studio, "COMMANDS", {}),
              patch.object(studio, "run_build_job", blocked)):
            first = studio.enqueue(payload)
            self.assertTrue(start.wait(3))
            other = studio.enqueue(payload)
            self.assertNotEqual(first["out_dir"], other["out_dir"])
            self.assertTrue(studio.cancel_build_job(other["job_id"]))
            release.set()
            studio.WORK.join()
            self.assertEqual(studio.JOBS[first["job_id"]]["status"], "done", studio.JOBS[first["job_id"]])
            self.assertEqual(studio.JOBS[other["job_id"]]["status"], "cancelled")
            retry = studio.enqueue({}, retry=other["job_id"])
            studio.WORK.join()
            self.assertEqual(studio.JOBS[retry["job_id"]]["status"], "done")
            studio.JOBS.clear()
            studio._restore_history()
            self.assertIn(first["job_id"], studio.JOBS)
            self.assertEqual(len(studio.JOBS), 2)

    def test_gifsicle_rescue_preserves_frame_count_for_exact_loop_sync(self):
        import numpy as np
        from core import gif_encoder
        from core.media import find_gifsicle

        rng = np.random.default_rng(7)
        base = rng.integers(0, 255, (160, 160, 3), dtype=np.uint8)
        frames = []
        for i in range(16):
            arr = base.copy()
            if i % 4 == 0:
                arr[0:50, 0:50] = rng.integers(0, 255, (50, 50, 3), dtype=np.uint8)
            frames.append(Image.fromarray(arr, mode="RGB").convert("RGBA"))
        raw_path = self.folder / "raw.gif"
        raw_sz = gif_encoder._encode_single_ffmpeg_gif(frames, 12.0, 255, "bayer:3", "full", False, raw_path)
        if find_gifsicle():
            target_mb = max(0.01, (raw_sz * 0.995) / (1024 * 1024))
            res = encode_steam_gif(frames, self.folder / "synced.gif", fps=12.0, target_mb=target_mb, exact_loop_seconds=1.33)
            self.assertEqual(len(gif_delays(res.path)), res.frame_count)
            self.assertEqual(sum(gif_delays(res.path)), 133)

    def test_short_clip_sync_and_waterfall_upload_subpaths(self):
        short_frames = [Image.new("RGBA", (615, 64), (i * 100, 50, 80, 255)) for i in range(2)]
        args = cli.build_parser().parse_args(["build", "-i", str(self.cover), "-o", str(self.folder / "short")])
        results = cli._encode_showcase_slices(short_frames, cli.get_spec("artwork"), self.folder / "short", False, 60.0, 0.03, args)
        self.assertEqual(gif_delays(results[0].path), gif_delays(results[1].path))
        self.assertEqual(sum(gif_delays(results[0].path)), 4)

        # Waterfall subdirectory paths must pass validation while parent-dir traversal stays blocked
        wf = self.folder / "wf_ok"
        (wf / "row_1").mkdir(parents=True)
        (wf / "row_1" / "artwork_main.gif").write_bytes(b"GIF89a")
        (wf / "manifest.json").write_text(json.dumps({
            "mode": "artwork", "waterfall_rows": 2,
            "files": [{"name": "row_1/artwork_main.gif"}],
        }), encoding="utf-8")
        browser = MagicMock()
        with (patch.object(uploader, "_ensure_playwright", return_value=MagicMock()),
              patch.object(uploader, "_launch_persistent_edge", return_value=browser),
              patch.object(uploader, "_get_steam_login_cookie_id", return_value="acc1"),
              patch.object(uploader, "_extract_steam_identity", return_value={}),
              patch.object(uploader, "_upload_single_file", return_value={"file": "artwork_main.gif", "id": "999"})):
            items = uploader.upload_showcase_dir(wf, auto_equip=False, headless=True)
            self.assertEqual(len(items), 1)

        bad_wf = self.folder / "wf_bad"
        bad_wf.mkdir()
        (bad_wf / "manifest.json").write_text(json.dumps({
            "mode": "artwork",
            "files": [{"name": "../cover.png"}],
        }), encoding="utf-8")
        with self.assertRaises(ValueError):
            uploader.upload_showcase_dir(bad_wf, auto_equip=False, headless=True)

    def test_corrupt_history_entry_does_not_abort_valid_restore_and_vinyl_safety(self):
        bad_dir = self.folder / "steam_artwork_anim_bad"
        good_dir = self.folder / "steam_artwork_anim_good"
        bad_dir.mkdir()
        good_dir.mkdir()
        (bad_dir / "manifest.json").write_text("{corrupt json", encoding="utf-8")
        (good_dir / "manifest.json").write_text(json.dumps({"mode": "artwork", "files": []}), encoding="utf-8")
        hist = self.folder / "hist.json"
        hist.write_text(json.dumps([
            {"id": "bad1", "name": "bad", "out_dir": str(bad_dir), "status": "done", "deploy": "local"},
            {"id": "good1", "name": "good", "out_dir": str(good_dir), "status": "done", "deploy": "local"},
        ]), encoding="utf-8")
        with patch.object(studio, "HISTORY", hist), patch.object(studio, "JOBS", {}):
            studio._restore_history()
            self.assertNotIn("bad1", studio.JOBS)
            self.assertIn("good1", studio.JOBS)
        self.assertIn("03:30", vinyl.player_text(None, None, None, None))
