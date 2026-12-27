"""Equal highs and lows. All prices use Decimal, all inputs are completed OHLC bars.

A pool is a price pattern, not evidence of actual stop orders. Its band is fixed
at confirmation. Repeated tests never move the boundary or rewrite its start.
"""

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal

from strategy import Candle


@dataclass(frozen=True)
class Rules:
    tolerance: Decimal = Decimal("0.50")
    min_bars: int = 3
    min_pullback: Decimal = Decimal("1.00")
    lookback: int = 60

    def __post_init__(self):
        for value in (self.tolerance, self.min_pullback):
            if not value.is_finite() or value < 0:
                raise ValueError("Tolerance and pullback must be finite and nonnegative.")
        if not 2 <= self.min_bars <= self.lookback <= 1440:
            raise ValueError("Require 2 <= min-bars <= pool-lookback <= 1440.")


def tip(bar, kind):
    return bar.high if kind == "EQH" else bar.low


def pivots(bars, i):
    """At the close of bar i, only its left neighbor can become a new swing."""
    if i < 2:
        return
    left, middle, right = bars[i - 2:i + 1]
    if left.high < middle.high > right.high:
        yield "EQH"
    if left.low > middle.low < right.low:
        yield "EQL"


def pullback(bars, first, second, kind):
    """Measure from the inner tip, excluding both pivot candles."""
    a, b = tip(bars[first], kind), tip(bars[second], kind)
    middle = bars[first + 1:second]
    if kind == "EQH":
        return min(a, b) - min(c.low for c in middle)
    return max(c.high for c in middle) - max(a, b)


@dataclass
class Pool:
    kind: str
    first: int
    second: int
    low: Decimal
    high: Decimal
    depth: Decimal
    extra: list[int] = field(default_factory=list)

    @property
    def edge(self):
        return self.high if self.kind == "EQH" else self.low

    @property
    def confirmed(self):
        return self.second + 1

    def crossing(self, bar):
        """Classify once, at the first strict breach of the outermost wick."""
        if self.kind == "EQH":
            if bar.high <= self.high:
                return None
            if bar.low > self.high:
                return "gap_beyond"
            if bar.close < self.low:
                return "swept"
            if bar.close > self.high:
                return "closed_beyond"
        else:
            if bar.low >= self.low:
                return None
            if bar.high < self.low:
                return "gap_beyond"
            if bar.close > self.high:
                return "swept"
            if bar.close < self.low:
                return "closed_beyond"
        return "in_band"


class Book:
    """Keep distinct price levels for one continuous stretch of one NY day."""

    def __init__(self, rules):
        self.rules = rules
        self.active = []
        self.seeds = {"EQH": [], "EQL": []}

    def add_pivot(self, bars, j, kind):
        rules = self.rules
        price = tip(bars[j], kind)
        # Do not count a third visit as a second overlapping pool.
        near = [p for p in self.active if p.kind == kind
                and abs(price - p.edge) <= rules.tolerance]
        if near:
            pool = min(near, key=lambda p: abs(price - p.edge))
            previous = pool.extra[-1] if pool.extra else pool.second
            if (j - previous >= rules.min_bars and
                    pullback(bars, previous, j, kind) >= rules.min_pullback):
                pool.extra.append(j)
            return None

        # Among qualifying anchors choose the nearest price, then the newest.
        eligible = []
        for a in self.seeds[kind]:
            a_price = tip(bars[a], kind)
            delta = abs(price - a_price)
            if j - a < rules.min_bars or delta > rules.tolerance:
                continue
            low, high = sorted((a_price, price))
            middle = bars[a + 1:j]
            if kind == "EQH" and any(c.high > high for c in middle):
                continue
            if kind == "EQL" and any(c.low < low for c in middle):
                continue
            depth = pullback(bars, a, j, kind)
            if depth >= rules.min_pullback:
                eligible.append((delta, -a, Pool(kind, a, j, low, high, depth)))
        if not eligible:
            self.seeds[kind].append(j)
            return None

        pool = min(eligible, key=lambda item: item[:2])[2]
        self.active.append(pool)
        self.seeds[kind] = [k for k in self.seeds[kind]
                            if abs(tip(bars[k], kind) - pool.edge) > rules.tolerance]
        return pool

    def advance(self, bars, i):
        """Return terminal events and newly confirmed pools, never a future bar."""
        closed, formed, surviving, retested = [], [], [], []
        for pool in self.active:
            state = pool.crossing(bars[i])
            if state:
                closed.append((pool, state))
            else:
                surviving.append(pool)
        self.active = surviving
        j = i - 1
        for kind, indices in self.seeds.items():
            self.seeds[kind] = [k for k in indices if j - k <= self.rules.lookback]
        for kind in pivots(bars, i):
            pool = self.add_pivot(bars, j, kind)
            if pool:
                formed.append(pool)
        for pool in self.active:
            if pool.extra and pool.extra[-1] == j:
                retested.append(pool)
        return closed, formed, retested


FIELDS = (
    "kind", "side", "first_open_ny", "first_price", "second_open_ny", "second_price",
    "band_low", "band_high", "outer_edge", "difference", "bars_apart", "pullback",
    "confirmed_close_ny", "confirmed_close_kigali", "tests", "extra_open_ny", "status",
    "cross_close_ny", "cross_close_kigali", "cross_extreme", "cross_close_price",
    "overshoot", "observed_until_ny", "end_reason",
)


