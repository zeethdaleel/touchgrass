import unittest

import helpers  # noqa: F401  (puts src/ on the path)

from services.break_manager import BreakEventKind as K
from services.break_manager import BreakManager, BreakState as S


def kinds(events):
    return [e.kind for e in events]


class Clock:
    """Real (monotonic) time for a manager, advanced in steps like the UI timer does."""

    def __init__(self, manager, start=1000.0):
        self.m, self.t = manager, start

    def run(self, seconds, step=1.0):
        """Advance ``seconds`` of real time, collecting every event."""
        events = []
        remaining = seconds
        while remaining > 1e-9:
            dt = min(step, remaining)
            self.t += dt
            remaining -= dt
            events += self.m.update(self.t)
        return events


def make(interval=600.0, duration=300.0, snooze=120.0, enabled=True, scale=1.0):
    m = BreakManager(interval, duration, snooze, enabled, scale)
    c = Clock(m)
    assert m.start_session(c.t)
    return m, c


class ReminderTests(unittest.TestCase):
    def test_reminder_is_due_after_the_work_interval(self):
        m, c = make(interval=600)
        self.assertEqual(kinds(c.run(599)), [])
        self.assertEqual(m.state, S.WORKING)
        events = c.run(2)
        self.assertEqual(kinds(events), [K.REMINDER_DUE])
        self.assertEqual(m.state, S.REMINDER)
        self.assertGreaterEqual(events[0].work_s, 600)

    def test_a_waiting_reminder_is_not_repeated(self):
        m, c = make(interval=60)
        self.assertEqual(kinds(c.run(61)), [K.REMINDER_DUE])
        self.assertEqual(kinds(c.run(600)), [])        # Ignored for ten minutes: still just one reminder.
        self.assertEqual(m.state, S.REMINDER)

    def test_no_reminder_when_disabled_and_it_can_be_enabled_later(self):
        m, c = make(interval=60, enabled=False)
        self.assertEqual(kinds(c.run(300)), [])
        self.assertIsNone(m.time_to_reminder_s())
        m.configure(enabled=True)
        self.assertEqual(kinds(c.run(1)), [K.REMINDER_DUE])    # The work time already passed the interval.

    def test_disabling_cancels_a_waiting_reminder(self):
        m, c = make(interval=60)
        c.run(61)
        self.assertEqual(kinds(m.configure(enabled=False)), [K.REMINDER_CANCELLED])
        self.assertEqual(m.state, S.WORKING)
        self.assertEqual(kinds(c.run(60)), [])

    def test_interval_is_configurable_while_running(self):
        m, c = make(interval=600)
        c.run(100)
        m.configure(interval_s=150)
        self.assertEqual(kinds(c.run(49)), [])
        self.assertEqual(kinds(c.run(2)), [K.REMINDER_DUE])

    def test_time_to_reminder_counts_down(self):
        m, c = make(interval=600)
        c.run(100)
        self.assertAlmostEqual(m.time_to_reminder_s(), 500, delta=1)

    def test_a_long_stall_gives_exactly_one_reminder(self):
        m, c = make(interval=60)
        c.t += 5000
        self.assertEqual(kinds(m.update(c.t)), [K.REMINDER_DUE])
        c.t += 5000
        self.assertEqual(kinds(m.update(c.t)), [])

    def test_time_going_backwards_changes_nothing(self):
        m, c = make(interval=60)
        c.run(30)
        work = m.work_s
        self.assertEqual(m.update(c.t - 20), [])
        self.assertAlmostEqual(m.work_s, work)


