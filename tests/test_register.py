import unittest

from register import Register


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.r = Register(self.clock)

    def promise(self, seconds=300):
        self.r.ingest("connected", (seconds, self.clock.now))

    def action(self, name, **data):
        t = self.r.ticket
        return self.r.act(dict(action=name, number=t.number if t else None, **data))

    def check_counts(self, total=0, ontime=0, late=0):
        self.assertEqual(self.r.snapshot()["stats"], dict(total=total, ontime=ontime, late=late))

    def test_deadline_inclusive(self):
        self.promise()
        self.check_counts(1)
        self.clock.now += 300
        self.assertEqual(self.action("done"), 200)
        self.assertEqual(self.action("done"), 409)
        self.check_counts(1, 1)
        self.clock.now += 5.9
        self.assertEqual(self.r.snapshot()["ticket"]["elapsed"], 300)
        self.clock.now += 0.1
        self.assertIsNone(self.r.snapshot()["ticket"])
        self.check_counts(1, 1)

    def test_overdue_percent_not_elapsed_percent(self):
        self.promise()
        self.clock.now += 300.1
        self.check_counts(1, 0, 1)
        self.assertEqual(self.r.snapshot()["ticket"]["overdue"], 0)
        self.clock.now = 100 + 47 * 60
        self.assertEqual(self.r.snapshot()["ticket"]["overdue"], 840)
        self.assertEqual(self.action("skip"), 409)
        self.action("done")
        self.assertEqual(self.r.snapshot()["ticket"]["status"], "late")
        self.check_counts(1, 0, 1)
        self.clock.now += 7
        self.check_counts(1, 0, 1)
        self.action("reset")
        self.check_counts()

    def test_cancel_overdue_and_pause(self):
        self.promise(10)
        self.action("pause")
        self.clock.now += 12
        self.check_counts(1, 0, 1)
        self.action("cancel")
        self.promise()
        self.check_counts()
        self.clock.now += 1
        self.action("resume")
        self.r.ingest("connected", (300, self.clock.now - .1))
        self.check_counts()
        self.promise()
        self.check_counts(1)

    def test_real_priority(self):
        self.action("test", limit=10)
        self.promise()
        self.promise(120)
        self.assertEqual(self.r.snapshot()["ticket"]["limit"], 300)
        self.assertTrue(self.r.ticket.public)
        self.assertFalse(self.r.ticket.demo)
        self.r.ingest("offline", None)
        self.clock.now += 50
        self.assertEqual(self.r.snapshot()["ticket"]["elapsed"], 50)
        self.check_counts(1)

    def test_test_never_counted(self):
        self.assertEqual(self.action("test", limit=1), 400)
        self.assertEqual(self.action("test", limit=10), 200)
        self.clock.now += 11
        self.check_counts()
        self.action("skip")
        self.assertEqual(self.r.snapshot()["ticket"]["overdue"], 840)
        self.clock.now += 29
        self.check_counts()
        self.clock.now += 1
        self.assertIsNone(self.r.snapshot()["ticket"])
        self.action("test", limit=300, public=True)
        self.action("done")
        self.check_counts()

    def test_reset_cannot_reuse_stale_ticket_id(self):
        self.promise()
        old = self.r.ticket.number
        self.action("reset")
        self.promise()
        self.assertEqual(self.r.act({"action": "cancel", "number": old}), 409)
        self.check_counts(1)


if __name__ == "__main__":
    unittest.main()
