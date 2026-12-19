import unittest

import helpers  # noqa: F401  (puts src/ on the path)

import config
from wellness.session import SessionTracker


class SessionTests(unittest.TestCase):
    def test_elapsed_and_uninterrupted_grow_from_the_start(self):
        s = SessionTracker()
        s.start(100.0)
        for t in range(101, 400, 5):
            s.update(float(t), True)
        self.assertAlmostEqual(s.elapsed_s(400.0), 300.0)
        self.assertAlmostEqual(s.uninterrupted_s(400.0), 300.0)

    def test_no_session_means_zero(self):
        s = SessionTracker()
        self.assertFalse(s.active)
        self.assertEqual(s.elapsed_s(500.0), 0.0)
        self.assertEqual(s.uninterrupted_s(500.0), 0.0)
        s.update(500.0, False)  # Must not raise or change anything.
        self.assertFalse(s.on_break)

    def test_stop_clears_the_session(self):
        s = SessionTracker()
        s.start(0.0)
        s.update(10.0, True)
        s.stop()
        self.assertFalse(s.active)
        self.assertEqual(s.elapsed_s(50.0), 0.0)
        self.assertEqual(s.uninterrupted_s(50.0), 0.0)

    def test_restart_begins_a_fresh_session(self):
        s = SessionTracker()
        s.start(0.0)
        s.update(600.0, True)
        s.stop()
        s.start(1000.0)
        self.assertAlmostEqual(s.elapsed_s(1030.0), 30.0)
        self.assertAlmostEqual(s.uninterrupted_s(1030.0), 30.0)

    def test_restart_without_stop_also_resets(self):
        s = SessionTracker()
        s.start(0.0)
        s.update(100.0, False)
        s.start(500.0)
        self.assertFalse(s.on_break)
        self.assertAlmostEqual(s.uninterrupted_s(520.0), 20.0)

    def test_short_absence_is_not_a_break(self):
        s = SessionTracker()
        s.start(0.0)
        s.update(100.0, True)
        absence = config.SESSION_BREAK_ABSENCE_S - 10
        for t in range(101, 101 + int(absence)):
            s.update(float(t), False)
        s.update(101.0 + absence, True)
        self.assertFalse(s.on_break)
        self.assertAlmostEqual(s.uninterrupted_s(101.0 + absence), 101.0 + absence)

    def test_long_absence_is_a_break_and_restarts_the_uninterrupted_timer(self):
        s = SessionTracker()
        s.start(0.0)
        s.update(600.0, True)
        t = 600.0
        while t < 600.0 + config.SESSION_BREAK_ABSENCE_S + 5:
            t += 1.0
            s.update(t, False)
        self.assertTrue(s.on_break)
        self.assertEqual(s.uninterrupted_s(t), 0.0)
        self.assertAlmostEqual(s.elapsed_s(t), t)  # The overall session keeps running.

        s.update(t + 1.0, True)  # The user returns.
        self.assertFalse(s.on_break)
        self.assertAlmostEqual(s.uninterrupted_s(t + 31.0), 30.0)
        self.assertAlmostEqual(s.elapsed_s(t + 31.0), t + 31.0)


if __name__ == "__main__":
    unittest.main()
