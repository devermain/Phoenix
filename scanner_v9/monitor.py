"""Transactional closed-candle scanner. No broker execution or trade simulation."""
import csv
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal as D
import json
from pathlib import Path
import sqlite3

import breakers
import dol
import ict2022
import liquidity
import trade_plan
from mt5_feed import FeedError, bar, check_symbol
from scan import NY, KIGALI, UTC
from validation import PRESETS, grid

SCHEMA="ict-feed-9"


def encode(obj):
    return json.dumps(obj,default=str,allow_nan=False,separators=(",",":"),sort_keys=True)


@dataclass(frozen=True)
class Settings:
    minutes: int=1
    window: str="09:30-11:00"
    setup: str="core"
    bias: str="both"
    factor: D=D("1.5")
    tolerance: D=D("0.50")
    pullback: D=D("1.00")
    delay: int=30
    entry: str="close"

    def __post_init__(self):
        self.trial()
        self.levels()
        if self.bias not in ("both","bullish","bearish") or not self.factor.is_finite() or self.factor<=0:
            raise ValueError("Check bias and displacement factor.")
        if not 0<=self.delay<=300:
            raise ValueError("Use 0 to 300 seconds for --max-delay.")

    def trial(self):
        return grid([self.setup],[self.window],[self.entry],["fixed"],self.minutes)[0]

    def levels(self):
        return liquidity.Rules(tolerance=self.tolerance,min_pullback=self.pullback)


def detect(bars, symbol, settings, after, through, profile=None):
    """Rebuild watches from closed history. Only emit newly confirmed setups."""
    trial=settings.trial()
    opts=dict(as_of=through,ny=NY,kigali=KIGALI,minutes=settings.minutes,
              start=trial.start,end=trial.end)
    model,_,flags=PRESETS[settings.setup]
    params=dict(**opts,bias=settings.bias,factor=settings.factor)
    if model=="2022":
        ob=flags[flags.index("--ob")+1] if "--ob" in flags else "report"
        raw=ict2022.replay_2022(bars,**params,ob_mode=ob,aligned_only="--aligned-only" in flags)
    else:
        raw=breakers.replay_breakers(bars,**params,require_draw="--require-draw" in flags,
                                     require_overlap="--require-overlap" in flags)
    rows=[dict(r,symbol=symbol) for r in raw
          if after<datetime.fromisoformat(r["candidate_close_ny"])<=through]
    if not rows:
        return []
    rules=settings.levels()
    pools=liquidity.replay_liquidity(bars,**opts,rules=rules)
    rows=liquidity.match_sweeps(rows,pools,"require" if "--equal" in flags else "report")
    rows=dol.History(bars,settings.minutes,NY,KIGALI,rules=rules).annotate(rows,"report")
    if profile:
        rows=trade_plan.annotate(bars,rows,settings.minutes,profile,entry=settings.entry)
    return rows


def signal(row, frame, now, settings):
    close=datetime.fromisoformat(row["candidate_close_ny"]).astimezone(UTC)
    age=(now-close).total_seconds()
    current=close==frame.current and 0<=age<=settings.delay
    zone="breaker" if "breaker_low" in row else "gap"
    result=dict(symbol=frame.symbol,setup=settings.setup,minutes=frame.minutes,
                direction=row["direction"],kind="fresh" if current else "catchup",
                signal_utc=close.isoformat(),signal_ny=row["candidate_close_ny"],
                signal_kigali=row["candidate_close_kigali"],observed_utc=now.isoformat(),
                delay_seconds=int(age),close=row["dol_close"],swept=row["swept_level"],
                sweep_ny=row["sweep_close_ny"],equal=row["eq_status"],zone=zone,
                low=row[zone+"_low"],high=row[zone+"_high"],target=row["dol_level"],
                target_source=row["dol_source"],plan=row.get("plan_status","off"),
                note=row.get("plan_note"),entry=row.get("entry_price"),stop=row.get("stop_price"),
                lots=row.get("plan_lots"),risk=row.get("plan_risk"),currency=row.get("currency"),
                targets=[dict(price=row[f"tp{i}_price"],lots=row[f"tp{i}_lots"])
                         for i in range(1,row.get("exit_count",0)+1)])
    return json.loads(encode(result))


