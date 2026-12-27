"""A single live promise, no transcript or history. All times are monotonic."""
from dataclasses import dataclass
import threading
import time

from bazar_link.promises import parse_promise

SAMPLES = {10: "Через десять секунд вернусь", 300: "Щас за пять минут сделаю"}


@dataclass
class Ticket:
    number: int
    limit: int
    start: float
    demo: bool
    public: bool
    done: float | None = None
    skipped: float | None = None

    def render(self, now):
        elapsed = 2820.0 if self.skipped is not None else max(0.0, (now if self.done is None else self.done) - self.start)
        status = "running" if self.done is None else "late" if elapsed > self.limit else "done"
        return dict(number=self.number, limit=self.limit, elapsed=elapsed,
                    status=status, overdue=max(0, int((elapsed - self.limit) * 100 / self.limit)),
                    demo=self.demo, public=self.public)


class Register:
    def __init__(self, clock=time.perf_counter):
        self.lock = threading.Lock()
        self.clock = clock
        self.source = "offline"
        self.paused = False
        self.serial = 0
        self.clear()

    def clear(self):
        self.ontime = self.late = 0
        self.ticket = None
        self.accept_after = self.clock()

    def expire(self, now):
        t = self.ticket
        if not t:
            return
        if t.done is not None:
            if now - t.done >= 6:
                self.ticket = None
        elif t.demo:
            deadline = t.skipped if t.skipped is not None else t.start + t.limit
            if now - deadline >= 30:
                self.ticket = None

    def issue(self, seconds, stamp, demo=False, public=True):
        self.serial += 1
        self.ticket = Ticket(self.serial, seconds, stamp, demo, public)

    def ingest(self, status, event):
        with self.lock:
            self.source = status
            self.expire(self.clock())
            if not event or self.paused or status != "connected":
                return
            seconds, stamp = event
            if stamp < self.accept_after or (self.ticket and not self.ticket.demo and self.ticket.done is None):
                return
            # A local rehearsal never masks a real promise.
            self.issue(seconds, stamp)

    def snapshot(self):
        with self.lock:
            now = self.clock()
            self.expire(now)
            view = self.ticket.render(now) if self.ticket else None
            active = bool(view and not view["demo"] and view["status"] == "running")
            overdue = bool(active and view["elapsed"] > view["limit"])
            counts = dict(total=self.ontime + self.late + int(active),
                          ontime=self.ontime, late=self.late + int(overdue))
            return dict(source=self.source, paused=self.paused, ticket=view, stats=counts)

    def act(self, data):
        with self.lock:
            now = self.clock()
            self.expire(now)
            t = self.ticket
            cmd = data.get("action")
            if cmd in ("pause", "resume"):
                self.paused = cmd == "pause"
                self.accept_after = now
                return 200
            if data.get("number") != (t.number if t else None) or (t and type(data.get("number")) is not int):
                return 409
            if cmd == "reset":
                self.clear()
            elif cmd == "quit":
                return 200
            elif cmd == "test":
                if t is not None:
                    return 409
                limit = data.get("limit", 10)
                if type(limit) is not int or limit not in SAMPLES:
                    return 400
                seconds = parse_promise(SAMPLES[limit])
                if seconds != limit:
                    return 400
                self.issue(seconds, now, True, data.get("public") is True)
            elif cmd in ("done", "cancel", "skip"):
                if not t or t.done is not None:
                    return 409
                if cmd == "skip":
                    if not t.demo or t.skipped is not None:
                        return 409
                    t.skipped, t.limit = now, 300
                elif cmd == "cancel":
                    self.ticket = None
                    self.accept_after = now
                else:
                    t.done = now
                    if not t.demo:
                        if now - t.start > t.limit:
                            self.late += 1
                        else:
                            self.ontime += 1
                        self.accept_after = now
            else:
                return 400
            return 200
