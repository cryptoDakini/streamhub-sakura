from __future__ import annotations

import ast
import http.client
import importlib.util
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from tools.render_mediamtx import render

ROOT = Path(__file__).resolve().parents[1]


class RepositoryTests(unittest.TestCase):
    def test_python_sources_compile(self):
        for relative in (
            "src/app.py",
            "src/supervisor.py",
            "tools/provision_state.py",
            "tools/change_admin_password.py",
            "tools/render_mediamtx.py",
            "tools/verify_repo.py",
        ):
            with self.subTest(path=relative):
                ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)

    def test_header_portraits_are_not_destination_choices(self):
        source = (ROOT / "src/app.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        registry = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "CHANNEL_ART" for t in node.targets
            ):
                gen = node.value.args[0].generators[0]
                indices = ast.literal_eval(gen.iter)
                registry = {f"sakura-destination-{i:02d}.webp" for i in indices}
        self.assertEqual(len(registry), 25)
        for n in range(1, 8):
            self.assertNotIn(f"top-girl-{n}.webp", registry)
            self.assertTrue((ROOT / "assets" / f"top-girl-{n}.webp").is_file())

    def test_delete_route_is_present(self):
        source = (ROOT / "src/app.py").read_text(encoding="utf-8")
        self.assertIn("def do_DELETE(self):", source)
        self.assertIn("deleteDestination(this)", source)
        self.assertIn("method:'DELETE'", source)


    def test_mediamtx_renderer_only_forwards_enabled_rtmp_targets(self):
        state = {
            "stream_key": "teststreamkey",
            "destinations": [
                {"url": "rtmps://ingest.example/live", "key": "active-key", "enabled": True},
                {"url": "rtmp://paused.example/app", "key": "paused-key", "enabled": False},
                {"url": "srt://relay.example:9000?mode=caller", "key": "", "enabled": True},
            ],
        }
        config = render(state)
        self.assertIn("rtmps://ingest.example/live#active-key", config)
        self.assertNotIn("paused.example", config)
        self.assertNotIn("srt://relay.example", config)
        self.assertIn("apiAddress: 127.0.0.1:9997", config)
        self.assertIn("rtmpsAddress: :1936", config)

    def test_every_destination_art_file_exists(self):
        source = (ROOT / "src/app.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        indices = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "CHANNEL_ART" for t in node.targets
            ):
                indices = ast.literal_eval(node.value.args[0].generators[0].iter)
        self.assertIsNotNone(indices)
        for index in indices:
            path = ROOT / "assets" / f"sakura-destination-{index:02d}.webp"
            self.assertTrue(path.is_file(), path)


class DashboardApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="streamhub-test-")
        base = Path(cls.temp_dir.name)
        cls.etc_dir = base / "etc"
        cls.asset_dir = base / "assets"
        cls.etc_dir.mkdir()
        cls.asset_dir.mkdir()
        for asset in (ROOT / "assets").glob("*.webp"):
            (cls.asset_dir / asset.name).write_bytes(asset.read_bytes())
        cls._old_env = {
            key: os.environ.get(key)
            for key in ("STREAMHUB_ETC_DIR", "STREAMHUB_ASSET_DIR")
        }
        os.environ["STREAMHUB_ETC_DIR"] = str(cls.etc_dir)
        os.environ["STREAMHUB_ASSET_DIR"] = str(cls.asset_dir)
        spec = importlib.util.spec_from_file_location("streamhub_test_app", ROOT / "src/app.py")
        cls.app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.app)
        cls.app.apply = lambda: (True, "integration-test apply stub")
        cls.server = cls.app.ThreadingHTTPServer(("127.0.0.1", 0), cls.app.H)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.password = "integration-test-password-2026"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        for key, value in cls._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.temp_dir.cleanup()

    def setUp(self):
        state = {
            "version": 5,
            "admin_user": "admin",
            "admin_hash": self.app.newhash(self.password),
            "stream_key": "test-ingest-key",
            "host": "stream.example.test",
            "destinations": [],
        }
        self.app.save(state)
        self.cookie = self.login()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        result = response.status, response.read(), dict(response.getheaders())
        conn.close()
        return result

    def login(self):
        body = urllib.parse.urlencode({"password": self.password})
        status, _, headers = self.request(
            "POST", "/login", body,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status, 302)
        cookie = headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Secure", cookie)
        self.assertIn("SameSite=Strict", cookie)
        return cookie.split(";", 1)[0]

    def json_request(self, method, path, payload):
        return self.request(
            method,
            path,
            json.dumps(payload),
            {"Content-Type": "application/json", "Cookie": self.cookie},
        )

    def test_destination_add_pause_and_delete_round_trip(self):
        status, _, _ = self.json_request("POST", "/api/destination", {
            "name": "Test Twitch route",
            "platform": "Twitch",
            "url": "rtmps://ingest.example.test/app",
            "key": "test-destination-key",
            "enabled": True,
        })
        self.assertEqual(status, 200)
        saved = self.app.load()["destinations"]
        self.assertEqual(len(saved), 1)
        destination = saved[0]
        self.assertIn(destination["icon"], self.app.CHANNEL_ART)

        status, page, _ = self.request("GET", "/", headers={"Cookie": self.cookie})
        self.assertEqual(status, 200)
        html_page = page.decode("utf-8")
        self.assertIn("/assets/" + destination["icon"], html_page)
        self.assertIn("deleteDestination(this)", html_page)
        for index in range(1, 8):
            self.assertIn(f"top-girl-{index}.webp", html_page)

        status, _, _ = self.json_request(
            "POST", f"/api/destination/{destination['id']}/enabled", {"enabled": False}
        )
        self.assertEqual(status, 200)
        self.assertFalse(self.app.load()["destinations"][0]["enabled"])

        status, _, _ = self.request(
            "DELETE", f"/api/destination/{destination['id']}",
            headers={"Cookie": self.cookie},
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.app.load()["destinations"], [])

    def test_duplicate_destination_portrait_is_rejected(self):
        first_icon = self.app.CHANNEL_ART[0]
        for name in ("first", "second"):
            status, _, _ = self.json_request("POST", "/api/destination", {
                "name": name,
                "platform": "Custom",
                "url": "srt://ingest.example.test:9000?mode=caller",
                "key": "",
                "enabled": True,
                "icon": first_icon,
            })
            if name == "first":
                self.assertEqual(status, 200)
            else:
                self.assertEqual(status, 400)
        self.assertEqual(len(self.app.load()["destinations"]), 1)


if __name__ == "__main__":
    unittest.main()
