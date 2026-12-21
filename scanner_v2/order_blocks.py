"""Sequence-based order blocks for the 2022 replay. No broker dependencies."""

from dataclasses import dataclass
from decimal import Decimal

from strategy import Candle


@dataclass(frozen=True)
class OrderBlock:
    first: int
    last: int
    opening: Decimal
    low: Decimal
    high: Decimal

    @property
    def length(self):
        return self.last - self.first + 1


def find_block(bars: list[Candle], origin: int, shift: int, bullish: bool):
    """Locate the opposing run at the sweep extreme, without using later prices.

    A reversal candle at the extreme can finish in the new direction.
    In that case only the immediately preceding run is eligible.
    """
    if not 0 <= origin < shift < len(bars):
        return None

    def opposing(candle):
        return candle.close < candle.open if bullish else candle.close > candle.open

    last = origin if opposing(bars[origin]) else origin - 1
    if last < 0 or not opposing(bars[last]):
        return None
    first = last
    while first > 0 and opposing(bars[first - 1]):
        first -= 1
    while last + 1 < shift and opposing(bars[last + 1]):
        last += 1

    # A run already in progress at the start of our data lacks a known first open.
    if first == 0:
        return None
    run = bars[first:last + 1]
    return OrderBlock(first, last, run[0].open, min(b.low for b in run), max(b.high for b in run))


@dataclass
class BlockReview:
    block: OrderBlock | None
    bullish: bool
    in_gap: bool | None
    status: str
    touched: int | None = None

    @classmethod
    def at_confirmation(cls, bars, origin, shift, bullish, gap, log):
        """Freeze the reference when the shift and the FVG are both known."""
        block = find_block(bars, origin, shift, bullish)
        if block is None:
            log("No complete opposing run at the sweep extreme")
            return cls(None, bullish, None, "unavailable")
        _, low, high = gap
        inside = low <= block.opening <= high
        price = bars[shift].close
        reclaimed = price > block.opening if bullish else price < block.opening
        where = "inside" if inside else "outside"
        unit = "candle" if block.length == 1 else "candles"
        log(f"Order block from {block.length} {unit}, first open {block.opening} "
            f"{where} the FVG, wick range {block.low} to {block.high}")
        if not reclaimed:
            log("The MSS close did not clear the block opening price")
            return cls(block, bullish, inside, "unconfirmed")
        return cls(block, bullish, inside, "untouched")

    def observe(self, i, bar, log):
        """A wick touch counts only on a later bar. A close through the far wick wins."""
        if self.status not in ("untouched", "retested"):
            return
        block = self.block
        failed = bar.close < block.low if self.bullish else bar.close > block.high
        if failed:
            self.status = "invalidated"
            log("Order block invalidated by a close beyond its far wick")
        elif self.touched is None and bar.low <= block.opening <= bar.high:
            self.touched = i
            self.status = "retested"
            log(f"Returned to the order block opening price {block.opening}")

    def rejected_by(self, mode):
        if mode == "report":
            return None
        if self.status not in ("untouched", "retested"):
            return f"order block {self.status}"
        if mode == "confluence" and not self.in_gap:
            return "order block opening price outside the FVG"
        return None

    def fields(self, bars, ny, close_ny, ready):
        block = self.block
        confirmed = self.status in ("untouched", "retested", "invalidated")
        return dict(
            ob_status=self.status,
            ob_start_ny=bars[block.first].opened.astimezone(ny).isoformat() if block else None,
            ob_last_open_ny=bars[block.last].opened.astimezone(ny).isoformat() if block else None,
            ob_candles=block.length if block else 0,
            ob_open=block.opening if block else None,
            ob_low=block.low if block else None,
            ob_high=block.high if block else None,
            ob_open_in_fvg=self.in_gap,
            ob_confirmed_close_ny=close_ny(ready) if confirmed else None,
            ob_retest_close_ny=close_ny(self.touched) if self.touched is not None else None,
        )


OB_FIELDS = (
    "ob_status", "ob_start_ny", "ob_last_open_ny", "ob_candles", "ob_open", "ob_low",
    "ob_high", "ob_open_in_fvg", "ob_confirmed_close_ny", "ob_retest_close_ny",
)
