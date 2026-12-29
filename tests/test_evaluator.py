import unittest
from unittest import mock

import helpers  # noqa: F401

import config
from wellness import evaluator as ev


class MappingTests(unittest.TestCase):
    def test_blink_score_ramp(self):
        self.assertEqual(ev.blink_score(config.BLINK_RATE_GOOD), 100.0)
        self.assertEqual(ev.blink_score(config.BLINK_RATE_GOOD + 10), 100.0)
        self.assertEqual(ev.blink_score(config.BLINK_RATE_POOR), 0.0)
        self.assertEqual(ev.blink_score(0.0), 0.0)
        middle = (config.BLINK_RATE_GOOD + config.BLINK_RATE_POOR) / 2
        self.assertAlmostEqual(ev.blink_score(middle), 50.0)

    def test_sustained_low_caps_the_blink_score(self):
        self.assertEqual(ev.blink_score(config.BLINK_RATE_GOOD, sustained_low=True), config.BLINK_SUSTAINED_LOW_SCORE_CAP)
        self.assertEqual(ev.blink_score(config.BLINK_RATE_POOR, sustained_low=True), 0.0)

    def test_session_score_falls_gradually_with_uninterrupted_time(self):
        full, zero = config.SESSION_FULL_SCORE_MIN, config.SESSION_ZERO_SCORE_MIN
        self.assertEqual(ev.session_score(0), 100.0)
        self.assertEqual(ev.session_score(full * 60), 100.0)
        self.assertEqual(ev.session_score(zero * 60), 0.0)
        self.assertEqual(ev.session_score((zero + 60) * 60), 0.0)
        self.assertAlmostEqual(ev.session_score((full + zero) / 2 * 60), 50.0)
        previous = 101.0
        for minutes in range(0, 120, 5):
            score = ev.session_score(minutes * 60)
            self.assertLessEqual(score, previous)
            previous = score

    def test_growth_mapping(self):
        none_above, full_below = config.WELLNESS_GRASS_NONE_ABOVE, config.WELLNESS_GRASS_FULL_BELOW
        self.assertEqual(ev.growth_from_score(100.0), 0.0)
        self.assertEqual(ev.growth_from_score(none_above), 0.0)
        self.assertEqual(ev.growth_from_score(full_below), 1.0)
        self.assertEqual(ev.growth_from_score(0.0), 1.0)
        self.assertAlmostEqual(ev.growth_from_score((none_above + full_below) / 2), 0.5)
        self.assertEqual(ev.growth_from_score(None), 0.0)

    def test_labels(self):
        self.assertEqual(ev.label_for(None), ev.OVERALL_UNAVAILABLE)
        self.assertEqual(ev.label_for(config.WELLNESS_LABEL_GOOD), "Good")
        self.assertEqual(ev.label_for(config.WELLNESS_LABEL_GOOD - 0.1), "Fair")
        self.assertEqual(ev.label_for(config.WELLNESS_LABEL_FAIR - 0.1), "Low")

    def test_weights_are_normalised(self):
        weights = ev.configured_weights()
        self.assertAlmostEqual(sum(weights.values()), 1.0)
        self.assertAlmostEqual(weights["blink"], 0.48)
        self.assertAlmostEqual(weights["session"], 0.32)
        self.assertAlmostEqual(weights["posture"], 0.20)
        with mock.patch.object(config, "WELLNESS_WEIGHT_BLINK", 3.0), mock.patch.object(config, "WELLNESS_WEIGHT_SESSION", 1.0), \
                mock.patch.object(config, "WELLNESS_WEIGHT_POSTURE", 0.0):
            self.assertAlmostEqual(ev.configured_weights()["blink"], 0.75)
        with mock.patch.object(config, "WELLNESS_WEIGHT_BLINK", 0.0), mock.patch.object(config, "WELLNESS_WEIGHT_SESSION", 0.0), \
                mock.patch.object(config, "WELLNESS_WEIGHT_POSTURE", 0.0):
            self.assertAlmostEqual(ev.configured_weights()["blink"], 1 / 3)

    def test_without_posture_blink_and_session_keep_their_60_40_ratio(self):
        e = ev.WellnessEvaluator()
        shares = e.effective_weights({"blink": 50.0, "session": 50.0, "posture": None})
        self.assertAlmostEqual(shares["blink"], 0.6)
        self.assertAlmostEqual(shares["session"], 0.4)
        self.assertEqual(shares["posture"], 0.0)
        all_three = e.effective_weights({"blink": 1.0, "session": 1.0, "posture": 1.0})
        self.assertAlmostEqual(all_three["blink"], 0.48)
        self.assertAlmostEqual(all_three["posture"], 0.20)
        self.assertAlmostEqual(all_three["blink"] / all_three["session"], 1.5)
        score = e.update(0.0, {"blink": 40.0, "session": 80.0, "posture": None})
        self.assertAlmostEqual(score, 0.6 * 40 + 0.4 * 80)


