"""Coverage, selection, causality and export checks for milestone 8."""
import csv
import json
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import backtest as bt
from compare_runs import comparison
import make_validation_demo
from scan import NY, UTC, load_candles
from trade_plan import Profile, DEMO_PROFILE
import validate as cli
import validation as v

AS_OF = datetime(2027,1,1,tzinfo=UTC)
PROFILE = Profile.read(DEMO_PROFILE, "DEMO")
BARS = list(load_candles(cli.DEMO))
TRIALS = v.grid(setups=("core","aligned"), windows=("08:30-11:00",), stops=("fixed",))
DESIGN = v.Design(min_trades=4)
DAYS = [date(2026,10,1)+timedelta(days=n) for n in range(30)]


def history(bars=BARS,cutoff=AS_OF):
    return v.History(bars,TRIALS,PROFILE,DESIGN,cutoff)


def run(bars=BARS, trials=TRIALS, design=DESIGN):
    return v.validate(bars,trials,PROFILE,design,cutoff=AS_OF,demo=True)


class CalendarTests(unittest.TestCase):
    def test_full_grid_and_immutable_flag_order(self):
        self.assertEqual(len(v.grid()),48)
        self.assertEqual(len(v.grid(entries=("close","midpoint"))),96)
        self.assertEqual(v.grid()[0].key,"core/08:30-11:00/close/fixed")
        self.assertIn("--require-overlap",v.grid()[-1].info()["flags"])

    def test_bad_window_or_axis(self):
        for args in (dict(setups=()),dict(setups=("bogus",)),dict(windows=("10:00-09:30",)),
                     dict(minutes=3,windows=("09:31-10:00",)),dict(windows=("09:30Z-11:00",)),
                     dict(entries=("close","close")),dict(stops=("wrong",)),dict(minutes=2)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                v.grid(**args)

    def test_invalid_design(self):
        for args in (dict(min_trades=0),dict(min_test=0),dict(folds=0),dict(test_days=-1),
                     dict(test_from=DAYS[1]),dict(folds=1,test_from=DAYS[1],test_days=2),
                     dict(objective="win_pct"),dict(horizon=0),dict(factor=D("NaN"))):
            with self.subTest(args=args), self.assertRaises(ValueError):
                v.Design(**args)

    def test_no_overlap_and_every_test_day_once(self):
        blocks=v.partitions(DAYS,DESIGN)
        self.assertEqual([(len(a),len(b)) for a,b in blocks],[(12,6),(18,6),(24,6)])
        self.assertEqual([d for _,test in blocks for d in test],DAYS[12:])
        for a,b in blocks:
            self.assertLess(max(a),min(b))

    def test_explicit_holdout_between_available_dates(self):
        train,test=v.partitions(DAYS[:9]+DAYS[12:],v.Design(folds=1,test_from=DAYS[10]))[0]
        self.assertEqual(train,DAYS[:9])
        self.assertEqual(test,DAYS[12:])

    def test_short_history_and_bad_order(self):
        for days,design in ((DAYS[:3],DESIGN),(DAYS[::-1],DESIGN),(DAYS,replace(DESIGN,test_days=10)),
                            (DAYS,v.Design(folds=1,test_from=DAYS[0])),
                            (DAYS,v.Design(folds=1,test_from=date(2027,1,1)))):
            with self.assertRaises(ValueError):
                v.partitions(days,design)

    def test_same_session_universe_including_no_signals(self):
        h=history()
        self.assertEqual(h.days[-1],date(2026,11,13))
        self.assertEqual((len(h.days),h.excluded,h.expected),(30,{},150))
        self.assertEqual(len(BARS),6300)

    def test_missing_minute_excludes_whole_session(self):
        h=history(BARS[:81]+BARS[82:])
        self.assertEqual(h.excluded,{"2026-10-05":149})
        self.assertEqual(len(h.days),29)
        bars,context=h.segment(h.days[:1])
        self.assertEqual(len(bars),210)
        self.assertGreater(len(context),len(bars))
        self.assertEqual(context[-1],bars[-1])

    def test_ongoing_bar_does_not_complete_window(self):
        h=history(cutoff=BARS[-1].opened+timedelta(seconds=59))
        self.assertEqual(h.ignored,1)
        self.assertEqual(h.excluded,{"2026-11-13":149})

    def test_bad_timestamp_and_off_grid(self):
        for bars in (BARS[:2][::-1],BARS[:2]+BARS[:1], [replace(BARS[0],high=D("20025.01")),BARS[1]],
                     [replace(BARS[0],opened=BARS[0].opened+timedelta(seconds=1)),BARS[1]]):
            with self.assertRaises(ValueError):
                history(bars)

    def test_demo_regenerates_exact_rows(self):
        with cli.DEMO.open(encoding="utf-8",newline="") as file:
            source=list(csv.reader(file))[1:]
        self.assertEqual(source,[list(map(str,a)) for a in make_validation_demo.mornings()])


class RankingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        h=history()
        cls.records=v.evaluate(h,h.days[:4],TRIALS)[TRIALS[0]]
        cls.loss,cls.win=cls.records[:2]

    def score(self,a,b,**options):
        return v.ranking(dict(zip(TRIALS,(a,b))),PROFILE.equity,
                         replace(DESIGN,min_trades=1,**options))

    def test_losing_and_zero_signal_trials_stay_out(self):
        table=self.score([self.loss],[])
        self.assertFalse(any(t["rank"] for t in table))
        self.assertEqual({r["reason"] for r in table},{"nonpositive score","too few trades"})

    def test_incomplete_history_disqualifies(self):
        table=self.score([self.win,dict(self.loss,status="incomplete")],[self.win])
        self.assertEqual(table[1]["reason"],"incomplete")
        self.assertEqual(table[0]["id"],TRIALS[1].key)

    def test_score_changes_selection(self):
        small=[self.win]
        large=[self.win]*3+[self.loss]
        self.assertEqual(self.score(small,large)[0]["id"],TRIALS[0].key)
        self.assertEqual(self.score(small,large,objective="net")[0]["id"],TRIALS[1].key)

    def test_ties_prefer_more_trades_then_first_config(self):
        self.assertEqual(self.score([self.win],[self.win]*2)[0]["id"],TRIALS[1].key)
        self.assertEqual(self.score([self.win],[self.win])[0]["id"],TRIALS[0].key)

    def test_ranking_does_not_rewrite_ledger(self):
        original=bt.serialize(self.records)
        self.score(self.records[::-1],self.records*2)
        self.assertEqual(original,bt.serialize(self.records))


class ForwardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result=run(trials=v.grid())

    def test_walk_forward_totals_and_flat_last_period(self):
        r=self.result
        self.assertEqual([x["selected"]["closed"] for x in r["folds"]],[2,3,0])
        self.assertEqual((r["selected"]["net"],r["baseline"]["net"],r["difference"]),
                         (71,D("169.65"),D("-98.65")))
        self.assertEqual(r["selected"]["max_drawdown"],50)
        self.assertEqual(r["baseline"]["max_drawdown"],D("99.50"))
        self.assertEqual(r["selected"]["expectancy_r"],D("0.284"))
        self.assertEqual(r["baseline"]["closed"],17)
        self.assertIn("Limited sample"," ".join(r["meta"]["warnings"]))

    def test_test_ledger_has_no_training_rows_or_duplicate_ids(self):
        for key,role in (("journal","selected"),("reference","baseline")):
            records=self.result[key]
            self.assertEqual([a["id"] for a in records],list(range(1,len(records)+1)))
            for row in records:
                block=self.result["folds"][row["fold"]-1]
                self.assertLess(block["train"]["last"],row["signal_ny"][:10])
                self.assertLessEqual(row["signal_ny"][:10],block["test"]["last"])
                trial=block["chosen"] if key=="journal" else self.result["meta"]["baseline"]
                self.assertEqual(row["trial"],trial)
            self.assertEqual(records[-1]["balance"],self.result[role]["ending"])

    def test_modify_holdout_prices_changes_only_test_scores(self):
        design=replace(DESIGN,folds=1,test_from=date(2026,11,6))
        r=run(design=design)
        changed=[replace(b,open=D(20000),high=D(20001),low=D(19999),close=D(20000))
                 if b.opened.astimezone(NY).date()>=design.test_from else b for b in BARS]
        s=run(changed,design=design)
        for key in ("training","chosen","train","test"):
            self.assertEqual(r["folds"][0][key],s["folds"][0][key])
        self.assertNotEqual(r["baseline"]["net"],s["baseline"]["net"])
        self.assertNotEqual(r["selected"]["net"],s["selected"]["net"])
        self.assertNotEqual(r["meta"]["ohlc_sha256"],s["meta"]["ohlc_sha256"])

    def test_only_locked_choice_and_baseline_evaluated_on_held_dates(self):
        trials=v.grid(setups=("core","equal","aligned"),windows=("08:30-11:00","09:30-11:00"))
        with patch.object(v,"evaluate",wraps=v.evaluate) as spy:
            r=run(trials=trials)
        self.assertEqual(len(spy.call_args_list),6)
        for i,block in enumerate(r["folds"]):
            train,test=spy.call_args_list[2*i:2*i+2]
            self.assertLess(max(train.args[1]),min(test.args[1]))
            self.assertEqual({t.key for t in test.args[2]}, {trials[0].key,block["chosen"]})

    def test_no_qualifier_never_falls_back_to_benchmark(self):
        r=run(design=replace(DESIGN,min_trades=500))
        self.assertEqual(r["journal"],[])
        self.assertEqual(r["selected"]["net"],0)
        self.assertEqual(r["baseline"]["closed"],17)
        self.assertTrue(all(f["chosen"] is None for f in r["folds"]))

    def test_ny_kigali_clocks_across_autumn_change(self):
        hours={r["signal_ny"][:10]:int(r["signal_kigali"][11:13])-int(r["signal_ny"][11:13])
               for r in self.result["reference"]}
        self.assertEqual((hours["2026-10-30"],hours["2026-11-02"]),(6,7))

    def test_same_choice_is_kept_in_separate_accounts(self):
        r=run(trials=TRIALS[:1])
        self.assertEqual(r["selected"],r["baseline"])
        self.assertEqual(r["journal"],r["reference"])
        self.assertIsNot(r["journal"][0],r["reference"][0])

    def test_export_audit_and_refuse_overwrite(self):
        with TemporaryDirectory() as temp:
            folder=Path(temp)/"report"
            cli.export(self.result,folder)
            with self.assertRaises(FileExistsError):
                cli.export(self.result,folder)
            def read_csv(filename):
                with (folder/filename).open(encoding="utf-8",newline="") as file:
                    return list(csv.DictReader(file))
            table=read_csv("Validation_Rankings.csv")
            entries=read_csv("Validation_Journal.csv")
            self.assertEqual(len(table),150)
            self.assertEqual(len(entries),22)
            self.assertEqual(sum(x["phase"]=="test" for x in table),6)
            saved=json.loads((folder/"Validation_Summary.json").read_text(encoding="utf-8"))
            self.assertEqual(saved,json.loads(bt.serialize(self.result)))
            self.assertEqual(json.loads(entries[0]["events"]),saved["journal"][0]["events"])

    def test_embedded_data_is_escaped(self):
        attack="</script><script>untrusted()</script>"
        html=cli.render(dict(self.result,meta=dict(self.result["meta"],symbol=attack)))
        self.assertNotIn(attack,html)
        self.assertNotIn("__VALIDATION__",html)
        self.assertEqual(html.count("<script"),2)
        self.assertIn(attack,json.loads(html.split('type="application/json">')[1].split("</script>")[0])["meta"]["symbol"])

    def comparison_inputs(self):
        a,b=json.loads(bt.serialize([self.result,self.result]))
        b["meta"]["symbol"]=b["meta"]["profile"]["symbol"]="DEMO_B"
        return a,b

    def test_compare_separate_symbols_and_roles(self):
        a,b=self.comparison_inputs()
        b["meta"]["timeline_sha256"]="different"
        rows=comparison([a,b])
        self.assertEqual([r["role"] for r in rows],["selected","baseline"]*2)
        self.assertTrue(all(r["test_sessions"]==18 and not r["same_candle_times"] for r in rows))
        self.assertEqual(rows[0]["net"],a["selected"]["net"])

    def test_comparison_rejects_different_dates_or_rules(self):
        for key,value in (("calendar",[]),("grid",[]),("demo",False),("symbol","DEMO"),
                          ("design",{"objective":"net"}),("baseline","other")):
            a,b=self.comparison_inputs()
            b["meta"][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                comparison([a,b])

    def test_cannot_compare_v7_and_v8(self):
        with self.assertRaises(ValueError):
            comparison([self.result,{"schema":bt.SCHEMA}])


if __name__=="__main__":
    unittest.main()
