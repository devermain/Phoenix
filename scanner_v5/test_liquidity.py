"""Exercise the equal-level rules using only historical, closed candles."""
import unittest
from dataclasses import replace
from datetime import time, timedelta, timezone
from decimal import Decimal as D

from breakers import replay_breakers
from chart import chart_data
from ict2022 import replay_2022
from liquidity import FIELDS, Rules, match_sweeps, replay_liquidity
from scan import KIGALI, NY, POOLS, load_candles
from strategy import Candle

BARS = list(load_candles(POOLS))
LOW, INSIDE, HIGH, BEYOND, TOUCH = (BARS[i:i+65] for i in range(0, len(BARS), 65))
STEP = timedelta(minutes=1)
LAST = BARS[-1].opened + STEP
CLOCKS = dict(ny=NY, kigali=KIGALI)


def scan(bars, as_of=LAST, **settings):
    return list(replay_liquidity(bars, as_of=as_of, **CLOCKS, **settings))


def edit(bars, i, **values):
    bars = list(bars)
    bars[i] = replace(bars[i], **{k: D(v) for k, v in values.items()})
    return bars


def candles(highs, lows=None, minutes=1):
    """Make a compact set of candles around a constant open and close of 5."""
    start = LOW[0].opened
    lows = lows or [4] * len(highs)
    return [Candle(start + STEP * (i * minutes), D(5), D(h), D(l), D(5))
            for i, (h, l) in enumerate(zip(highs, lows))]


