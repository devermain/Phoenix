"""Milestone 10. Consume the verified M1 bridge. No broker credentials or Python order API."""
import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal as D
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from tempfile import NamedTemporaryFile

from live_review import save_review
from monitor import Settings, accept, open_state, stored
from mt5_feed import Bridge, FeedError, default_folder
from scan import NY, UTC, KIGALI, load_candles
from trade_plan import verified_targets

SERVER = "HFMarketsGlobal-Demo"
SYMBOLS = ("US100.F", "US500.F")
TTL = 15
RULES = Settings(delay=TTL)
STEP = timedelta(minutes=1)
ROOT = Path(__file__).resolve().parent
STATE = ROOT / "hfm_v10"
def utcnow():
    return datetime.now(UTC)


def in_session(t):
    ny = t.astimezone(NY)
    return (ny.weekday() < 5 and 570 < 60*ny.hour + ny.minute <= 660
            and not ny.second and not ny.microsecond)


def check_feed(frame, name, now):
    frame.validate(now)
    if (name not in SYMBOLS or frame.symbol != name or frame.minutes != 1
            or frame.server != SERVER or frame.source != "bridge"):
        raise FeedError("Expected HFM demo, exact index, chart bridge and M1.")
    if frame.offset not in (7200, 10800):
        raise FeedError("Unexpected HFM server offset. Check the Windows clock.")
    if frame.through != frame.current:
        raise FeedError("Waiting for a consecutive closed candle.")
    return frame


@dataclass(frozen=True)
class Adviser:
    token: str
    mode: str
    stamp: int

    @classmethod
    def read(cls, channel, now):
        try:
            line = (channel / "ready.txt").read_text(encoding="ascii").strip()
            magic, server, mode, token, stamp = line.split("|")
            if (magic != "ICT10" or server != SERVER or mode not in ("PREVIEW", "DEMO")
                    or not re.fullmatch("[0-9]{8,32}", token)
                    or not re.fullmatch("[0-9]{10}", stamp)
                    or not -1 <= now.timestamp()-int(stamp) <= 5):
                raise ValueError
            return cls(token, mode, int(stamp))
        except (OSError, ValueError) as e:
            raise FeedError("No current ICT10Demo EA heartbeat. Check Experts in MT5.") from e


@dataclass(frozen=True)
class Intent:
    symbol: str
    close: datetime
    side: int
    price: D
    anchor: D
    targets: tuple
    offset: int

    def message(self, advisor, mode, now):
        if mode not in ("PREVIEW", "DEMO") or advisor.mode != mode:
            raise FeedError("MT5 and scanner modes differ.")
        if not -1 <= now.timestamp()-advisor.stamp <= 5:
            raise FeedError("Expired EA heartbeat.")
        if not 0 <= (now-self.close).total_seconds() <= TTL or not in_session(self.close):
            raise FeedError("Signal expired or outside the New York opening window.")
        values = (self.price, self.anchor, *self.targets)
        if (self.symbol not in SYMBOLS or self.side not in (-1, 1)
                or self.offset not in (7200,10800) or not 2 <= len(self.targets) <= 3
                or not all(p.is_finite() and 0 < p < 10000000 and p.as_tuple().exponent >= -8
                           for p in values)
                or (self.price-self.anchor)*self.side < 0
                or not all((b-a)*self.side > 0 for a,b in zip((self.price,*self.targets),self.targets))):
            raise FeedError("Invalid stop, price or target ladder.")
        parts = ["ICT10", advisor.token, mode, SERVER, self.symbol, str(int(self.close.timestamp())),
                 str(self.offset), str(self.side)]
        parts += [format(p,"f") for p in values] + ["0"]*(3-len(self.targets))
        return "|".join(parts + ["END"])


