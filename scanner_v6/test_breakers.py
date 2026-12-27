"""Tests for order-block failure, the later return and the separate hold."""
import unittest
from dataclasses import replace
from datetime import time, timedelta
from decimal import Decimal

from breakers import replay_breakers, FIELDS
from chart import chart_data
from scan import BREAKERS, KIGALI, NY, load_candles


BARS = list(load_candles(BREAKERS))
LONG, SHORT, NO_GAP, FAIL = BARS[:66], BARS[66:131], BARS[131:196], BARS[196:]
STEP = timedelta(minutes=1)
FINAL = BARS[-1].opened + STEP


def scan(bars, cutoff=FINAL, **kwargs):
    return list(replay_breakers(bars, as_of=cutoff, ny=NY, kigali=KIGALI, **kwargs))


def modify(bars, i, **changes):
    result = list(bars)
    result[i] = replace(result[i], **{k: Decimal(v) for k, v in changes.items()})
    return result


class BreakerTests(unittest.TestCase):
    def test_bullish_sequence(self):
        r, = scan(LONG)
        self.assertEqual(set(r), set(FIELDS))
        self.assertEqual((r["direction"], r["prior_ob_direction"]), ("bullish", "bearish"))
        self.assertEqual((r["prior_ob_open"], r["breaker_low"], r["breaker_high"]),
                         (20011, 20020, 20025))
        self.assertEqual([r[key][11:16] for key in ("prior_ob_confirmed_ny", "sweep_close_ny",
                         "break_close_ny", "retest_close_ny", "candidate_close_ny",
                         "candidate_close_kigali")],
                         ["09:30", "09:31", "09:33", "09:35", "09:36", "15:36"])
        self.assertEqual((r["bars_to_retest"], r["bars_to_hold"]), (2, 1))
        self.assertEqual((r["overlap_low"], r["overlap_high"]), (20020, 20025))

    def test_bearish_same_bar_hold(self):
        r, = scan(SHORT)
        self.assertEqual((r["direction"], r["prior_ob_direction"]), ("bearish", "bullish"))
        self.assertEqual((r["breaker_low"], r["breaker_high"]), (20030, 20035))
        self.assertEqual(r["retest_close_ny"], r["candidate_close_ny"])
        self.assertEqual(r["candidate_close_kigali"][11:16], "16:35")
        self.assertEqual(r["bars_to_hold"], 0)

    def test_invalidation_chart_only(self):
        review = []
        self.assertFalse(scan(FAIL, review=review))
        invalid, = review
        self.assertEqual(invalid["invalidated_close_ny"][11:16], "09:35")
        self.assertIsNone(invalid["candidate_close_ny"])
        self.assertIsNone(invalid["retest_close_ny"])
        self.assertIsNone(invalid["hold_price"])
        self.assertFalse(scan(FAIL+[replace(SHORT[-1], opened=FAIL[-1].opened+STEP)]))

    def test_strict_close_for_hold(self):
        self.assertFalse(scan(modify(LONG, -1, close=20025)))
        self.assertFalse(scan(modify(SHORT, -1, close=20030)))
        self.assertTrue(scan(modify(SHORT, -1, close="20029.99")))

    def test_hold_requires_a_separate_retest_after_failure(self):
        self.assertFalse(scan(LONG[:63]))
        self.assertFalse(scan(LONG[:64]))
        self.assertFalse(scan(LONG[:65]))
        self.assertFalse(scan(modify(SHORT, -1, high="20029.99")))
        self.assertTrue(scan(modify(SHORT, -1, high=20030)))

    def test_wick_is_not_a_break(self):
        messages = []
        self.assertFalse(scan(modify(LONG[:63], -1, close=20025), trace=messages.append))
        self.assertTrue(any("Wick crossed" in m for m in messages))
        self.assertFalse(any("Prior block failed" in m for m in messages))

    def test_weak_close_and_first_block_not_established(self):
        self.assertFalse(scan(modify(LONG, 62, high=20046)))
        self.assertFalse(scan(modify(LONG, 59, close=20011)))
        self.assertFalse(scan(modify(SHORT, 59, close=20044)))
        self.assertFalse(scan(LONG, factor=Decimal("100")))

    def test_bad_pivot_doji_or_no_sweep(self):
        self.assertFalse(scan(modify(LONG, 55, close=20021)))
        self.assertFalse(scan(modify(SHORT, 55, close=20034)))
        self.assertFalse(scan(modify(LONG, 60, low=20005)))
        self.assertFalse(scan(modify(SHORT, 60, high=20050)))
        self.assertFalse(scan(modify(LONG, 60, high=20026)))

    def test_morning_filters(self):
        self.assertEqual(len(scan(BARS)), 3)
        self.assertEqual(len(scan(BARS, bias="bullish")), 2)
        self.assertEqual(len(scan(BARS, bias="bearish")), 1)
        self.assertEqual(len(scan(BARS, require_overlap=True)), 2)
        self.assertFalse(scan(LONG, end=time(9, 35)))
        self.assertTrue(scan(LONG, end=time(9, 36)))
        self.assertFalse(scan(LONG, start=time(9, 31)))

    def test_new_extreme_and_time_gaps(self):
        self.assertFalse(scan(modify(LONG, -1, low=19999)))
        self.assertFalse(scan(modify(SHORT, -1, high=20056)))
        self.assertFalse(scan(LONG[:61]+LONG[62:]))
        self.assertFalse(scan(LONG[:64]+LONG[65:]))
        self.assertFalse(scan(LONG[16:]))

    def test_draw_filter_includes_hold_bar(self):
        taken = modify(LONG, -1, high=20060)
        self.assertEqual(scan(taken)[0]["draw_status"], "reached")
        self.assertFalse(scan(taken, require_draw=True))
        self.assertTrue(scan(LONG, require_draw=True))
        self.assertFalse(scan(modify(SHORT, -1, low=19995), require_draw=True))

    def test_unknown_draw_is_distinct(self):
        # Begin at 08:45. The original low still has a left neighbor, but the
        # earlier opposing high no longer has one.
        self.assertEqual(scan(LONG[15:])[0]["draw_status"], "unavailable")
        self.assertFalse(scan(LONG[15:], require_draw=True))

    def test_overlap_before_retest_and_positive_width(self):
        self.assertIsNone(scan(NO_GAP)[0]["gap_low"])
        self.assertFalse(scan(NO_GAP, require_overlap=True))
        # A gap first becoming visible on the retest bar is too late.
        same_bar = modify(NO_GAP, 63, low=20022)
        self.assertTrue(scan(same_bar))
        self.assertFalse(scan(same_bar, require_overlap=True))
        # The gap and zone share a boundary and nothing else.
        boundary = modify(LONG, 61, high=20025)
        self.assertIsNone(scan(boundary)[0]["overlap_low"])
        self.assertFalse(scan(boundary, require_overlap=True))

    def test_retest_misses_intersection(self):
        # A narrow overlap at 20030 to 20031. The entire return bar gaps above it.
        bars = modify(SHORT, 61, low=20031)
        bars = modify(bars, 64, open=20032, low=20032, high=20034, close=20033)
        bars.append(replace(SHORT[-1], opened=bars[-1].opened+STEP))
        self.assertTrue(scan(bars))
        self.assertFalse(scan(bars, require_overlap=True))

    def test_gap_in_price_is_not_contact(self):
        self.assertFalse(scan(modify(SHORT, -1, open=20037, low=20036, high=20039, close=20038)))

    def test_invalidated_after_inside_touch(self):
        reviews = []
        self.assertFalse(scan(modify(LONG, -1, low=20015, close=20018), review=reviews))
        self.assertEqual(reviews[0]["retest_close_ny"][11:16], "09:35")
        self.assertEqual(reviews[0]["invalidated_close_ny"][11:16], "09:36")

    def test_shift_expiry(self):
        delayed = LONG[:61]+[replace(LONG[61], opened=LONG[61].opened+k*STEP) for k in range(6)]
        delayed += [replace(b, opened=b.opened+5*STEP) for b in LONG[62:]]
        self.assertFalse(scan(delayed))

    def test_tenth_return_bar_allowed(self):
        def later(n):
            held = [replace(SHORT[-2], opened=SHORT[-2].opened+k*STEP) for k in range(n)]
            return SHORT[:63]+held+[replace(SHORT[-1], opened=SHORT[-2].opened+n*STEP)]
        self.assertEqual(scan(later(9))[0]["bars_to_retest"], 10)
        self.assertFalse(scan(later(10)))

    def test_candle_by_candle_and_no_duplicate_records(self):
        for group in (LONG, SHORT, NO_GAP[:64], FAIL):
            for i, bar in enumerate(group):
                with self.subTest(date=bar.opened):
                    self.assertEqual(scan(group, cutoff=bar.opened+STEP), scan(group[:i+1]))
                    self.assertFalse(scan(group, cutoff=bar.opened+STEP-timedelta(microseconds=1)))
        self.assertEqual(scan(LONG+[replace(LONG[-1],opened=LONG[-1].opened+STEP)]),scan(LONG))

    def test_chart_event_alignment(self):
        reviews=[]
        rows=scan(BARS,review=reviews)
        self.assertEqual(reviews[:3], rows)
        cases=chart_data(BARS,reviews,1,NY,KIGALI)
        self.assertEqual(len(cases),4)
        a=cases[0]
        self.assertEqual(a["bars"][a["pos"]["touch"]]["end"],["09:35","15:35"])
        self.assertEqual(a["bars"][-1]["end"],["09:36","15:36"])
        self.assertEqual(cases[2]["bars"][-1]["end"][0],"09:34")
        self.assertIsNone(cases[-1]["pos"]["touch"])

    def test_other_supported_timeframes(self):
        for minutes in (3, 5):
            with self.subTest(minutes=minutes):
                history = []
                for i in range(0, 60, minutes):
                    group = LONG[i:i + minutes]
                    history.append(replace(group[0], high=max(b.high for b in group),
                                           low=min(b.low for b in group), close=group[-1].close))
                history = modify(history, -3, high=20022, open=20018, close=20016, low=20012)
                history = modify(history, -2, high=20025, open=20016, close=20020, low=20015)
                history = modify(history, -1, high=20021, open=20020, close=20009, low=20008)
                tail = [replace(b, opened=LONG[60].opened + k * minutes * STEP)
                        for k, b in enumerate(LONG[60:])]
                row, = scan(history + tail, minutes=minutes)
                self.assertEqual(row["breaker_high"], 20025)
                self.assertEqual(row["swept_level"], 20005)
                self.assertEqual(row["candidate_close_ny"][11:16],
                                 "09:48" if minutes == 3 else "10:00")

    def test_draw_must_be_untouched_to_the_decision(self):
        earlier = modify(SHORT, 63, low=19994)
        self.assertEqual(scan(earlier)[0]["draw_status"], "reached")
        self.assertFalse(scan(earlier, require_draw=True))

    def test_touching_without_earlier_gap_cannot_create_overlap(self):
        bars = modify(SHORT, 63, high=20030)
        self.assertTrue(scan(bars))
        self.assertFalse(scan(bars, require_overlap=True))


if __name__ == "__main__":
    unittest.main()
