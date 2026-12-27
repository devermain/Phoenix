"""Price rules for a single candidate. See scan.py for the clock and CSV reader."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class Candle:
    opened: datetime  # UTC, at the start of the bar
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class Setup:
    direction: str
    swept_level: Decimal
    gap_low: Decimal
    gap_high: Decimal
    opposite_level: Decimal
    middle_close_break: bool


def detect_setup(history: list[Candle], c1: Candle, c2: Candle, c3: Candle) -> Setup | None:
    """Check three consecutive, closed candles against the range BEFORE c1."""
    if not history:
        raise ValueError("The sweep needs an earlier price range.")

    floor = min(bar.low for bar in history)
    ceiling = max(bar.high for bar in history)

    # A sweep must close back inside. Skip candles that cross both sides
    # because these prices cannot tell us which side broke first.
    if not floor < c1.close < ceiling:
        return None
    swept_low = c1.low < floor
    swept_high = c1.high > ceiling
    if swept_low and swept_high:
        return None

    # Test wick tips. A touch leaves no gap, and candle colors do not matter.
    if swept_low and c1.high < c3.low:
        return Setup("bullish", floor, c1.high, c3.low, ceiling, c2.close > ceiling)

    if swept_high and c1.low > c3.high:
        return Setup("bearish", ceiling, c3.high, c1.low, floor, c2.close < floor)

    return None