def build(db, event, frame, now):
    """Use only evidence committed with this confirmation, never journal exports or historical backfill."""
    t = datetime.fromisoformat(event["signal_utc"])
    symbol = event["symbol"]
    check_feed(frame, symbol, now)
    if (event["kind"] != "fresh" or t != frame.current or event["setup"] != RULES.setup
            or not in_session(t) or not 0 <= (now-t).total_seconds() <= TTL):
        raise FeedError("Skip late, historical or out-of-session entry.")
    record = db.execute("SELECT evidence FROM signals WHERE symbol=? AND t=?",
                        (symbol,int(t.timestamp()))).fetchone()
    if not record:
        raise FeedError("Missing signal evidence.")
    row = json.loads(record[0])
    row["dol_close"] = D(row["dol_close"])
    if (row["symbol"] != symbol or datetime.fromisoformat(row["candidate_close_ny"]) != t
            or row["direction"] != event["direction"] or row["direction"] not in ("bullish","bearish")):
        raise FeedError("Signal evidence mismatch.")
    first = datetime.fromisoformat(row["sweep_close_ny"]).astimezone(UTC) - STEP
    if not timedelta(0) < t-first <= timedelta(minutes=30):
        raise FeedError("Invalid sweep window.")
    bars = [b for b in stored(db,symbol,int(first.timestamp())) if b.opened < t]
    if (len(bars)*STEP != t-first or any(b.opened != first+i*STEP for i,b in enumerate(bars))
            or bars[-1].close != row["dol_close"] or bars[-1] != frame.closed[-1]):
        raise FeedError("Incomplete sweep or inconsistent closing price.")
    sign = 1 if row["direction"] == "bullish" else -1
    anchor = min(b.low for b in bars) if sign == 1 else max(b.high for b in bars)
    levels = tuple(p for p,_ in verified_targets(row, sign)[:3])
    if len(levels) < 2:
        raise FeedError("Skip entry. Fewer than two verified liquidity targets.")
    return Intent(symbol,t,sign,row["dol_close"],anchor,levels,frame.offset)


def publish(channel, intent, adviser, mode, now):
    data = intent.message(adviser, mode, now)
    # Local MT5 Common/Files only. Complete records appear by atomic same-directory rename.
    dest = channel / (intent.symbol+".txt")
    with NamedTemporaryFile("w",encoding="ascii",dir=channel,delete=False,newline="") as h:
        tmp = Path(h.name)
        h.write(data)
    try:
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


def record(db, clock, name, decision, note):
    with db:
        db.execute("INSERT INTO demo_log(at,symbol,decision,note) VALUES (?,?,?,?)",
                   (clock().isoformat(), name, decision, note))
    print(f"{name} | {decision} | {note}",flush=True)


class Runner:
    def __init__(self, db, feed, channel, arm=None, clock=utcnow):
        self.db, self.feed, self.channel = db, feed, channel
        self.arm, self.clock = arm, clock
        self.mode = "DEMO" if arm else "PREVIEW"
        self.previous = {}
        self.last = {}
        self.token = None
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS demo_log(at TEXT,symbol TEXT,decision TEXT,note TEXT)")

    def check_date(self):
        if self.arm and self.arm != self.clock().astimezone(NY).date():
            raise FeedError("Demo authorization is valid only on the specified New York date.")

    def cycle(self):
        self.check_date()
        states, candidates, current = {}, [], {}
        for name in SYMBOLS:
            try:
                f = check_feed(self.feed.read(name,1,self.clock()),name,self.clock())
                status, rows = accept(self.db,f,self.clock(),RULES,server=SERVER)
                states[name] = status,f,None
                current[name] = f.current
                for event in rows:
                    if (status != "advanced" or self.previous.get(name) != f.current-STEP
                            or event["kind"] != "fresh"):
                        record(self.db,self.clock,name,"SKIP","Warm-up, gap or catch-up.")
                    else:
                        candidates.append((name,f,event))
            except (ValueError, OSError, ArithmeticError) as exc:
                states[name] = "paused",None,str(exc)
            status,f,err = states[name]
            key = err or f.through
            if self.last.get(name) != key:
                print(name, status, err or f"{f.through.isoformat()} | {f.closed[-1].close}",flush=True)
                self.last[name] = key
        # A momentary late first tick at a minute boundary is normal. The next bar must
        # still be exactly adjacent and pass its own freshness checks.
        self.previous.update(current)
        for name,f,event in candidates:
            try:
                intent = build(self.db,event,f,self.clock())
                adviser = Adviser.read(self.channel,self.clock())
                if self.token is None or adviser.token != self.token:
                    raise FeedError("EA restarted. Reconnect before sending a new signal.")
                if self.arm and self.clock().astimezone(NY).date() != self.arm:
                    raise FeedError("Expired demo authorization.")
                publish(self.channel,intent,adviser,self.mode,self.clock())
                record(self.db,self.clock,name,"PUBLISHED",f"{self.mode} {intent.close.isoformat()} | see MT5 Experts for result")
            except (ValueError, OSError, ArithmeticError, KeyError) as exc:
                record(self.db,self.clock,name,"SKIP",str(exc))
        return states

    def connect(self):
        self.check_date()
        advisor = Adviser.read(self.channel,self.clock())
        if advisor.mode != self.mode:
            raise FeedError("Mode mismatch. MT5 must show "+self.mode+".")
        self.token = advisor.token

    def run(self, folder):
        self.connect()
        print(f"{self.mode} | {SERVER} | {RULES.window} New York | Ctrl+C stops new signals",flush=True)
        saved = -100.0
        while True:
            a = Adviser.read(self.channel,self.clock())
            if a.mode != self.mode or a.token != self.token:
                raise FeedError("EA changed. Stopped. Check MT5 before restarting.")
            states = self.cycle()
            if time.monotonic()-saved >= 10 or any(s == "advanced" for s,_,_ in states.values()):
                save_review(folder,self.db,states,RULES,self.clock())
                saved = time.monotonic()
            time.sleep(1)


