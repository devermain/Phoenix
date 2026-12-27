"""Export a standalone browser review of completed 2022 candidates."""

import json
from datetime import datetime, timedelta
from pathlib import Path


def chart_data(candles, rows, minutes, ny, kigali):
    """Make a compact slice per result, ending on the decision candle."""
    def clocks(stamp):
        return [stamp.astimezone(z).strftime("%H:%M") for z in (ny, kigali)]

    step = timedelta(minutes=minutes)
    by_open = {c.opened: i for i, c in enumerate(candles)}
    cases = []
    for row in rows:
        def index(key, opened=False):
            stamp = row[key]
            if not stamp:
                return None
            when = datetime.fromisoformat(stamp)
            return by_open[when if opened else when - step]

        sweep = index("sweep_close_ny")
        breaker = "breaker_low" in row
        last = index("invalidated_close_ny" if row.get("invalidated_close_ny") else "candidate_close_ny")
        first = index("prior_ob_start_ny" if breaker else "ob_start_ny", opened=True)
        left = min(sweep - 12, first - 2) if first is not None else sweep - 12
        start = sweep
        day = candles[sweep].opened.astimezone(ny).date()
        while start > max(0, left):
            prev = candles[start - 1].opened
            if candles[start].opened - prev != step or prev.astimezone(ny).date() != day:
                break
            start -= 1
        positions = dict(sweep=sweep, first=first, fvg=index("fvg_close_ny"), end=last)
        if breaker:
            positions.update(pivot=index("pivot_open_ny", opened=True),
                             established=index("prior_ob_confirmed_ny"),
                             ready=index("break_close_ny"), touch=index("retest_close_ny"))
        else:
            positions.update(mss=index("mss_close_ny"), ready=index("ready_ny"),
                             last=index("ob_last_open_ny", opened=True),
                             obTouch=index("ob_retest_close_ny"), gapTouch=index("retest_close_ny"))
        relative = {k: v - start if v is not None else None for k, v in positions.items()}
        bars = []
        for c in candles[start:last + 1]:
            bars.append(dict(t=clocks(c.opened), end=clocks(c.opened + step),
                             p=[str(n) for n in (c.open, c.high, c.low, c.close)]))
        cases.append(dict(row=row, pos=relative, bars=bars))
    return cases


def render(candles, rows, minutes, ny, kigali, symbol, mode, demo):
    data = dict(cases=chart_data(candles, rows, minutes, ny, kigali),
                symbol=symbol, minutes=minutes, mode=mode, demo=demo)
    # A filename, symbol or other input must never close the embedded data block.
    safe = json.dumps(data, default=str, allow_nan=False, separators=(",", ":"))
    safe = safe.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = Path(__file__).with_name("review_template.html").read_text(encoding="utf-8")
    return template.replace("__REVIEW_DATA__", safe)
