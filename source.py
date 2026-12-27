"""Read the current local Chat Reader instance without querying private panel state."""

import ctypes
from ctypes import wintypes
import http.client
import mmap
import socket
import struct
import time

from bazar_link import MAGIC, RECORD, SIZE, channel

HOST = "127.0.0.1"
CHAT_PORT = 17863


def listener(port):
    """PID of the IPv4 loopback listener. No process enumeration or debug access."""
    size = wintypes.DWORD()
    query = ctypes.windll.iphlpapi.GetExtendedTcpTable
    # TCP_TABLE_OWNER_PID_LISTENER, AF_INET
    if query(None, ctypes.byref(size), False, socket.AF_INET, 3, 0) != 122:
        return None
    buf = ctypes.create_string_buffer(size.value)
    if query(buf, ctypes.byref(size), False, socket.AF_INET, 3, 0):
        return None
    for i in range(struct.unpack_from("<I", buf)[0]):
        _, address, p, _, _, pid = struct.unpack_from("<6I", buf, 4 + 24 * i)
        if address == 0x0100007f and socket.ntohs(p & 65535) == port:
            return pid
    return None


def is_reader(port):
    connection = http.client.HTTPConnection(HOST, port, timeout=0.6)
    try:
        connection.request("GET", "/")
        reply = connection.getresponse()
        if reply.status != 200:
            return False
        page = reply.read(65536).decode("utf-8", "replace")
        return "Читаю чат" in page and 'id="heard"' in page and "/ui.js" in page
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def read_event(pid):
    # Open only an existing mapping. Never keep it alive after the sender exits.
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    open_mapping = api.OpenFileMappingW
    open_mapping.restype = wintypes.HANDLE
    open_mapping.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    handle = open_mapping(4, False, channel(pid))  # FILE_MAP_READ
    if not handle:
        return None
    try:
        with mmap.mmap(-1, SIZE, tagname=channel(pid), access=mmap.ACCESS_READ) as area:
            raw = area[:]
    finally:
        api.CloseHandle(wintypes.HANDLE(handle))
    if raw[:RECORD.size] != raw[RECORD.size:]:
        return None
    magic, instance, enabled, number, stamp, seconds = RECORD.unpack_from(raw)
    if magic != MAGIC or (seconds and not 5 <= seconds <= 86400):
        return None
    return instance, enabled, number, stamp, seconds


class Source:
    def __init__(self, port=CHAT_PORT):
        self.port = port
        self.pid = None
        self.verified = False
        self.verify_at = 0.0
        self.event = None
        self.started = time.perf_counter()

    def poll(self):
        now = time.perf_counter()
        pid = listener(self.port)
        if pid != self.pid:
            self.pid, self.verified, self.verify_at = pid, False, 0.0
        if not pid:
            return "offline", None
        if now >= self.verify_at:
            self.verified = is_reader(self.port)
            self.verify_at = now + (30 if self.verified else 2)
        if not self.verified:
            return "offline", None
        record = read_event(pid)
        if record is None:
            return "unsupported", None
        instance, enabled, sequence, stamp, seconds = record
        key = pid, instance, sequence
        fresh = self.event != key and self.started <= stamp and 0 <= time.perf_counter() - stamp <= 4
        self.event = key
        if not enabled:
            return "waiting", None
        return "connected", (seconds, stamp) if fresh and seconds else None

    def watch(self, state, stop):
        while not stop.is_set():
            try:
                status, event = self.poll()
            except (OSError, ValueError, struct.error):
                status, event = "offline", None
                self.verified, self.verify_at = False, 0
            state.ingest(status, event)
            stop.wait(0.20 if status == "connected" else 0.65)
