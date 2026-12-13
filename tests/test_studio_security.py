"""Security, allowlist, CSRF, progress parsing, and API tests for studio.py."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import studio


def _make_png_bytes(w: int = 80, h: int = 60) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (90, 130, 175)).save(buf, format="PNG")
    return buf.getvalue()


class TestStudioSecurityAndAPIs(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), studio.StudioHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _req(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        headers: dict | None = None,
    ) -> tuple[int, bytes]:
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = dict(headers or {})
        conn.request(method, path, body=body, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    def test_index_injects_session_token(self) -> None:
        status, body = self._req("GET", "/")
        self.assertEqual(status, 200)
        text = body.decode("utf-8")
        self.assertIn(studio.STUDIO_TOKEN, text)
        self.assertNotIn("__STUDIO_TOKEN__", text)
        self.assertIn("function initTools(", text)
        for removed in ("v-style", "id=\"jacket\"", "opt-compression", "projects-toggle", "save-preset", "project-file", "listProjects("):
            self.assertNotIn(removed, text)

    def test_queue_routes_require_token(self):
        for route in ("/api/draft", "/api/jobs", "/api/retry", "/api/build"):
            status, _ = self._req("POST", route, b"{}")
            self.assertEqual(status, 403)
        status, raw = self._req("POST", "/api/jobs", b"{}", {"X-Studio-Token": studio.STUDIO_TOKEN})
        self.assertEqual(status, 200)
        self.assertIsInstance(json.loads(raw)["jobs"], list)

    def test_rejects_foreign_origin_and_host(self) -> None:
        status, _ = self._req("GET", "/api/init", headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

        status2, _ = self._req("GET", "/api/init", headers={"Host": "evil.example:80"})
        self.assertEqual(status2, 403)

    def test_media_and_open_path_block_arbitrary_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            secret = Path(td) / "secret.png"
            secret.write_bytes(_make_png_bytes())

            # Unregistered path must be denied (403)
            status, _ = self._req("GET", f"/api/media?path={quote(str(secret))}")
            self.assertEqual(status, 403)

            # POST /api/open-path without token must be denied (403)
            status2, _ = self._req(
                "POST",
                "/api/open-path",
                body=json.dumps({"path": str(secret)}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(status2, 403)

            # POST /api/open-path WITH valid token but non-allowlisted path must still be denied (403)
            status3, _ = self._req(
                "POST",
                "/api/open-path",
                body=json.dumps({"path": str(secret)}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Studio-Token": studio.STUDIO_TOKEN},
            )
            self.assertEqual(status3, 403)

    def test_import_upload_registers_allowlist_and_builds_zero_focus(self) -> None:
        png = _make_png_bytes(160, 90)
        # Missing token -> 403
        st_no_tok, _ = self._req("POST", "/api/import-upload?name=demo.png", body=png)
        self.assertEqual(st_no_tok, 403)

        # Unsupported extension -> 400
        st_bad_ext, _ = self._req(
            "POST",
            "/api/import-upload?name=hack.exe",
            body=b"MZ",
            headers={"X-Studio-Token": studio.STUDIO_TOKEN},
        )
        self.assertEqual(st_bad_ext, 400)

        # Valid PNG upload -> 200 & allowlisted for /api/media
        st_ok, raw = self._req(
            "POST",
            "/api/import-upload?name=demo.png",
            body=png,
            headers={"X-Studio-Token": studio.STUDIO_TOKEN},
        )
        self.assertEqual(st_ok, 200)
        info = json.loads(raw.decode("utf-8"))
        uploaded_path = Path(info["path"])
        try:
            self.assertEqual(info["name"], "demo.png")
            self.assertEqual(info["width"], 160)
            self.assertEqual(info["height"], 90)

            st_media, media_bytes = self._req("GET", f"/api/media?path={quote(str(uploaded_path))}")
            self.assertEqual(st_media, 200)
            self.assertEqual(media_bytes, png)

            # Verify focus_x=0.0 and focus_y=0.0 are NOT dropped by falsy checks
            cmd, _ = studio.build_cli_args_from_payload({
                "input_path": str(uploaded_path),
                "mode": "artwork",
                "height": "800",
                "focus_x": 0.0,
                "focus_y": 0.0,
                "deploy": "local",
            })
            self.assertIn("--focus-x", cmd)
            self.assertEqual(cmd[cmd.index("--focus-x") + 1], "0.0")
            self.assertIn("--focus-y", cmd)
            self.assertEqual(cmd[cmd.index("--focus-y") + 1], "0.0")
            self.assertIn("--height", cmd)
            self.assertEqual(cmd[cmd.index("--height") + 1], "800")
        finally:
            uploaded_path.unlink(missing_ok=True)

    def test_steam_logout_isolated_profile_and_csrf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_prof = Path(td) / "edge_profile"
            (fake_prof / "Default").mkdir(parents=True)
            (fake_prof / "_steam_showcase_meta.json").write_text(
                json.dumps({"logged_in": True, "account_name": "UnitTester"}),
                encoding="utf-8",
            )
            old_env = os.environ.get("STEAM_SHOWCASE_PROFILE")
            os.environ["STEAM_SHOWCASE_PROFILE"] = str(fake_prof)
            try:
                st_denied, _ = self._req("POST", "/api/steam/logout")
                self.assertEqual(st_denied, 403)
                self.assertTrue(fake_prof.exists())

                st_ok, raw = self._req(
                    "POST",
                    "/api/steam/logout",
                    headers={"X-Studio-Token": studio.STUDIO_TOKEN},
                )
                self.assertEqual(st_ok, 200)
                data = json.loads(raw.decode("utf-8"))
                self.assertFalse(data["steam"]["logged_in"])
                self.assertFalse(fake_prof.exists())
            finally:
                if old_env is None:
                    os.environ.pop("STEAM_SHOWCASE_PROFILE", None)
                else:
                    os.environ["STEAM_SHOWCASE_PROFILE"] = old_env
                if fake_prof.exists():
                    shutil.rmtree(fake_prof, ignore_errors=True)

    def test_progress_stage_parser(self) -> None:
        job = {"progress": 6, "stage": "init"}
        studio._update_job_progress(job, "[1/5] 加载主素材: clip.mp4", has_upload=True)
        self.assertGreaterEqual(job["progress"], 14)
        studio._update_job_progress(job, "[AI抠图] 进度 10/20", has_upload=True)
        self.assertGreaterEqual(job["progress"], 35)
        self.assertIn("10/20", job["stage"])
        studio._update_job_progress(job, "[4/5] 切片与输出...", has_upload=True)
        self.assertGreaterEqual(job["progress"], 62)
        studio._update_job_progress(job, "[自动上传(静默无头)] 模式=artwork", has_upload=True)
        self.assertGreaterEqual(job["progress"], 88)
        studio._update_job_progress(job, "[自动装配] 选中第 1 个展柜槽位", has_upload=True)
        self.assertGreaterEqual(job["progress"], 95)

    def test_inprocess_frozen_build_worker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "demo.png"
            out_dir = Path(td) / "out_featured"
            src.write_bytes(_make_png_bytes(320, 240))
            jid = "testinproc"
            studio.JOBS[jid] = {
                "id": jid,
                "status": "running",
                "progress": 6,
                "stage": "init",
                "cancel_requested": False,
                "out_dir": str(out_dir),
                "logs": "",
                "manifest": None,
                "uploaded": None,
                "equipped": None,
            }
            try:
                studio.run_build_job_inprocess(
                    jid,
                    ["build", "-m", "featured", "-i", str(src), "--static", "-o", str(out_dir)],
                    out_dir,
                    has_upload=False,
                )
                job = studio.JOBS[jid]
                self.assertEqual(job["status"], "done")
                self.assertEqual(job["progress"], 100)
                self.assertIsNotNone(job["manifest"])
                self.assertEqual(job["manifest"]["files"][0]["width"], 630)
                self.assertIn("[5/5]", job["logs"])
            finally:
                studio.JOBS.pop(jid, None)


if __name__ == "__main__":
    unittest.main()
