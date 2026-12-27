"""Construct thirty fictional mornings for software checks. Never use for inference."""
import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
from pathlib import Path

import backtest
from scan import NY, UTC, load_candles

DEMO = Path(__file__).with_name("validation_examples.csv")

# Each event describes a sweep clock, direction (L/S) and artificial future.
# A lower-case direction removes one equal-level test. X means a quiet day.
# The paths deliberately change across periods, with wins, stops and gaps.
CASES = """
8L- 9S+ 0L+ 9s+ 8l- 0L~ 9L+ 8S- 0s+ 9L~ 8L+ 0S+
9S- 0S- 8L+ 0l- 9s+ 0L~
8S+ 9L+ 0S- 9L- 8s+ 0L+
0s+ 8L- 9L~ 0S! 9S+ X
""".split()
CLOCK = {"8": time(8, 30), "9": time(9, 30), "0": time(10)}


def mornings():
    source = {"L": {}, "S": {}}
    for b in load_candles(backtest.EXAMPLES):
        local = b.opened.astimezone(NY)
        if local.date() not in (date(2026, 7, 14), date(2026, 7, 16)):
            continue
        key = "L" if local.day == 14 else "S"
        source[key][local.hour*60+local.minute-570] = b.open, b.high, b.low, b.close
    day = date(2026, 10, 5)
    for i, case in enumerate(CASES):
        while day.weekday() > 4:
            day += timedelta(days=1)
        moment = datetime.combine(day, CLOCK.get(case[0], time(9, 30)), NY)
        key = "S" if "s" in case.lower() else "L"
        sign = 1 if key == "L" else -1
        shift = D(3*i)
        path = dict(source[key])
        if case != "X" and case[1].islower():
            # Move the second low/high away from the previously equal wick.
            o,h,l,c = path[-8]
            path[-8] = (o,h,l+2,c) if sign == 1 else (o,h-2,l,c)
        if case != "X":
            # Simulate prices relative to the signal close. No actual quotes.
            close = path[4][-1]
            moves = {"+": [-5, 12, 21, 44], "-": [-7, -16, -34],
                     "~": [13, 24, -4, 8, 42], "!": [-6, -42]}[case[2]]
            prev = close
            for j, move in enumerate(moves, 5):
                nxt = close + sign*move
                if case[2] == "!" and j == 6:
                    prev = nxt + sign
                path[j] = prev, max(prev,nxt)+1, min(prev,nxt)-1, nxt
                prev = nxt
        t = datetime.combine(day, time(7,30), NY)
        last = D(20025)
        while t.time() < time(11):
            k = (t-moment)//timedelta(minutes=1)
            bar = (last, last+1, last-1, last)
            if case != "X" and -60 <= k < 5+len(moves):
                bar = path[k]
            last = bar[-1]
            yield [t.astimezone(UTC).isoformat(), *(p+shift for p in bar)]
            t += timedelta(minutes=1)
        day += timedelta(days=1)


if __name__ == "__main__":
    with DEMO.open("x", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(("time", "open", "high", "low", "close"))
        writer.writerows(mornings())
