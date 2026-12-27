"""Read-only ICT monitor. No order interface, credentials or unattended login."""
import argparse
from contextlib import closing
import csv
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys
import time

from monitor import Settings, accept, open_state, stored, events, export_bars
from mt5_feed import Bridge, Terminal, Frame, FeedError, check_symbol
from scan import NY, UTC, parse_offset, point_distance, load_candles
from strategy import Candle
from trade_plan import Profile, DEMO_PROFILE
from validation import PRESETS
from live_review import save_review

HERE=Path(__file__).resolve().parent


def show(event,demo=False):
    label="DEMO " if demo else ""
    label+="NEW SETUP" if event["kind"]=="fresh" else "CATCH-UP RECORD"
    print(f"{label} | {event['symbol']} | {event['direction']} | "
          f"{event['signal_ny'][:16]} NY / {event['signal_kigali'][11:16]} Kigali | "
          f"{event['zone']} {event['low']} to {event['high']} | plan {event['plan']}",flush=True)


def demo(folder):
    """Pass two invented symbol streams through the exact production cursor and detectors."""
    if folder.exists() and any(folder.iterdir()):
        raise ValueError("Choose a fresh --state directory for the fictional replay.")
    history=list(load_candles(HERE/"validation_examples.csv"))
    spec=Profile.read(DEMO_PROFILE,"DEMO")
    settings=Settings()
    start=datetime(2026,11,10,9,30,tzinfo=NY).astimezone(UTC)
    feeds={}
    for name,day,lag,discount in (("DEMO100",13,0,0),("DEMO500",6,15,15000)):
        source=[c for c in history if c.opened.astimezone(NY).strftime("%m%d")==f"10{day:02d}"]
        feeds[name]=tuple(Candle(start+timedelta(minutes=j-120+lag),
                           *(p-discount for p in (c.open,c.high,c.low,c.close)))
                           for j,c in enumerate(source))
    states={}
    print("Fictional closed-bar replay | No MT5 connection")
    with closing(open_state(folder)) as db:
        for minute in (0,4,5,5,12,19,20,22,25):
            current=start+timedelta(minutes=minute)
            now=current+timedelta(seconds=2)
            for name,bars in feeds.items():
                if name=="DEMO500" and minute==20:
                    continue  # Simulate a missed update before reconnecting.
                frame=Frame(name,1,"demo","Fictional",0,now,now,current,
                            tuple(c for c in bars if c.opened<current))
                state,rows=accept(db,frame,now,settings,replace(spec,symbol=name))
                states[name]=(state,frame,None)
                for e in rows:
                    show(e,True)
        save_review(folder,db,states,settings,now,demo=True,journal=True)
        print(f"{len(events(db))} unique confirmations | {folder/'Live_Feed_Review.html'}")


def transport(a):
    if a.source=="bridge":
        if a.terminal or a.mt5_offset is not None or a.count is not None:
            raise ValueError("--terminal, --mt5-offset and --count apply to --source mt5 only.")
        return Bridge(a.folder)
    if a.folder:
        raise ValueError("--folder is for the chart bridge.")
    shift=int(a.mt5_offset.utcoffset(None).total_seconds()) if a.mt5_offset else 0
    return Terminal(a.terminal,1600 if a.count is None else a.count,shift)


def read_profiles(directory,symbols):
    if not directory:
        return {}
    result={}
    for name in symbols:
        path=directory/(name+".json")
        if path.resolve()==DEMO_PROFILE:
            raise ValueError("Use an instrument-specific profile.")
        result[name]=Profile.read(path,name)
    return result


def poll(db,feed,names,settings,profiles,server,clock):
    states={}
    for name in names:
        try:
            frame=feed.read(name,settings.minutes,clock())
            if frame.symbol!=name:
                raise FeedError("The requested and returned symbols differ.")
            state,rows=accept(db,frame,clock(),settings,profiles.get(name),server)
            states[name]=(state,frame,None)
            for row in rows:
                show(row)
        except (OSError,ValueError,ArithmeticError,RuntimeError,TypeError,OverflowError) as exc:
            if isinstance(feed,Terminal):
                feed.close()
            states[name]=("paused",None,str(exc))
    return states


def watch(a,feed):
    names=[check_symbol(n) for n in a.symbols]
    if len(set(n.casefold() for n in names))!=len(names):
        raise ValueError("Choose distinct symbols.")
    if not 1<=a.poll<=60:
        raise ValueError("Use 1 to 60 seconds for --poll.")
    settings=Settings(a.minutes,a.window,a.setup,a.bias,a.factor,a.tolerance,
                      a.min_pullback,a.max_delay,a.entry)
    profiles=read_profiles(a.profiles,names)
    if a.entry!="close" and not profiles:
        raise ValueError("Midpoint plans require --profiles.")
    def clock():
        return datetime.now(UTC)
    print(f"Read-only | {a.source} | {a.setup} | M{a.minutes} | {a.window} NY | "
          f"{'illustrative plans' if profiles else 'signals only'}",flush=True)
    print(f"Review {a.state/'Live_Feed_Review.html'} | Ctrl+C stops monitoring",flush=True)
    with closing(open_state(a.state)) as db:
        last={}
        saved=None
        retry_save=False
        while True:
            states=poll(db,feed,names,settings,profiles,a.server,clock)
            changed=any(state not in ("unchanged","paused") for state,_,_ in states.values())
            errors=False
            for name,(state,frame,error) in states.items():
                update=error or str(frame.through)
                if state=="paused":
                    errors=True
                if last.get(name)!=update:
                    detail=error or (f"{frame.server} | UTC shift {frame.offset//60:+d} min | "
                                     f"through {frame.through.isoformat()} | last {frame.closed[-1].close}")
                    print(f"{name} | {state} | {detail}",flush=True)
                    changed=True
                last[name]=update
            now=clock()
            if changed or retry_save or not saved or (now-saved).total_seconds()>=10:
                try:
                    save_review(a.state,db,states,settings,now,journal=changed or retry_save or saved is None)
                    saved=now
                    retry_save=False
                except PermissionError:
                    if not retry_save:
                        print("Close the locked CSV or HTML file. Database intact. Retrying exports.",flush=True)
                    retry_save=True
            if a.once:
                return 2 if errors or retry_save else 0
            time.sleep(a.poll)


