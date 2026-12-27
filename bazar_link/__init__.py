"""Optional source-side extension. Only a fixed-size numeric record leaves this process."""

import hashlib
import mmap
import os
import struct
import time

from .promises import parse_promise

# Magic, random instance id, mic enabled, event number, monotonic timestamp, seconds.
RECORD = struct.Struct("<8sQ?7xQdI")
MAGIC = b"BAZAR01\0"
SIZE = 2 * RECORD.size


def channel(pid):
    return "Local\\OtvechayZaBazar.v1." + str(pid)


class Sender:
    def __init__(self):
        self.map = mmap.mmap(-1, SIZE, tagname=channel(os.getpid()))
        self.instance = int.from_bytes(os.urandom(8), "little")
        self.sequence = 0
        self.last = None
        self.last_at = 0.0
        self.enabled = False
        self.publish(False)

    def publish(self, enabled, seconds=0):
        self.sequence += 1
        data = RECORD.pack(MAGIC, self.instance, enabled, self.sequence, time.perf_counter(), seconds)
        # Discard torn reads without waiting on the audio thread.
        self.map[:] = data + data

    def send(self, kind, value):
        if kind == "final":
            if not self.enabled:
                return
            seconds = parse_promise(value)
            if seconds:
                key = hashlib.blake2s(" ".join(value.lower().split()).encode(), digest_size=16).digest()
                now = time.perf_counter()
                if self.last == key and now - self.last_at < 12:
                    return
                self.last, self.last_at = key, now
                self.publish(True, seconds)
        elif kind in ("on", "off"):
            self.enabled = kind == "on"
            self.last = None
            self.publish(self.enabled)


_sender = None


def emit(kind, value=None):
    """The host must keep working even if this optional extension fails."""
    global _sender
    try:
        if _sender is None:
            _sender = Sender()
        _sender.send(kind, value)
    except Exception:
        pass
