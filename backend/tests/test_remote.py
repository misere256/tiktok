"""Sécurité de l'accès téléphone, testée sur de vrais serveurs HTTP (dossier de données temporaire).

    docker run --rm --entrypoint python -v ./backend:/src -w /src clipdeck:latest -m unittest discover -s tests
"""
import http.client
import json
import os
import time
import unittest
from pathlib import Path

from tests import base  # noqa: F401  (dossier de données temporaire, avant tout import de l'app)

import uvicorn  # noqa: E402

from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import remote  # noqa: E402

import threading  # noqa: E402

LAN = 18799
PC = 18798


def call(method, path, *, port=LAN, cookie=None, body=None, headers=None, origin=True):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {**(headers or {})}
    if cookie:
        h["Cookie"] = cookie
    if origin and method != "GET":
        h.setdefault("Origin", f"http://127.0.0.1:{port}")
    if isinstance(body, dict):
        body, h["Content-Type"] = json.dumps(body), "application/json"
    c.request(method, path, body, h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r, data


def pair(ua="Mozilla/5.0 (iPhone) Safari/604"):
    code = remote.new_code()["value"]
    r, _ = call("POST", "/connect", body=f"code={code}", headers={"User-Agent": ua})
    assert r.status == 303, r.status
    return r.getheader("Set-Cookie").split(";")[0], code


class RemoteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PC, log_config=None))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        while not cls.server.started:
            time.sleep(0.05)
        clips = Path(os.environ["MEDIA_DIR"]) / "clips"
        clips.mkdir(parents=True, exist_ok=True)
        (clips / "été.mp4").write_bytes(b"0123456789")

    @classmethod
    def tearDownClass(cls):
        remote.set_mode("off")
        cls.server.should_exit = True
        cls.thread.join(30)  # sinon son arrêt tardif couperait la file de tâches des tests suivants

    def setUp(self):
        remote.set_mode("lan")
        remote.revoke(None)

    def test_off_by_default_and_nothing_listens(self):
        remote.set_mode("off")
        with self.assertRaises(OSError):
            call("GET", "/")
        with self.assertRaises(remote.RemoteError):
            remote.new_code()

    def test_everything_needs_a_session(self):
        for path in ("/", "/api/clips", "/api/health", "/api/system", "/media/clips/%C3%A9t%C3%A9.mp4", "/assets/x.js", "/docs", "/openapi.json", "/api/remote", "//api/clips"):
            for cookie in (None, "clipdeck=faux", "clipdeck=", "__Host-clipdeck=x"):
                r, data = call("GET", path, cookie=cookie)
                self.assertEqual(r.status, 401, path)
                self.assertNotIn(b"APP", data)
        self.assertEqual(call("POST", "/api/projects", body={"title": "x"})[0].status, 401)
        self.assertEqual(call("GET", "/manifest.webmanifest")[0].status, 200)

    def test_spoofed_local_headers_do_not_help(self):
        for h in ({"Host": "localhost"}, {"X-Forwarded-For": "127.0.0.1"}, {"X-Real-IP": "127.0.0.1", "Host": "127.0.0.1:8765"}):
            self.assertEqual(call("GET", "/api/clips", headers=h)[0].status, 401)

    def test_pairing_then_use(self):
        cookie, code = pair()
        self.assertIn(b"APP", call("GET", "/", cookie=cookie)[1])
        self.assertEqual(call("GET", "/api/clips", cookie=cookie)[0].status, 200)
        self.assertTrue(json.loads(call("GET", "/api/system", cookie=cookie)[1])["remote"])
        self.assertEqual(call("POST", "/api/projects", cookie=cookie, body={"title": "x"})[0].status, 200)
        self.assertEqual(remote.status()["devices"][0]["name"], "iPhone · Safari")
        # Le code a servi : il ne vaut plus rien
        self.assertEqual(call("POST", "/connect", body=f"code={code}")[0].status, 401)

    def test_opening_the_link_does_not_burn_the_code(self):
        code = remote.new_code()["value"]
        r, page = call("GET", f"/connect/{code}")
        self.assertEqual(r.status, 200)
        self.assertIn(code.encode(), page)
        self.assertIsNone(r.getheader("Set-Cookie"))
        self.assertEqual(call("POST", "/connect", body=f"code={code[:4].lower()}-{code[4:]}")[0].status, 303)

    def test_page_does_not_echo_html(self):
        self.assertNotIn(b"<script", call("GET", "/connect/%22%3E%3Cscript%3Ealert(1)%3C/script%3E")[1].lower())

    def test_code_expires_and_locks_after_errors(self):
        code = remote.new_code()["value"]
        remote._code["expires_at"] = time.time() - 1
        self.assertEqual(call("POST", "/connect", body=f"code={code}")[0].status, 401)
        code = remote.new_code()["value"]
        for _ in range(remote.CODE_ATTEMPTS):
            self.assertEqual(call("POST", "/connect", body="code=ZZZZZZZZ")[0].status, 401)
        self.assertEqual(call("POST", "/connect", body=f"code={code}")[0].status, 401)

    def test_pc_only_features_are_refused(self):
        cookie, _ = pair()
        for method, path in (("GET", "/api/remote"), ("PUT", "/api/remote"), ("POST", "/api/remote/pair"), ("POST", "/api/system/reveal"),
                             ("POST", "/api/system/airdrop"), ("GET", "/api/share/config"), ("POST", "/api/share"), ("GET", "/docs"),
                             ("GET", "/openapi.json"), ("GET", "/api/ai/status"), ("PUT", "/api/ai/config"), ("POST", "/api/ai/runs"), ("POST", "/api/ai/extension"),
                             ("GET", "/api/ai/tools"), ("PUT", "/api/studio/blender"), ("POST", "/api/studio/export"), ("GET", "/api/clips/../remote"), ("GET", "/api/%72emote"), ("GET", "/api")):
            r, data = call(method, path, cookie=cookie, body={} if method != "GET" else None)
            self.assertIn(r.status, (403, 404, 405, 422), f"{method} {path}")
            self.assertNotIn(b"devices", data)

    def test_cross_site_writes_are_refused(self):
        cookie, _ = pair()
        for h in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {}):
            self.assertEqual(call("POST", "/api/projects", cookie=cookie, body={"title": "x"}, headers=h, origin=False)[0].status, 403)

    def test_revoked_device_is_out_immediately(self):
        a, _ = pair()
        b, _ = pair("Mozilla/5.0 (Linux; Android 15) Chrome/130")
        remote.revoke(remote.status()["devices"][0]["id"])
        self.assertEqual(call("GET", "/api/clips", cookie=a)[0].status, 401)
        self.assertEqual(call("GET", "/api/clips", cookie=b)[0].status, 200)

    def test_sessions_survive_restart_and_are_not_stored_in_clear(self):
        cookie, _ = pair()
        raw = (Path(os.environ["DATA_DIR"]) / "remote.json").read_text()
        self.assertNotIn(cookie.split("=", 1)[1], raw)
        remote.set_mode("off")
        remote.startup(app)
        remote.set_mode("lan")
        self.assertEqual(call("GET", "/api/clips", cookie=cookie)[0].status, 200)

    def test_download_and_range(self):
        cookie, _ = pair()
        r, data = call("GET", "/media/clips/%C3%A9t%C3%A9.mp4?dl=1", cookie=cookie)
        self.assertEqual((r.status, data), (200, b"0123456789"))
        self.assertEqual(r.getheader("Content-Disposition"), "attachment; filename*=UTF-8''%C3%A9t%C3%A9.mp4")
        r, data = call("GET", "/media/clips/%C3%A9t%C3%A9.mp4", cookie=cookie, headers={"Range": "bytes=2-4"})
        self.assertEqual((r.status, data, r.getheader("Content-Disposition")), (206, b"234", None))
        for p in ("/media/../data/remote.json", "/media/%2e%2e/data/remote.json", "/media/..%5cdata%5cremote.json"):
            self.assertNotIn(b"hash", call("GET", p, cookie=cookie)[1])

    def test_secure_cookie_over_tunnel(self):
        listener = remote._Listener("127.0.0.1", 0, secure=True)
        try:
            code = remote.new_code()["value"]
            r, _ = call("POST", "/connect", port=listener.port, body=f"code={code}")
            c = r.getheader("Set-Cookie")
            for part in ("__Host-clipdeck=", "Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
                self.assertIn(part, c)
            self.assertTrue(r.getheader("Strict-Transport-Security"))
        finally:
            listener.stop()

    def test_settings_api_refuses_other_sites(self):
        self.assertEqual(call("GET", "/api/remote", port=PC)[0].status, 200)
        self.assertEqual(call("GET", "/api/remote", port=PC, headers={"Host": "evil.example"})[0].status, 403)
        self.assertEqual(call("PUT", "/api/remote", port=PC, body={"mode": "off"}, headers={"Origin": "https://evil.example"})[0].status, 403)

    def test_busy_port_is_reported(self):
        import socket

        remote.set_mode("off")
        with socket.socket() as s:
            s.bind(("0.0.0.0", LAN))
            s.listen()
            with self.assertRaises(remote.RemoteError):
                remote.set_mode("lan")
        self.assertEqual(remote.status()["mode"], "off")


if __name__ == "__main__":
    unittest.main()