def parser():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    d=sub.add_parser("demo",help="Fictional two-stream replay without MT5")
    d.add_argument("--state",type=Path,default=Path("demo_feed"))
    shared=argparse.ArgumentParser(add_help=False)
    shared.add_argument("--source",choices=("bridge","mt5"),default="bridge")
    shared.add_argument("--folder",type=Path,help="ICT9 snapshot directory for the chart script")
    shared.add_argument("--terminal",type=Path,help="Optional terminal64.exe for the Python package")
    shared.add_argument("--minutes",type=int,choices=(1,3,5),default=1)
    shared.add_argument("--count",type=int,help="Closed bars requested from the Python API, default 1600")
    shared.add_argument("--mt5-offset",type=parse_offset,help="Verified fixed correction for non-UTC API data")
    ls=sub.add_parser("list",parents=[shared],help="Find exact symbol names")
    ls.add_argument("--match",default="",help="Substring in symbol name or description")
    w=sub.add_parser("watch",parents=[shared],help="Monitor new completed bars")
    w.add_argument("--symbols",nargs="+",required=True)
    w.add_argument("--server",help="Require this exact MT5 server label")
    w.add_argument("--state",type=Path,default=Path("live_state"))
    w.add_argument("--once",action="store_true",help="One poll for diagnostics or a scheduled run")
    w.add_argument("--poll",type=int,default=3,help="Seconds between reads")
    w.add_argument("--max-delay",type=int,default=30,help="Seconds after close for a fresh alert")
    w.add_argument("--setup",choices=tuple(PRESETS),default="core")
    w.add_argument("--window",default="09:30-11:00",help="New York HH:MM-HH:MM")
    w.add_argument("--bias",choices=("both","bullish","bearish"),default="both")
    w.add_argument("--factor",type=point_distance,default="1.5")
    w.add_argument("--tolerance",type=point_distance,default="0.50")
    w.add_argument("--min-pullback",type=point_distance,default="1.00")
    w.add_argument("--profiles",type=Path,help="Optional folder of SYMBOL.json files for hypothetical plans")
    w.add_argument("--entry",choices=("close","midpoint"),default="close")
    for label,help_text in (("export","Export archived closed bars for v8"),
                            ("history","Save one snapshot of available closed prices without arming a scanner")):
        p=sub.add_parser(label,help=help_text,parents=[shared] if label=="history" else [])
        p.add_argument("--symbol",required=True)
        p.add_argument("--out",type=Path,required=True)
        if label=="export":
            p.add_argument("--state",type=Path,default=Path("live_state"))
    return ap


def main(argv=None):
    ap=parser()
    a=ap.parse_args(argv)
    try:
        if a.command=="demo":
            demo(a.state)
            return 0
        if a.command=="export":
            with closing(open_state(a.state,False)) as db:
                count=export_bars(a.out,stored(db,check_symbol(a.symbol)))
            print(f"Exported {count} closed UTC bars to {a.out}")
            return 0
        with closing(transport(a)) as feed:
            if a.command=="list":
                matches=[(s,desc) for s,desc in feed.names(a.minutes)
                         if a.match.casefold() in (s+" "+desc).casefold()]
                for name,desc in matches:
                    print(name,"|",desc)
                if not matches:
                    print("No matches. Check your chart scripts, timeframe or --source.")
                return 0
            if a.command=="history":
                now=datetime.now(UTC)
                frame=feed.read(check_symbol(a.symbol),a.minutes,now)
                frame.validate(datetime.now(UTC),fresh=False)
                count=export_bars(a.out,frame.closed)
                print(f"{a.symbol} | {frame.server} | {count} historical bars through {frame.through.isoformat()}")
                print("Snapshot only. Check coverage, UTC alignment and instrument settings before testing.")
                if a.count and count<a.count:
                    print("The terminal supplied fewer bars than requested.")
                return 0
            return watch(a,feed)
    except KeyboardInterrupt:
        print("Monitor stopped. Saved confirmations remain in the state folder.")
        return 130
    except (ValueError,OSError,RuntimeError,ArithmeticError,TypeError,csv.Error,sqlite3.Error) as error:
        ap.error(str(error))


if __name__=="__main__":
    sys.exit(main())
