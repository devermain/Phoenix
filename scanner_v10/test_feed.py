"""No terminal required. Check the native file format and optional Python API boundary."""
from dataclasses import replace
from datetime import datetime,timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
import unittest

from mt5_feed import Bridge, Frame, FeedError, Terminal, check_symbol
from scan import UTC
from strategy import Candle

NOW=datetime(2026,11,10,14,35,2,tzinfo=UTC)
OPEN=NOW.replace(second=0)
STEP=timedelta(minutes=1)


def sample():
    candles=tuple(Candle(OPEN-i*STEP,D("5001.25"),D("5004.00"),D("5000.75"),D("5002.25"))
                  for i in (3,2,1))
    return Frame("USA500.S",1,"bridge","Demo-Server",7200,NOW,NOW,OPEN,candles)


def bridge_file(frame):
    stamp=lambda t: int(t.timestamp())
    lines=[("ICT9",frame.symbol,frame.minutes,frame.server,frame.offset,stamp(frame.written),
            stamp(frame.tick),stamp(frame.current),len(frame.closed))]
    lines.extend((stamp(c.opened),c.open,c.high,c.low,c.close) for c in frame.closed)
    lines.append(("END",len(frame.closed)))
    return "\r\n".join("\t".join(map(str,line)) for line in lines)+"\r\n"


class BridgeTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.f=sample()
        self.path=Path(temp.name)/"USA500.S.M1.tsv"
        self.api=Bridge(self.path.parent)

    def read(self,content):
        self.path.write_bytes(content.encode("utf-8-sig"))
        return self.api.read(self.f.symbol,1,NOW)

    def test_native_file_round_trip(self):
        self.assertEqual(self.read(bridge_file(self.f)).validate(NOW),self.f)
        self.assertEqual(list(self.api.names(1)),[("USA500.S","chart snapshot")])
        self.assertFalse(list(self.api.names(3)))

    def test_missing_and_incomplete(self):
        with self.assertRaises(FeedError):
            self.api.read(self.f.symbol,1,NOW)
        for bad in ("","ICT9",bridge_file(self.f)[:-5],bridge_file(self.f).replace("END","BAD"),
                    bridge_file(self.f).replace("5001.25","invalid")):
            with self.assertRaises(FeedError):
                self.read(bad)

    def test_wrong_metadata(self):
        for bad in (replace(self.f,symbol="OTHER"),replace(self.f,minutes=3)):
            with self.assertRaises(FeedError):
                self.read(bridge_file(bad))

    def test_restrict_file_names(self):
        for name in ("../file","name:stream",r"a\b","", "x\nx","a"*65):
            with self.assertRaises(FeedError):
                check_symbol(name)
        self.assertEqual(check_symbol("USA100.S#"),"USA100.S#")

    def test_stale_and_future(self):
        for frame in (replace(self.f,tick=NOW-2*STEP),replace(self.f,written=NOW-STEP),
                      replace(self.f,written=NOW+STEP),replace(self.f,tick=NOW+STEP),
                      replace(self.f,current=OPEN-STEP),replace(self.f,tick=OPEN-timedelta(seconds=1))):
            with self.assertRaises(FeedError):
                frame.validate(NOW)

    def test_historical_export_can_be_older_but_never_future(self):
        self.f.validate(NOW+timedelta(days=1),fresh=False)
        with self.assertRaises(FeedError):
            self.f.validate(NOW-STEP,fresh=False)

    def test_bad_prices(self):
        first=self.f.closed[0]
        for value in (dict(close=D(4990)),dict(high=D("Infinity")),dict(open=D("NaN")),
                      dict(open=D(5050)),dict(low=D(0))):
            with self.assertRaises(FeedError):
                replace(self.f,closed=(replace(first,**value),)).validate(NOW)

    def test_misaligned_duplicate_and_unfinished(self):
        a,b,c=self.f.closed
        for bars in ((b,a),(a,a),(),(a,replace(b,opened=OPEN)),(replace(c,opened=c.opened-STEP/2),)):
            with self.assertRaises(FeedError):
                replace(self.f,closed=bars).validate(NOW)

    def test_gaps_are_preserved(self):
        a,_,c=self.f.closed
        self.assertEqual(len(replace(self.f,closed=(a,c)).validate(NOW).closed),2)


