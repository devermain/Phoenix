"""Price data only. Two interchangeable transports, with one UTC contract."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
import os
import re

from scan import UTC
from strategy import Candle

MAX_HEARTBEAT = 30
MAX_TICK = 90
MAX_ROWS = 50000


class FeedError(ValueError):
    """A bad or unavailable snapshot must never advance the scanner."""


def check_symbol(value):
    if not re.fullmatch(r"[A-Za-z0-9_.#+-]{1,64}", value) or ".." in value:
        raise FeedError("Use the exact MT5 symbol with letters, digits or . _ # + - only.")
    return value


def stamp(seconds):
    return datetime.fromtimestamp(int(seconds), UTC)


def bar(values, offset=0):
    t, *prices = values
    return Candle(stamp(int(t)-offset), *(D(str(p)) for p in prices))


@dataclass(frozen=True)
class Frame:
    symbol: str
    minutes: int
    source: str
    server: str
    offset: int
    written: datetime
    tick: datetime
    current: datetime
    closed: tuple

    @property
    def step(self):
        return timedelta(minutes=self.minutes)

    @property
    def through(self):
        return self.closed[-1].opened+self.step

    def validate(self, now, *, fresh=True):
        check_symbol(self.symbol)
        if self.minutes not in (1,3,5) or not 1 <= len(self.closed) <= MAX_ROWS:
            raise FeedError("Need 1 to 50000 closed M1, M3 or M5 bars.")
        if not self.server.strip() or abs(self.offset)>50400 or self.offset%60:
            raise FeedError("Missing server label or invalid UTC correction.")
        if any(t.tzinfo is None or t.utcoffset()!=timedelta(0)
               for t in (now,self.written,self.current,self.tick)):
            raise FeedError("Feed and observation times must use UTC.")
        if fresh and not -3 <= (now-self.written).total_seconds() <= MAX_HEARTBEAT:
            raise FeedError("Stale or future snapshot. Check the feed and PC clock.")
        if fresh and not -3 <= (now-self.tick).total_seconds() <= MAX_TICK:
            raise FeedError("Stale or future quote. Check market hours and UTC offset.")
        if fresh and not self.current <= self.tick < self.current+self.step:
            raise FeedError("Quote and forming bar disagree. Waiting for prices to synchronize.")
        if self.current>now or (fresh and now>=self.current+self.step):
            raise FeedError("No current bar for this clock interval. Check the feed and UTC offset.")
        if self.current.second or self.current.microsecond or self.current.minute%self.minutes:
            raise FeedError("Misaligned current bar.")
        previous=None
        for c in self.closed:
            t=c.opened
            if (t.tzinfo is None or t.utcoffset()!=timedelta(0) or t.microsecond or
                    t.second or t.minute%self.minutes or t+self.step>self.current or
                    (previous is not None and t<=previous)):
                raise FeedError("Duplicate, unordered, misaligned or forming candle in closed history.")
            if (not all(p.is_finite() and p>0 for p in (c.open,c.high,c.low,c.close)) or
                    not c.low<=c.open<=c.high or not c.low<=c.close<=c.high):
                raise FeedError("Invalid OHLC prices.")
            previous=t
        return self


def default_folder():
    root=os.environ.get("APPDATA")
    if not root:
        raise FeedError("Use --folder for the shared ICT9 directory on this system.")
    return Path(root)/"MetaQuotes"/"Terminal"/"Common"/"Files"/"ICT9"


class Bridge:
    def __init__(self,folder=None):
        self.folder=Path(folder) if folder else default_folder()

    def close(self):
        pass

    def names(self,minutes):
        suffix=f".M{minutes}.tsv"
        for path in sorted(self.folder.glob("*"+suffix)):
            yield path.name[:-len(suffix)], "chart snapshot"

    def read(self,symbol,minutes,now):
        path=self.folder/f"{check_symbol(symbol)}.M{minutes}.tsv"
        try:
            lines=path.read_text(encoding="utf-8-sig").splitlines()
        except FileNotFoundError as exc:
            raise FeedError(f"No snapshot for {symbol} M{minutes}. Check the chart script and --folder.") from exc
        try:
            magic,name,tf,server,shift,written,tick,current,count=lines[0].split("\t")
            if (magic!="ICT9" or name!=symbol or int(tf)!=minutes or len(lines)!=int(count)+2 or
                    lines[-1]!=f"END\t{count}" or not 1<=int(count)<=MAX_ROWS):
                raise FeedError("Wrong symbol, interval or incomplete chart snapshot.")
            rows=tuple(bar(line.split("\t")) for line in lines[1:-1])
            return Frame(name,minutes,"bridge",server,int(shift),stamp(written),stamp(tick),
                         stamp(current),rows)
        except FeedError:
            raise
        except (ValueError,TypeError,ArithmeticError,IndexError,OverflowError,OSError) as exc:
            raise FeedError("Invalid ICT9 snapshot. Check the script version and next refresh.") from exc


class Terminal:
    """Optional MetaQuotes Python package. Never switches login or selects an instrument."""
    def __init__(self,path=None,count=1600,offset=0,api=None):
        if not 1<=count<=MAX_ROWS or abs(offset)>50400 or offset%60:
            raise FeedError("Use 1 to 50000 bars and a valid offset in whole minutes.")
        if api is None:
            try:
                import MetaTrader5 as api
            except (ImportError,OSError) as exc:
                raise FeedError("Install requirements-mt5.txt in Windows Python or use the chart bridge.") from exc
        self.api,self.path,self.count,self.offset=api,path,count,offset
        self.ready=False

    def close(self):
        if self.ready:
            self.ready=False
            self.api.shutdown()

    def failure(self,action):
        code=self.api.last_error()
        return FeedError(f"{action} failed (MT5 code {code[0] if code else 'unknown'}).")

    def connect(self):
        if not self.ready:
            params=(str(self.path),) if self.path else ()
            if not self.api.initialize(*params,timeout=10000):
                raise self.failure("MT5 connection")
            self.ready=True
        info=self.api.terminal_info()
        if info is None or not info.connected:
            self.close()
            raise FeedError("Terminal disconnected. Check the open MT5 session.")

    def names(self,minutes):
        self.connect()
        items=self.api.symbols_get()
        if items is None:
            raise self.failure("Symbol discovery")
        for item in items:
            yield item.name,("visible" if item.visible else "hidden")+" | "+item.description

    def read(self,symbol,minutes,now):
        check_symbol(symbol)
        if minutes not in (1,3,5):
            raise FeedError("Use M1, M3 or M5.")
        self.connect()
        mt=self.api
        info=mt.symbol_info(symbol)
        if not info or info.name!=symbol or not info.visible:
            raise FeedError("Check the exact symbol and show it in Market Watch.")
        # Read only the server label. Never store or log account objects or credentials.
        before=mt.account_info()
        if before is None:
            raise self.failure("Server check")
        rates=mt.copy_rates_from_pos(symbol,getattr(mt,f"TIMEFRAME_M{minutes}"),0,self.count+1)
        if rates is None or len(rates)<2:
            raise self.failure("Closed price history")
        quote=mt.symbol_info_tick(symbol)
        if quote is None:
            raise self.failure("Last quote")
        after=mt.account_info()
        if after is None or after.server!=before.server:
            raise FeedError("Server changed during the request.")
        # Physical order is oldest first. Bar zero (last row) supplies time only.
        shift=self.offset
        closed=tuple(bar([r[key] for key in ("time","open","high","low","close")],shift)
                     for r in rates[:-1])
        return Frame(symbol,minutes,"mt5",after.server,shift,now,stamp(quote.time-shift),
                     stamp(int(rates[-1]["time"])-shift),closed)