def contract(channel, advisor, symbol, now):
    try:
        tkn,stamp,detail=(channel/(symbol+".contract")).read_text(encoding="ascii").split("|",2)
        if (advisor.token != tkn or not -1 <= now.timestamp()-int(stamp) <= 25 or
                not re.fullmatch(r"min [0-9.]+ \| step [0-9.]+ \| tick [0-9.]+ \| spread [0-9.]+ \| 100-tick loss at min lot USD [0-9.]+",detail)):
            raise ValueError
        return detail
    except (OSError,ValueError) as exc:
        raise FeedError("Waiting for a current contract probe. Check Market Watch.") from exc


def check(feed, channel):
    ok = True
    for name in SYMBOLS:
        try:
            for attempt in range(7):
                try:
                    f = check_feed(feed.read(name,1,utcnow()),name,utcnow())
                    break
                except FeedError as exc:
                    if attempt==6 or "No current bar" not in str(exc):
                        raise
                    time.sleep(1)
            print(name,SERVER,len(f.closed),"closed M1 candles through",f.through.astimezone(KIGALI).isoformat())
        except (ValueError,OSError) as exc:
            print(name, exc)
            ok = False
    try:
        adv=Adviser.read(channel,utcnow())
        print("ICT10Demo",adv.mode)
        for name in SYMBOLS:
            try:
                print(name,contract(channel,adv,name,utcnow()))
            except FeedError as exc:
                print(name,exc)
                ok=False
    except FeedError as exc:
        print(exc)
        ok = False
    return 0 if ok else 2


def replay():
    """Exercise the real detector and preview protocol in an isolated temporary folder."""
    from tempfile import TemporaryDirectory
    from mt5_feed import Frame
    data=tuple(x for x in load_candles(ROOT/"validation_examples.csv")
               if x.opened.astimezone(NY).date()==date(2026,10,13))
    print("Offline example | synthetic candles | no broker connection")
    with TemporaryDirectory() as temp, closing(open_state(Path(temp))) as db:
        channel=Path(temp)
        for index in (124,125,125):
            when=data[index].opened
            now=when+timedelta(seconds=2)
            f=Frame(SYMBOLS[0],1,"bridge",SERVER,10800,now,now,when,data[:index])
            status,events=accept(db,f,now,RULES,server=SERVER)
            print(status,when.astimezone(NY).isoformat(),len(events),"fresh confirmations")
            for event in events:
                intent=build(db,event,f,now)
                advisor=Adviser("17984477099100","PREVIEW",int(now.timestamp()))
                publish(channel,intent,advisor,"PREVIEW",now)
                print("Illustrative",event["direction"],"reference",intent.price,
                      "| stop anchor",intent.anchor,"| targets",*[str(p) for p in intent.targets])
        if not (channel/(SYMBOLS[0]+".txt")).is_file():
            raise FeedError("Missing expected preview.")
    return 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    cmd=p.add_subparsers(dest="command",required=True)
    cmd.add_parser("check",help="Read both feeds and the EA heartbeat. Write nothing.")
    cmd.add_parser("replay",help="Offline example with fictional data. Never writes to MT5.")
    run=cmd.add_parser("run",help="Listen for new confirmations. Preview by default.")
    run.add_argument("--arm-demo",type=date.fromisoformat,metavar="YYYY-MM-DD",
                     help="Request demo submissions on this New York date only.")
    a=p.parse_args(argv)
    try:
        if a.command=="replay":
            return replay()
        feed=Bridge()
        channel=default_folder().parent/"ICT10"
        if a.command=="check":
            return check(feed,channel)
        with closing(open_state(STATE)) as db:
            Runner(db,feed,channel,a.arm_demo).run(STATE)
    except KeyboardInterrupt:
        print("Stopped. Any previously submitted legs retain their own SL and TP.")
        return 0
    except (OSError,ValueError,ArithmeticError,sqlite3.Error) as exc:
        print("Stopped:",exc,file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
