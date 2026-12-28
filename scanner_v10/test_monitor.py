"""End-to-end confirmation, journal, failure isolation and restart tests."""
from contextlib import closing, redirect_stdout
import csv
from dataclasses import replace
from datetime import datetime,timedelta
from decimal import Decimal as D
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from live import demo,main,poll
from live_review import render
from monitor import Settings, accept, detect, events, export_bars, open_state, stored
from mt5_feed import Bridge, Frame, FeedError
from scan import NY, UTC, load_candles
from test_feed import bridge_file
from trade_plan import DEMO_PROFILE, Profile
from validate import DEMO
from validation import PRESETS, History, Design, evaluate, grid

DAY=tuple(b for b in load_candles(DEMO) if b.opened.astimezone(NY).strftime("%m%d")=="1013")
PROFILE=Profile.read(DEMO_PROFILE,"DEMO")
RULES=Settings()


def snapshot(n,seconds=2,symbol="DEMO"):
    at=DAY[n].opened
    now=at+timedelta(seconds=seconds)
    return Frame(symbol,1,"bridge","Demo-Server",7200,now,now,at,DAY[:n])


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.db=open_state(self.path/"state")
        self.addCleanup(lambda:self.db.close())

    def push(self,n,seconds=2,**kw):
        frame=snapshot(n,seconds)
        return accept(self.db,frame,frame.written,RULES,**kw)

    def test_no_alert_on_start_even_with_signal(self):
        self.assertEqual(self.push(125),("primed",[]))
        self.assertEqual(self.push(126),("advanced",[]))
        self.assertEqual(events(self.db),[])

    def test_restart_repeated_close_and_sliding_window(self):
        self.push(124)
        self.assertEqual(self.push(125)[1][0]["direction"],"bullish")
        self.db.close()
        self.db=open_state(self.path/"state")
        self.assertEqual(self.push(125),("unchanged",[]))
        next_frame=replace(snapshot(126),closed=DAY[12:126])
        self.assertEqual(accept(self.db,next_frame,next_frame.written,RULES),("advanced",[]))
        self.assertEqual(len(events(self.db)),1)
        self.assertEqual(tuple(stored(self.db,"DEMO")),DAY[:126])

    def test_duplicate_polls_never_rerun_detector(self):
        self.push(124)
        with patch("monitor.detect",wraps=detect) as scanner:
            self.push(125)
            self.push(125)
            self.push(125)
            self.assertEqual(scanner.call_count,1)

    def test_earlier_history_extends_context_once(self):
        f=replace(snapshot(123),closed=DAY[60:123])
        accept(self.db,f,f.written,RULES)
        self.push(123)
        self.assertEqual(tuple(stored(self.db,"DEMO")),DAY[:123])
        self.assertEqual(len(self.push(125)[1]),1)

    def test_late_close_and_recovery(self):
        self.push(124)
        event=self.push(130)[1][0]
        self.assertEqual((event["kind"],event["delay_seconds"]),("catchup",302))
        self.assertEqual(event["signal_ny"][11:16],"09:35")
        self.assertEqual(event["signal_kigali"][11:16],"15:35")

    def test_exact_deadline(self):
        self.push(124)
        self.assertEqual(self.push(125,30)[1][0]["kind"],"fresh")

    def test_after_deadline(self):
        self.push(124)
        self.assertEqual(self.push(125,31)[1][0]["kind"],"catchup")

    def test_catchup_does_not_use_later_prices(self):
        a=detect(DAY[:125],"DEMO",RULES,DAY[121].opened,DAY[125].opened,PROFILE)
        b=detect(DAY[:150],"DEMO",RULES,DAY[121].opened,DAY[150].opened,PROFILE)
        self.assertEqual(a,b)
        self.assertEqual(len(a),1)

    def test_interrupted_watch_reset(self):
        self.push(122)
        f=replace(snapshot(125),closed=DAY[:122]+DAY[123:125])
        self.assertEqual(accept(self.db,f,f.written,RULES),("gap",[]))
        with self.assertRaises(FeedError):
            self.push(126)

    def test_outage_longer_than_feed_window(self):
        self.push(2)
        f=replace(snapshot(125),closed=DAY[4:125])
        self.assertEqual(accept(self.db,f,f.written,RULES),("resynced",[]))

    def test_revised_candle_rejected_instead_of_rewritten(self):
        self.push(124)
        f=replace(snapshot(124),closed=(*DAY[:123],replace(DAY[123],high=DAY[123].high+1)))
        with self.assertRaises(FeedError):
            accept(self.db,f,f.written,RULES)
        self.assertEqual(tuple(stored(self.db,"DEMO")),DAY[:124])

    def test_rollback_on_scanner_failure(self):
        self.push(124)
        with patch("monitor.detect",side_effect=ValueError("test failure")):
            with self.assertRaises(ValueError):
                self.push(125)
        self.assertEqual(tuple(stored(self.db,"DEMO")),DAY[:124])
        self.assertEqual(len(self.push(125)[1]),1)

    def test_stale_and_reordered_never_advance_cursor(self):
        self.push(124)
        f=snapshot(125)
        with self.assertRaises(FeedError):
            accept(self.db,f,f.written+timedelta(seconds=40),RULES)
        with self.assertRaises(FeedError):
            self.push(120)
        self.assertEqual(len(self.push(125)[1]),1)

    def test_server_profile_and_rules_cannot_mix(self):
        self.push(124)
        f=snapshot(125)
        for invalid in (replace(f,server="Other"),replace(f,source="mt5"),replace(f,offset=0)):
            with self.assertRaises(FeedError):
                accept(self.db,invalid,f.written,RULES)
        with self.assertRaises(FeedError):
            self.push(125,profile=PROFILE)
        with self.assertRaises(FeedError):
            self.push(125,server="Unrelated")
        with self.assertRaises(FeedError):
            accept(self.db,f,f.written,replace(RULES,setup="aligned"))
        self.assertEqual(events(self.db),[])

    def test_signals_and_plans_are_separate(self):
        self.push(124,profile=PROFILE)
        event=self.push(125,profile=PROFILE)[1][0]
        self.assertEqual((event["plan"],D(event["risk"])),("planned",D(50)))
        self.assertEqual(sum(D(t["lots"]) for t in event["targets"]),D(event["lots"]))
        self.assertEqual(D(event["entry"]),DAY[124].close)

    def test_two_symbols_no_cross_talk(self):
        for symbol in ("A","B"):
            for n in (124,125):
                f=snapshot(n,symbol=symbol)
                accept(self.db,f,f.written,RULES)
        self.assertEqual(len(events(self.db)),2)
        self.assertEqual(events(self.db,["B"])[0]["symbol"],"B")

    def test_bad_symbol_does_not_block_other_stream(self):
        api=Bridge(self.path)
        for n in (124,125):
            f=snapshot(n)
            (self.path/"DEMO.M1.tsv").write_bytes(bridge_file(f).encode("utf-8"))
            with redirect_stdout(StringIO()):
                result=poll(self.db,api,["MISSING","DEMO"],RULES,{},None,lambda:f.written)
        self.assertEqual(result["MISSING"][0],"paused")
        self.assertEqual(result["DEMO"][0],"advanced")
        self.assertEqual(events(self.db)[0]["plan"],"off")

    def test_v8_presets_agree(self):
        trials=grid(tuple(PRESETS),[RULES.window],stops=["fixed"])
        h=History(DAY,trials,PROFILE,Design(),datetime(2027,1,1,tzinfo=UTC))
        replays=evaluate(h,h.days,trials)
        for trial in trials:
            rules=replace(RULES,setup=trial.setup)
            hits=detect(DAY,"DEMO",rules,DAY[0].opened,DAY[-1].opened+timedelta(minutes=1),PROFILE)
            self.assertEqual([(r["candidate_close_ny"],r["direction"],r["entry_price"]) for r in hits],
                             [(r["signal_ny"],r["direction"],r["reference"]) for r in replays[trial]])

    def test_csv_export_and_safety(self):
        self.push(125)
        target=self.path/"market.csv"
        self.assertEqual(export_bars(target,stored(self.db,"DEMO")),125)
        self.assertEqual(tuple(load_candles(target)),DAY[:125])
        with self.assertRaises(FileExistsError):
            export_bars(target,DAY)
        with self.assertRaises(ValueError):
            export_bars(self.path/"oops.csv",stored(self.db,"MISSING"))
        self.assertFalse((self.path/"oops.csv").exists())

    def test_reject_unrelated_directory(self):
        with self.assertRaises(ValueError):
            open_state(self.path)
        with self.assertRaises(ValueError):
            open_state(self.path/"missing",False)

    def test_demo_html_and_journal(self):
        out=self.path/"demo"
        with redirect_stdout(StringIO()):
            demo(out)
        with (out/"Live_Signals.csv").open(encoding="utf-8",newline="") as f:
            recs=list(csv.DictReader(f))
        self.assertEqual([r["kind"] for r in recs],["fresh","catchup"])
        self.assertEqual([int(r["delay_seconds"]) for r in recs],[2,122])
        html=(out/"Live_Feed_Review.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("<article>"),2)
        self.assertEqual(html.count("<rect "),80)
        self.assertIn("16:50",html)
        self.assertNotIn("@@",html)
        with self.assertRaises(ValueError):
            demo(out)

    def test_paused_html_escapes_untrusted_text(self):
        html=render({"A":("paused",None,"<script>oops()</script>")},RULES,snapshot(1).written,[],False)
        self.assertNotIn("<script>oops()",html)
        self.assertIn("No new confirmations",html)

    def test_cli_bridge_once_and_history(self):
        folder=self.path/"prices"
        folder.mkdir()
        output=self.path/"logs"
        dst=self.path/"saved.csv"
        args=["watch","--folder",str(folder),"--state",str(output),"--symbols","DEMO","--once"]
        with patch("live.datetime") as clock,redirect_stdout(StringIO()):
            clock.now.return_value=snapshot(124).written
            self.assertEqual(main(args),2)
            for n in (124,125,125):
                f=snapshot(n)
                clock.now.return_value=f.written
                (folder/"DEMO.M1.tsv").write_bytes(bridge_file(f).encode("utf-8"))
                self.assertEqual(main(args),0)
            self.assertEqual(main(["history","--folder",str(folder),"--symbol","DEMO","--out",str(dst)]),0)
        self.assertEqual(tuple(load_candles(dst)),DAY[:125])
        with closing(open_state(output)) as db:
            self.assertEqual(len(events(db)),1)

    def test_invalid_settings(self):
        for kw in (dict(window="10:00-09:30"),dict(setup="other"),dict(delay=-1),
                   dict(minutes=4),dict(bias="any"),dict(factor=D(0)),dict(tolerance=D("-1"))):
            with self.assertRaises(ValueError):
                Settings(**kw)
