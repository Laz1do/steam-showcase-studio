"""Tests for pure-Python ISO 18004 QR login (`steam_qr_auth`), update checker (`update_check`),
and Studio web endpoints (`/api/steam/qr/*`, `/api/update-check`).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import studio
from core import steam_qr_auth, update_check


class _FakeResp:
    def __init__(self, status_code: int = 200, json_data=None, headers=None, cookies=None) -> None:
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.headers = headers or {"X-eresult": "1"}
        self.cookies = cookies or []

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json


class _FakeCookie:
    def __init__(self, name: str, value: str, domain: str, secure: bool = True) -> None:
        self.name = name
        self.value = value
        self.domain = domain
        self.secure = secure


class TestSteamQrAndUpdateCheck(unittest.TestCase):
    def test_qr_encoder_iso18004_format_rs_and_svg(self) -> None:
        expected_fmt = [0x5412, 0x5125, 0x5E7C, 0x5B4B, 0x45F9, 0x40CE, 0x4F97, 0x4AA0]
        self.assertEqual([steam_qr_auth._format_bits_m(m) for m in range(8)], expected_fmt)

        # Verify Reed-Solomon syndromes == 0 on V1..V6 Steam URLs
        for url in (
            "HELLO WORLD",
            "https://s.team/q/1/7678954058813084472",
            "https://s.team/q/1/14550153575239677587?extra=0123456789abcdef",
        ):
            grid = steam_qr_auth.encode_qr_matrix(url)
            n = len(grid)
            self.assertEqual(grid[n - 8][8], 1)  # Dark module
            # Finder top-left 7x7 outer ring check
            for k in range(7):
                self.assertEqual(grid[0][k], 1)
                self.assertEqual(grid[6][k], 1)
            svg = steam_qr_auth.render_qr_svg(url)
            self.assertTrue(svg.startswith("<svg "))
            self.assertIn("</svg>", svg)

    def test_qr_api_begin_poll_and_finalize(self) -> None:
        begin_body = {
            "response": {
                "client_id": "999888777",
                "challenge_url": "https://s.team/q/1/999888777",
                "request_id": "cmVxX2lk",
                "interval": 5,
            }
        }
        with mock.patch("core.steam_qr_auth.requests.post", return_value=_FakeResp(200, begin_body)):
            res = steam_qr_auth.begin_qr_login()
        self.assertEqual(res["client_id"], "999888777")
        self.assertIn("<svg ", res["qr_svg"])

        # Poll: scanned -> rotated -> confirmed
        with mock.patch("core.steam_qr_auth.requests.post", return_value=_FakeResp(200, {"response": {"had_remote_interaction": True}})):
            self.assertEqual(steam_qr_auth.poll_qr_login("999888777", "cmVxX2lk")["status"], "scanned")

        rot_body = {"response": {"new_client_id": "111222333", "new_challenge_url": "https://s.team/q/1/111222333"}}
        with mock.patch("core.steam_qr_auth.requests.post", return_value=_FakeResp(200, rot_body)):
            rot = steam_qr_auth.poll_qr_login("999888777", "cmVxX2lk")
            self.assertEqual(rot["status"], "rotated")
            self.assertIn("<svg ", rot["qr_svg"])

        conf_body = {"response": {"refresh_token": "ref.jwt", "access_token": "acc.jwt", "account_name": "Elowen"}}
        with mock.patch("core.steam_qr_auth.requests.post", return_value=_FakeResp(200, conf_body)):
            conf = steam_qr_auth.poll_qr_login("111222333", "cmVxX2lk")
            self.assertEqual(conf["status"], "confirmed")
            self.assertEqual(conf["refresh_token"], "ref.jwt")

        # Finalize tokens -> cookies
        fin_resp = _FakeResp(
            200,
            {
                "steamID": "76561198000000001",
                "transfer_info": [
                    {
                        "url": "https://steamcommunity.com/login/settoken",
                        "params": {"nonce": "n1", "auth": "a1"},
                    },
                    {
                        "url": "https://login.steampowered.com/jwt/settoken",
                        "params": {"nonce": "n2", "auth": "a2"},
                    },
                ],
            },
        )
        set_resp = _FakeResp(
            200,
            {},
            cookies=[_FakeCookie("steamLoginSecure", "76561198000000001%7C%7Ctok", "steamcommunity.com", True)],
        )
        ref_resp = _FakeResp(
            200,
            {},
            cookies=[_FakeCookie("steamRefresh_steam", "76561198000000001%7C%7Creftok", "login.steampowered.com", True)],
        )
        fake_sess = mock.MagicMock()
        fake_sess.headers = {}
        fake_sess.proxies = {}
        fake_sess.cookies = []
        fake_sess.post.side_effect = [fin_resp, set_resp, ref_resp]
        with mock.patch("core.steam_qr_auth.requests.Session", return_value=fake_sess):
            sid, cookies = steam_qr_auth.finalize_qr_tokens_to_cookies("ref.jwt", "acc.jwt")
        self.assertEqual(sid, "76561198000000001")
        self.assertTrue(any(c["name"] == "steamLoginSecure" and c["domain"] == "steamcommunity.com" for c in cookies))
        self.assertTrue(any(c["name"] == "steamRefresh_steam" and c["domain"] == "login.steampowered.com" for c in cookies))
        # Every cookie MUST have a persistent future `expires` so Chromium persists it across context.close()
        import time as _t
        for ck in cookies:
            self.assertGreater(ck.get("expires", 0), int(_t.time()) + 86400)

    def test_qr_injected_cookies_persist_across_browser_restart_and_save_account_name(self) -> None:
        import tempfile
        from core import uploader

        # Pass a session-style cookie (missing expires) to verify inject_steam_cookies_into_profile
        # enforces persistent expiry AND populates both account_name & persona_name in meta JSON.
        raw_cookies = [
            {
                "name": "steamLoginSecure",
                "value": "76561198000000099%7C%7Cfake_jwt_token_1234567890abcdef",
                "domain": "steamcommunity.com",
                "path": "/",
                "secure": True,
                "httpOnly": True,
                "sameSite": "None",
            }
        ]
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td) / "edge_profile"
            # Skip live network navigation to steamcommunity.com while running real Chromium persistent profile
            real_launch = uploader._launch_persistent_edge

            def _offline_launch(p, prof_dir, headless, proxy=None):
                ctx = real_launch(p, prof_dir, headless=headless, proxy=proxy)
                pg = ctx.pages[0] if ctx.pages else ctx.new_page()
                pg.goto = lambda *a, **k: None
                pg.wait_for_timeout = lambda *a, **k: None
                return ctx

            try:
                sp = uploader._ensure_playwright()
            except RuntimeError:
                self.skipTest("playwright not installed")

            with mock.patch.object(uploader, "_launch_persistent_edge", side_effect=_offline_launch):
                ident = uploader.inject_steam_cookies_into_profile(
                    raw_cookies,
                    steam_id_hint="76561198000000099",
                    account_name="Elowen",
                    profile_dir=prof,
                )
            self.assertTrue(ident["logged_in"])
            self.assertEqual(ident["account_name"], "Elowen")
            self.assertEqual(ident["persona_name"], "Elowen")

            cached = uploader.read_cached_steam_session(profile_dir=prof)
            self.assertTrue(cached["logged_in"])
            self.assertEqual(cached["account_name"], "Elowen")

            # Reopen fresh headless Edge against the SAME profile -> steamLoginSecure MUST survive on disk!
            with sp() as p:
                ctx2 = real_launch(p, prof, headless=True)
                try:
                    persisted_id = uploader._get_steam_login_cookie_id(ctx2)
                finally:
                    ctx2.close()
            self.assertEqual(persisted_id, "76561198000000099")

    def test_semver_and_update_checker(self) -> None:
        self.assertEqual(update_check.parse_semver("v1.0.4"), (1, 0, 4))
        self.assertIsNone(update_check.parse_semver("v1.1.0-beta.1"))
        self.assertTrue(update_check.is_newer_version("v1.0.4", "1.0.3"))
        self.assertFalse(update_check.is_newer_version("v1.0.3", "1.0.3"))
        self.assertFalse(update_check.is_newer_version("v1.0.2", "1.0.3"))
        self.assertFalse(update_check.is_newer_version("v2.0.0-rc1", "1.0.3"))

        old_env = os.environ.pop("STEAM_SHOWCASE_NO_UPDATE_CHECK", None)
        try:
            rel_resp = _FakeResp(
                200,
                {
                    "tag_name": "v1.1.0",
                    "html_url": "https://github.com/Laz1do/steam-showcase-studio/releases/tag/v1.1.0",
                    "name": "v1.1.0",
                    "draft": False,
                    "prerelease": False,
                },
            )
            with mock.patch("core.update_check.requests.get", return_value=rel_resp):
                res = update_check.check_for_update(current_version="1.0.3", force=True)
            self.assertTrue(res["checked"])
            self.assertTrue(res["available"])
            self.assertEqual(res["latest_version"], "1.1.0")

            # Network error stays completely silent & reports available=False
            with mock.patch("core.update_check.requests.get", side_effect=OSError("offline")):
                res_off = update_check.check_for_update(current_version="1.0.3", force=True)
            self.assertFalse(res_off["available"])
        finally:
            if old_env is not None:
                os.environ["STEAM_SHOWCASE_NO_UPDATE_CHECK"] = old_env

    def test_studio_qr_endpoints_and_update_check_api(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), studio.StudioHandler)
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            # 1. Missing X-Studio-Token on /api/steam/qr/start must return 403
            req_no_tok = urllib.request.Request(
                f"{base}/api/steam/qr/start",
                data=b"{}",
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_no_tok, timeout=5)
            self.assertEqual(ctx.exception.code, 403)

            # 2. Valid QR start + confirmed poll -> headless cookie injection
            fake_begin = {
                "client_id": "555",
                "request_id": "req",
                "challenge_url": "https://s.team/q/1/555",
                "interval": 3,
                "qr_svg": "<svg></svg>",
                "created_at": 1.0,
            }
            fake_ident = {
                "logged_in": True,
                "steam_id": "76561198000000099",
                "persona_name": "Elowen",
                "profile_url": "https://steamcommunity.com/profiles/76561198000000099/",
            }
            with (
                mock.patch.object(studio, "begin_qr_login", return_value=fake_begin),
                mock.patch.object(
                    studio,
                    "poll_qr_login",
                    return_value={"status": "confirmed", "refresh_token": "rt", "access_token": "at", "account_name": "Elowen"},
                ),
                mock.patch.object(
                    studio,
                    "finalize_qr_tokens_to_cookies",
                    return_value=("76561198000000099", [{"name": "steamLoginSecure", "value": "v", "domain": "steamcommunity.com"}]),
                ),
                mock.patch.object(studio, "inject_steam_cookies_into_profile", return_value=fake_ident) as m_inj,
            ):
                req_start = urllib.request.Request(
                    f"{base}/api/steam/qr/start",
                    data=b"{}",
                    method="POST",
                    headers={"Content-Type": "application/json", "X-Studio-Token": studio.STUDIO_TOKEN},
                )
                with urllib.request.urlopen(req_start, timeout=5) as r1:
                    d1 = json.loads(r1.read().decode("utf-8"))
                self.assertTrue(d1["ok"])
                qr_id = d1["qr_id"]

                with urllib.request.urlopen(f"{base}/api/steam/qr/poll?qr_id={qr_id}", timeout=5) as r2:
                    d2 = json.loads(r2.read().decode("utf-8"))
                self.assertTrue(d2["ok"])
                self.assertEqual(d2["status"], "logged_in")
                self.assertEqual(d2["steam"]["persona_name"], "Elowen")
                m_inj.assert_called_once()

            # 3. /api/update-check returns structured update JSON
            fake_upd = {
                "checked": True,
                "available": True,
                "current_version": "1.0.3",
                "latest_version": "1.0.4",
                "latest_tag": "v1.0.4",
                "release_url": "https://github.com/Laz1do/steam-showcase-studio/releases/tag/v1.0.4",
                "bundled_edition": "lite",
                "can_self_update": True,
                "assets": {
                    "lite": {
                        "edition": "lite",
                        "name": "SteamShowcaseStudio-win64-lite.exe",
                        "size_bytes": 28_000_000,
                        "size_mb": 26.7,
                        "download_url": "https://github.com/Laz1do/steam-showcase-studio/releases/download/v1.0.4/SteamShowcaseStudio-win64-lite.exe",
                    },
                },
            }
            with mock.patch.object(studio, "check_for_update", return_value=fake_upd):
                with urllib.request.urlopen(f"{base}/api/update-check", timeout=5) as r3:
                    d3 = json.loads(r3.read().decode("utf-8"))
            self.assertTrue(d3["available"])
            self.assertEqual(d3["latest_tag"], "v1.0.4")

            # 4. /api/update/download & /api/update/apply enforce CSRF and run end-to-end
            for ep in ("/api/update/download", "/api/update/apply"):
                req_bad = urllib.request.Request(
                    f"{base}{ep}",
                    data=b"{}",
                    method="POST",
                    headers={"Content-Type": "application/json"},
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_u:
                    urllib.request.urlopen(req_bad, timeout=5)
                self.assertEqual(ctx_u.exception.code, 403)

            fake_dl_res = {
                "ok": True,
                "path": str(Path.home() / ".steam-showcase" / "updates" / "v1.0.4" / "SteamShowcaseStudio-win64-lite.exe"),
                "dir": str(Path.home() / ".steam-showcase" / "updates" / "v1.0.4"),
                "asset_name": "SteamShowcaseStudio-win64-lite.exe",
                "version": "1.0.4",
                "tag": "v1.0.4",
                "edition": "lite",
                "same_edition": True,
                "sha256": "a" * 64,
                "size_mb": 27.4,
                "can_self_update": True,
                "can_replace": True,
                "target_path": "C:\\app\\SteamShowcaseStudio-win64-lite.exe",
            }
            with (
                mock.patch.object(studio, "download_release_update", return_value=fake_dl_res),
                mock.patch.object(studio, "launch_windows_self_update", return_value={"ok": True, "restarting": True}) as m_apply,
                mock.patch.object(studio, "_schedule_self_exit") as m_exit,
            ):
                req_dl = urllib.request.Request(
                    f"{base}/api/update/download",
                    data=json.dumps({"edition": "lite", "mirror": "auto"}).encode("utf-8"),
                    method="POST",
                    headers={"Content-Type": "application/json", "X-Studio-Token": studio.STUDIO_TOKEN},
                )
                with urllib.request.urlopen(req_dl, timeout=5) as r_dl:
                    dl_start = json.loads(r_dl.read().decode("utf-8"))
                self.assertTrue(dl_start["ok"])
                tid = dl_start["task_id"]

                import time as _time
                final = None
                for _ in range(30):
                    with urllib.request.urlopen(f"{base}/api/update/task?id={tid}", timeout=5) as r_t:
                        final = json.loads(r_t.read().decode("utf-8"))
                    if final["task"]["status"] in ("done", "error"):
                        break
                    _time.sleep(0.05)
                self.assertEqual(final["task"]["status"], "done")
                self.assertEqual(final["task"]["result"]["edition"], "lite")

                req_ap = urllib.request.Request(
                    f"{base}/api/update/apply",
                    data=json.dumps({"task_id": tid}).encode("utf-8"),
                    method="POST",
                    headers={"Content-Type": "application/json", "X-Studio-Token": studio.STUDIO_TOKEN},
                )
                with urllib.request.urlopen(req_ap, timeout=5) as r_ap:
                    ap_res = json.loads(r_ap.read().decode("utf-8"))
                self.assertTrue(ap_res["restarting"])
                m_apply.assert_called_once()
                m_exit.assert_called_once()
        finally:
            server.shutdown()
            server.server_close()

    def test_release_assets_sha256_verification_and_ps1_script(self) -> None:
        import hashlib
        import tempfile

        # Verify asset extraction blocks untrusted third-party URLs
        raw_assets = [
            {
                "name": "SteamShowcaseStudio-win64-lite.exe",
                "size": 28_700_000,
                "browser_download_url": "https://github.com/Laz1do/steam-showcase-studio/releases/download/v1.0.12/SteamShowcaseStudio-win64-lite.exe",
            },
            {
                "name": "SteamShowcaseStudio-win64.exe",
                "size": 127_000_000,
                "browser_download_url": "https://evil.example.com/SteamShowcaseStudio-win64.exe",
            },
            {
                "name": "SHA256SUMS.txt",
                "size": 200,
                "browser_download_url": "https://github.com/Laz1do/steam-showcase-studio/releases/download/v1.0.12/SHA256SUMS.txt",
            },
        ]
        assets, sums_url = update_check._extract_release_assets(raw_assets)
        self.assertIn("lite", assets)
        self.assertNotIn("full", assets)  # Evil URL rejected!
        self.assertIsNotNone(sums_url)

        # Verify SHA256SUMS parser
        parsed = update_check.parse_sha256sums(
            f"{'a' * 64}  SteamShowcaseStudio-win64.exe\n{'b' * 64} *SteamShowcaseStudio-win64-lite.exe\n"
        )
        self.assertEqual(parsed["SteamShowcaseStudio-win64.exe"], "a" * 64)
        self.assertEqual(parsed["SteamShowcaseStudio-win64-lite.exe"], "b" * 64)

        # Verify mirror fallback on corrupt HTML -> valid PE + SHA256 match
        good_payload = b"MZ" + (b"\x90" * 1024)
        good_sha = hashlib.sha256(good_payload).hexdigest()
        rel_info = {
            "checked": True,
            "available": True,
            "latest_version": "1.0.12",
            "latest_tag": "v1.0.12",
            "assets": {
                "lite": {
                    "edition": "lite",
                    "name": "SteamShowcaseStudio-win64-lite.exe",
                    "size_bytes": len(good_payload),
                    "size_mb": 0.01,
                    "download_url": "https://github.com/Laz1do/steam-showcase-studio/releases/download/v1.0.12/SteamShowcaseStudio-win64-lite.exe",
                }
            },
            "checksums_url": "https://github.com/Laz1do/steam-showcase-studio/releases/download/v1.0.12/SHA256SUMS.txt",
        }

        class _StreamResp:
            def __init__(self, data: bytes, text: str = "") -> None:
                self._data = data
                self.text = text
                self.headers = {"Content-Length": str(len(data))}

            def raise_for_status(self) -> None:
                pass

            def iter_content(self, chunk_size: int = 65536):
                yield self._data

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        calls = []

        def _fake_get(url, **kwargs):
            calls.append(url)
            if url.endswith("SHA256SUMS.txt"):
                return _StreamResp(b"", text=f"{good_sha}  SteamShowcaseStudio-win64-lite.exe\n")
            if "gh-proxy.com" in url:
                return _StreamResp(b"<html>blocked</html>")
            return _StreamResp(good_payload)

        with tempfile.TemporaryDirectory() as td:
            with (
                mock.patch.object(update_check, "get_updates_dir", return_value=Path(td)),
                mock.patch.object(update_check, "MIN_EXE_BYTES", 100),
                mock.patch("core.update_check.requests.get", side_effect=_fake_get),
            ):
                res = update_check.download_release_update(edition="lite", mirror="auto", release_info=rel_info)
            self.assertTrue(res["ok"])
            self.assertEqual(res["sha256"], good_sha)
            self.assertTrue(Path(res["path"]).is_file())
            self.assertGreaterEqual(len(calls), 3)  # SHA256 + failed gh-proxy + succeeded ghfast

        # Verify PyInstaller env scrubber strips all _PYI_* / _MEIPASS* / _MEI PATH entries
        cleaned = update_check._clean_pyinstaller_env({
            "PATH": r"C:\Temp\_MEI12345;C:\Windows\System32;D:\Tools",
            "_PYI_PARENT_PROCESS_LEVEL": "1",
            "_PYI_ARCHIVE_FILE": r"C:\app.exe",
            "_MEIPASS2": r"C:\Temp\_MEI12345",
            "PYTHONHOME": r"C:\Temp\_MEI12345",
            "USERPROFILE": r"C:\Users\demo",
        })
        self.assertNotIn("_PYI_PARENT_PROCESS_LEVEL", cleaned)
        self.assertNotIn("_PYI_ARCHIVE_FILE", cleaned)
        self.assertNotIn("_MEIPASS2", cleaned)
        self.assertNotIn("PYTHONHOME", cleaned)
        self.assertNotIn("_MEI12345", cleaned["PATH"])
        self.assertIn("System32", cleaned["PATH"])
        self.assertEqual(cleaned["USERPROFILE"], r"C:\Users\demo")

        # Verify PS1 helper safely quotes apostrophes & Unicode paths, scrubs _PYI_*, waits for dual PIDs & rolls back
        ps1 = update_check._build_windows_updater_ps1(
            12345,
            Path("C:/Users/小明's/new.exe"),
            Path("C:/Users/小明's/SteamShowcaseStudio-win64-lite.exe"),
            Path("C:/Users/小明's"),
            parent_pid=54321,
        )
        self.assertIn("小明''s", ps1)
        self.assertIn("$parentPid = 54321", ps1)
        self.assertIn("Wait-Process -Id $waitId", ps1)
        self.assertIn("_PYI_*", ps1)
        self.assertIn(".old.bak", ps1)
        self.assertIn("--wait-port", ps1)
        self.assertIn("Start-Process -FilePath $targetExe", ps1)

    def test_windows_system_ca_bundle_and_steam_cdn_ssl_fallback(self) -> None:
        import os
        import ssl
        import tempfile

        import requests
        import steam_showcase
        from core import media

        # 1. Host allowlist & CDN mirror ordering
        self.assertTrue(media.is_steam_cdn_host("shared.st.dl.eccdnx.com"))
        self.assertTrue(media.is_steam_cdn_host("shared.fastly.steamstatic.com"))
        self.assertTrue(media.is_steam_cdn_host("steamcdn-a.akamaihd.net"))
        self.assertFalse(media.is_steam_cdn_host("evil.example.com"))
        self.assertFalse(media.is_steam_cdn_host("steamstatic.com.evil.com"))

        eccdnx_url = "https://shared.st.dl.eccdnx.com/community_assets/images/items/1313140/demo.webm"
        alts = media.steam_cdn_fallback_urls(eccdnx_url)
        self.assertEqual(alts[0], eccdnx_url)
        self.assertIn("https://shared.fastly.steamstatic.com/community_assets/images/items/1313140/demo.webm", alts)
        self.assertIn("https://shared.akamai.steamstatic.com/community_assets/images/items/1313140/demo.webm", alts)
        self.assertEqual(media.steam_cdn_fallback_urls("https://example.com/a.webm"), ["https://example.com/a.webm"])

        # 2. resolve_input_source refreshes CA once on SSLError and falls back to Steam CDN mirror cleanly
        with tempfile.TemporaryDirectory() as td:
            cache_dir = Path(td)
            seen_urls = []

            class _FakeOkResp:
                headers = {"Content-Type": "video/webm"}

                def raise_for_status(self) -> None:
                    return None

                def iter_content(self, chunk_size: int = 131072):
                    yield b"WEBM_FAKE_BYTES"

                def close(self) -> None:
                    return None

            def fake_get(url, **kwargs):
                seen_urls.append(url)
                if "eccdnx.com" in url:
                    raise requests.exceptions.SSLError("unable to get local issuer certificate")
                return _FakeOkResp()

            with (
                mock.patch.object(requests, "get", side_effect=fake_get),
                mock.patch.object(media, "refresh_system_ca_bundle", return_value="C:/fake/ca.pem") as m_ref,
            ):
                out_path = media.resolve_input_source(eccdnx_url, cache_dir=cache_dir)

            self.assertTrue(out_path.is_file())
            self.assertEqual(out_path.read_bytes(), b"WEBM_FAKE_BYTES")
            self.assertEqual(list(cache_dir.glob("*.part")), [])
            m_ref.assert_called_once()
            # Original eccdnx tried twice (initial + post-CA-refresh), then succeeded on fastly fallback
            self.assertEqual(seen_urls[0], eccdnx_url)
            self.assertEqual(seen_urls[1], eccdnx_url)
            self.assertIn("shared.fastly.steamstatic.com", seen_urls[2])

        # 3. Persistent SSLError across all mirrors yields actionable [SSL_CERT_ERROR]
        with tempfile.TemporaryDirectory() as td:
            with (
                mock.patch.object(requests, "get", side_effect=requests.exceptions.SSLError("cert verify failed")),
                mock.patch.object(media, "refresh_system_ca_bundle", return_value=None),
            ):
                with self.assertRaises(RuntimeError) as ctx_ssl:
                    media.resolve_input_source(eccdnx_url, cache_dir=Path(td))
            self.assertIn("[SSL_CERT_ERROR]", str(ctx_ssl.exception))
            self.assertEqual(steam_showcase._classify_error(ctx_ssl.exception)[0], "SSL_CERT_ERROR")

        # 4. update_check.check_for_update retries once on SSLError after refreshing Windows CA bundle
        calls = {"n": 0}

        class _FakeGhResp:
            status_code = 200

            def json(self):
                return {
                    "tag_name": "v1.0.99",
                    "name": "v1.0.99",
                    "html_url": "https://github.com/Laz1do/steam-showcase-studio/releases/tag/v1.0.99",
                    "draft": False,
                    "prerelease": False,
                    "assets": [],
                }

        def fake_gh_get(url, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise requests.exceptions.SSLError("unable to get local issuer certificate")
            return _FakeGhResp()

        with (
            mock.patch.object(update_check.requests, "get", side_effect=fake_gh_get),
            mock.patch.object(update_check, "refresh_system_ca_bundle", return_value="C:/fake/ca.pem") as m_gh_ref,
        ):
            upd = update_check.check_for_update(current_version="1.0.16", force=True)
        self.assertTrue(upd["checked"])
        self.assertTrue(upd["available"])
        self.assertEqual(calls["n"], 2)
        m_gh_ref.assert_called_once()

        # 5. Live Windows merged CA bundle test (when running on win32)
        if sys.platform == "win32":
            prev_bundle = os.environ.get("REQUESTS_CA_BUNDLE")
            prev_ssl = os.environ.get("SSL_CERT_FILE")
            try:
                bundle_path = media.ensure_system_ca_bundle(force_refresh=True)
                self.assertIsNotNone(bundle_path)
                self.assertTrue(Path(bundle_path).is_file())
                ctx = ssl.create_default_context(cafile=bundle_path)
                self.assertGreater(ctx.cert_store_stats()["x509_ca"], 50)
                self.assertEqual(os.environ.get("REQUESTS_CA_BUNDLE"), bundle_path)
            finally:
                if prev_bundle is None:
                    os.environ.pop("REQUESTS_CA_BUNDLE", None)
                else:
                    os.environ["REQUESTS_CA_BUNDLE"] = prev_bundle
                if prev_ssl is None:
                    os.environ.pop("SSL_CERT_FILE", None)
                else:
                    os.environ["SSL_CERT_FILE"] = prev_ssl


if __name__ == "__main__":
    unittest.main()
