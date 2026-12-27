"""Trade planning uses frozen reports, instrument units and no assumed future candles."""
import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory

from chart import render
from dol import History
from scan import NY, KIGALI
from test_dol import DATA, BREAKERS, SETUPS
from trade_plan import DEMO_PROFILE, FIELDS, Profile, annotate, plan, split_steps

P = Profile.read(DEMO_PROFILE, "DEMO")
HISTORY = History(DATA, 1, NY, KIGALI)
ROWS = HISTORY.annotate(SETUPS, "report")
BROWS = HISTORY.annotate(BREAKERS, "report")
A, B, C, REJECT = ROWS


def run(row=A, **changes):
    p = replace(P, **changes)
    anchor = D(20000 if row["direction"] == "bullish" else 20055)
    return plan(row, anchor, p)


class PlanTests(unittest.TestCase):
    def test_long_and_budget(self):
        x = run()
        self.assertEqual(set(x), set(FIELDS))
        self.assertEqual(x["plan_status"], "planned")
        self.assertEqual((x["entry_price"], x["stop_price"], x["stop_ticks"]), (20024, D("19999.5"), 98))
        self.assertEqual((x["risk_budget"], x["loss_per_lot"], x["plan_lots"]), (50, 125, D(".40")))
        self.assertEqual(x["plan_risk"], 50)
        self.assertEqual((x["net_if_all"], x["net_r"]), (D("65.80"), D("1.316")))

    def test_ladder_and_distinct_prices(self):
        x = run()
        self.assertEqual([x[f"tp{i}_lots"] for i in (1, 2, 3)], [D(".20"), D(".12"), D(".08")])
        self.assertEqual([x[f"tp{i}_price"] for i in (1, 2, 3)], [20046, 20060, 20082])
        self.assertEqual(x["tp2_source"], "Session H + 15m H")
        self.assertEqual((x["tp1_net"], x["tp1_r"]), (D("21.5"), D("0.86")))

    def test_short_round_down_and_merge(self):
        x = run(B)
        self.assertEqual((x["stop_price"], x["stop_ticks"]), (D("20055.5"), 118))
        self.assertEqual((x["plan_lots"], x["plan_risk"]), (D(".33"), D("49.50")))
        self.assertEqual((x["tp1_lots"], x["tp2_lots"]), (D(".17"), D(".16")))
        self.assertIsNone(x["tp3_lots"])
        self.assertLess(x["tp2_price"], x["tp1_price"])

    def test_scenarios_conserve_lots_and_costs(self):
        x = run()
        paths = json.loads(x["scenarios"], parse_float=D)
        self.assertEqual([D(v["net"]) for v in paths], [D(-50), D("-3.5"), D("32.8"), D("65.8")])
        for k, v in enumerate(paths):
            reached = sum(x[f"tp{i}_lots"] for i in range(1, k+1))
            self.assertEqual(reached + D(v["remaining"]), x["plan_lots"])
            self.assertEqual(D(v["net"]), D(v["realized"]) + D(v["stop_loss"]))
        self.assertEqual(D(paths[0]["r"]), -1)
        self.assertEqual(D(paths[-1]["r"]), x["net_r"])

    def test_one_target_uses_full_volume(self):
        x = run(C)
        self.assertEqual(x["tp1_lots"], x["plan_lots"])
        self.assertIsNone(x["tp2_price"])
        self.assertEqual(len(json.loads(x["scenarios"])), 2)

    def test_no_target_and_filter(self):
        x = run(REJECT)
        self.assertEqual((x["plan_status"], x["plan_lots"], x["plan_risk"]), ("no_target", 0, 0))
        for candidates in (ROWS, BROWS):
            self.assertEqual(len(annotate(DATA, candidates, 1, P, mode="require")), 3)
            self.assertEqual(len(annotate(DATA, candidates, 1, P, mode="report")), 4)
            self.assertNotIn("plan_status", candidates[0])

    def test_partial_or_late_evidence_must_not_be_used(self):
        for change in (dict(partial=True), dict(known_ny="2027-01-01T00:00:00+00:00"),
                       dict(state="touched"), dict(rank=None)):
            audit = [dict(i, **change) for i in json.loads(A["dol_audit"])]
            self.assertEqual(run(dict(A, dol_audit=json.dumps(audit)))["plan_status"], "no_target")

    def test_duplicate_dol_price_can_have_one_verified_source(self):
        audit = json.loads(A["dol_audit"])
        for item in audit:
            if item["source"] == "Session H":
                item["partial"] = True
        x = run(dict(A, dol_audit=json.dumps(audit)))
        self.assertEqual(x["tp2_source"], "15m H")

    def test_entry_midpoints_for_each_model(self):
        for rows, expected in [(ROWS, [20015, 20034]), (BROWS, [D("20022.5"), D("20032.5")])]:
            x = annotate(DATA, rows, 1, P, entry="midpoint")
            self.assertEqual([v["entry_price"] for v in x[:2]], expected)
            self.assertTrue(all(v["entry_basis"] == "midpoint" for v in x))
            self.assertIn("retracement", x[0]["plan_note"])

    def test_midpoint_rounds_away_from_current_price(self):
        x = plan(dict(A, gap_midpoint=D("20015.125")), D(20000), P, "midpoint")
        y = plan(dict(B, gap_midpoint=D("20033.875")), D(20055), P, "midpoint")
        self.assertEqual((x["entry_price"], y["entry_price"]), (20015, 20034))

    def test_midpoint_must_require_a_later_pullback(self):
        for mid, code in ((D(20024), "no_pullback"), (D(20025), "no_pullback"),
                          (None, "no_midpoint"), (D(19998), "bad_stop")):
            x = plan(dict(A, gap_midpoint=mid), D(20000), P, "midpoint")
            self.assertEqual(x["plan_status"], code)
            self.assertEqual(x["plan_lots"], 0)

    def test_cap_and_below_minimum(self):
        x = run(volume_max=D(".08"))
        self.assertEqual(x["plan_lots"], D(".08"))
        self.assertIn("capped", x["plan_note"])
        small = run(equity=D("249.99"))
        self.assertEqual(small["plan_status"], "below_minimum")
        self.assertEqual(small["plan_lots"], 0)
        exact = run(equity=250, min_r=0)
        self.assertEqual((exact["plan_lots"], exact["exit_count"]), (D(".01"), 1))

    def test_combined_reward_is_rechecked_after_an_exit_merge(self):
        x = run(equity=250)
        self.assertEqual(x["plan_status"], "below_min_r")
        self.assertIn("only 1 of 3", x["plan_note"])
        self.assertIn("0.860000R", x["plan_note"])
        self.assertEqual(x["plan_lots"], 0)

    def test_integer_and_nonstandard_size_increments(self):
        for increment, expected in [(D(".03"), D(".39")), (D(".10"), D(".40"))]:
            x = run(volume_step=increment, volume_min=increment, volume_max=increment*100)
            self.assertEqual(x["plan_lots"], expected)
            self.assertEqual(x["plan_lots"] % increment, 0)
        x = run(equity=25000, volume_min=1, volume_step=1, min_r=0)
        self.assertEqual((x["plan_lots"], x["exit_count"]), (1, 1))

    def test_asymmetric_tick_values_and_costs(self):
        x = run(tick_value_loss=D("2.5"), tick_value_profit=2)
        self.assertEqual(x["loss_per_lot"], D("247.5"))
        self.assertEqual(x["tp1_net"], (D(88)*2-D("2.50"))*x["tp1_lots"])
        self.assertEqual(run(round_trip_cost_per_lot=110)["plan_status"], "costs")
        self.assertEqual(run(round_trip_cost_per_lot=0)["loss_per_lot"], D("122.5"))

    def test_threshold_uses_unrounded_combined_reward(self):
        self.assertEqual(run(min_r=D("1.316"))["plan_status"], "planned")
        x = run(min_r=D("1.31600001"))
        self.assertEqual(x["plan_status"], "below_min_r")
        self.assertEqual(x["plan_lots"], 0)
        self.assertEqual(x["scenarios"], "[]")
        self.assertIsNone(x["tp1_price"])
        self.assertEqual(run(exit_weights=(100,))["plan_status"], "below_min_r")

    def test_tick_grid_mismatch_excludes(self):
        self.assertEqual(run(tick_size=D(5))["plan_status"], "price_grid")
        self.assertEqual(run(tick_size=D(4))["plan_status"], "price_grid")
        self.assertEqual(plan(A, D("19999.99"), P)["plan_status"], "price_grid")

    def test_stop_uses_the_entire_window_including_decision(self):
        index = next(i for i,b in enumerate(DATA)
                     if b.opened + timedelta(minutes=1) == datetime.fromisoformat(A["candidate_close_ny"]))
        changed = list(DATA)
        changed[index] = replace(DATA[index], low=D("19997.25"))
        result, = annotate(changed, [A], 1, P)
        self.assertEqual(result["stop_price"], D("19996.75"))
        self.assertLess(result["plan_lots"], run()["plan_lots"])
        with self.assertRaises(ValueError):
            annotate(changed[:index-1] + changed[index:], [A], 1, P)

    def test_results_independent_of_later_candles(self):
        for r in ROWS + BROWS:
            cut = datetime.fromisoformat(r["candidate_close_ny"])
            prefix = [b for b in DATA if b.opened < cut]
            future = replace(prefix[-1], opened=cut, high=D(90000), low=D(1))
            self.assertEqual(annotate(prefix, [r], 1, P), annotate(prefix+[future], [r], 1, P))

    def test_no_profile_or_history_mismatch(self):
        with self.assertRaises(ValueError):
            plan(dict(A, symbol="OTHER"), D(20000), P)
        with self.assertRaises(ValueError):
            annotate(DATA, [dict(A, dol_close=D(20025))], 1, P)
        with self.assertRaises(ValueError):
            Profile.read(DEMO_PROFILE, "OTHER")

    def test_price_sizes_and_weights_invariants(self):
        for weights in ((100,), (50, 50), (50, 30, 20), (1, 1, 98), (20, 30, 50)):
            for minimum in (1, 2, 7):
                for steps in range(minimum, 110):
                    for count in (1, 2, 3):
                        sizes = split_steps(steps, minimum, weights, count)
                        self.assertEqual(sum(sizes), steps)
                        self.assertGreaterEqual(min(sizes), minimum)
                        self.assertLessEqual(len(sizes), min(count, len(weights)))

    def test_multiple_equities_never_exceed_budget(self):
        for equity in (10, 250, 1000, 4999, 10000, 123456, 900000):
            for pct in (D(".1"), D(".25"), D(".5"), D("1.5")):
                for a in (A, B, C):
                    x = run(a, equity=equity, risk_percent=pct, min_r=0)
                    self.assertLessEqual(x["plan_risk"], D(equity)*pct/100)
                    self.assertLessEqual(x["plan_lots"], P.volume_max)
                    if x["plan_status"] == "planned":
                        self.assertEqual(x["plan_risk"], x["loss_per_lot"] * x["plan_lots"])

    def test_profile_rejects_unsafe_values(self):
        for settings in (dict(currency="usd"), dict(tick_size=0), dict(risk_percent=101),
                         dict(risk_percent=0), dict(equity=D("NaN")), dict(tick_value_loss=-2),
                         dict(tick_value_profit=0), dict(volume_min=D(".015")), dict(volume_step=0),
                         dict(volume_max=D(".001")), dict(buffer_ticks=True), dict(buffer_ticks=0),
                         dict(min_r=-1), dict(round_trip_cost_per_lot=-1), dict(exit_weights=[10, 0, 90]),
                         dict(exit_weights=[20, 50]), dict(exit_weights=(20, 30, 25, 25))):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                replace(P, **settings)

    def test_json_profile_schema_and_overrides(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"profile.json"
            demo = DEMO_PROFILE.read_text(encoding="utf-8")
            for content in ('{"equity": 10, "equity": 20}', '{}', '[]', demo.replace('"equity"', '"equty"')):
                path.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError):
                    Profile.read(path, "DEMO")
            path.write_text(demo.replace("DEMO", "TEST"), encoding="utf-8")
            custom = Profile.read(path, "TEST", equity=2000, risk_percent=D(".3"), buffer_ticks=3)
            self.assertEqual((custom.equity, custom.risk_percent, custom.buffer_ticks), (2000, D(".3"), 3))

    def test_plan_html_is_safe_and_self_contained(self):
        symbol = "</script><script>alert(1)</script>"
        for rows in ([], annotate(DATA, ROWS, 1, P)):
            page = render(DATA, rows, 1, NY, KIGALI, symbol, "plan", True)
            self.assertIn("Trade planner", page)
            self.assertNotIn("__REVIEW_DATA__", page)
            self.assertNotIn(symbol, page)
            self.assertNotIn("<script src=", page)


if __name__ == "__main__":
    unittest.main()
