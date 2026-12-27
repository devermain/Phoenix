"""A testable reading of the ICT 2022 morning model. All input times are UTC.

Follow replay_2022() from the bottom up. The current candle is checked against
previously confirmed levels before it can confirm a new three-bar swing.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from statistics import median

from strategy import Candle
from order_blocks import OB_FIELDS, BlockReview


@dataclass
class Swings:
    high: Decimal | None = None
    low: Decimal | None = None
    high_at: datetime | None = None
    low_at: datetime | None = None

    def update(self, bars):
        """Keep the most recently confirmed pivot on each side."""
        if len(bars) >= 3:
            left, middle, right = bars[-3:]
            if left.high < middle.high > right.high:
                self.high = middle.high
                self.high_at = middle.opened
            if left.low > middle.low < right.low:
                self.low = middle.low
                self.low_at = middle.opened

    def consume(self, bar):
        """Remove each level the first time price trades strictly beyond it."""
        taken = Swings()
        if self.high is not None and bar.high > self.high:
            taken.high, self.high = self.high, None
            taken.high_at, self.high_at = self.high_at, None
        if self.low is not None and bar.low < self.low:
            taken.low, self.low = self.low, None
            taken.low_at, self.low_at = self.low_at, None
        return taken


def displacement(previous, bar, bullish, factor):
    """Mechanical proxy for a decisive move. These numbers are adjustable."""
    if len(previous) < 5:
        return False
    typical = median(abs(b.close - b.open) for b in previous[-5:])
    body = bar.close - bar.open if bullish else bar.open - bar.close
    tail = bar.high - bar.close if bullish else bar.close - bar.low
    return body > 0 and body >= factor * typical and 4 * tail <= bar.high - bar.low


def fresh_gap(bars, origin, bullish):
    """Find the newest untouched gap from the extreme through the current bar."""
    for j in range(len(bars) - 1, origin + 1, -1):
        first, third = bars[j - 2], bars[j]
        if bullish:
            low, high = first.high, third.low
            untouched = all(b.low > high for b in bars[j + 1:])
        else:
            low, high = third.high, first.low
            untouched = all(b.high < low for b in bars[j + 1:])
        if low < high and untouched:
            return j, low, high
    return None


@dataclass
class Watch:
    bullish: bool
    sweep: int
    swept_level: Decimal
    pivot: Decimal
    opposing_15m: Decimal | None
    origin: int
    shift: int | None = None
    gap: tuple[int, Decimal, Decimal] | None = None
    ob: BlockReview | None = None
    fvg_touch: int | None = None

    @property
    def direction(self):
        return "bullish" if self.bullish else "bearish"

    def check_shift(self, bars, factor, log):
        """Shared displacement and invalidation rules for both 2022 models."""
        i = len(bars) - 1
        bar, origin = bars[i], bars[self.origin]
        new_extreme = bar.low < origin.low if self.bullish else bar.high > origin.high

        if self.shift is None:
            if i - self.sweep > 6:
                return "expired before the shift"
            if new_extreme:
                self.origin = i
            broke = bar.close > self.pivot if self.bullish else bar.close < self.pivot
            if not broke:
                return "waiting"
            if not displacement(bars[-6:-1], bar, self.bullish, factor):
                return "first close beyond the swing lacked displacement"
            self.shift = i
            log(f"MSS with displacement, close {bar.close} beyond {self.pivot}")
        elif new_extreme:
            return "sweep extreme broken after the shift"
        return None

    def advance(self, bars, factor, log, ob_mode="report"):
        """Return waiting, rejected, or retested. Never assume an intrabar fill."""
        problem = self.check_shift(bars, factor, log)
        if problem:
            return problem
        i, bar = len(bars) - 1, bars[-1]

        if self.gap is None:
            # If the breaking candle is C2, wait one more close to see C3.
            self.gap = fresh_gap(bars, self.origin, self.bullish)
            if self.gap:
                _, low, high = self.gap
                log(f"FVG {low} to {high} confirmed, watching for a later return")
                self.ob = BlockReview.at_confirmation(
                    bars, self.origin, self.shift, self.bullish, self.gap, log
                )
                rejected = self.ob.rejected_by(ob_mode)
                if rejected:
                    return rejected
            elif i > self.shift:
                return "no fresh directional FVG in the displacement leg"
            return "waiting"

        j, low, high = self.gap
        if i - max(j, self.shift) > 10:
            if self.fvg_touch is not None:
                return "missing order block retest within ten bars"
            return "no FVG return within ten bars"
        crossed = bar.close < low if self.bullish else bar.close > high
        if crossed:
            return "closed through the far edge of the FVG"
        self.ob.observe(i, bar, log)
        rejected = self.ob.rejected_by(ob_mode)
        if rejected:
            return rejected
        if self.fvg_touch is None and bar.low <= high and bar.high >= low:
            self.fvg_touch = i
            log("First later return into the FVG")
        if self.fvg_touch is None:
            return "waiting"
        if ob_mode != "report" and self.ob.touched is None:
            if i == self.fvg_touch:
                log("Waiting for the order block opening price")
            return "waiting"
        return "retested"


def new_watch(raid, internal, external, bar, i, bias, log):
    if raid.low is None and raid.high is None:
        return None
    if raid.low is not None and raid.high is not None:
        log("Skipped a two-sided 15m sweep")
        return None
    bullish = raid.low is not None
    swept = raid.low if bullish else raid.high
    pivot = internal.high if bullish else internal.low
    opposite = external.high if bullish else external.low
    direction = "bullish" if bullish else "bearish"
    if bias not in ("both", direction):
        log(f"Skipped {direction} sweep at {swept} under the bias filter")
        return None
    if pivot is None or (pivot <= swept if bullish else pivot >= swept):
        log(f"Skipped sweep at {swept}, no suitable pre-sweep swing")
        return None
    crossed_both = bar.high > pivot if bullish else bar.low < pivot
    if crossed_both:
        log(f"Skipped sweep at {swept}, same candle crossed the internal swing")
        return None
    log(f"{direction} watch, swept 15m level {swept}, internal swing {pivot}")
    return Watch(bullish, i, swept, pivot, opposite, i)


REPORT_FIELDS = (
    "direction", "sweep_close_ny", "swept_level", "internal_swing", "mss_close_ny",
    "mss_price", "fvg_close_ny", "ready_ny", "gap_low", "gap_high", "gap_midpoint",
    "leg_low", "leg_high", "equilibrium", "gap_zone", "opposing_15m_at_sweep",
    "retest_close_ny", "retest_close_kigali",
) + OB_FIELDS + ("candidate_close_ny", "candidate_close_kigali")


def result(watch, bars, step, ny, kigali):
    """Freeze the dealing range when both MSS and FVG were known."""
    j, low, high = watch.gap
    ready = max(watch.shift, j)
    leg = bars[watch.origin:ready + 1]
    bottom, top = min(b.low for b in leg), max(b.high for b in leg)
    midpoint, equilibrium = (high + low) / 2, (bottom + top) / 2
    zone = "equilibrium"
    if midpoint > equilibrium:
        zone = "premium"
    elif midpoint < equilibrium:
        zone = "discount"

    def close_ny(index):
        return (bars[index].opened + step).astimezone(ny).isoformat()

    return dict(direction=watch.direction, sweep_close_ny=close_ny(watch.sweep),
                swept_level=watch.swept_level, internal_swing=watch.pivot,
                mss_close_ny=close_ny(watch.shift), mss_price=bars[watch.shift].close,
                fvg_close_ny=close_ny(j), ready_ny=close_ny(ready),
                gap_low=low, gap_high=high, gap_midpoint=midpoint,
                leg_low=bottom, leg_high=top, equilibrium=equilibrium, gap_zone=zone,
                opposing_15m_at_sweep=watch.opposing_15m, retest_close_ny=close_ny(watch.fvg_touch),
                retest_close_kigali=(bars[watch.fvg_touch].opened + step).astimezone(kigali).isoformat(),
                **watch.ob.fields(bars, ny, close_ny, ready),
                candidate_close_ny=close_ny(-1),
                candidate_close_kigali=(bars[-1].opened + step).astimezone(kigali).isoformat())


def session_frames(candles, *, as_of, ny, minutes, start, end, factor, bias):
    """Supply a shared chronological view of the current day, one closed bar at a time.

    The histories and swing trackers are borrowed until the next iteration.
    Process each frame immediately. The current bar confirms pivots only after
    its own trading decisions are finished.
    """
    if minutes not in (1, 3, 5):
        raise ValueError("The 2022 model expects 1, 3 or 5 minute data.")
    if as_of.tzinfo is None or start >= end or not factor.is_finite() or factor <= 0:
        raise ValueError("Check the cutoff, session times and displacement factor.")
    if bias not in ("both", "bullish", "bearish"):
        raise ValueError("Use both, bullish or bearish for bias.")
    step = timedelta(minutes=minutes)
    count = 15 // minutes
    bars, higher = [], []
    internal, external = Swings(), Swings()
    day = None

    for bar in candles:
        closed = (bar.opened + step).astimezone(ny)
        if closed > as_of:
            break
        if bar.opened.minute % minutes or bar.opened.second or bar.opened.microsecond:
            raise ValueError("Candle opens must align to the selected minute interval.")
        opened = bar.opened.astimezone(ny)
        reset = opened.date() != day or (bool(bars) and bar.opened - bars[-1].opened != step)
        if reset:
            day = opened.date()
            bars, higher = [], []
            internal, external = Swings(), Swings()
        bars.append(bar)
        raid = external.consume(bar)
        inside = start <= opened.time() and closed.time() <= end and closed.date() == day
        yield closed, reset, inside, bars, internal, external, raid

        internal.consume(bar)
        internal.update(bars)
        if closed.minute % 15 == 0 and len(bars) >= count:
            chunk = bars[-count:]
            higher.append(Candle(chunk[0].opened, chunk[0].open, max(b.high for b in chunk),
                                 min(b.low for b in chunk), chunk[-1].close))
            external.update(higher)


def replay_2022(candles, *, as_of: datetime, ny, kigali, minutes=1,
                start=time(8, 30), end=time(11), bias="both",
                factor=Decimal("1.5"), aligned_only=False, trace=None, ob_mode="report"):
    """One active sequence per instrument. Every decision uses closed bars only."""
    if ob_mode not in ("report", "retest", "confluence"):
        raise ValueError("Use report, retest or confluence for ob_mode.")
    step = timedelta(minutes=minutes)
    watch = None

    def log(message):
        if trace:
            trace(f"{closed:%Y-%m-%d %H:%M} NY | {message}")

    frames = session_frames(candles, as_of=as_of, ny=ny, minutes=minutes, start=start,
                            end=end, factor=factor, bias=bias)
    for closed, reset, inside, bars, internal, external, raid in frames:
        if reset and watch:
            log("Reset pending watch at a new day or break in the data")
            watch = None
        bar = bars[-1]
        if not inside:
            if watch:
                log("Expired at session end")
            watch = None
        elif watch is None:
            watch = new_watch(raid, internal, external, bar, len(bars) - 1, bias, log)
        else:
            status = watch.advance(bars, factor, log, ob_mode)
            if status == "retested":
                row = result(watch, bars, step, ny, kigali)
                wanted = "discount" if watch.bullish else "premium"
                if aligned_only and row["gap_zone"] != wanted:
                    log(f"Skipped retest, gap midpoint {row['gap_midpoint']} outside {wanted}")
                else:
                    log(f"Candidate recorded, order block {watch.ob.status}")
                    yield row
            elif status != "waiting":
                log(f"Skipped, {status}")
            if status != "waiting":
                watch = None
    if watch:
        log("Replay ended with an unfinished sequence")