class FakeMT5:
    TIMEFRAME_M1=1
    TIMEFRAME_M3=3
    TIMEFRAME_M5=5
    connected=True
    visible=True
    ok=True
    shutdowns=0
    shift=7200
    def initialize(self,*args,**kwargs):
        self.init=args,kwargs
        return self.ok
    def terminal_info(self):
        return Obj(connected=self.connected)
    def account_info(self):
        return Obj(server="Demo-Server")
    def symbols_get(self):
        return [self.symbol_info("USA500.S")]
    def symbol_info(self,name):
        return Obj(name=name,visible=self.visible,description="Test index")
    def symbol_info_tick(self,name):
        return Obj(time=int(NOW.timestamp())+self.shift)
    def copy_rates_from_pos(self,name,tf,pos,count):
        self.request=(name,tf,pos,count)
        values=[dict(time=int((OPEN-i*tf*STEP).timestamp())+self.shift,open=5001.25,
                     high=5004.00,low=5000.75,close=5002.25) for i in (3,2,1)]
        # No forming prices. Reading them would raise a KeyError.
        return values+[dict(time=int(OPEN.timestamp())+self.shift)]
    def shutdown(self):
        self.shutdowns+=1
    def last_error(self):
        return -1,"unused"


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.api=FakeMT5()
        self.t=Terminal("terminal64.exe",count=3,offset=7200,api=self.api)

    def test_both_sources_agree_and_skip_current_prices(self):
        frame=self.t.read("USA500.S",1,NOW).validate(NOW)
        self.assertEqual(frame,replace(sample(),source="mt5"))
        self.assertEqual(self.api.request,("USA500.S",1,0,4))
        self.assertEqual(self.api.init,(("terminal64.exe",),{"timeout":10000}))
        self.t.close()
        self.t.close()
        self.assertEqual(self.api.shutdowns,1)

    def test_list_and_optional_timeframes(self):
        self.assertEqual(list(self.t.names(1)),[("USA500.S","visible | Test index")])
        for tf in (3,5):
            m=NOW.replace(minute=30)
            self.api.shift=7200-5*60
            self.t.read("USA500.S",tf,m).validate(m)
            self.assertEqual(self.api.request[1],tf)

    def test_refresh_after_disconnect(self):
        self.api.connected=False
        with self.assertRaises(FeedError):
            self.t.read("USA500.S",1,NOW)
        self.assertFalse(self.t.ready)
        self.api.connected=True
        self.t.read("USA500.S",1,NOW).validate(NOW)

    def test_no_silent_market_watch_change(self):
        self.api.visible=False
        with self.assertRaises(FeedError):
            self.t.read("USA500.S",1,NOW)
        self.assertFalse(hasattr(self.api,"request"))

    def test_missing_data_and_init_failure(self):
        self.api.ok=False
        with self.assertRaises(FeedError):
            self.t.connect()
        self.api.ok=True
        self.api.copy_rates_from_pos=lambda *args:None
        with self.assertRaises(FeedError):
            self.t.read("USA500.S",1,NOW)

    def test_server_switch(self):
        servers=iter(["first","other"])
        self.api.account_info=lambda:Obj(server=next(servers))
        with self.assertRaisesRegex(FeedError,"changed"):
            self.t.read("USA500.S",1,NOW)

    def test_wrong_utc_assumption_rejected(self):
        self.t.offset=0
        with self.assertRaises(FeedError):
            self.t.read("USA500.S",1,NOW).validate(NOW)
