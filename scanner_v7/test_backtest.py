"""Version 7 invariant tests, including the end-to-end fictional casebook."""
import json
import unittest
from copy import deepcopy
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal as D

import backtest as bt
from compare_runs import comparison
from dol import History
from ict2022 import replay_2022
from scan import NY, KIGALI, load_candles
from strategy import Candle
from trade_plan import DEMO_PROFILE, Profile, annotate

P = Profile.read(DEMO_PROFILE, "DEMO")
STEP = timedelta(minutes=1)
AT = datetime(2026, 7, 14, 13, 35, tzinfo=timezone.utc)
QUIET = (100, 103, 98, 102)
TP1 = (100, 111, 97, 106)
ALL = (100, 135, 96, 120)
LOSS = (100, 103, 89, 91)


def plan(at=AT, short=False, midpoint=False):
    sign = -1 if short else 1
    r = dict(symbol=P.symbol, currency=P.currency, candidate_close_ny=bt.stamp(at, NY),
             candidate_close_kigali=bt.stamp(at, KIGALI), direction="bearish" if short else "bullish",
             entry_basis="midpoint" if midpoint else "close", entry_price=D(100), stop_price=D(100-10*sign),
             plan_lots=D(1), risk_budget=D(11), plan_risk=D(11), exit_count=3, plan_status="planned",
             tick_size=D(1), tick_value_loss=D(1), tick_value_profit=D(1), round_trip_cost_per_lot=D(1))
    for i, volume in enumerate((".5", ".3", ".2"), 1):
        r.update({f"tp{i}_price":D(100+sign*i*10), f"tp{i}_lots":D(volume), f"tp{i}_source":"fixture"})
    return r


def run_bars(values, plans=None, rules=bt.Rules(), as_of=None, skip=None):
    candles = [Candle(AT-STEP, *map(D, (99, 155, 60, 100)))]
    candles += [Candle(AT+i*STEP, *map(D, bar)) for i, bar in enumerate(values) if i != skip]
    return bt.replay(candles, plans if plans is not None else [plan()], rules=rules, profile=P,
                     as_of=as_of or AT+len(values)*STEP, ny=NY, kigali=KIGALI)


def first(*bars, policy=0, **kw):
    return run_bars(bars, **kw)[policy]["records"][0]


