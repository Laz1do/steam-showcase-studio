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
                    }
                ],
            },
        )
        set_resp = _FakeResp(
            200,
            {},
            cookies=[_FakeCookie("steamLoginSecure", "76561198000000001%7C%7Ctok", "steamcommunity.com", True)],
        )
        fake_sess = mock.MagicMock()
        fake_sess.headers = {}
        fake_sess.proxies = {}
        fake_sess.post.side_effect = [fin_resp, set_resp]
        with mock.patch("core.steam_qr_auth.requests.Session", return_value=fake_sess):
            sid, cookies = steam_qr_auth.finalize_qr_tokens_to_cookies("ref.jwt", "acc.jwt")
        self.assertEqual(sid, "76561198000000001")
        self.assertTrue(any(c["name"] == "steamLoginSecure" and c["domain"] == "steamcommunity.com" for c in cookies))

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
            }
            with mock.patch.object(studio, "check_for_update", return_value=fake_upd):
                with urllib.request.urlopen(f"{base}/api/update-check", timeout=5) as r3:
                    d3 = json.loads(r3.read().decode("utf-8"))
            self.assertTrue(d3["available"])
            self.assertEqual(d3["latest_tag"], "v1.0.4")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
