"""הרצה: python -m unittest test_tracker  (מתוך pc_server)"""
import unittest
from server import DrowsinessTracker


def feed(t, start, seconds, eyes, mouth="closed"):
    """10 תמונות בשנייה; מחזיר את זמן הסיום."""
    for i in range(round(seconds * 10)):
        t.update(eyes, mouth, start + i / 10)
    return start + seconds


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.t = DrowsinessTracker()

    def drowsy(self, now):
        return self.t.status(now)["drowsy"]

    def test_alarm_after_three_seconds_and_stops_on_open(self):
        n = feed(self.t, 100, 2.9, "closed")
        self.assertFalse(self.drowsy(n))
        n = feed(self.t, n, 0.3, "closed")
        self.assertTrue(self.drowsy(n))
        n = feed(self.t, n, 0.6, "open")
        self.assertFalse(self.drowsy(n))
        self.assertAlmostEqual(self.t.status(n)["last_closure_seconds"], 3.1)

    def test_blinks_do_not_alarm(self):
        n = 100
        for _ in range(20):
            n = feed(self.t, n, 0.3, "closed")
            n = feed(self.t, n, 1, "open")
            self.assertFalse(self.drowsy(n))

    def test_wide_mouth_does_not_alarm(self):
        n = feed(self.t, 100, 6, "closed", "wide")
        self.assertFalse(self.drowsy(n))
        self.assertGreater(self.t.status(n)["closed_seconds"], 5)
        n = feed(self.t, n, 3.2, "closed")
        self.assertTrue(self.drowsy(n))

    def test_single_wrong_frame_is_ignored(self):
        n = feed(self.t, 100, 2, "closed")
        n = feed(self.t, n, 0.1, "open")
        n = feed(self.t, n, 1.2, "closed")
        self.assertTrue(self.drowsy(n))

    def test_head_drop_keeps_alarm_then_expires(self):
        n = feed(self.t, 100, 3.2, "closed")
        n = feed(self.t, n, 3, "unknown", "unknown")
        self.assertTrue(self.drowsy(n))
        n = feed(self.t, n, 3, "unknown", "unknown")
        self.assertFalse(self.drowsy(n))

    def test_camera_disconnect(self):
        n = feed(self.t, 100, 3.5, "closed")
        self.assertFalse(self.drowsy(n + 5))
        self.t.update("closed", "closed", n + 5)
        self.assertFalse(self.drowsy(n + 5))


if __name__ == "__main__":
    unittest.main()