class FillTests(unittest.TestCase):
    def test_extremes_on_the_signal_bar_cannot_execute(self):
        r = first()
        self.assertEqual((r["status"], r["events"], r["net"]), ("incomplete", [], None))

    def test_unclosed_candle_is_invisible(self):
        r = first(QUIET, ALL, as_of=AT+STEP+timedelta(seconds=59))
        self.assertEqual(r, first(QUIET))
        self.assertFalse(run_bars([ALL], as_of=AT-timedelta(seconds=1))[0]["records"])

    def test_next_open_not_previous_close(self):
        r = first((102, 103, 90, 91))
        self.assertEqual((r["fill_price"], r["fill_risk"], r["net"]), (102, 13, -13))
        self.assertEqual(r["fill_bar_ny"], r["signal_ny"])

    def test_gap_to_either_boundary_before_entry(self):
        for op in (89, 90, 110, 112):
            r = first((op, op+1, op-1, op))
            self.assertEqual((r["status"], r["fill_price"]), ("missed", None))

    def test_partial_exits_and_costs(self):
        r = first(ALL)
        self.assertEqual((r["reached"], r["gross"], r["costs"], r["remaining"], r["net"]), (3, 17, 1, 0, 16))
        self.assertEqual(sum(e["net"] or 0 for e in r["events"]), r["net"])
        self.assertEqual(r["net_r"], D("1.454545"))

    def test_short_symmetry(self):
        r = first((100, 101, 69, 80), plans=[plan(short=True)])
        self.assertEqual((r["reason"], r["net"]), ("targets", 16))

    def test_profit_and_loss_have_independent_tick_values(self):
        r = first(TP1, LOSS, plans=[dict(plan(), tick_value_loss=D(2), tick_value_profit=D(3))])
        self.assertEqual((r["net"], r["fill_risk"]), (4, 21))

    def test_adverse_gap_is_paid_at_open(self):
        r = first(QUIET, (77, 125, 75, 107))
        self.assertEqual((r["reason"], r["net"], r["ambiguous"]), ("gap_stop", -24, 0))

    def test_short_adverse_gap(self):
        r = first(QUIET, (120, 121, 85, 120), plans=[plan(short=True)])
        self.assertEqual((r["reason"], r["net"]), ("gap_stop", -21))

    def test_opening_targets_precede_adverse_wick(self):
        r = first(QUIET, (125, 127, 87, 110))
        self.assertEqual((r["reached"], r["net"], r["ambiguous"]), (2, 8, 0))

    def test_collision_uses_stop(self):
        r = first((100, 131, 89, 123))
        self.assertEqual((r["reached"], r["ambiguous"], r["net"]), (0, 1, -11))
        self.assertEqual(r["events"][-2]["action"], "stop_first")

    def test_break_even_begins_after_tp1_candle(self):
        fixed, moved = run_bars([TP1, LOSS])
        a, b = (x["records"][0] for x in (fixed, moved))
        self.assertEqual((a["net"], b["net"]), (-1, 4))
        self.assertEqual([e["bar"] for e in b["events"]], [1, 1, 1, 2])
        self.assertEqual(b["events"][-1]["net"], D("-.5"))

    def test_break_even_uses_fill_not_reference(self):
        r = first((102, 111, 100, 107), (108, 109, 101, 102), policy=1)
        self.assertEqual((r["events"][-1]["price"], r["net"]), (102, 3))

    def test_midpoint_retracement_and_uncertain_wick(self):
        r = first((105, 113, 99, 104), LOSS, plans=[plan(midpoint=True)])
        self.assertEqual((r["fill_price"], r["ambiguous"], r["reached"], r["net"]), (100, 1, 0, -11))

    def test_midpoint_guaranteed_close(self):
        r = first((105, 116, 99, 112), LOSS, plans=[plan(midpoint=True)])
        self.assertEqual((r["reached"], r["net"], r["ambiguous"]), (1, -1, 0))

    def test_midpoint_expiry_and_missed_target(self):
        opts = dict(plans=[plan(midpoint=True)], rules=bt.Rules(wait=1))
        self.assertEqual(first((105, 106, 101, 105), ALL, **opts)["status"], "expired")
        self.assertEqual(first((105, 110, 101, 105), ALL, **opts)["status"], "missed")

    def test_midpoint_favorable_open_improves_limit(self):
        r = first((98, 101, 95, 99), ALL, plans=[plan(midpoint=True)])
        self.assertEqual((r["fill_price"], r["net"]), (98, 18))

    def test_deadline_includes_waiting_candles(self):
        r = first((105, 106, 101, 105), QUIET, ALL, plans=[plan(midpoint=True)], rules=bt.Rules(horizon=2))
        self.assertEqual((r["reason"], r["net"], r["observed_bars"]), ("time_exit", 1, 2))

    def test_session_close(self):
        r = first(QUIET, ALL, rules=bt.Rules(end=time(9, 36)))
        self.assertEqual((r["reason"], r["net"]), ("session_end", 1))
        self.assertEqual(first(ALL, rules=bt.Rules(end=time(9, 35)))["status"], "no_window")

    def test_gap_in_history_does_not_jump_to_target(self):
        r = first(QUIET, QUIET, ALL, skip=1)
        self.assertEqual((r["status"], r["reason"], r["net"]), ("incomplete", "Missing candle", None))

    def test_incomplete_partial_excluded(self):
        run = run_bars([TP1])[0]
        self.assertEqual(run["records"][0]["booked"], D("4.5"))
        self.assertEqual((run["stats"]["net"], run["stats"]["tp1"]["hits"]), (0, 0))

    def test_overlap_and_new_setup_at_exit_close(self):
        r = run_bars([QUIET, ALL, LOSS], [plan(AT+i*STEP) for i in range(3)])[0]
        self.assertEqual([row["status"] for row in r["records"]], ["closed", "overlap", "closed"])

    def test_pending_limit_blocks_other_entry(self):
        r = run_bars([(105, 106, 101, 105), QUIET, LOSS], [plan(midpoint=True), plan(AT+STEP)])[0]
        self.assertEqual(r["records"][1]["status"], "overlap")

    def test_wrong_grid_profile_and_clock(self):
        with self.assertRaises(ValueError):
            first((100, "101.2", 99, 101))
        with self.assertRaises(ValueError):
            first(ALL, plans=[dict(plan(), symbol="OTHER")])
        with self.assertRaises(ValueError):
            first(ALL, plans=[plan(AT+timedelta(seconds=1))])
        with self.assertRaises(ValueError):
            bt.Rules(minutes=5, end=time(10, 59))

    def test_sequence_statistics_and_flat(self):
        outcomes = [ALL, LOSS, LOSS, (100, 102, 99, 101), LOSS]
        r = run_bars(outcomes, [plan(AT+i*STEP) for i in range(5)], bt.Rules(horizon=1))[0]["stats"]
        self.assertEqual((r["wins"], r["losses"], r["flat"], r["win_pct"]), (1, 3, 1, 20))
        self.assertEqual((r["net"], r["max_drawdown"], r["max_loss_streak"]), (-17, 33, 2))
        self.assertEqual((r["profit_factor"], r["expectancy"]), (D("0.484848"), D("-3.4")))

    def test_empty_and_no_losses(self):
        s = run_bars([], [])[0]["stats"]
        self.assertIsNone(s["win_pct"])
        self.assertIsNone(s["expectancy_r"])
        self.assertIsNone(run_bars([ALL])[0]["stats"]["profit_factor"])