class LevelTests(unittest.TestCase):
    def test_five_fictional_days(self):
        rows = scan(BARS)
        self.assertEqual([r["kind"] for r in rows], ["EQL", "EQL", "EQH", "EQH", "EQH"])
        self.assertEqual([r["status"] for r in rows],
                         ["swept", "in_band", "swept", "closed_beyond", "active"])
        self.assertTrue(all(set(r) == set(FIELDS) for r in rows))
        self.assertEqual([r["tests"] for r in rows], [2, 2, 2, 2, 3])

    def test_confirmation_requires_close_after_second_swing(self):
        known = LOW[53].opened + STEP
        self.assertEqual(scan(LOW, known - timedelta(microseconds=1)), [])
        row, = scan(LOW, known)
        self.assertEqual([row[k][11:16] for k in
                          ("first_open_ny", "second_open_ny", "confirmed_close_ny")],
                         ["09:09", "09:22", "09:24"])
        self.assertEqual(row["status"], "active")
        self.assertIsNone(row["cross_close_ny"])

    def test_prefix_replay_does_not_depend_on_future_prices(self):
        for bars in [LOW, HIGH, TOUCH]:
            for n in range(1, len(bars) + 1):
                with self.subTest(first=bars[0].opened, length=n):
                    self.assertEqual(scan(bars[:n]), scan(bars, bars[n - 1].opened + STEP))

    def test_observe_cross_only_on_close(self):
        for bars in [LOW, HIGH]:
            close = bars[60].opened + STEP
            before, = scan(bars, close - timedelta(microseconds=1))
            after, = scan(bars, close)
            self.assertEqual((before["status"], after["status"]), ("active", "swept"))
            self.assertEqual(after["overshoot"], 5)
            self.assertEqual(after["cross_close_ny"][11:16], "09:31")
            self.assertEqual(after["end_reason"], "crossed")
            self.assertEqual(scan(bars), [after])

    def test_kigali_clock_in_both_seasons(self):
        for bars, hour in [(LOW, "15"), (HIGH, "16")]:
            row, = scan(bars)
            self.assertEqual(row["confirmed_close_kigali"][11:16], hour + ":24")
            self.assertEqual(row["cross_close_kigali"][11:16], hour + ":31")

    def test_exact_and_inclusive_tolerance(self):
        exact, = scan(BARS, rules=Rules(tolerance=D(0)))
        self.assertEqual((exact["difference"], exact["tests"]), (0, 3))
        self.assertEqual(len(scan(LOW, rules=Rules(tolerance=D(".25")))), 1)
        self.assertFalse(scan(LOW, rules=Rules(tolerance=D(".2499"))))
        self.assertEqual(scan(HIGH)[0]["difference"], D(".50"))

    def test_pullback_measures_intervening_wicks(self):
        self.assertEqual(scan(LOW)[0]["pullback"], D("26.75"))
        self.assertFalse(scan(LOW, rules=Rules(min_pullback=D("26.76"))))
        self.assertTrue(scan(LOW, rules=Rules(min_pullback=D("26.75"))))

    def test_distance_applies_between_pivot_centers(self):
        self.assertTrue(scan(LOW, rules=Rules(min_bars=13, lookback=13)))
        self.assertFalse(scan(LOW, rules=Rules(min_bars=14)))
        self.assertFalse(scan(LOW, rules=Rules(lookback=12)))

    def test_adjacent_flat_tops_are_not_strict_swings(self):
        self.assertFalse(scan(candles([6, 10, 10, 6, 6, 10, 6])))

    def test_inside_wicks_and_third_tap_do_not_move_the_edge(self):
        bars = candles([6, 10, 6, 6, "9.75", 6, 6, "9.5", 6])
        before, = scan(bars[:-1])
        after, = scan(bars)
        self.assertEqual((before["tests"], after["tests"]), (2, 3))
        self.assertEqual((after["band_low"], after["outer_edge"]), (D("9.75"), 10))
        self.assertEqual(before["confirmed_close_ny"], after["confirmed_close_ny"])

    def test_exact_touch_is_not_a_breach(self):
        row, = scan(TOUCH)
        self.assertEqual(row["status"], "active")
        self.assertIsNone(row["cross_extreme"])
        self.assertEqual(row["extra_open_ny"][11:16], "09:30")
        self.assertEqual(row["observed_until_ny"][11:16], "09:35")

    def test_intervening_breach_prevents_reusing_old_swing(self):
        self.assertFalse(scan(candles([6, 10, 6, 12, 6, 10, 6])))

    def test_precise_closes_at_both_edges_are_in_band(self):
        for bars, prices in [(LOW, ("20005", "20005.25")), (HIGH, ("20049.5", "20050"))]:
            for price in prices:
                row, = scan(edit(bars, 60, close=price))
                self.assertEqual(row["status"], "in_band")

    def test_close_beyond_lower_level(self):
        row, = scan(edit(LOW, 60, close=20001))
        self.assertEqual(row["status"], "closed_beyond")

    def test_gap_entirely_past_level_is_separate(self):
        for bars, price in [(LOW, 19998), (HIGH, 20056)]:
            changed = edit(bars, 60, open=price, high=price+1, low=price-1, close=price)
            row, = scan(changed[:61])
            self.assertEqual(row["status"], "gap_beyond")

    def test_two_different_levels_can_remain_active(self):
        rows = scan(candles([6, 12, 6, 6, 12, 6, 10, 6, 6, 10, 6]))
        self.assertEqual([(r["outer_edge"], r["status"]) for r in rows],
                         [(12, "active"), (10, "active")])

    def test_outside_bar_can_cross_two_sides_without_order_assumption(self):
        rows = scan(candles([6, 9, 6, 6, 9, 6, 10], [4, 2, 4, 4, 2, 4, 1]))
        self.assertEqual({r["kind"] for r in rows}, {"EQL", "EQH"})
        self.assertTrue(all(r["status"] == "swept" for r in rows))
        self.assertEqual(rows[0]["cross_close_ny"], rows[1]["cross_close_ny"])

    def test_no_pair_across_missing_bar(self):
        self.assertFalse(scan(LOW[:45] + LOW[46:]))
        row, = scan(LOW[:58] + LOW[59:])
        self.assertEqual((row["status"], row["end_reason"]), ("active", "data_gap"))
        self.assertEqual(row["observed_until_ny"][11:16], "09:28")

    def test_window_context_and_end(self):
        self.assertEqual(scan(LOW, start=time(9, 30)), scan(LOW))
        self.assertFalse(scan(LOW, start=time(9, 31)))
        row, = scan(LOW, end=time(9, 30))
        self.assertEqual((row["status"], row["end_reason"]), ("active", "session_end"))
        self.assertEqual(row["observed_until_ny"][11:16], "09:30")

    def test_no_cross_day_pairs_even_if_contiguous(self):
        bars = candles([6, 10, 6, 6, 10, 6])
        start = LOW[0].opened.astimezone(NY).replace(hour=23, minute=57).astimezone(timezone.utc)
        bars = [replace(b, opened=start + STEP * i) for i, b in enumerate(bars)]
        self.assertFalse(scan(bars, start=time(0), end=time(23, 59)))

    def test_supported_intervals_use_bar_close(self):
        for n in (1, 3, 5, 15):
            bars = candles([6, 10, 6, 6, 10, 6], minutes=n)
            row, = scan(bars, minutes=n)
            self.assertEqual(row["confirmed_close_ny"],
                             (bars[0].opened + STEP * (6 * n)).astimezone(NY).isoformat())

    def test_rejects_invalid_settings_and_timestamps(self):
        for kw in [dict(lookback=2), dict(min_bars=1), dict(tolerance=D("-1")),
                   dict(tolerance=D("NaN")), dict(min_pullback=D("Infinity"))]:
            with self.assertRaises(ValueError):
                Rules(**kw)
        for kw in [dict(minutes=2), dict(start=time(11)), dict(as_of=LAST.replace(tzinfo=None))]:
            with self.assertRaises(ValueError):
                scan(LOW, **kw)
        with self.assertRaises(ValueError):
            scan(LOW[:2] + LOW[1:])

    def test_chart_ends_at_decision_and_preserves_indices(self):
        cases = chart_data(BARS, scan(BARS), 1, NY, KIGALI)
        for case in cases:
            row, pos, bars = case["row"], case["pos"], case["bars"]
            self.assertEqual(bars[-1]["end"][0], row["observed_until_ny"][11:16])
            self.assertEqual(pos["end"], len(bars)-1)
            self.assertEqual(pos["confirmed"], pos["second"]+1)
            self.assertEqual(len(pos["extra"]), row["tests"]-2)
            self.assertEqual(bars[pos["first"]]["t"][0], row["first_open_ny"][11:16])


