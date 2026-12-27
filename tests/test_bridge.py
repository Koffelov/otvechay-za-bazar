"""Exercise the actual Windows mapping and loopback PID lookup, using no speech devices."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import threading
import time
import unittest
from unittest.mock import patch

from bazar_link import Sender
from register import Register
from source import Source, read_event, listener


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        if self.path == "/" and self.server.compatible:
            self.wfile.write('Читаю чат <div id="heard"></div><script src="/ui.js"></script>'.encode())


@unittest.skipUnless(os.name == "nt", "Windows IPC")
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.web = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        self.web.compatible = True
        threading.Thread(target=self.web.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.s = Source(self.web.server_port)
        self.r = Register()
        self.sender = Sender()
        self.addCleanup(self.sender.map.close)

    def test_privacy_and_dedup(self):
        self.assertEqual(listener(self.web.server_port), os.getpid())
        self.assertEqual(self.s.poll(), ("waiting", None))
        self.sender.send("on", None)
        self.sender.send("partial", "За пять минут сделаю")
        self.assertEqual(self.s.poll(), ("connected", None))
        phrase = "Щас за пять минут сделаю"
        self.sender.send("final", phrase)
        self.assertNotIn(phrase.encode(), self.sender.map[:])
        self.r.ingest(*self.s.poll())
        self.assertEqual(self.r.snapshot()["ticket"]["limit"], 300)
        self.r.act(dict(action="cancel", number=1))
        self.assertEqual(self.s.poll(), ("connected", None))
        self.sender.send("final", phrase)
        self.assertEqual(self.s.poll(), ("connected", None))
        self.sender.send("off", None)
        self.sender.send("final", phrase)
        self.assertEqual(self.s.poll(), ("waiting", None))
        self.sender.send("on", None)
        self.sender.send("final", phrase)
        self.assertEqual(self.s.poll()[1][0], 300)
        self.sender.map.close()
        self.assertEqual(self.s.poll(), ("unsupported", None))

    def test_stale_and_reconnect(self):
        self.sender.send("on", None)
        self.sender.send("final", "Ща за минуту починю")
        time.sleep(.01)
        new_source = Source(self.web.server_port)
        self.assertEqual(new_source.poll(), ("connected", None))
        with patch("source.listener", return_value=None):
            self.assertEqual(new_source.poll(), ("offline", None))
        self.assertEqual(new_source.poll(), ("connected", None))
        self.sender.send("final", "Через две минуты вернусь")
        self.assertEqual(new_source.poll()[1][0], 120)
        self.assertEqual(read_event(os.getpid())[4], 120)

    def test_unrelated_server_and_invalid_data(self):
        self.web.compatible = False
        self.assertEqual(self.s.poll(), ("offline", None))
        self.sender.map[0] = 0
        self.assertIsNone(read_event(os.getpid()))


if __name__ == "__main__":
    unittest.main()
