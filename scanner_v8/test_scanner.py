import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from scan import EXAMPLE, KIGALI, UTC, load_candles, parse_offset, scan
from strategy import detect_setup


BARS = list(load_candles(EXAMPLE))
UP, DOWN, TOUCH = BARS[:8], BARS[8:16], BARS[16:]
AFTER_REPLAY = BARS[-1].opened + timedelta(minutes=5)


def replay(bars, **options):
    return list(scan(bars, as_of=AFTER_REPLAY, **options))


class PriceRules(unittest.TestCase):
    def test_mixed_color_bullish(self):
        match = detect_setup(UP[:5], *UP[5:])
        self.assertEqual(match.direction, "bullish")
        self.assertEqual((match.swept_level, match.gap_low, match.gap_high), (20005, 20010, 20020))
        self.assertTrue(match.middle_close_break)

    def test_bearish(self):
        match = detect_setup(DOWN[:5], *DOWN[5:])
        self.assertEqual(match.direction, "bearish")
        self.assertEqual((match.swept_level, match.gap_low, match.gap_high), (20050, 20028, 20040))

    def test_no_wick_gap(self):
        self.assertFalse(replay(TOUCH))
        self.assertFalse(replay(DOWN[:-1] + [replace(DOWN[-1], high=20040)]))
        self.assertFalse(replay(UP[:-1] + [replace(UP[-1], low=20009)]))

    def test_touching_level_is_not_a_sweep(self):
        self.assertFalse(replay(UP[:5] + [replace(UP[5], low=20005)] + UP[6:]))

    def test_must_close_strictly_inside(self):
        for close in (20001, 20005):
            with self.subTest(close=close):
                self.assertFalse(replay(UP[:5] + [replace(UP[5], close=close)] + UP[6:]))

    def test_skip_two_sided_sweep_even_with_gap(self):
        bars = UP[:5] + [replace(UP[5], high=20026), UP[6], replace(UP[7], low=20027, close=20028)]
        self.assertFalse(replay(bars))

    def test_break_is_optional_and_needs_a_close(self):
        bars = UP[:6] + [replace(UP[6], close=20025), UP[7]]
        self.assertFalse(replay(bars)[0][2].middle_close_break)
        self.assertFalse(replay(bars, require_break=True))
        self.assertEqual(len(replay(DOWN, require_break=True)), 1)


class Replay(unittest.TestCase):
    def test_kigali_clock_in_two_seasons(self):
        results = replay(BARS)
        self.assertEqual(len(results), 2)
        self.assertEqual([last.time() for _, last, _ in results], [time(10, 15)] * 2)
        self.assertEqual([last.astimezone(KIGALI).time() for _, last, _ in results],
                         [time(16, 15), time(17, 15)])

    def test_no_early_signal(self):
        close = UP[-1].opened + timedelta(minutes=5)
        self.assertFalse(list(scan(UP, as_of=close - timedelta(seconds=1))))
        self.assertEqual(list(scan(UP, as_of=close)), replay(UP))
        self.assertEqual(replay(UP), replay(BARS)[:1])

    def test_missing_bar_resets_history(self):
        shifted = [replace(b, opened=b.opened + timedelta(minutes=5)) for b in UP[6:]]
        self.assertFalse(replay(UP[:6] + shifted))
        self.assertFalse(replay(UP[1:]))

    def test_window_boundaries(self):
        self.assertEqual(len(replay(UP, end=time(10, 15))), 1)
        self.assertFalse(replay(UP, end=time(10, 14)))
        self.assertFalse(replay(UP, start=time(10, 1)))

    def test_one_minute_candles(self):
        bars = [replace(b, opened=UP[5].opened + timedelta(minutes=i-5)) for i, b in enumerate(UP)]
        self.assertEqual(replay(bars, minutes=1)[0][1].time(), time(10, 3))


class DataChecks(unittest.TestCase):
    def read(self, data, offset=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            path.write_text(data, encoding="utf-8")
            return list(load_candles(path, offset))

    def test_mt5_style_tsv_and_offset(self):
        text = ("<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<VOL>\n"
                "2026.12.14\t17:00:00\t20.25\t21\t20\t20.50\t12\n")
        with self.assertRaisesRegex(ValueError, "offset"):
            self.read(text)
        candle = self.read(text, parse_offset("+02:00"))[0]
        self.assertEqual(candle.opened, datetime(2026, 12, 14, 15, tzinfo=UTC))
        self.assertEqual(candle.open, Decimal("20.25"))

    def test_invalid_price_or_time_order(self):
        header = "time,open,high,low,close\n"
        row = "2026-01-09T10:00:00Z,20,21,19,21\n"
        for body in (row * 2, row.replace(",20,", ",NaN,"), row.replace(",19,", ",22,")):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.read(header + body)


if __name__ == "__main__":
    unittest.main()
