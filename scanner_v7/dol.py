"""Draw on Liquidity. Freeze a directional map at each existing candidate close.

A target is a price reference, not a forecast. Only the completed prefix of the
price series is visible to the session, swing and equal-level checks.
"""
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
import json

from ict2022 import session_frames
from liquidity import Book, Rules

UTC = timezone.utc
FIELDS = (
    "dol_mode", "dol_coverage", "dol_range_ny", "dol_close", "dol_count",
    "dol_source", "dol_level", "dol_distance", "dol_next_source", "dol_next_level",
    "dol_next_distance", "dol_audit",
)


@dataclass(frozen=True)
class Settings:
    start: time = time(8, 30)
    end: time = time(9, 30)
    coverage: str = "strict"

    def validate(self, minutes):
        if self.coverage not in ("strict", "observed"):
            raise ValueError("Use strict or observed coverage for DOL.")
        if minutes not in (1, 3, 5):
            raise ValueError("DOL expects 1, 3 or 5 minute data.")
        for t in (self.start, self.end):
            if t.tzinfo or t.second or t.microsecond or t.minute % minutes:
                raise ValueError("Align the DOL range to local New York bar opens.")
        if self.start >= self.end:
            raise ValueError("The DOL range must start and finish on one NY date, in that order.")


def previous_weekday(day):
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def stamp(value, zone):
    return value.astimezone(zone).isoformat() if value is not None else None