class SnoozeTests(unittest.TestCase):
    def test_snooze_hides_the_reminder_and_waits(self):
        m, c = make(interval=60, snooze=120)
        c.run(61)
        events = m.snooze(c.t)
        self.assertEqual(kinds(events), [K.SNOOZED])
        self.assertEqual(m.state, S.WORKING)
        self.assertAlmostEqual(m.snooze_remaining_s, 120, delta=0.5)
        self.assertEqual(kinds(c.run(110)), [])         # Still snoozed.
        self.assertEqual(kinds(c.run(15)), [K.REMINDER_DUE])

    def test_snooze_applies_after_every_reminder(self):
        m, c = make(interval=60, snooze=30)
        c.run(61)
        m.snooze(c.t)
        self.assertEqual(kinds(c.run(31)), [K.REMINDER_DUE])
        m.snooze(c.t)
        self.assertEqual(kinds(c.run(29)), [])
        self.assertEqual(kinds(c.run(2)), [K.REMINDER_DUE])

    def test_snooze_without_a_reminder_does_nothing(self):
        m, c = make(interval=600)
        c.run(10)
        self.assertEqual(m.snooze(c.t), [])
        self.assertEqual(m.snooze_remaining_s, 0.0)

    def test_snoozing_twice_does_not_extend_or_duplicate(self):
        m, c = make(interval=60, snooze=120)
        c.run(61)
        self.assertEqual(kinds(m.snooze(c.t)), [K.SNOOZED])
        c.run(50)
        before = m.snooze_remaining_s
        self.assertEqual(m.snooze(c.t), [])
        self.assertAlmostEqual(m.snooze_remaining_s, before, delta=0.5)

    def test_snooze_length_is_configurable(self):
        m, c = make(interval=60, snooze=300)
        c.run(61)
        m.configure(snooze_s=45)
        m.snooze(c.t)
        self.assertAlmostEqual(m.snooze_remaining_s, 45, delta=0.5)