class MatchingTests(unittest.TestCase):
    def test_both_models_keep_only_same_bar_sweeps(self):
        pools = scan(BARS)
        for engine in [replay_2022, replay_breakers]:
            candidates = list(engine(BARS, as_of=LAST, **CLOCKS))
            annotated = match_sweeps(candidates, pools, "report")
            strict = match_sweeps(candidates, pools, "require")
            self.assertEqual([r["eq_status"] for r in annotated],
                             ["swept", "in_band", "swept", "closed_beyond"])
            self.assertEqual([r["eq_kind"] for r in strict], ["EQL", "EQH"])
            self.assertEqual(strict, [annotated[0], annotated[2]])
            self.assertNotIn("eq_kind", candidates[0])

    def test_unrelated_or_late_pairs_dont_qualify(self):
        row, = replay_2022(LOW, as_of=LAST, **CLOCKS)
        level, = scan(LOW)
        for change in [dict(kind="EQH"), dict(cross_close_ny=None),
                       dict(confirmed_close_ny=row["sweep_close_ny"]),
                       dict(cross_close_ny=level["confirmed_close_ny"]),
                       dict(band_low=D("20005.01"))]:
            pools = [dict(level, **change)]
            self.assertFalse(match_sweeps([row], pools, "require"))
            self.assertEqual(match_sweeps([row], pools, "report")[0]["eq_status"], "none")

    def test_matching_times_represent_same_instant(self):
        row, = replay_2022(LOW, as_of=LAST, **CLOCKS)
        row["sweep_close_ny"] = (LOW[60].opened + STEP).isoformat()
        self.assertTrue(match_sweeps([row], scan(LOW), "require"))


if __name__ == "__main__":
    unittest.main()
