"""Replay the swing-based breaker pattern from the 2022 mentorship.

The block we test was established BEFORE the raid. A failed order block at an
arbitrary location is insufficient. No account, execution or P&L is involved.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from ict2022 import Watch, fresh_gap, new_watch, session_frames
from order_blocks import OrderBlock, find_block

INVALIDATED = "close through the far edge of the breaker"


@dataclass
class Breaker:
    setup: Watch
    liquidity_at: datetime
    pivot_index: int
    block: OrderBlock
    established: int
    low: Decimal
    high: Decimal
    touch: int | None = None
    gap: tuple[int, Decimal, Decimal] | None = None
    draw_reached: bool = False

    @property
    def overlap(self):
        if self.gap is None:
            return None
        _, gap_low, gap_high = self.gap
        lower, upper = max(self.low, gap_low), min(self.high, gap_high)
        return (lower, upper) if lower < upper else None

    @property
    def draw_status(self):
        if self.setup.opposing_15m is None:
            return "unavailable"
        return "reached" if self.draw_reached else "untouched"

    def note_draw(self, bar):
        level = self.setup.opposing_15m
        if level is not None:
            reached = bar.high >= level if self.setup.bullish else bar.low <= level
            self.draw_reached |= reached

    def advance(self, bars, factor, require_overlap, require_draw, log):
        """A close through the swing, then a later retest, then a hold."""
        i, bar = len(bars) - 1, bars[-1]
        w = self.setup
        self.note_draw(bar)
        if require_draw and self.draw_status != "untouched":
            return "opposing 15m level no longer untouched"
        problem = w.check_shift(bars, factor, log)
        if problem == "waiting":
            wick_crossed = bar.high > self.high if w.bullish else bar.low < self.low
            if wick_crossed:
                log("Wick crossed the pivot without a confirming close")
        if problem:
            return problem

        # Only the shift or the very next close can supply a fresh leg FVG.
        if i <= w.shift + 1 and self.gap is None:
            self.gap = fresh_gap(bars, w.origin, w.bullish)
            if self.gap:
                log(f"Displacement FVG {self.gap[1]} to {self.gap[2]}")
        if i == w.shift:
            log(f"Prior block failed. Watching {self.low} to {self.high} for a later return")
            return "waiting"
        if i - w.shift > 10:
            return "no completed retest and hold within ten bars"

        # Failure has priority over any tap within this candle.
        invalid = bar.close < self.low if w.bullish else bar.close > self.high
        if invalid:
            return INVALIDATED
        contact = bar.low <= self.high and bar.high >= self.low
        if require_overlap:
            if not self.overlap:
                return "no positive overlap between the displacement FVG and the breaker"
            _, gap_low, gap_high = self.gap
            gap_failed = bar.close < gap_low if w.bullish else bar.close > gap_high
            if gap_failed:
                return "close through the FVG"
        if self.touch is None:
            if not contact:
                return "waiting"
            if require_overlap:
                if self.gap[0] >= i:
                    return "the gap was not confirmed before the first retest"
                a, b = self.overlap
                if bar.low > b or bar.high < a:
                    return "first retest missed the overlapping prices"
            self.touch = i
            log("First later candle touched the breaker zone")
        held = bar.close > self.high if w.bullish else bar.close < self.low
        if not held:
            log("Waiting for a close back beyond the near edge")
            return "waiting"
        return "held"


def after_sweep(bars, step, raid, internal, external, bias, log):
    """Freeze the intervening pivot and verify that the earlier block existed."""
    i = len(bars) - 1
    w = new_watch(raid, internal, external, bars[-1], i, bias, log)
    if w is None:
        return None
    stamp = internal.high_at if w.bullish else internal.low_at
    prior = raid.low_at if w.bullish else raid.high_at
    if stamp < prior + timedelta(minutes=15):
        log("Skipped, pivot must follow the original 15m liquidity candle")
        return None
    p = (stamp - bars[0].opened) // step
    source = bars[p]
    correct_color = source.close > source.open if w.bullish else source.close < source.open
    if not correct_color:
        log("Skipped, pivot candle has the wrong direction or is a doji")
        return None

    # A bullish breaker starts with a bearish block at the high, and vice versa.
    block = find_block(bars, p, i, bullish=not w.bullish)
    if block is None:
        log("Skipped, incomplete pre-sweep block")
        return None
    for k in range(block.last + 1, i):
        price = bars[k].close
        cleared = price < block.opening if w.bullish else price > block.opening
        if cleared:
            log(f"Earlier block confirmed across {block.opening}, "
                f"pivot range {source.low} to {source.high}")
            candidate = Breaker(w, prior, p, block, k, source.low, source.high)
            candidate.note_draw(bars[i])
            return candidate
    log("Skipped, original block never cleared its opening price before the sweep")
    return None


FIELDS = (
    "direction", "liquidity_bar_open_ny", "swept_level", "sweep_close_ny",
    "sweep_extreme", "prior_ob_direction", "prior_ob_start_ny", "prior_ob_open",
    "prior_ob_low", "prior_ob_high", "prior_ob_confirmed_ny", "pivot_open_ny",
    "breaker_low", "breaker_high", "breaker_midpoint", "break_close_ny", "break_price",
    "fvg_close_ny", "gap_low", "gap_high", "overlap_low", "overlap_high",
    "retest_close_ny", "retest_close_kigali", "retest_low", "retest_high",
    "candidate_close_ny", "candidate_close_kigali", "hold_price", "bars_to_retest",
    "bars_to_hold", "opposing_15m_at_sweep", "draw_status"
)


def report(b, bars, step, ny, kigali, invalidated=False):
    w = b.setup

    def opened(i):
        return bars[i].opened.astimezone(ny).isoformat()

    def closed(i, zone=ny):
        return (bars[i].opened + step).astimezone(zone).isoformat()

    overlap_low, overlap_high = b.overlap or (None, None)
    gap_at, gap_low, gap_high = b.gap or (None, None, None)
    extreme = bars[w.origin].low if w.bullish else bars[w.origin].high
    touched = b.touch is not None
    record = dict(
        direction=w.direction, liquidity_bar_open_ny=b.liquidity_at.astimezone(ny).isoformat(),
        swept_level=w.swept_level, sweep_close_ny=closed(w.sweep), sweep_extreme=extreme,
        prior_ob_direction="bearish" if w.bullish else "bullish",
        prior_ob_start_ny=opened(b.block.first), prior_ob_open=b.block.opening,
        prior_ob_low=b.block.low, prior_ob_high=b.block.high,
        prior_ob_confirmed_ny=closed(b.established), pivot_open_ny=opened(b.pivot_index),
        breaker_low=b.low, breaker_high=b.high, breaker_midpoint=(b.low + b.high) / 2,
        break_close_ny=closed(w.shift), break_price=bars[w.shift].close,
        fvg_close_ny=closed(gap_at) if gap_at is not None else None,
        gap_low=gap_low, gap_high=gap_high, overlap_low=overlap_low, overlap_high=overlap_high,
        retest_close_ny=closed(b.touch) if touched else None,
        retest_close_kigali=closed(b.touch, kigali) if touched else None,
        retest_low=bars[b.touch].low if touched else None,
        retest_high=bars[b.touch].high if touched else None,
        candidate_close_ny=None if invalidated else closed(-1),
        candidate_close_kigali=None if invalidated else closed(-1, kigali),
        hold_price=None if invalidated else bars[-1].close,
        bars_to_retest=b.touch - w.shift if touched else None,
        bars_to_hold=None if invalidated else len(bars) - 1 - b.touch,
        opposing_15m_at_sweep=w.opposing_15m,
        draw_status=b.draw_status,
    )
    if invalidated:
        record["invalidated_close_ny"] = closed(-1)
    return record


def replay_breakers(candles, *, as_of, ny, kigali, minutes=1, start=time(8, 30),
                    end=time(11), bias="both", factor=Decimal("1.5"),
                    require_overlap=False, require_draw=False, trace=None, review=None):
    """Yield exactly one review row at the first qualifying hold of each watch."""
    step = timedelta(minutes=minutes)
    frames = session_frames(candles, as_of=as_of, ny=ny, minutes=minutes, start=start,
                            end=end, factor=factor, bias=bias)
    active = None

    def log(message):
        if trace:
            trace(f"{closed:%Y-%m-%d %H:%M} NY | {message}")

    for closed, reset, inside, bars, internal, external, raid in frames:
        if active and (reset or not inside):
            log("Discarded unfinished breaker at a session boundary or data gap")
            active = None
        if not inside:
            continue
        if active is None:
            active = after_sweep(bars, step, raid, internal, external, bias, log)
            if active and require_draw and active.draw_status != "untouched":
                log("Skipped, no untouched opposing 15m level")
                active = None
            continue
        outcome = active.advance(bars, factor, require_overlap, require_draw, log)
        if outcome == "waiting":
            continue
        if outcome == "held":
            log(f"{active.setup.direction.title()} breaker held at the close {bars[-1].close}")
            row = report(active, bars, step, ny, kigali)
            if review is not None:
                review.append(row.copy())
            yield row
        else:
            if outcome == INVALIDATED and review is not None:
                review.append(report(active, bars, step, ny, kigali, invalidated=True))
            log(f"Skipped, {outcome}")
        active = None
    if active:
        log("Replay ended with an unfinished breaker")