class BreakTests(unittest.TestCase):
    def test_a_break_starts_only_when_the_user_chooses_it(self):
        m, c = make(interval=60)
        c.run(500)                                          # The reminder is waiting; nothing starts.
        self.assertEqual(m.state, S.REMINDER)
        self.assertEqual(m.break_remaining_s, 0.0)
        events = m.start_break(c.t)
        self.assertEqual(kinds(events), [K.BREAK_STARTED])
        self.assertEqual(m.state, S.BREAK)
        self.assertEqual(m.break_remaining_s, 300)

    def test_countdown_and_completion(self):
        m, c = make(interval=60, duration=300)
        c.run(61)
        m.start_break(c.t)
        c.run(100)
        self.assertAlmostEqual(m.break_remaining_s, 200, delta=1)
        self.assertEqual(kinds(c.run(190)), [])
        events = c.run(15)
        self.assertEqual(kinds(events), [K.BREAK_COMPLETED])
        self.assertEqual(events[0].credit, 1.0)
        self.assertAlmostEqual(events[0].planned_s, 300)
        self.assertEqual(m.state, S.WORKING)
        self.assertLess(m.work_s, 10)                      # A full break clears the work timer (5 s of new work passed).

    def test_break_duration_is_configurable(self):
        for duration in (20.0, 90.0, 1800.0):
            with self.subTest(duration=duration):
                m, c = make(interval=60, duration=duration)
                c.run(61)
                m.start_break(c.t)
                self.assertEqual(kinds(c.run(duration - 2)), [])
                self.assertEqual(kinds(c.run(3)), [K.BREAK_COMPLETED])

    def test_changing_the_duration_does_not_change_a_running_break(self):
        m, c = make(interval=60, duration=100)
        c.run(61)
        m.start_break(c.t)
        m.configure(duration_s=1000)
        self.assertEqual(kinds(c.run(101)), [K.BREAK_COMPLETED])

    def test_no_reminder_during_a_break(self):
        m, c = make(interval=60, duration=300)
        c.run(61)
        m.start_break(c.t)
        events = c.run(299)
        self.assertNotIn(K.REMINDER_DUE, kinds(events))
        self.assertEqual(m.state, S.BREAK)

    def test_no_reminder_right_after_a_completed_break(self):
        m, c = make(interval=600, duration=60)
        c.run(601)
        m.start_break(c.t)
        c.run(61)
        self.assertEqual(kinds(c.run(500)), [])
        self.assertEqual(kinds(c.run(101)), [K.REMINDER_DUE])  # A full interval later.

    def test_end_early_gives_partial_credit_and_a_snooze(self):
        m, c = make(interval=600, duration=300, snooze=120)
        c.run(601)
        m.start_break(c.t)
        c.run(75)
        events = m.end_break_early(c.t)
        self.assertEqual(kinds(events), [K.BREAK_ENDED_EARLY])
        self.assertAlmostEqual(events[0].credit, 0.25, delta=0.01)
        self.assertAlmostEqual(events[0].elapsed_s, 75, delta=1)
        self.assertEqual(m.state, S.WORKING)
        self.assertAlmostEqual(m.work_s, 601 * 0.75, delta=2)  # Only the credited share is removed.
        self.assertAlmostEqual(m.snooze_remaining_s, 120, delta=0.5)
        # The reminder cannot come back until the snooze has passed and the work timer is due again
        # (150 s more work, because 25% of the break counted).
        self.assertEqual(kinds(c.run(140)), [])
        self.assertEqual(kinds(c.run(15)), [K.REMINDER_DUE])

    def test_ending_immediately_earns_no_credit(self):
        m, c = make(interval=60)
        c.run(61)
        m.start_break(c.t)
        events = m.end_break_early(c.t)
        self.assertEqual(events[0].credit, 0.0)
        self.assertAlmostEqual(m.work_s, 61, delta=1)

    def test_snooze_blocks_a_repeat_reminder_after_a_break_that_earned_no_credit(self):
        m, c = make(interval=60, duration=300, snooze=120)
        c.run(61)
        m.start_break(c.t)
        m.end_break_early(c.t)                             # Changed their mind at once.
        self.assertEqual(kinds(c.run(110)), [])            # Work is still past the interval, but snoozed.
        self.assertEqual(kinds(c.run(15)), [K.REMINDER_DUE])

    def test_a_manual_break_works_before_a_reminder(self):
        m, c = make(interval=600)
        c.run(200)
        self.assertTrue(m.can_start_break)
        self.assertEqual(kinds(m.start_break(c.t)), [K.BREAK_STARTED])
        c.run(300)
        self.assertEqual(m.state, S.WORKING)
        self.assertEqual(m.work_s, 0.0)

    def test_work_time_is_frozen_during_a_break(self):
        m, c = make(interval=600, duration=300)
        c.run(400)
        m.start_break(c.t)
        c.run(120)
        self.assertAlmostEqual(m.work_s, 400, delta=1)

    def test_duplicate_actions_are_ignored(self):
        m, c = make(interval=60, duration=300)
        c.run(61)
        self.assertEqual(kinds(m.start_break(c.t)), [K.BREAK_STARTED])
        c.run(100)
        remaining = m.break_remaining_s
        self.assertEqual(m.start_break(c.t), [])           # A second Start Break does not restart the timer.
        self.assertAlmostEqual(m.break_remaining_s, remaining, delta=0.5)
        self.assertEqual(kinds(m.end_break_early(c.t)), [K.BREAK_ENDED_EARLY])
        self.assertEqual(m.end_break_early(c.t), [])
        self.assertEqual(m.snooze(c.t), [])

    def test_cannot_start_a_break_without_a_session(self):
        m = BreakManager(600, 300, 120)
        self.assertEqual(m.start_break(1000.0), [])
        self.assertEqual(m.state, S.IDLE)


