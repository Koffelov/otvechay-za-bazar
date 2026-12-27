"""Loopback-only HTTP checks. Each case owns a fresh server and no speech source."""

import http.client
import json
import threading
import unittest

from app import Server


class PanelHTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = Server(0)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.auth = {
            "Origin": self.server.origin,
            "Content-Type": "application/json",
            "X-Token": self.get("/api/state")["token"],
        }

    def request(self, method, path, status, body=None, headers=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            reply = conn.getresponse()
            payload = reply.read()
            self.assertEqual(reply.status, status, (method, path))
            self.assertEqual(reply.getheader("Cache-Control"), "no-store")
            self.assertIsNone(reply.getheader("Access-Control-Allow-Origin"))
            return payload
        finally:
            conn.close()

    def get(self, path):
        return json.loads(self.request("GET", path, 200))

    def action(self, action, number=None, status=200, **extra):
        body = json.dumps(dict(action=action, number=number, **extra))
        reply = self.request("POST", "/api/action", status, body, self.auth)
        self.assertEqual(json.loads(reply), {"ok": status == 200})

    def test_only_local_clients(self):
        for key, value in (("Host", "other.invalid"), ("Origin", "https://other.invalid"),
                           ("Origin", "null"), ("Sec-Fetch-Site", "cross-site")):
            with self.subTest(header=key, value=value):
                self.request("GET", "/api/state", 403, headers={key: value})
                self.request("POST", "/api/action", 403, '{"action":"quit"}',
                             {**self.auth, key: value})
        self.assertFalse(self.server.stop.is_set())

    def test_post_requires_origin_and_token(self):
        for key in ("Origin", "X-Token"):
            headers = self.auth.copy()
            del headers[key]
            self.request("POST", "/api/action", 403, '{"action":"quit"}', headers)
        self.request("POST", "/api/action", 403, '{"action":"quit"}',
                     {**self.auth, "X-Token": "invalid"})
        self.assertFalse(self.server.stop.is_set())

    def test_method_and_path_allowlist(self):
        for path in ("/api/action", "/api/state?x=1", "/api/overlay?preview=0", "/app.py"):
            self.request("GET", path, 404)
        for path in ("/api/state", "/api/overlay", "/api/action?extra=1"):
            self.request("POST", path, 403, '{"action":"quit"}', self.auth)
        for method in ("PUT", "DELETE", "OPTIONS"):
            self.request(method, "/api/action", 501, headers=self.auth)
        self.assertFalse(self.server.stop.is_set())

    def test_action_input(self):
        for payload in ("", "[1]", "{", '{"action":"quit"}' + " " * 512):
            self.request("POST", "/api/action", 400, payload, self.auth)
        self.request("POST", "/api/action", 400, '{"action":"quit"}',
                     {**self.auth, "Content-Type": "text/plain"})
        self.action("test", limit=1, status=400)
        self.assertFalse(self.server.stop.is_set())
        self.assertIsNone(self.get("/api/state")["ticket"])

    def test_default_test_is_private_even_after_skip(self):
        self.action("test", limit=10)
        self.assertEqual(self.get("/api/overlay"), {"ticket": None})
        ticket = self.get("/api/overlay?preview=1")["ticket"]
        self.assertEqual(ticket["limit"], 10)
        self.assertTrue(ticket["demo"])
        self.assertFalse(ticket["public"])
        self.action("skip", ticket["number"])
        self.assertEqual(self.get("/api/overlay?preview=1")["ticket"]["overdue"], 840)
        self.assertEqual(self.get("/api/overlay"), {"ticket": None})
        self.action("cancel", ticket["number"])
        self.assertEqual(self.get("/api/overlay?preview=1"), {"ticket": None})

    def test_public_test_requires_opt_in_and_does_not_affect_stats(self):
        self.action("test", limit=300, public=True)
        ticket = self.get("/api/overlay")["ticket"]
        self.assertTrue(ticket["demo"])
        self.assertTrue(ticket["public"])
        number = ticket["number"]
        self.action("skip", number)
        ticket = self.get("/api/overlay")["ticket"]
        self.assertEqual((ticket["limit"], ticket["elapsed"], ticket["overdue"]), (300, 2820, 840))
        self.action("skip", number, status=409)
        self.action("cancel", number)
        self.assertEqual(self.get("/api/overlay"), {"ticket": None})
        self.assertEqual(self.get("/api/state")["stats"], {"total": 0, "ontime": 0, "late": 0})
        self.action("test", limit=300, public=False)
        self.assertEqual(self.get("/api/overlay"), {"ticket": None})

    def test_overlay_exposes_only_receipt_fields(self):
        self.server.state.ingest("connected", (300, self.server.state.clock()))
        for path in ("/api/overlay", "/api/overlay?preview=1"):
            response = self.get(path)
            self.assertEqual(set(response), {"ticket"})
            ticket = response["ticket"]
            self.assertEqual(set(ticket), {
                "number", "limit", "elapsed", "status", "overdue", "demo", "public"
            })
            self.assertEqual(ticket["status"], "running")
            self.assertFalse(ticket["demo"])
            for key in ("number", "limit", "elapsed", "overdue", "demo", "public"):
                self.assertIsInstance(ticket[key], (int, float))
        for path in ("/overlay", "/receipt.js", "/receipt.css"):
            payload = self.request("GET", path, 200)
            self.assertFalse(self.auth["X-Token"].encode() in payload)
            self.assertNotIn(b"/api/state", payload)

    def test_stale_actions_cannot_change_new_receipt_or_quit(self):
        self.action("test", limit=10)
        first = self.get("/api/state")["ticket"]["number"]
        self.action("cancel", first)
        self.action("test", limit=300)
        for command in ("skip", "done", "cancel", "reset", "quit"):
            self.action(command, first, status=409)
        self.assertFalse(self.server.stop.is_set())
        ticket = self.get("/api/state")["ticket"]
        self.assertNotEqual(ticket["number"], first)
        self.assertEqual(ticket["status"], "running")
        self.assertEqual(ticket["overdue"], 0)

    def test_quit(self):
        self.action("quit")
        self.assertTrue(self.server.stop.wait(timeout=1))


if __name__ == "__main__":
    unittest.main()
