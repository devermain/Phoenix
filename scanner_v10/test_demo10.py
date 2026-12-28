"""Synthetic v9 feed -> v10 signal file. A temporary sandbox replaces MT5 Common/Files."""
from dataclasses import replace
from datetime import timedelta, date
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import patch
import json
import demo10 as m
import monitor
from test_monitor import snapshot
from test_feed import bridge_file
from mt5_feed import Bridge, FeedError


class DemoTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.feed=self.root/"ICT9"
        self.ea=self.root/"ICT10"
        self.feed.mkdir()
        self.ea.mkdir()
        self.db=m.open_state(self.root/"state")
        self.addCleanup(self.db.close)
        self.frames=[replace(snapshot(i,symbol=m.SYMBOLS[0]),server=m.SERVER,offset=10800)
                     for i in (124,125,126)]
        self.now=self.frames[0].written
        self.runner=m.Runner(self.db,Bridge(self.feed),self.ea,clock=lambda:self.now)
        self.token="17984477099100"
        self.status()
        self.runner.connect()
        self.file=self.ea/"US100.F.txt"

    def status(self,mode="PREVIEW",token=None,stamp=None,server=m.SERVER):
        stamp=stamp or int(self.now.timestamp())
        (self.ea/"ready.txt").write_text(f"ICT10|{server}|{mode}|{token or self.token}|{stamp}",encoding="ascii")

    def cycle(self,i,mode="PREVIEW",token=None,lag=0,server=None,both=False):
        f=self.frames[i]
        self.now=f.written+timedelta(seconds=lag)
        self.status(mode,token)
        for name in (m.SYMBOLS if both else m.SYMBOLS[:1]):
            content=bridge_file(replace(f,server=server or m.SERVER,symbol=name))
            (self.feed/(name+".M1.tsv")).write_bytes(content.encode())
        with redirect_stdout(StringIO()):
            return self.runner.cycle()

    def entries(self):
        return self.db.execute("SELECT decision,note FROM demo_log").fetchall()

    def make_signal(self):
        f,g=self.frames[:2]
        m.accept(self.db,f,f.written,m.RULES)
        event=m.accept(self.db,g,g.written,m.RULES)[1][0]
        return event,g

    def test_both_symbols_and_preview_only(self):
        self.cycle(0,both=True)
        self.assertFalse(self.file.exists())
        self.cycle(1,both=True)
        for sym in m.SYMBOLS:
            text=(self.ea/(sym+".txt")).read_text()
            self.assertEqual(text.split("|"),["ICT10",self.token,"PREVIEW",m.SERVER,sym,
                    str(int(self.frames[1].current.timestamp())),"10800","1","20042","20018","20064","20078","0","END"])
        self.assertEqual(len(self.entries()),2)

    def test_no_duplicates_on_same_minute_or_restart(self):
        self.cycle(0)
        self.cycle(1)
        self.file.unlink()
        self.cycle(1)
        self.runner=m.Runner(self.db,Bridge(self.feed),self.ea,clock=lambda:self.now)
        self.runner.connect()
        self.cycle(1)
        self.cycle(2)
        self.assertFalse(self.file.exists())
        self.assertEqual(len(self.entries()),1)

    def test_no_startup_backfill(self):
        self.cycle(1)
        self.assertFalse(self.file.exists())

    def test_catchup_is_not_an_entry(self):
        self.cycle(0)
        self.cycle(2)
        self.assertFalse(self.file.exists())
        self.assertEqual(self.entries()[0][0],"SKIP")

    def test_older_state_cannot_fire_after_restart(self):
        self.cycle(0)
        self.runner=m.Runner(self.db,Bridge(self.feed),self.ea,clock=lambda:self.now)
        self.runner.connect()
        self.cycle(1)
        self.assertFalse(self.file.exists())

    def test_delay_rejected(self):
        self.cycle(0)
        self.cycle(1,lag=14)
        self.assertFalse(self.file.exists())

    def test_deadline_inclusive(self):
        self.cycle(0)
        self.cycle(1,lag=13)
        self.assertTrue(self.file.exists())

    def test_advisor_restart(self):
        self.cycle(0)
        self.cycle(1,token="11223344556")
        self.assertFalse(self.file.exists())
        self.assertIn("restarted",self.entries()[0][1])

    def test_other_broker_rejected(self):
        self.cycle(0)
        result=self.cycle(1,server="MetaQuotes-Demo")
        self.assertEqual(result["US100.F"][0],"paused")
        self.assertFalse(self.file.exists())

    def test_other_mode_refused(self):
        self.status("DEMO")
        with self.assertRaises(FeedError):self.runner.connect()
        self.cycle(0)
        self.cycle(1,mode="DEMO")
        self.assertFalse(self.file.exists())

    def test_demo_explicit_and_dated(self):
        self.runner=m.Runner(self.db,Bridge(self.feed),self.ea,date(2026,10,13),clock=lambda:self.now)
        self.status("DEMO")
        self.runner.connect()
        self.cycle(0,mode="DEMO")
        self.cycle(1,mode="DEMO")
        self.assertEqual(self.file.read_text().split("|")[2],"DEMO")
        self.now+=timedelta(days=1)
        with self.assertRaises(FeedError):self.runner.cycle()

    def test_stale_bad_or_wrong_heartbeat(self):
        for opt in (dict(stamp=1),dict(stamp=int(self.now.timestamp())+10),
                    dict(server="Other"),dict(token="x../folder"),dict(mode="LIVE")):
            self.status(**opt)
            with self.assertRaises(FeedError):self.runner.connect()
        (self.ea/"ready.txt").unlink()
        with self.assertRaises(FeedError):self.runner.connect()

    def test_source_and_clock(self):
        g=self.frames[0]
        for f in (replace(g,source="demo"),replace(g,offset=21600),replace(g,minutes=5),
                  replace(g,closed=g.closed[:-1]),replace(g,symbol="EURUSD")):
            with self.assertRaises(FeedError):m.check_feed(f,"US100.F",g.written)

    def test_sweep_and_targets(self):
        e,g=self.make_signal()
        obj=m.build(self.db,e,g,g.written)
        self.assertEqual((obj.anchor,obj.targets),(D('20018'),(D('20064'),D('20078'))))

    def test_missing_verified_target(self):
        e,g=self.make_signal()
        with patch("demo10.verified_targets",return_value=[(D(20064),"first")]):
            with self.assertRaisesRegex(FeedError,"two verified"):m.build(self.db,e,g,g.written)

    def test_missing_history_blocked(self):
        e,g=self.make_signal()
        self.db.execute("DELETE FROM bars WHERE t=?",(int(g.current.timestamp())-120,))
        with self.assertRaises(FeedError):m.build(self.db,e,g,g.written)

    def test_missing_or_corrupted_evidence(self):
        e,g=self.make_signal()
        with self.assertRaises(FeedError):m.build(self.db,dict(e,direction="bearish"),g,g.written)
        self.db.execute("DELETE FROM signals")
        with self.assertRaises(FeedError):m.build(self.db,e,g,g.written)

    def test_skip_wrong_side_bad_levels_and_delimiters(self):
        e,g=self.make_signal()
        obj=m.build(self.db,e,g,g.written)
        a=m.Adviser(self.token,"PREVIEW",int(g.written.timestamp()))
        for bad in (dict(symbol="US100.F|DEMO"),dict(side=0),dict(anchor=D(20100)),
                    dict(targets=(D(20075),D(20074))),dict(targets=(D(20063),D(20063))),
                    dict(price=D("NaN")),dict(offset=21600),dict(close=g.current+timedelta(minutes=1))):
            with self.assertRaises(FeedError):replace(obj,**bad).message(a,"PREVIEW",g.written)

    def test_no_accidental_live_command_line(self):
        from contextlib import redirect_stderr
        with redirect_stderr(StringIO()):
            for args in (["run","--live"],["run","--arm-demo"],["run","--arm-demo","forever"]):
                with self.assertRaises(SystemExit):m.main(args)

    def test_closed_bar_window_dst_weekend(self):
        at=m.datetime.fromisoformat
        for t in ["2026-12-28T14:31+00:00","2026-12-28T16:00+00:00","2026-07-06T13:31+00:00"]:
            self.assertTrue(m.in_session(at(t)))
        for t in ["2026-12-28T14:30+00:00","2026-12-28T16:01+00:00","2026-07-05T13:31+00:00"]:
            self.assertFalse(m.in_session(at(t)))

    def test_contract_probe_is_current_and_matches_ea(self):
        a=m.Adviser.read(self.ea,self.now)
        p=self.ea/"US100.F.contract"
        line="min 0.01 | step 0.01 | tick 0.25 | spread 0.5 | 100-tick loss at min lot USD 0.25"
        p.write_text(f"{a.token}|{a.stamp}|{line}")
        self.assertEqual(m.contract(self.ea,a,"US100.F",self.now),line)
        for token,stamp,value in [(a.token,a.stamp-26,line),("other",a.stamp,line),(a.token,a.stamp,"unavailable")]:
            p.write_text(f"{token}|{stamp}|{value}")
            with self.assertRaises(FeedError):m.contract(self.ea,a,"US100.F",self.now)

    def test_replay_cannot_reach_the_mt5_folder(self):
        with patch("demo10.default_folder",side_effect=AssertionError),redirect_stdout(StringIO()):
            self.assertEqual(m.main(["replay"]),0)

    def test_failed_publish_does_not_retry(self):
        self.cycle(0)
        with patch("demo10.publish",side_effect=PermissionError("Locked by reader")):
            self.cycle(1)
        self.cycle(1)
        self.assertFalse(self.file.exists())
        self.assertEqual(self.entries(),[("SKIP","Locked by reader")])

if __name__=="__main__":
    unittest.main()