def open_state(folder,create=True):
    folder=Path(folder)
    db=folder/"feed.sqlite3"
    if not db.exists():
        if not create:
            raise ValueError("No scanner state in this directory.")
        if folder.exists() and any(folder.iterdir()):
            raise ValueError("Choose a new or empty state folder to protect existing files.")
        folder.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(db,timeout=5)
    try:
        if not conn.execute("PRAGMA user_version").fetchone()[0]:
            if conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise ValueError("Not a scanner state database.")
            conn.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE streams(symbol TEXT PRIMARY KEY, identity TEXT, through INTEGER);
                CREATE TABLE bars(symbol TEXT, t INTEGER, o TEXT, h TEXT, l TEXT, c TEXT,
                                  PRIMARY KEY(symbol,t)) WITHOUT ROWID;
                CREATE TABLE signals(symbol TEXT, t INTEGER, event TEXT, evidence TEXT,
                                     PRIMARY KEY(symbol,t)) WITHOUT ROWID;
                PRAGMA user_version=9;
                COMMIT;
            """)
        if conn.execute("PRAGMA user_version").fetchone()[0]!=9:
            raise ValueError("Unexpected scanner state version.")
        return conn
    except Exception:
        conn.close()
        raise


def stored(conn,symbol,since=0):
    data=conn.execute("SELECT t,o,h,l,c FROM bars WHERE symbol=? AND t>=? ORDER BY t",
                      (symbol,since))
    return (bar(values) for values in data)


def events(conn,symbols=None,limit=None):
    query="SELECT event FROM signals"
    args=[]
    if symbols:
        query+=" WHERE symbol IN ("+",".join("?" for _ in symbols)+")"
        args.extend(symbols)
    query+=" ORDER BY t DESC,symbol"
    if limit:
        query+=" LIMIT ?"
        args.append(limit)
    return [json.loads(x[0]) for x in conn.execute(query,args)]


def export_bars(path,bars):
    if path.suffix.lower()!=".csv":
        raise ValueError("Use a new .csv filename.")
    bars=iter(bars)
    first=next(bars,None)
    if first is None:
        raise ValueError("No bars for that symbol.")
    with path.open("x",encoding="utf-8",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(("time","open","high","low","close"))
        count=0
        def write(c):
            writer.writerow([c.opened.isoformat(),c.open,c.high,c.low,c.close])
        write(first)
        for c in bars:
            write(c)
            count+=1
    return count+1


def accept(conn, frame, now, settings, profile=None, server=None):
    """Advance one persistent cursor. Never announce warm-up history as a new setup."""
    frame.validate(now)
    symbol=check_symbol(frame.symbol)
    if frame.minutes!=settings.minutes or (profile and profile.symbol!=symbol):
        raise FeedError("Interval or profile mismatch.")
    if server is not None and server!=frame.server:
        raise FeedError("Unexpected trade server. Check your MT5 session.")
    identity=encode(dict(schema=SCHEMA,settings=vars(settings),source=frame.source,
                         server=frame.server,offset=frame.offset,profile=vars(profile) if profile else None))
    through=int(frame.through.timestamp())
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        state=conn.execute("SELECT identity,through FROM streams WHERE symbol=?",(symbol,)).fetchone()
        if state and identity!=state[0]:
            raise FeedError("Server, offset, source, profile or settings changed. Verify and use a new --state.")
        previous=state[1] if state else None
        if previous is not None and previous>through:
            raise FeedError("History moved backwards. Check the terminal and wait for synchronization.")
        first=int(frame.closed[0].opened.timestamp())
        # Never silently rewrite an already archived candle or decision.
        old={c.opened:c for c in stored(conn,symbol,first)}
        original=conn.execute("SELECT min(t) FROM bars WHERE symbol=?",(symbol,)).fetchone()[0]
        step=frame.step
        new=[]
        prefix=[]
        for c in frame.closed:
            if previous is not None and int(c.opened.timestamp())<previous:
                if original is not None and int(c.opened.timestamp())<original:
                    # The terminal may load older context after its first short
                    # response. Only extend the beginning of the entire archive.
                    prefix.append(c)
                elif old.get(c.opened)!=c:
                    raise FeedError("Earlier bars changed or were backfilled. Check the history and use a new --state.")
            else:
                new.append(c)
        conn.executemany("INSERT INTO bars VALUES (?,?,?,?,?,?)",(
            (symbol,int(c.opened.timestamp()),str(c.open),str(c.high),str(c.low),str(c.close))
            for c in prefix+new))
        if previous==through:
            return "unchanged",[]
        output=[]
        if previous is None:
            status="primed"
        elif first>previous:
            # Long outage. The new snapshot no longer reaches the saved boundary.
            status="resynced"
        else:
            after=datetime.fromtimestamp(previous,UTC)
            status="advanced"
            if new[0].opened!=after or any(b.opened-a.opened!=step for a,b in zip(new,new[1:])):
                status="gap"
            # Session state resets at NYC midnight. Preserve preceding weekday context for DOL.
            day=dol.previous_weekday(after.astimezone(NY).date())
            start=int(datetime.combine(day,time.min,NY).timestamp())
            data=list(stored(conn,symbol,start))
            for row in detect(data,symbol,settings,after,frame.through,profile):
                e=signal(row,frame,now,settings)
                t=int(datetime.fromisoformat(e["signal_utc"]).timestamp())
                conn.execute("INSERT INTO signals VALUES (?,?,?,?)",(symbol,t,encode(e),encode(row)))
                output.append(e)
        conn.execute("INSERT OR REPLACE INTO streams VALUES (?,?,?)",(symbol,identity,through))
    return status,output
