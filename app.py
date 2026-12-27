"""Windows launcher and loopback-only panel for Отвечай за базар."""

import ctypes
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
from urllib.parse import urlsplit

from connector import install
from register import Register
from source import HOST, Source

PORT = 17864
VERSION = "v0.1.0-beta.1"
BASE = f"http://{HOST}:{PORT}"
TITLE = "Отвечай за базар · Бета"
ROOT = Path(__file__).parent / "web"
ASSETS = {
    "/": "index.html", "/help": "help.html", "/overlay": "overlay.html",
    "/panel.js": "panel.js", "/panel.css": "panel.css",
    "/receipt.js": "receipt.js", "/receipt.css": "receipt.css",
    "/icon.ico": "icon.ico",
}
TYPES = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
         "js": "text/javascript; charset=utf-8", "ico": "image/x-icon"}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port=PORT):
        self.state = Register()
        self.token = secrets.token_urlsafe(32)
        self.stop = threading.Event()
        super().__init__((HOST, port), Handler)
        self.address = f"{HOST}:{self.server_port}"
        self.origin = "http://" + self.address

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        pass


class Handler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = "Bazar"
    sys_version = ""

    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        self.reply({}, code)

    def reply(self, body, code=200, kind="application/json; charset=utf-8"):
        payload = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "microphone=(), camera=(), geolocation=()")
        ancestors = "'self'" if self.path.startswith("/overlay") else "'none'"
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors " + ancestors)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def local(self):
        return (self.headers.get("Host") == self.server.address and
                self.headers.get("Origin", self.server.origin) == self.server.origin and
                self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none"))

    def do_GET(self):
        if not self.local():
            return self.reply({}, 403)
        target = urlsplit(self.path)
        if target.path in ASSETS:
            filename = ASSETS[target.path]
            return self.reply((ROOT / filename).read_bytes(), kind=TYPES[filename.rsplit(".", 1)[1]])
        if self.path == "/api/ping":
            return self.reply({"app": "otvechay-za-bazar", "version": VERSION})
        if self.path == "/api/state":
            return self.reply(dict(self.server.state.snapshot(), token=self.server.token))
        if self.path in ("/api/overlay", "/api/overlay?preview=1"):
            ticket = self.server.state.snapshot()["ticket"]
            if ticket and not ticket["public"] and not target.query:
                ticket = None
            return self.reply({"ticket": ticket})
        self.reply({}, 404)

    def do_POST(self):
        if (not self.local() or self.path != "/api/action" or
                self.headers.get("Origin") != self.server.origin or
                not secrets.compare_digest(self.headers.get("X-Token", "").encode(), self.server.token.encode())):
            return self.reply({}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 512 or self.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.reply({}, 400)
        code = self.server.state.act(data)
        self.reply({"ok": code == 200}, code)
        if code == 200 and data.get("action") == "quit":
            self.server.stop.set()


def message(body, style=0x40):
    if os.name == "nt":
        return ctypes.windll.user32.MessageBoxW(None, body, TITLE, style)
    print(body)


def connect_dialog(path):
    if message("Подключить локальный мост к «Читаю чат»?\n\n"
               "Только для совместимой версии с исходниками. Будет добавлен модуль "
               "и сохранена копия изменяемого файла. Перезапуск вручную. "
               "Мост передаёт только срок и служебные числа.", 0x124) != 6:
        return
    try:
        changed = install(path)
    except (OSError, ValueError, SyntaxError):
        message("Мост не подключён. Нужна поддерживаемая локальная версия с исходниками "
                "и доступ для записи. Инструкция есть в справке.", 0x30)
        return
    message(("Мост установлен." if changed else "Мост уже установлен.") +
            "\nПри следующем запуске «Читаю чат» включите распознавание.")


def open_panel():
    try:
        os.startfile(BASE + "/")
    except (AttributeError, OSError):
        message("Откройте панель в браузере\n" + BASE)


def running():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=1)
    try:
        conn.request("GET", "/api/ping")
        return json.loads(conn.getresponse().read(512)).get("app") == "otvechay-za-bazar"
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def main():
    silent = sys.argv[1:] == ["--no-browser"]
    if len(sys.argv) == 2 and not silent and sys.argv[1].lower().endswith(".exe"):
        return connect_dialog(sys.argv[1])
    try:
        server = Server()
    except OSError:
        if not silent:
            if running():
                open_panel()
            else:
                message("Порт 17864 занят. Закройте приложение, которое использует этот порт.", 0x30)
        return
    with server:
        server.timeout = 0.25
        threading.Thread(target=Source().watch, args=(server.state, server.stop), daemon=True).start()
        if not silent:
            open_panel()
        try:
            while not server.stop.is_set():
                server.handle_request()
        except KeyboardInterrupt:
            server.stop.set()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if "--no-browser" not in sys.argv:
            message("Не удалось запустить приложение. Распакуйте сборку и попробуйте ещё раз.", 0x30)