def snapshot(pool, bars, i, state, reason, step, ny, kigali):
    def opened(k):
        return bars[k].opened.astimezone(ny).isoformat()

    def closed(k, zone):
        return (bars[k].opened + step).astimezone(zone).isoformat()

    crossed = state != "active"
    extreme = tip(bars[i], pool.kind) if crossed else None
    return dict(
        kind=pool.kind, side="buy-side" if pool.kind == "EQH" else "sell-side",
        first_open_ny=opened(pool.first), first_price=tip(bars[pool.first], pool.kind),
        second_open_ny=opened(pool.second), second_price=tip(bars[pool.second], pool.kind),
        band_low=pool.low, band_high=pool.high, outer_edge=pool.edge,
        difference=pool.high - pool.low, bars_apart=pool.second - pool.first,
        pullback=pool.depth, confirmed_close_ny=closed(pool.confirmed, ny),
        confirmed_close_kigali=closed(pool.confirmed, kigali), tests=2 + len(pool.extra),
        extra_open_ny="|".join(opened(j) for j in pool.extra), status=state,
        cross_close_ny=closed(i, ny) if crossed else None,
        cross_close_kigali=closed(i, kigali) if crossed else None,
        cross_extreme=extreme, cross_close_price=bars[i].close if crossed else None,
        overshoot=abs(extreme - pool.edge) if crossed else None,
        observed_until_ny=closed(i, ny), end_reason=reason,
    )


def replay_liquidity(candles, *, as_of: datetime, ny, kigali, minutes=1, start=time(8, 30),
                     end=time(11), rules=Rules(), trace=None):
    """One row per pair present during the review window, including active levels.

    Earlier, continuous same-day bars supply context. Pools consumed before
    the window opens are discarded. No carry across data gaps or NY midnight.
    """
    if minutes not in (1, 3, 5, 15) or start >= end or as_of.tzinfo is None:
        raise ValueError("Use 1, 3, 5 or 15 minutes, an aware cutoff and a same-day window.")
    step = timedelta(minutes=minutes)
    book, bars = Book(rules), []
    seen_window = False
    day = None

    def pending(reason):
        if seen_window:
            for pool in book.active:
                yield snapshot(pool, bars, len(bars)-1, "active", reason, step, ny, kigali)

    for bar in candles:
        if bar.opened.tzinfo is None:
            raise ValueError("Candle times must carry an offset.")
        if bar.opened + step > as_of:
            break
        if bar.opened.minute % minutes or bar.opened.second or bar.opened.microsecond:
            raise ValueError("Align candle opens with the selected minute interval.")
        opened = bar.opened.astimezone(ny)
        closed = (bar.opened + step).astimezone(ny)
        if bars and bar.opened <= bars[-1].opened:
            raise ValueError("Candle times must be unique and increasing.")
        if day != opened.date() or (bars and bar.opened - bars[-1].opened != step):
            yield from pending("day_end" if day != opened.date() else "data_gap")
            book, bars, seen_window, day = Book(rules), [], False, opened.date()
        if closed.date() != day or closed.time() > end:
            if seen_window:
                yield from pending("session_end")
                seen_window = False
            continue
        bars.append(bar)
        i = len(bars) - 1
        outcomes, formed, retested = book.advance(bars, i)
        if opened.time() < start:
            continue
        if trace and not seen_window:
            for pool in book.active + [p for p, _ in outcomes]:
                if pool.confirmed < i:
                    trace(f"{opened:%Y-%m-%d %H:%M} NY | carried in {pool.kind} at {pool.edge}")
        seen_window = True
        for pool, state in outcomes:
            if trace:
                trace(f"{closed:%Y-%m-%d %H:%M} NY | {pool.kind} {pool.edge} "
                      f"{state}, close {bar.close}")
            yield snapshot(pool, bars, i, state, "crossed", step, ny, kigali)
        if trace:
            for pool in formed:
                trace(f"{closed:%Y-%m-%d %H:%M} NY | {pool.kind} confirmed "
                      f"{pool.low} to {pool.high}, {pool.second-pool.first} bars apart")
            for pool in retested:
                trace(f"{closed:%Y-%m-%d %H:%M} NY | {pool.kind} test "
                      f"{2 + len(pool.extra)} confirmed, edge unchanged at {pool.edge}")
        if closed.time() == end:
            yield from pending("session_end")
            seen_window = False
    yield from pending("last_closed_bar")


MATCH_FIELDS = ("eq_kind", "eq_status", "eq_confirmed_ny", "eq_low", "eq_high", "eq_tests")


def match_sweeps(rows, pools, mode, trace=None):
    """Annotate or filter completed setups using only the original 15m raid bar."""
    if mode not in ("report", "require"):
        raise ValueError("Use report or require to match equal levels.")
    events = {}
    for p in pools:
        if p["cross_close_ny"]:
            key = (datetime.fromisoformat(p["cross_close_ny"]), p["kind"])
            events.setdefault(key, []).append(p)
    result = []
    for row in rows:
        kind = "EQL" if row["direction"] == "bullish" else "EQH"
        stamp = datetime.fromisoformat(row["sweep_close_ny"])
        price = row["swept_level"]
        matches = [p for p in events.get((stamp, kind), ())
                   if p["band_low"] <= price <= p["band_high"]
                   and datetime.fromisoformat(p["confirmed_close_ny"]) < stamp]
        match = min(matches, key=lambda p: abs(p["outer_edge"]-price), default=None)
        state = match["status"] if match else "none"
        if trace:
            trace(f"{stamp} | matching {kind} at 15m level {price}: {state}")
        if mode == "require" and state != "swept":
            continue
        result.append(dict(row, eq_kind=kind if match else None, eq_status=state,
                           eq_confirmed_ny=match["confirmed_close_ny"] if match else None,
                           eq_low=match["band_low"] if match else None,
                           eq_high=match["band_high"] if match else None,
                           eq_tests=match["tests"] if match else None))
    return result