class History:
    """Index a single symbol once. All subsequent slice ends are exclusive."""

    def __init__(self, candles, minutes, ny, kigali, settings=Settings(), rules=Rules()):
        settings.validate(minutes)
        self.settings = settings
        self.rules = rules
        self.minutes = minutes
        self.step = timedelta(minutes=minutes)
        self.ny = ny
        self.kigali = kigali
        self.bars = candles
        self.times = []
        for b in candles:
            t = b.opened
            if t.tzinfo is None or t.minute % minutes or t.second or t.microsecond:
                raise ValueError("DOL requires aligned candle opens with UTC offsets.")
            t = t.astimezone(UTC)
            if self.times and t <= self.times[-1]:
                raise ValueError("DOL requires unique chronological candles.")
            self.times.append(t)

    def clock(self, day, value):
        return datetime.combine(day, value, self.ny).astimezone(UTC)

    def between(self, start, end):
        return self.bars[bisect_left(self.times, start):bisect_left(self.times, end)]

    def snapshot(self, row):
        if row["direction"] not in ("bullish", "bearish"):
            raise ValueError("DOL needs a bullish or bearish setup.")
        bullish = row["direction"] == "bullish"
        cut = datetime.fromisoformat(row["candidate_close_ny"])
        sweep = datetime.fromisoformat(row["sweep_close_ny"])
        if cut.tzinfo is None or sweep.tzinfo is None or sweep > cut:
            raise ValueError("Use an offset-aware sweep and a later candidate close.")
        cut, sweep = cut.astimezone(UTC), sweep.astimezone(UTC)
        last = bisect_left(self.times, cut)
        if not last or self.times[last - 1] + self.step != cut:
            raise ValueError("The candidate must match a completed input candle.")
        close = self.bars[last - 1].close
        day = cut.astimezone(self.ny).date()
        first = last - 1
        midnight = self.clock(day, time.min)
        while (first and self.times[first - 1] >= midnight
               and self.times[first] - self.times[first - 1] == self.step):
            first -= 1
        today = self.bars[first:last]
        if not self.times[first] < sweep or (cut - sweep) % self.step:
            raise ValueError("The sweep and candidate must share a continuous NY session.")
        audit = []

        def add(code, price=None, known=None, state=None, *, inner=None, partial=False, origins=()):
            """After confirmation, even exact contact removes an untouched objective."""
            hit = None
            boundary = price if inner is None else inner
            if state is None:
                for bar in self.between(known, cut):
                    if (bar.high >= boundary if bullish else bar.low <= boundary):
                        hit = bar.opened + self.step
                        state = "passed" if (bar.low > price if bullish else bar.high < price) else "touched"
                        break
                if not state:
                    ahead = price > close if bullish else price < close
                    state = "eligible" if ahead else "wrong_side"
            audit.append(dict(source=code, price=price, inner=inner, state=state,
                              opens_ny=[stamp(t, self.ny) for t in origins],
                              opens_kigali=[stamp(t, self.kigali) for t in origins],
                              known_ny=stamp(known, self.ny), known_kigali=stamp(known, self.kigali),
                              contact_ny=stamp(hit, self.ny), contact_kigali=stamp(hit, self.kigali),
                              partial=partial, rank=None))

        def window(code, date, start, end, previous=False):
            a, b = self.clock(date, start), self.clock(date, end)
            if b > cut:
                add(code, state="not_closed")
                return
            bars = self.between(a, b)
            if not bars or len(bars) * self.step != b - a:
                add(code, state="incomplete_range")
                return
            extreme = max(bars, key=lambda c: c.high) if bullish else min(bars, key=lambda c: c.low)
            price = extreme.high if bullish else extreme.low
            missing = (last - bisect_left(self.times, b)) * self.step != cut - b
            if missing and not (previous and self.settings.coverage == "observed"):
                add(code, price, b, "history_gap", partial=True, origins=(extreme.opened,))
                return
            add(code, price, b, partial=missing, origins=(extreme.opened,))

        window("PDH" if bullish else "PDL", previous_weekday(day), time(9, 30), time(16),
               previous=True)
        window("Session H" if bullish else "Session L", day, self.settings.start, self.settings.end)

        # Recover the exact confirmation of the original opposing 15-minute swing.
        # Use the same frame builder as the two detectors to avoid a second pivot rule.
        swing = row["opposing_15m_at_sweep"]
        code = "15m H" if bullish else "15m L"
        if swing is None:
            add(code, state="absent")
        else:
            frames = session_frames(today, as_of=sweep, ny=self.ny, minutes=self.minutes,
                                    start=time.min, end=time.max, factor=Decimal(1), bias="both")
            pivot = None
            for _, _, _, _, _, external, _ in frames:
                value = external.high if bullish else external.low
                pivot = (external.high_at if bullish else external.low_at) if value == swing else None
            if pivot is None:
                add(code, swing, state="unconfirmed")
            else:
                add(code, swing, pivot + timedelta(minutes=30), origins=(pivot,))

        # Retain formed pairs for the audit, including those later removed by Book.
        # A visit to the near edge is enough to disqualify a pristine band.
        kind = "EQH" if bullish else "EQL"
        book = Book(self.rules)
        found = False
        for i in range(len(today)):
            _, formed, _ = book.advance(today, i)
            for pool in formed:
                if pool.kind != kind:
                    continue
                found = True
                add(kind, pool.edge, today[i].opened + self.step,
                    inner=pool.low if bullish else pool.high,
                    origins=(today[pool.first].opened, today[pool.second].opened))
        if not found:
            add(kind, state="absent")

        groups = {}
        for item in audit:
            if item["state"] == "eligible":
                groups.setdefault(item["price"], []).append(item)
        ordered = sorted(groups, key=lambda p: abs(p - close))
        for rank, price in enumerate(ordered, 1):
            for item in groups[price]:
                item["rank"] = rank

        def target(index):
            if index >= len(ordered):
                return None, None, None
            price = ordered[index]
            codes = [item["source"] for item in groups[price]]
            return " + ".join(dict.fromkeys(codes)), price, abs(price - close)

        source, level, distance = target(0)
        second, next_level, next_distance = target(1)
        return dict(dol_coverage=self.settings.coverage,
                    dol_range_ny=f"{self.settings.start:%H:%M}-{self.settings.end:%H:%M}",
                    dol_close=close, dol_count=len(ordered),
                    dol_source=source, dol_level=level, dol_distance=distance,
                    dol_next_source=second, dol_next_level=next_level, dol_next_distance=next_distance,
                    dol_audit=json.dumps(audit, default=str, separators=(",", ":")))

    def annotate(self, rows, mode, trace=None):
        if mode not in ("report", "require"):
            raise ValueError("Use report or require for DOL.")
        result = []
        for row in rows:
            details = self.snapshot(row)
            if trace:
                trace(f"{row['candidate_close_ny']} | DOL from close {details['dol_close']}")
                for item in json.loads(details["dol_audit"]):
                    tags = [item["source"], item["price"], item["state"]]
                    if item["rank"]:
                        tags.append(f"rank {item['rank']}")
                    if item["contact_ny"]:
                        tags.append(f"at {item['contact_ny']}")
                    if item["partial"]:
                        tags.append("missing bars")
                    trace("  " + " | ".join(tag for tag in tags if tag))
            if mode == "require" and not details["dol_count"]:
                continue
            result.append(dict(row, dol_mode=mode, **details))
        return result
