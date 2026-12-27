"""Causality, data coverage and setup integration for the draw-on-liquidity map."""
import json
import unittest
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D

from breakers import replay_breakers
from chart import chart_data, render
from dol import FIELDS, History, Settings, previous_weekday
from ict2022 import replay_2022
from liquidity import Rules, match_sweeps, replay_liquidity
from scan import DRAWS, NY, KIGALI, load_candles

DATA = list(load_candles(DRAWS))
STEP = timedelta(minutes=1)
WINDOW = dict(as_of=DATA[-1].opened + STEP, ny=NY, kigali=KIGALI)
SETUPS = list(replay_2022(DATA, **WINDOW))
BREAKERS = list(replay_breakers(DATA, **WINDOW))
FIRST = DATA[:1445]
SECOND = DATA[1445:2890]


def history(bars, **kw):
    return History(bars, 1, NY, KIGALI, **kw)


def audit(row, source):
    return next(a for a in json.loads(row["dol_audit"]) if a["source"] == source)


def adjusted(bars, i, **values):
    result = list(bars)
    result[i] = replace(bars[i], **{k: D(v) for k, v in values.items()})
    return result


class DrawMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = history(DATA)
        cls.report = cls.history.annotate(SETUPS, "report")

    def test_expected_map_and_report_schema(self):
        self.assertEqual([r["dol_count"] for r in self.report], [3, 2, 1, 0])
        self.assertEqual([r["dol_level"] for r in self.report], [20046, 19995, 20082, None])
        self.assertEqual([r["dol_distance"] for r in self.report], [22, 31, 58, None])
        for old, new in zip(SETUPS, self.report):
            self.assertEqual(set(new) - set(old), set(FIELDS))
            self.assertEqual({key: new[key] for key in old}, old)
            self.assertEqual(new["dol_mode"], "report")

    def test_bullish_targets_above_and_bearish_below(self):
        for row in self.report:
            sign = 1 if row["direction"] == "bullish" else -1
            for a in json.loads(row["dol_audit"]):
                if a["rank"]:
                    self.assertGreater((D(a["price"]) - row["dol_close"]) * sign, 0)
                    self.assertLessEqual(datetime.fromisoformat(a["known_ny"]),
                                         datetime.fromisoformat(row["candidate_close_ny"]))

    def test_equal_prices_share_a_rank(self):
        first, second = self.report[:2]
        self.assertEqual(first["dol_next_source"], "Session H + 15m H")
        self.assertEqual(first["dol_next_level"], 20060)
        self.assertEqual(first["dol_next_distance"], 36)
        self.assertEqual(audit(first, "PDH")["rank"], 3)
        self.assertEqual(second["dol_source"], "Session L + 15m L")
        self.assertEqual(second["dol_next_level"], 19978)
        self.assertEqual(second["dol_next_distance"], 48)

    def test_swing_confirmation_is_at_right_15_minute_close(self):
        self.assertEqual(audit(self.report[0], "15m H")["known_ny"][11:16], "09:15")
        self.assertEqual(audit(self.report[1], "15m L")["known_ny"][11:16], "09:15")
        self.assertEqual(audit(self.report[0], "Session H")["known_ny"][11:16], "09:30")

    def test_equal_pair_uses_wicks_and_prior_confirmation(self):
        pair = audit(self.report[0], "EQH")
        self.assertEqual((pair["price"], pair["inner"]), ("20046", "20045.75"))
        self.assertEqual(pair["known_ny"][11:16], "09:03")
        self.assertEqual(pair["known_kigali"][11:16], "15:03")
        self.assertIsNone(pair["contact_ny"])

    def test_source_opens_are_distinct_from_confirmation(self):
        row = self.report[0]
        self.assertEqual([t[11:16] for t in audit(row, "EQH")["opens_ny"]], ["08:57", "09:01"])
        self.assertEqual(audit(row, "15m H")["opens_ny"][0][11:16], "08:45")
        self.assertEqual(audit(row, "Session H")["opens_kigali"][0][11:16], "14:48")
        self.assertEqual(audit(row, "PDH")["opens_ny"][0][:10], "2026-07-13")
        self.assertEqual(audit(self.report[3], "PDL")["opens_ny"], [])

    def test_distance_uses_actual_breaker_hold_not_fvg_retest(self):
        first = self.history.annotate(BREAKERS, "report")[0]
        self.assertEqual(first["dol_close"], first["hold_price"])
        self.assertEqual((first["dol_close"], first["dol_distance"]), (20026, 20))
        self.assertNotEqual(first["dol_distance"], self.report[0]["dol_distance"])

    def test_no_target_filter_is_optional_on_both_models(self):
        for rows in (SETUPS, BREAKERS):
            filtered = self.history.annotate(rows, "require")
            self.assertEqual(len(filtered), 3)
            self.assertTrue(all(x["dol_level"] is not None for x in filtered))
            self.assertEqual(len(self.history.annotate(rows, "report")), 4)
        self.assertEqual(audit(self.report[-1], "PDL")["state"], "incomplete_range")
        self.assertIsNone(self.report[-1]["dol_source"])

    def test_swept_eql_is_not_the_opposing_objective(self):
        pools = list(replay_liquidity(DATA, **WINDOW))
        for rows in (SETUPS, BREAKERS):
            matches = match_sweeps(rows, pools, "require")
            selected = self.history.annotate(matches, "require")
            self.assertEqual(len(selected), 3)
            self.assertEqual((selected[0]["eq_kind"], selected[0]["dol_source"]), ("EQL", "EQH"))

    def test_existing_breaker_filter_is_narrower_in_these_examples(self):
        older = list(replay_breakers(DATA, require_draw=True, **WINDOW))
        self.assertEqual(len(older), 2)
        fallback = self.history.annotate(BREAKERS, "require")[-1]
        self.assertEqual((fallback["draw_status"], fallback["dol_source"]), ("reached", "PDH"))

    def test_future_candles_cannot_rewrite_a_frozen_map(self):
        for row in SETUPS + BREAKERS:
            end = datetime.fromisoformat(row["candidate_close_ny"])
            prefix = [b for b in DATA if b.opened < end]
            expected = self.history.snapshot(row)
            self.assertEqual(history(prefix).snapshot(row), expected)
            after = replace(prefix[-1], opened=prefix[-1].opened + STEP, high=D(30000), low=D(1))
            self.assertEqual(history(prefix + [after]).snapshot(row), expected)

    def test_exact_contact_in_decision_candle_retires_band(self):
        for high in ("20045.75", "20046"):
            row = history(adjusted(FIRST, -1, high=high)).snapshot(SETUPS[0])
            self.assertEqual(row["dol_level"], 20060)
            eq = audit(row, "EQH")
            self.assertEqual(eq["state"], "touched")
            self.assertEqual(eq["contact_ny"][11:16], "09:35")
        almost = history(adjusted(FIRST, -1, high="20045.74")).snapshot(SETUPS[0])
        self.assertEqual(almost["dol_level"], 20046)

    def test_gap_past_level_is_not_described_as_trade_at_price(self):
        bars = adjusted(FIRST, -1, low=20047, open=20048, close=20049, high=20050)
        row = history(bars).snapshot(SETUPS[0])
        self.assertEqual(audit(row, "EQH")["state"], "passed")
        self.assertEqual(row["dol_level"], 20060)

    def test_fresh_15m_level_can_be_removed_before_the_raid(self):
        row = history(adjusted(FIRST, -10, high=20060)).snapshot(SETUPS[0])
        self.assertEqual(audit(row, "15m H")["state"], "touched")
        self.assertEqual(audit(row, "Session H")["state"], "eligible")

    def test_touched_low_and_confirmed_high_use_right_seasonal_clock(self):
        low = audit(self.report[1], "EQL")
        self.assertEqual(low["state"], "touched")
        self.assertEqual(low["contact_kigali"][11:16], "15:34")
        swing = audit(self.report[2], "15m H")
        self.assertEqual(swing["contact_kigali"][11:16], "16:34")
        self.assertEqual(swing["known_kigali"][11:16], "16:15")

    def test_an_incomplete_previous_weekday_is_never_a_source(self):
        for policy in ("strict", "observed"):
            row = history(FIRST[1:], settings=Settings(coverage=policy)).snapshot(SETUPS[0])
            self.assertEqual(audit(row, "PDH")["state"], "incomplete_range")
            self.assertEqual(row["dol_count"], 2)

    def test_gap_after_previous_close_requires_explicit_observed_mode(self):
        missing = FIRST[:500] + FIRST[501:]
        strict = history(missing).snapshot(SETUPS[0])
        self.assertEqual(audit(strict, "PDH")["state"], "history_gap")
        relaxed = history(missing, settings=Settings(coverage="observed")).snapshot(SETUPS[0])
        pdh = audit(relaxed, "PDH")
        self.assertTrue(pdh["partial"])
        self.assertEqual(pdh["rank"], 3)

    def test_observed_policy_still_uses_available_overnight_prices(self):
        missing = FIRST[:500] + FIRST[501:]
        row = history(adjusted(missing, 430, high=20082),
                      settings=Settings(coverage="observed")).snapshot(SETUPS[0])
        self.assertEqual(audit(row, "PDH")["state"], "touched")
        self.assertEqual(audit(row, "PDH")["contact_ny"][11:16], "16:41")

    def test_reference_day_is_previous_weekday_not_previous_file_date(self):
        self.assertEqual(previous_weekday(date(2026, 12, 14)), date(2026, 12, 11))
        self.assertEqual(previous_weekday(date(2026, 7, 14)), date(2026, 7, 13))
        self.assertEqual(audit(self.report[0], "PDH")["known_ny"][:16], "2026-07-13T16:00")

    def test_reference_range_must_have_closed(self):
        late = Settings(time(9), time(10))
        row = history(FIRST, settings=late).snapshot(SETUPS[0])
        self.assertEqual(audit(row, "Session H")["state"], "not_closed")
        self.assertIsNone(audit(row, "Session H")["price"])
        short = history(FIRST[-50:]).snapshot(SETUPS[0])
        self.assertEqual(audit(short, "Session H")["state"], "incomplete_range")

    def test_exact_pair_setting_can_change_nearest_target(self):
        row = history(FIRST, rules=Rules(tolerance=D(0))).snapshot(SETUPS[0])
        self.assertEqual((row["dol_count"], row["dol_level"]), (2, 20060))
        self.assertEqual(audit(row, "EQH")["state"], "absent")

    def test_three_and_five_minute_reference_windows(self):
        for minutes in (3, 5):
            bars = []
            for i in range(1380, 1440, minutes):
                part = FIRST[i:i+minutes]
                bars.append(replace(part[0], high=max(b.high for b in part),
                                    low=min(b.low for b in part), close=part[-1].close))
            bars.append(replace(FIRST[-1], opened=FIRST[-5].opened))
            close = (bars[-1].opened + minutes*STEP).isoformat()
            sample = dict(SETUPS[0], candidate_close_ny=close, sweep_close_ny=close,
                          opposing_15m_at_sweep=None)
            row = History(bars, minutes, NY, KIGALI).snapshot(sample)
            self.assertEqual(audit(row, "Session H")["price"], "20060")
            self.assertEqual(audit(row, "Session H")["state"], "eligible")

    def test_reject_invalid_input_or_missing_setup_bar(self):
        for settings in (Settings(time(10), time(9)), Settings(coverage="other"),
                         Settings(time(8, 30, 5), time(9))):
            with self.assertRaises(ValueError):
                history(FIRST, settings=settings)
        with self.assertRaises(ValueError):
            history(FIRST[:-1]).snapshot(SETUPS[0])
        with self.assertRaises(ValueError):
            history(FIRST[:-3] + FIRST[-2:]).snapshot(SETUPS[0])
        with self.assertRaises(ValueError):
            history(FIRST[:2] + FIRST[:1])
        with self.assertRaises(ValueError):
            self.history.annotate(SETUPS, "any")

    def test_chart_cutoff_and_safe_symbol(self):
        for case in chart_data(DATA, self.report, 1, NY, KIGALI):
            self.assertEqual(case["bars"][-1]["end"][0], case["row"]["candidate_close_ny"][11:16])
            self.assertEqual(case["pos"]["end"] + 1, len(case["bars"]))
        symbol = "</script><script>throw 42</script>"
        page = render(DATA, self.report, 1, NY, KIGALI, symbol, "dol", False)
        self.assertNotIn(symbol, page)
        self.assertNotIn("__REVIEW_DATA__", page)
        self.assertIn("Draw on Liquidity", page)

    def test_trace_explains_why_a_candidate_was_filtered(self):
        messages = []
        self.assertFalse(self.history.annotate(SETUPS[-1:], "require", messages.append))
        self.assertIn("incomplete_range", " ".join(messages))
        self.assertIn("touched", " ".join(messages))


if __name__ == "__main__":
    unittest.main()