class SessionTests(unittest.TestCase):
    def test_stopping_cancels_a_waiting_reminder(self):
        m, c = make(interval=60)
        c.run(61)
        events = m.stop_session(c.t)
        self.assertEqual(kinds(events), [K.REMINDER_CANCELLED])
        self.assertEqual(m.state, S.IDLE)
        self.assertEqual(kinds(c.run(1000)), [])           # Nothing fires without a session.

    def test_stopping_while_working_leaves_no_timers(self):
        m, c = make(interval=60)
        c.run(30)
        self.assertEqual(m.stop_session(c.t), [])
        self.assertEqual(m.state, S.IDLE)
        self.assertEqual(m.work_s, 0.0)

    def test_restart_starts_a_fresh_work_timer(self):
        m, c = make(interval=60)
        c.run(50)
        m.stop_session(c.t)
        c.run(500)
        self.assertTrue(m.start_session(c.t))
        self.assertEqual(m.work_s, 0.0)
        self.assertEqual(kinds(c.run(50)), [])
        self.assertEqual(kinds(c.run(11)), [K.REMINDER_DUE])

    def test_restart_after_a_reminder_does_not_show_it_again_at_once(self):
        m, c = make(interval=60)
        c.run(61)
        m.stop_session(c.t)
        m.start_session(c.t)
        self.assertEqual(kinds(c.run(5)), [])
        self.assertEqual(m.state, S.WORKING)

    def test_a_running_break_continues_after_the_session_stops(self):
        m, c = make(interval=60, duration=300)
        c.run(61)
        m.start_break(c.t)
        c.run(100)
        self.assertEqual(m.stop_session(c.t), [])
        self.assertEqual(m.state, S.BREAK)
        self.assertFalse(m.session_active)
        events = c.run(205)
        self.assertEqual(kinds(events), [K.BREAK_COMPLETED])
        self.assertEqual(m.state, S.IDLE)                  # No session to go back to.

    def test_monitoring_cannot_restart_during_a_break(self):
        m, c = make(interval=60, duration=300)
        c.run(61)
        m.start_break(c.t)
        m.stop_session(c.t)
        self.assertFalse(m.start_session(c.t))
        self.assertEqual(m.state, S.BREAK)
        c.run(301)
        self.assertTrue(m.start_session(c.t))
        self.assertEqual(m.state, S.WORKING)

    def test_starting_a_second_session_is_refused(self):
        m, c = make(interval=60)
        self.assertFalse(m.start_session(c.t))

    def test_an_early_end_after_the_session_stopped_goes_idle(self):
        m, c = make(interval=60)
        c.run(61)
        m.start_break(c.t)
        m.stop_session(c.t)
        m.end_break_early(c.t)
        self.assertEqual(m.state, S.IDLE)

    def test_away_break_restarts_the_work_timer_and_cancels_a_reminder(self):
        m, c = make(interval=600)
        c.run(500)
        self.assertEqual(m.note_away_break(c.t), [])
        self.assertEqual(m.work_s, 0.0)
        self.assertEqual(kinds(c.run(200)), [])           # The old 500 s no longer counts.
        m2, c2 = make(interval=60)
        c2.run(61)
        self.assertEqual(kinds(m2.note_away_break(c2.t)), [K.REMINDER_CANCELLED])
        self.assertEqual(m2.state, S.WORKING)


class DemoTimeScaleTests(unittest.TestCase):
    def test_everything_runs_faster_with_a_time_scale(self):
        m, c = make(interval=1800, duration=300, snooze=600, scale=60)
        self.assertEqual(kinds(c.run(29)), [])
        self.assertEqual(kinds(c.run(2)), [K.REMINDER_DUE])         # 30 minutes in about 30 real seconds.
        m.snooze(c.t)
        self.assertEqual(kinds(c.run(9)), [])
        self.assertEqual(kinds(c.run(2)), [K.REMINDER_DUE])         # A 10 minute snooze takes about 10 s.
        m.start_break(c.t)
        self.assertEqual(kinds(c.run(4)), [])
        self.assertEqual(kinds(c.run(2)), [K.BREAK_COMPLETED])      # A 5 minute break takes about 5 s.

    def test_changing_the_scale_does_not_jump_the_timers(self):
        m, c = make(interval=1800, scale=1)
        c.run(100)
        before = m.work_s
        m.set_time_scale(c.t, 60)
        self.assertAlmostEqual(m.work_s, before, delta=1)
        c.run(10)
        self.assertAlmostEqual(m.work_s, before + 600, delta=60)
        m.set_time_scale(c.t, 1)
        work = m.work_s
        c.run(10)
        self.assertAlmostEqual(m.work_s, work + 10, delta=1)


if __name__ == "__main__":
    unittest.main()