class EvaluatorTests(unittest.TestCase):
    def test_weighted_mean_of_available_indicators(self):
        e = ev.WellnessEvaluator()
        w = e.weights
        score = e.update(0.0, {"blink": 40.0, "session": 80.0, "posture": 20.0})
        self.assertAlmostEqual(score, w["blink"] * 40 + w["session"] * 80 + w["posture"] * 20)
        self.assertEqual(set(e.basis), {"blink", "session", "posture"})

    def test_unavailable_indicator_is_excluded_not_counted_as_healthy(self):
        e = ev.WellnessEvaluator()
        score = e.update(0.0, {"blink": None, "session": 60.0})
        self.assertAlmostEqual(score, 60.0)  # Not pulled up toward 100.
        self.assertEqual(e.basis, ("session",))

    def test_no_data_gives_no_score_and_holds_the_last_one(self):
        e = ev.WellnessEvaluator()
        self.assertIsNone(e.update(0.0, {"blink": None, "session": None}))
        e.update(1.0, {"blink": 50.0, "session": 50.0})
        self.assertAlmostEqual(e.update(2.0, {"blink": None, "session": None}), 50.0)

    def test_score_moves_gradually_toward_the_target(self):
        e = ev.WellnessEvaluator()
        e.update(0.0, {"blink": 100.0, "session": 100.0})
        previous = 100.0
        for i in range(1, 600):
            score = e.update(i / 30.0, {"blink": 0.0, "session": 100.0})
            self.assertLess(previous - score, 0.5)  # Per-frame change stays small.
            self.assertLessEqual(score, previous)
            previous = score
        self.assertGreater(previous, e.target)  # Still on its way after 20 s.

    def test_recovery_is_slower_than_decline(self):
        falling = ev.WellnessEvaluator()
        falling.update(0.0, {"blink": 100.0, "session": 100.0})
        rising = ev.WellnessEvaluator()
        rising.update(0.0, {"blink": 0.0, "session": 0.0})
        for i in range(1, 301):  # 10 s
            falling.update(i / 30.0, {"blink": 0.0, "session": 0.0})
            rising.update(i / 30.0, {"blink": 100.0, "session": 100.0})
        self.assertGreater(100.0 - falling.score, rising.score)

    def test_hold_up_blocks_rises_but_not_falls(self):
        e = ev.WellnessEvaluator()
        e.update(0.0, {"blink": 40.0, "session": 40.0})
        before = e.score
        for i in range(1, 100):
            e.update(i, {"blink": None, "session": 100.0}, hold_up=True)
        self.assertAlmostEqual(e.score, before)
        for i in range(100, 200):
            e.update(i, {"blink": None, "session": 0.0}, hold_up=True)
        self.assertLess(e.score, before)

    def test_a_long_stall_does_not_jump_the_score(self):
        e = ev.WellnessEvaluator()
        e.update(0.0, {"blink": 100.0, "session": 100.0})
        score = e.update(500.0, {"blink": 0.0, "session": 0.0})  # 500 s without updates
        self.assertGreater(score, 100.0 * 0.5)  # The step is capped, not a full jump to 0.


if __name__ == "__main__":
    unittest.main()
