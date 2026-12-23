"""Playwright headless UI regression test for the local web workbench (runs in CI on Windows & Linux)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]


def _launch_any_browser(p):
    """Prefer system Edge/Chrome (Windows) or bundled Playwright Chromium (Linux CI)."""
    last_err = None
    for ch in ("msedge", "chrome", None):
        try:
            kwargs = {"headless": True}
            if ch:
                kwargs["channel"] = ch
            return p.chromium.launch(**kwargs)
        except Exception as e:
            last_err = e
    raise RuntimeError(f"No browser available for UI regression test: {last_err}")


class TestWorkbenchUIE2E(unittest.TestCase):
    def test_workbench_i18n_slice_drag_custom_fx_and_build(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fx_dir = root / "effects"
            fx_dir.mkdir()
            (fx_dir / "noop_badge.py").write_text(
                '"""Noop test effect."""\nEFFECT_NAME = "TestFX"\ndef apply(frames, ctx):\n    return frames\n',
                encoding="utf-8",
            )
            sample = root / "ui_demo.png"
            Image.new("RGB", (1200, 700), (75, 105, 145)).save(sample)

            env = os.environ.copy()
            env["USERPROFILE"] = env["HOME"] = str(root)
            (root / "Downloads").mkdir()
            env["STEAM_SHOWCASE_PROFILE"] = str(root / "empty_prof")
            env["STEAM_SHOWCASE_EFFECTS_DIR"] = str(fx_dir)
            env["PYTHONUTF8"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"

            proc = subprocess.Popen(
                [sys.executable, "-B", str(REPO_ROOT / "scripts" / "studio.py"), "--port", "0", "--no-browser"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            url = None
            boot_lines = []
            t0 = time.time()
            while time.time() - t0 < 15:
                assert proc.stdout is not None
                line = proc.stdout.readline()
                if not line:
                    break
                boot_lines.append(line.rstrip())
                m = re.search(r"http://127\.0\.0\.1:\d+/", line)
                if m:
                    url = m.group(0)
                    break
            self.assertIsNotNone(url, "studio.py did not print a localhost URL. Output:\n" + "\n".join(boot_lines))

            errors = []
            out_dir_to_clean = None
            try:
                with sync_playwright() as p:
                    try:
                        browser = _launch_any_browser(p)
                    except RuntimeError as e:
                        self.skipTest(str(e))

                    page = browser.new_page(viewport={"width": 1280, "height": 900})
                    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)

                    page.goto(url, wait_until="networkidle")

                    # 1. Verify hot-loaded custom effect rendered into #fx-grid (wait for async /api/init)
                    custom_btn = page.locator("#fx-grid .fx-custom:has-text('TestFX')")
                    custom_btn.wait_for(state="visible", timeout=8000)
                    self.assertEqual(custom_btn.count(), 1)

                    # 2. Verify 4-language i18n switcher (en -> ja -> ru -> zh)
                    for lang, expected_title in [("en", "Artwork Showcase"), ("ja", "アートワーク"), ("ru", "Иллюстрации"), ("zh", "艺术作品展柜")]:
                        page.locator("#lang-btn").click()
                        page.locator(f'.lang-opt[data-lang="{lang}"]').click()
                        self.assertEqual(page.locator("#top-title").inner_text().strip(), expected_title)

                    # 3. Upload media, verify slice guide (including 4-panel guide mode) + focal drag
                    page.locator("#file-picker").set_input_files(str(sample))
                    page.locator("#slice-card.active").wait_for(timeout=6000)
                    page.locator('#nav-list .nav-item[data-mode="guide"]').click()
                    self.assertEqual(page.locator("#slice-overlay .slice-gap").count(), 3)
                    page.locator('#nav-list .nav-item[data-mode="artwork"]').click()
                    page.locator('#crop-seg button[data-val="506"]').click()
                    box = page.locator("#slice-viewport").bounding_box()
                    assert box is not None
                    before_ro = page.locator("#slice-readout").inner_text().strip()
                    page.mouse.move(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
                    page.mouse.down()
                    page.mouse.move(box["x"] + box["width"] * 0.78, box["y"] + box["height"] * 0.5, steps=5)
                    page.mouse.up()
                    self.assertNotEqual(page.locator("#slice-readout").inner_text().strip(), before_ro)

                    # 4. Run real static local build via CSRF-protected API
                    page.locator('#anim-seg button[data-val="static"]').click()
                    page.locator('#deploy-seg button[data-val="local"]').click()
                    page.locator("#btn-run").click()
                    page.locator("#result-card.active").wait_for(timeout=20000)
                    self.assertEqual(page.locator("#progress-pct").inner_text().strip(), "100%")
                    self.assertEqual(page.locator("#result-gallery img").count(), 2)

                    log_txt = page.locator("#log-view").inner_text()
                    m_out = re.search(r">>> 输出目录:\s*(.+)", log_txt)
                    if m_out:
                        out_dir_to_clean = Path(m_out.group(1).strip())
                    # A queued build reports zero even when a preview is running ahead of it.
                    queued = {"status": "queued", "progress": 0, "ahead": 1, "previews_ahead": 1}
                    page.route("**/api/job/waiting", lambda route: route.fulfill(json=queued))
                    page.evaluate("async () => { state.jobId = 'waiting'; await pollJob(); clearTimeout(pollTimer); state.jobId = null; }")
                    self.assertEqual(page.locator("#progress-pct").text_content(), "0%")
                    self.assertIn("其中预览 1", page.locator("#progress-stage").text_content())

                    # Older preview work must finish before any replacement is submitted.
                    submitted = []
                    cancelled = []

                    def fake_draft(route):
                        submitted.append(route.request.post_data_json)
                        route.fulfill(json={"job_id": "slow"})

                    def stop_draft(route):
                        cancelled.append(True)
                        route.fulfill(json={"ok": True})

                    page.route("**/api/draft", fake_draft)
                    page.route("**/api/job/slow", lambda route: route.fulfill(
                        json={"status": "cancelled"} if cancelled else queued))
                    page.route("**/api/job/slow/cancel", stop_draft)
                    page.locator("#preview-btn").click()
                    page.locator("#preview-status").filter(has_text="前方任务 1").wait_for(timeout=5000)
                    page.evaluate("() => { changed(); preview(); changed(); preview(); }")
                    page.locator("#preview-status").filter(has_text="等待上次预览结束 ·").wait_for(timeout=5000)
                    self.assertEqual(len(submitted), 1)
                    page.locator("#cancel-preview").click()
                    page.locator("#cancel-preview").wait_for(state="hidden", timeout=5000)
                    self.assertEqual(cancelled, [True])
                    self.assertEqual(len(submitted), 1)
                    page.unroute("**/api/draft")

                    # 5. Local comparison and profile preview work without project controls.
                    page.locator("#preview-btn").click()
                    page.locator("#after img").wait_for(timeout=15000)
                    page.locator("#profile-preview").check()
                    self.assertTrue(page.locator("#compare.profile").is_visible())
                    self.assertEqual(page.locator("#projects-toggle, #projects, #opt-compression").count(), 0)
                    self.assertTrue(page.locator("#deploy-seg [data-val=local].active").is_visible())

                    # 5b. Quality enhancement, color grading & Points Shop Fitting Room modal work cleanly
                    page.locator("#quality-panel > summary").click()
                    page.locator("#opt-upscale").select_option("fast")
                    page.locator("#opt-dither").select_option("none")
                    page.locator("#opt-brightness").fill("15")
                    page.locator("#opt-brightness").dispatch_event("input")
                    self.assertEqual(page.locator("#val-brightness").inner_text().strip(), "+15")
                    page.locator("#btn-reset-grade").click()
                    self.assertEqual(page.locator("#val-brightness").inner_text().strip(), "0")
                    page.locator("#opt-upscale").select_option("none")
                    page.locator("#opt-dither").select_option("auto")

                    # Open Points Shop modal (without relying on external network in CI)
                    page.route("**/api/steam/points-shop/search*", lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='{"ok":true,"total":1,"items":[{"defid":121148,"appid":1091500,"game_name":"Cyberpunk 2077","title":"Consumerism","point_cost":2000,"animated":true,"bg_kind":"animated_webm","thumb_url":"data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7","bg_url":"https://example.invalid/bg.webm","shop_url":"https://store.steampowered.com/points/shop/reward/121148"}]}',
                    ))
                    page.locator("#btn-open-shop-top").click()
                    page.locator("#shop-grid .shop-card").first.wait_for(timeout=5000)
                    self.assertIn("Consumerism", page.locator("#shop-grid").inner_text())
                    page.locator("#shop-scrim button[onclick*='closeModal']").click()

                    # 6. The single-cover workflow must work without a Steam account.
                    page.locator('#nav-list [data-mode="vinyl"]').click()
                    self.assertEqual(page.locator("#v-style, #jacket").count(), 0)
                    self.assertEqual(page.locator("#disc img").count(), 1)
                    page.locator("#v-finish").select_option("tonearm")
                    self.assertEqual(page.locator("#disc").get_attribute("data-style"), "tonearm")
                    page.locator("#v-finish").select_option("clean")
                    self.assertTrue(page.locator("#disc img").evaluate(
                        "img => img.offsetWidth === img.parentElement.clientWidth && "
                        "img.offsetHeight === img.parentElement.clientHeight"
                    ))
                    page.locator("#v-title").fill("Studio test")
                    page.locator("#v-artist").fill("JayChou")
                    page.locator("#v-lyrics").fill("Winter leaves")
                    page.locator("#v-size").select_option("150")
                    page.locator("#v-duration").fill("1")
                    self.assertEqual(page.locator("#player-title").inner_text().strip(), "Studio test - JayChou")
                    self.assertIn("Studio test", page.locator("#player").inner_text())
                    desc_txt = page.locator("#player-desc").inner_text()
                    self.assertIn("Winter leaves", desc_txt)
                    self.assertNotIn("Studio test", desc_txt)
                    self.assertNotIn("JayChou", desc_txt)
                    self.assertEqual(
                        page.locator("#player-desc").evaluate("el => getComputedStyle(el).whiteSpace"),
                        "normal",
                    )
                    # Open Guide Manager modal & verify mocked list + delete button works
                    page.route("**/api/steam/guides*", lambda route: route.fulfill(json={
                        "ok": True,
                        "items": [{"id": "3456789012", "title": "Studio test - JayChou", "mode": "vinyl", "appid": "753",
                                   "url": "https://steamcommunity.com/sharedfiles/filedetails/?id=3456789012", "thumb_url": ""}],
                        "remote_loaded": False,
                    }))
                    page.route("**/api/steam/guides/delete", lambda route: route.fulfill(json={"ok": True, "deleted": True, "id": "3456789012"}))
                    page.on("dialog", lambda d: d.accept())
                    page.locator("#btn-manage-guides").click()
                    page.locator("#guides-list .guide-item").wait_for(timeout=5000)
                    page.locator("#guides-list .btn-danger-ghost").click()
                    page.locator("#guides-list .guide-item").wait_for(state="detached", timeout=5000)
                    page.locator("#guides-scrim button[onclick*='closeModal']").click()
                    page.unroute("**/api/steam/guides*")
                    page.unroute("**/api/steam/guides/delete")
                    page.locator("#btn-run").click()
                    page.locator("#result-card.active").wait_for(timeout=20000)
                    self.assertEqual(page.locator("#result-gallery img").count(), 1)
                    self.assertIn("record.gif", page.locator("#result-meta").inner_text())
                    page.locator("#tasks-toggle").click()
                    page.locator("#task-list .studio-row").nth(1).wait_for(timeout=5000)
                    page.locator("#batch-files").set_input_files([str(sample), str(sample)])
                    page.locator("#task-list .studio-row").nth(3).wait_for(timeout=15000)
                    page.wait_for_function("document.querySelector('#task-count').textContent === ''", timeout=30000)
                    self.assertEqual(page.locator("#task-list small").filter(has_text="已完成").count(), 4)
                    browser.close()
            finally:
                proc.terminate()
                proc.wait(timeout=5)
                if out_dir_to_clean and out_dir_to_clean.exists() and "ui_demo" in out_dir_to_clean.name:
                    shutil.rmtree(out_dir_to_clean, ignore_errors=True)

            self.assertEqual(errors, [], f"Console/Page errors detected: {errors}")


if __name__ == "__main__":
    unittest.main()