def pipeline(candles):
    end = candles[-1].opened + STEP
    raw = replay_2022(candles, as_of=end, ny=NY, kigali=KIGALI)
    rows = [dict(hit, symbol="DEMO") for hit in raw]
    decorated = History(candles, 1, NY, KIGALI).annotate(rows, "report")
    plans = annotate(candles, decorated, 1, P)
    return plans, bt.replay(candles, plans, rules=bt.Rules(), profile=P, as_of=end, ny=NY, kigali=KIGALI)


class CasebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = list(load_candles(bt.EXAMPLES))
        cls.plans, cls.runs = pipeline(cls.data)

    def test_append_future_cannot_rewrite_first_plan_or_exit(self):
        end = datetime.fromisoformat(self.plans[0]["candidate_close_ny"])
        cut = next(i for i,b in enumerate(self.data) if b.opened == end)
        earlier, pending = pipeline(self.data[:cut])
        self.assertEqual(earlier, self.plans[:1])
        self.assertEqual(pending[0]["records"][0]["status"], "incomplete")
        closed = pipeline(self.data[:cut+6])[1]
        for a, b in zip(closed, self.runs):
            self.assertEqual(a["records"], b["records"][:1])

    def test_replay_totals(self):
        a, b = [r["stats"] for r in self.runs]
        self.assertEqual((a["signals"], a["closed"], a["statuses"]["rejected"]), (9, 8, 1))
        self.assertEqual((a["net"], b["net"]), (D("172.15"), D("165.65")))
        self.assertEqual((a["win_pct"], b["win_pct"]), (D("62.5"), D("75")))
        self.assertEqual((a["max_drawdown"], a["ambiguous_bars"], a["loss_over_budget"]), (107, 1, 1))
        self.assertEqual((a["tp2"]["hits"], b["tp2"]["hits"], b["tp2"]["eligible"]), (3, 2, 7))

    def test_page_escapes_untrusted_label(self):
        hostile = "</script><script>bad()</script>"
        page = bt.render(dict(settings=dict(minutes=1), symbol=hostile), self.runs, self.data, NY, KIGALI)
        self.assertNotIn(hostile, page)
        self.assertNotIn("__REVIEW_DATA__", page)

    def summaries(self):
        settings = dict(model="2022", minutes=1)
        a = json.loads(bt.serialize(dict(schema=bt.SCHEMA, symbol="DEMO", currency=P.currency,
            profile=vars(P), settings=settings, demo=True, bar_count=len(self.data), first_open="a",
            last_close="b", timeline_sha256="abc", runs={r["policy"]:r["stats"] for r in self.runs})))
        b = deepcopy(a)
        b["symbol"] = b["profile"]["symbol"] = "SECOND"
        return a, b

    def test_independent_rows_and_time_coverage(self):
        a,b = self.summaries()
        self.assertEqual(len(comparison([a,b])), 4)
        b["timeline_sha256"] = "changed"
        self.assertTrue(all(not r["same_candle_times"] for r in comparison([a,b])))

    def test_refuse_dissimilar_settings_and_repeated_symbol(self):
        a,b = self.summaries()
        for x in [a, dict(b, demo=False), dict(b, settings={}), dict(b, runs={}),
                  dict(b, profile=dict(b["profile"], risk_percent="0.65"))]:
            with self.assertRaises(ValueError):
                comparison([a,x])


if __name__ == "__main__":
    unittest.main()
