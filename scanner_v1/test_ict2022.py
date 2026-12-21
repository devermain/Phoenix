"""Regression tests for the multi-timeframe morning replay."""

import unittest
from dataclasses import replace
from datetime import time, timedelta
from decimal import Decimal

from ict2022 import Swings, fresh_gap, replay_2022
from scan import KIGALI, MORNING, NY, load_candles


ALL = list(load_candles(MORNING))
UP, DOWN, TOUCH = ALL[:65], ALL[65:130], ALL[130:]
MINUTE = timedelta(minutes=1)
CUTOFF = ALL[-1].opened + MINUTE


def run(bars, cutoff=CUTOFF, **options):
    return list(replay_2022(bars, as_of=cutoff, ny=NY, kigali=KIGALI, **options))


def change(bars, index, **changes):
    result = list(bars)
    result[index] = replace(result[index], **{k: Decimal(v) for k, v in changes.items()})
    return result


class MorningModel(unittest.TestCase):
    def test_bullish_sweep_shift_and_gap(self):
        row, = run(UP)
        self.assertEqual((row["direction"], row["swept_level"], row["internal_swing"]),
                         ("bullish", 20005, 20025))
        self.assertEqual((row["gap_low"], row["gap_high"], row["gap_midpoint"]),
                         (20010, 20020, 20015))
        self.assertEqual((row["opposing_15m_at_sweep"], row["equilibrium"]), (20060, 20020))
        self.assertEqual([row[field][11:16] for field in (
            "sweep_close_ny", "mss_close_ny", "fvg_close_ny", "retest_close_ny",
            "retest_close_kigali")], ["09:31", "09:33", "09:34", "09:35", "15:35"])

    def test_bearish_and_manual_bias(self):
        row, = run(ALL, bias="bearish")
        self.assertEqual((row["direction"], row["swept_level"], row["internal_swing"]),
                         ("bearish", 20050, 20030))
        self.assertEqual((row["gap_low"], row["gap_high"]), (20028, 20040))
        self.assertEqual(row["retest_close_kigali"][11:16], "16:35")
        self.assertEqual(run(ALL, bias="bullish"), run(UP))

    def test_zone_filter_uses_fixed_range(self):
        self.assertEqual(run(ALL, aligned_only=True), run(UP))
        self.assertEqual(run(DOWN)[0]["gap_zone"], "discount")
        lower_low = change(DOWN, -2, low=20010)
        self.assertEqual(run(lower_low, aligned_only=True)[0]["gap_zone"], "premium")
        equilibrium = change(DOWN, -2, low=20013)
        self.assertEqual(run(equilibrium)[0]["gap_zone"], "equilibrium")
        self.assertFalse(run(equilibrium, aligned_only=True))
        self.assertEqual(run(change(UP, -1, high=20070))[0]["equilibrium"], 20020)

    def test_no_lookahead_on_any_prefix(self):
        for n in range(len(UP)):
            with self.subTest(n=n):
                self.assertFalse(run(UP[:n]))
        close = UP[-1].opened + MINUTE
        self.assertFalse(run(UP, cutoff=close - timedelta(microseconds=1)))
        self.assertEqual(run(ALL, cutoff=close), run(UP))
        self.assertEqual(run(ALL), run(UP) + run(DOWN))

    def test_swing_needs_the_right_bar_and_is_consumed_once(self):
        levels = Swings()
        levels.update(UP[54:56])
        self.assertIsNone(levels.high)
        levels.update(UP[54:57])
        self.assertEqual(levels.high, 20025)
        self.assertEqual(levels.consume(UP[-3]).high, 20025)
        self.assertIsNone(levels.consume(UP[-3]).high)

    def test_no_partial_quarter_hour_or_gap_in_history(self):
        self.assertFalse(run(UP[16:]))  # lacks a complete left 15m neighbor
        self.assertFalse(run(UP[:35] + UP[36:]))
        self.assertFalse(run(UP[:61] + UP[62:]))

    def test_touching_wicks_explained(self):
        messages = []
        self.assertFalse(run(TOUCH, trace=messages.append))
        self.assertIn("no fresh directional FVG", messages[-1])

    def test_no_sweep_or_same_bar_ambiguity(self):
        self.assertFalse(run(change(UP, 60, low=20005)))
        self.assertFalse(run(change(UP, 60, high=20026)))
        self.assertFalse(run(change(UP, 60, high=20065)))

    def test_weak_break_wick_and_body_filter(self):
        messages = []
        self.assertFalse(run(change(UP, -3, high=20050), trace=messages.append))
        self.assertIn("lacked displacement", messages[-1])
        self.assertFalse(run(change(UP, -3, close=20025)))
        self.assertFalse(run(UP, factor=Decimal("100")))

    def test_retest_is_required_and_invalidations_win(self):
        self.assertFalse(run(change(UP, -1, low=20021)))
        self.assertFalse(run(change(UP, -1, low=20006, close=20007)))
        self.assertFalse(run(change(UP, -1, low=19999)))
        self.assertFalse(run(change(DOWN, -1, high=20056)))

    def test_retest_expiry_and_no_repeated_matches(self):
        wait = change(UP, -1, low=20021)[-1]
        def after(n):
            holding = [replace(wait, opened=wait.opened + k * MINUTE) for k in range(n)]
            return UP[:-1] + holding + [replace(UP[-1], opened=wait.opened + n * MINUTE)]
        self.assertTrue(run(after(9)))
        self.assertFalse(run(after(10)))
        self.assertEqual(run(UP + [replace(UP[-1], opened=wait.opened + MINUTE)]), run(UP))

    def test_session_and_shift_expiry(self):
        self.assertTrue(run(UP, start=time(9, 30), end=time(9, 35)))
        self.assertFalse(run(UP, start=time(9, 31)))
        self.assertFalse(run(UP, end=time(9, 34)))
        holding = [replace(UP[61], opened=UP[61].opened + k * MINUTE) for k in range(6)]
        late = [replace(bar, opened=bar.opened + 5 * MINUTE) for bar in UP[62:]]
        self.assertFalse(run(UP[:61] + holding + late))

    def test_do_not_reuse_a_touched_gap(self):
        self.assertEqual(fresh_gap(UP[:64], 60, True), (63, 20010, 20020))
        self.assertIsNone(fresh_gap(UP, 60, True))

    def test_full_15_minute_bars_from_three_and_five_minutes(self):
        # Stretch just the last five bars and rebuild the prior hour at each resolution.
        for minutes in (3, 5):
            with self.subTest(minutes=minutes):
                history = []
                for i in range(0, 60, minutes):
                    group = UP[i:i + minutes]
                    history.append(replace(group[0], high=max(b.high for b in group),
                                           low=min(b.low for b in group), close=group[-1].close))
                # Make a confirmed pre-raid internal swing on this coarser timeframe.
                history = change(history, -3, high=20022, open=20018, close=20016, low=20012)
                history = change(history, -2, high=20025, open=20016, close=20020, low=20015)
                history = change(history, -1, high=20021, open=20020, close=20009, low=20008)
                tail = [replace(b, opened=UP[60].opened + k * minutes * MINUTE)
                        for k, b in enumerate(UP[60:])]
                self.assertEqual(run(history + tail, minutes=minutes)[0]["swept_level"], 20005)


if __name__ == "__main__":
    unittest.main()
