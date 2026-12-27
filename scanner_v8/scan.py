"""Replay one instrument's historical candles. No connection to a trading account."""

import argparse
import csv
from collections import deque
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from strategy import Candle, Setup, detect_setup
from ict2022 import REPORT_FIELDS, replay_2022
from breakers import FIELDS as BREAKER_FIELDS, replay_breakers
import liquidity
import dol
import trade_plan
import backtest

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE / "example.csv"
MORNING = HERE / "morning.csv"
BREAKERS = HERE / "breaker_examples.csv"
POOLS = HERE / "liquidity_examples.csv"
DRAWS = HERE / "draw_examples.csv"
UTC = timezone.utc


def load_zone(name):
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:  # Some Windows installations lack zone data.
        with (HERE / "zones" / name).open("rb") as source:
            return ZoneInfo.from_file(source, key=name)


NY = load_zone("America/New_York")
KIGALI = load_zone("Africa/Kigali")


def load_candles(path, offset=None):
    """Read ISO timestamps or tab-separated <DATE> and <TIME> columns."""
    previous = None
    with path.open(encoding="utf-8-sig", newline="") as source:
        header = source.readline()
        delimiter = "\t" if "\t" in header else ","
        names = [s.strip().strip("<>").lower() for s in header.split(delimiter)]
        if not {"time", "open", "high", "low", "close"}.issubset(names):
            raise ValueError("Expected headers time,open,high,low,close.")
        if len(set(names)) != len(names):
            raise ValueError("Duplicate column name.")
        for n, row in enumerate(csv.DictReader(source, names, delimiter=delimiter), 2):
            try:
                if None in row or None in row.values():
                    raise ValueError("column count differs from the header")
                stamp = row["time"].strip()
                if "date" in row:
                    stamp = row["date"].strip().replace(".", "-") + "T" + stamp
                opened = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                if opened.tzinfo is None:
                    if offset is None:
                        raise ValueError("use a timestamp with a UTC offset or pass --offset")
                    opened = opened.replace(tzinfo=offset)
                opened = opened.astimezone(UTC)
                if previous is not None and opened <= previous:
                    raise ValueError("times must be unique and increasing")
                prices = [Decimal(row[k]) for k in ("open", "high", "low", "close")]
                if not all(p.is_finite() for p in prices):
                    raise ValueError("non-finite price")
                o, h, low, c = prices
                if not (low <= o <= h and low <= c <= h):
                    raise ValueError("open and close must be between low and high")
            except (ValueError, InvalidOperation) as error:
                raise ValueError(f"Data row {n}: {error}") from error
            previous = opened
            yield Candle(opened, o, h, low, c)


def scan(candles, *, as_of, minutes=5, lookback=5, start=time(10), end=time(11),
         require_break=False):
    """Yield (sweep open, confirmation time, setup) in chronological order."""
    if minutes < 1 or lookback < 1 or start >= end:
        raise ValueError("Use positive minutes and lookback, and a same-day window.")
    if as_of.tzinfo is None:
        raise ValueError("as_of must carry a time zone.")
    step = timedelta(minutes=minutes)
    window = deque(maxlen=lookback + 3)
    for bar in candles:
        confirmed = bar.opened + step
        if confirmed > as_of:
            break  # The last candle may still be forming.
        if window and bar.opened - window[-1].opened != step:
            window.clear()  # Do not manufacture a gap across missing candles.
        window.append(bar)
        if len(window) < window.maxlen:
            continue

        first = window[-3].opened.astimezone(NY)
        last = confirmed.astimezone(NY)
        if first.date() != last.date() or first.time() < start or last.time() > end:
            continue
        if window[0].opened.astimezone(NY).date() != first.date():
            continue

        *history, c1, c2, c3 = window
        match = detect_setup(history, c1, c2, c3)
        if match and (not require_break or match.middle_close_break):
            yield first, last, match


FIELDS = ("symbol", "minutes", "lookback", "direction", "sweep_open_ny", "confirmed_ny",
          "confirmed_kigali", "swept_level", "gap_low", "gap_high", "opposite_level",
          "middle_close_break")


def report_row(symbol, minutes, lookback, first, last, match: Setup):
    return (symbol, minutes, lookback, match.direction, first.isoformat(),
            last.isoformat(), last.astimezone(KIGALI).isoformat(), match.swept_level,
            match.gap_low, match.gap_high, match.opposite_level, match.middle_close_break)


def parse_offset(value):
    try:
        return datetime.strptime(value, "%z").tzinfo
    except ValueError as error:
        raise argparse.ArgumentTypeError("Expected a UTC offset such as +02:00.") from error


def point_distance(value):
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise argparse.ArgumentTypeError("Expected a decimal distance in price points.") from error
    if not number.is_finite() or number < 0:
        raise argparse.ArgumentTypeError("Expected a finite, nonnegative number of points.")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="CSV or TSV (default: fictional demo)")
    parser.add_argument("--symbol", help="instrument label for the report")
    parser.add_argument("--model", choices=("2022", "basic", "breaker", "liquidity"), default="2022")
    parser.add_argument("--equal", choices=("report", "require"),
                        help="annotate 2022 or breaker setups, or require an EQH/EQL sweep")
    parser.add_argument("--dol", choices=("report", "require"),
                        help="rank untouched objectives at the candidate close or require at least one")
    parser.add_argument("--plan", choices=("report", "require"),
                        help="illustrate independent offline plans or keep only qualifying plans")
    parser.add_argument("--backtest", choices=("fixed", "breakeven", "compare"),
                        help="replay plans after confirmation, with fixed or entry-price stops or both")
    parser.add_argument("--horizon", type=int, help="bars from signal through time exit, default 30")
    parser.add_argument("--wait-bars", type=int, help="bars to wait for a midpoint entry, default 5")
    parser.add_argument("--summary", type=Path, help="write a backtest summary to a new .json file")
    parser.add_argument("--profile", type=Path, help="JSON contract and account assumptions for --plan")
    parser.add_argument("--entry", choices=("close", "midpoint"),
                        help="setup close reference or a future zone midpoint retracement")
    parser.add_argument("--equity", type=point_distance, help="override modeled account equity")
    parser.add_argument("--risk-pct", type=point_distance, help="override percent of equity per setup")
    parser.add_argument("--buffer-ticks", type=int, help="stop buffer beyond the setup extreme")
    parser.add_argument("--min-r", type=point_distance, help="minimum net reward in R across all exits")
    parser.add_argument("--range-start", type=time.fromisoformat, help="DOL range start in NY (08:30)")
    parser.add_argument("--range-end", type=time.fromisoformat, help="DOL range end in NY (09:30)")
    parser.add_argument("--dol-coverage", choices=("strict", "observed"),
                        help="strict by default, observed permits gaps after the previous session")
    parser.add_argument("--tolerance", type=point_distance, help="maximum wick difference in price points (0.50)")
    parser.add_argument("--min-bars", type=int, help="minimum separation of swing centers (3)")
    parser.add_argument("--min-pullback", type=point_distance, help="minimum move away in price points (1.00)")
    parser.add_argument("--pool-lookback", type=int, help="maximum distance between the first two swings (60)")
    parser.add_argument("--minutes", type=int, help="bar duration, default 1 for 2022 or 5 for basic")
    parser.add_argument("--lookback", type=int, help="basic only, bars before the sweep (5)")
    parser.add_argument("--start", type=time.fromisoformat, help="NY start, 08:30 for 2022 or 10:00 for basic")
    parser.add_argument("--end", type=time.fromisoformat, default=time(11), help="New York HH:MM (11:00)")
    parser.add_argument("--offset", type=parse_offset, help="UTC offset for timestamps without a zone")
    parser.add_argument("--require-break", action="store_true", help="basic only, require C2 range break")
    parser.add_argument("--trace", action="store_true", help="explain each sequence")
    parser.add_argument("--bias", choices=("bullish", "bearish", "both"), help="manual direction filter")
    parser.add_argument("--factor", help="displacement body multiple (1.5)")
    parser.add_argument("--require-overlap", action="store_true",
                        help="breaker only, require a return to the overlap with an earlier FVG")
    parser.add_argument("--require-draw", action="store_true",
                        help="breaker only, require the opposing 15m level to remain untouched")
    parser.add_argument("--aligned-only", action="store_true",
                        help="2022 only, bullish gap midpoint in discount or bearish in premium")
    parser.add_argument("--ob", choices=("report", "retest", "confluence"),
                        help="2022 order blocks: annotate (default), require a retest, "
                             "or require a retest of an opening price inside the FVG")
    parser.add_argument("--out", type=Path, help="save results to a new CSV file")
    parser.add_argument("--chart", type=Path, help="create a standalone HTML review for any non-basic model")
    args = parser.parse_args()
    basic = args.model == "basic"
    breaker = args.model == "breaker"
    pools_only = args.model == "liquidity"
    if args.backtest:
        if args.plan == "require":
            parser.error("--backtest keeps rejected plans for the audit. Omit --plan require.")
        args.plan = "report"
        args.horizon = 30 if args.horizon is None else args.horizon
        args.wait_bars = 5 if args.wait_bars is None else args.wait_bars
        if args.summary and args.summary.suffix.lower() != ".json":
            parser.error("Use a .json filename for --summary.")
        if args.summary and args.out and args.summary.resolve() == args.out.resolve():
            parser.error("Use separate filenames for the journal and summary.")
    elif any(v is not None for v in (args.horizon, args.wait_bars, args.summary)):
        parser.error("Use --horizon, --wait-bars and --summary with --backtest.")
    if args.plan:
        if pools_only or basic:
            parser.error("--plan applies to --model 2022 or --model breaker.")
        args.dol = args.dol or "report"
        args.entry = args.entry or "close"
    elif any(v is not None for v in (args.profile, args.entry, args.equity, args.risk_pct,
                                      args.buffer_ticks, args.min_r)):
        parser.error("Use risk, profile and entry settings with --plan report or --plan require.")
    if args.dol and (pools_only or basic):
        parser.error("--dol applies to --model 2022 or --model breaker.")
    if not args.dol and (args.range_start or args.range_end or args.dol_coverage):
        parser.error("--range-start, --range-end and --dol-coverage need --dol.")
    if args.equal and (pools_only or basic):
        parser.error("--equal applies to --model 2022 or --model breaker.")
    if pools_only and (args.bias or args.factor is not None or args.aligned_only or args.ob):
        parser.error("The liquidity model maps both sides without strategy filters.")
    if not (pools_only or args.equal or args.dol) and any(v is not None for v in
            (args.tolerance, args.min_bars, args.min_pullback, args.pool_lookback)):
        parser.error("Use level settings with --model liquidity, --dol or --equal.")
    if not breaker and (args.require_overlap or args.require_draw):
        parser.error("--require-overlap and --require-draw need --model breaker.")
    if breaker and (args.ob or args.aligned_only):
        parser.error("--ob and --aligned-only apply to --model 2022.")
    if basic and (args.trace or args.bias or args.factor is not None or args.aligned_only or args.ob or args.chart):
        parser.error("The basic model does not support 2022 filters, tracing or charts.")
    if args.chart and args.chart.suffix.lower() != ".html":
        parser.error("Use an .html filename for --chart.")
    if args.chart and args.out and args.chart.resolve() == args.out.resolve():
        parser.error("Use separate paths for --chart and --out.")
    for target in (args.out, args.chart, args.summary):
        if target and target.exists():
            parser.error(f"{target} already exists. Choose a new output filename.")
    args.ob = args.ob or "report"
    if not basic and (args.lookback is not None or args.require_break):
        parser.error("--lookback and --require-break apply to --model basic.")
    args.start = args.start or (time(10) if basic else time(8, 30))
    if args.minutes is None:
        args.minutes = 5 if basic else 1
    if args.lookback is None:
        args.lookback = 5
    examples = {"basic": EXAMPLE, "2022": MORNING, "breaker": BREAKERS, "liquidity": POOLS}
    path = args.file or (backtest.EXAMPLES if args.backtest else DRAWS if args.dol else examples[args.model])
    demo = path.resolve() in examples.values() or path.resolve() in (
        DRAWS, backtest.EXAMPLES, HERE / "validation_examples.csv")
    symbol = args.symbol or ("DEMO" if demo else path.stem)
    if args.plan and not demo and (not args.profile or args.profile.resolve() == trade_plan.DEMO_PROFILE):
        parser.error("Supply --profile with your export's instrument specifications. The bundled profile is fictional.")
    if args.start.tzinfo or args.end.tzinfo:
        parser.error("Use local New York clock times for --start and --end.")
    if args.minutes < 1 or args.minutes > 1440:
        parser.error("--minutes must be between 1 and 1440.")
    if args.lookback < 1 or args.lookback > 1440:
        parser.error("--lookback must be between 1 and 1440.")
    try:
        if args.backtest:
            replay_rules = backtest.Rules(args.minutes, args.horizon, args.wait_bars, args.end)
        if args.plan:
            profile = trade_plan.Profile.read(args.profile or trade_plan.DEMO_PROFILE, symbol,
                                              equity=args.equity, risk_percent=args.risk_pct,
                                              buffer_ticks=args.buffer_ticks, min_r=args.min_r)
            if args.backtest:
                print(f"Offline backtest | {profile.currency} | fixed sizing equity {profile.equity} | simulated fills")
            else:
                print(f"Offline illustration | {profile.currency} | risk {profile.risk_percent}% per setup"
                      " | no orders or fills")
        candles = list(load_candles(path, args.offset))
        if not candles:
            raise ValueError("No candles in this file.")
        step = timedelta(minutes=args.minutes)
        if len(candles) > 1 and min(b.opened - a.opened for a, b in zip(candles, candles[1:])) != step:
            raise ValueError("Check --minutes. It differs from the shortest interval in the file.")
        cutoff = candles[-1].opened + step if demo else datetime.now(UTC)
        if demo:
            print("Fictional example candles for practice.")
        options = dict(as_of=cutoff, minutes=args.minutes, start=args.start, end=args.end)
        if pools_only or args.equal or args.dol:
            overrides = dict(tolerance=args.tolerance, min_bars=args.min_bars,
                             min_pullback=args.min_pullback, lookback=args.pool_lookback)
            rules = liquidity.Rules(**{k: v for k, v in overrides.items() if v is not None})
            pool_settings = dict(tolerance=rules.tolerance, min_bars=rules.min_bars,
                                 min_pullback=rules.min_pullback, pool_lookback=rules.lookback)
        if pools_only or args.equal:
            pools = list(liquidity.replay_liquidity(candles, **options, ny=NY, kigali=KIGALI,
                         rules=rules, trace=print if pools_only and args.trace else None))
        if pools_only:
            fields = ("symbol", "minutes") + tuple(pool_settings) + liquidity.FIELDS
            rows = [dict(symbol=symbol, minutes=args.minutes, **pool_settings, **p) for p in pools]
            rows.sort(key=lambda r: datetime.fromisoformat(r["confirmed_close_ny"]))
        elif basic:
            matches = scan(candles, **options, lookback=args.lookback, require_break=args.require_break)
            fields = FIELDS
            rows = [dict(zip(fields, report_row(symbol, args.minutes, args.lookback, *hit)))
                    for hit in matches]
        elif breaker:
            review = [] if args.chart and not args.dol else None
            factor = Decimal(args.factor if args.factor is not None else "1.5")
            settings = dict(bias=args.bias or "both", factor=factor,
                            require_overlap=args.require_overlap, require_draw=args.require_draw)
            matches = replay_breakers(candles, **options, **settings, ny=NY, kigali=KIGALI, review=review,
                                      trace=print if args.trace else None)
            fields = ("symbol", "minutes") + tuple(settings) + BREAKER_FIELDS
            rows = [dict(symbol=symbol, minutes=args.minutes, **settings, **hit) for hit in matches]
        else:
            factor = Decimal(args.factor if args.factor is not None else "1.5")
            matches = replay_2022(candles, **options, ny=NY, kigali=KIGALI,
                                  factor=factor, bias=args.bias or "both", aligned_only=args.aligned_only,
                                  trace=print if args.trace else None, ob_mode=args.ob)
            fields = ("symbol", "minutes", "bias", "factor", "aligned_only") + REPORT_FIELDS + ("ob_mode",)
            rows = [dict(symbol=symbol, minutes=args.minutes, bias=args.bias or "both",
                         factor=factor, aligned_only=args.aligned_only, ob_mode=args.ob, **hit) for hit in matches]
        if args.equal:
            matched = liquidity.match_sweeps(rows, pools, args.equal, print if args.trace else None)
            rows = [dict(row, equal_mode=args.equal, **pool_settings) for row in matched]
            fields += liquidity.MATCH_FIELDS + ("equal_mode",) + tuple(pool_settings)
        if args.dol:
            bounds = dol.Settings(args.range_start or time(8, 30), args.range_end or time(9, 30),
                                  args.dol_coverage or "strict")
            history = dol.History(candles, args.minutes, NY, KIGALI, bounds, rules)
            rows = history.annotate(rows, args.dol, print if args.trace else None)
            if not args.equal:
                rows = [dict(row, **pool_settings) for row in rows]
                fields += tuple(pool_settings)
            fields += dol.FIELDS
        if args.plan:
            rows = trade_plan.annotate(candles, rows, args.minutes, profile, mode=args.plan,
                                       entry=args.entry, trace=print if args.trace else None)
            fields += trade_plan.FIELDS
        if args.backtest:
            complete = [c for c in candles if c.opened + step <= cutoff]
            runs = backtest.replay(complete, rows, rules=replay_rules, profile=profile,
                                   as_of=cutoff, ny=NY, kigali=KIGALI, mode=args.backtest,
                                   trace=print if args.trace else None)
            backtest.export(runs, args=args, profile=profile, demo=demo, bars=complete, ny=NY, kigali=KIGALI)
            return
        if args.chart:
            from chart import render
            mode = "liquidity" if pools_only else "breaker" if breaker else args.ob
            chart_rows = review if breaker and not args.dol else rows
            if args.plan:
                mode = "plan"
            elif args.dol:
                mode = "dol"
            elif breaker and args.equal:
                # Include failed holds in the lesson without treating them as candidates.
                chart_rows = liquidity.match_sweeps(review, pools, args.equal)
            page = render(candles, chart_rows, args.minutes, NY, KIGALI, symbol, mode, demo)
            with args.chart.open("x", encoding="utf-8") as output:
                output.write(page)
        if args.out:
            with args.out.open("x", encoding="utf-8", newline="") as output:
                writer = csv.DictWriter(output, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)
    except (OSError, ValueError, ArithmeticError, csv.Error) as error:
        parser.error(str(error))

    noun = "pool" if pools_only else "candidate"
    if len(rows) != 1:
        noun += "s"
    print(f"{symbol} | {args.model} | {len(candles)} bars | {len(rows)} {noun}")
    for row in rows:
        if args.plan:
            print(f"{row['candidate_close_ny'][:10]} | {row['candidate_close_ny'][11:16]} NY / "
                  f"{row['candidate_close_kigali'][11:16]} Kigali | {row['direction']} | "
                  f"{row['plan_status']} | {row['plan_note']}")
            if row["plan_status"] == "planned":
                print(f"  {row['entry_basis']} {row['entry_price']} | stop {row['stop_price']} | "
                      f"{row['plan_lots']} lots | risk {row['plan_risk']} / {row['risk_budget']} "
                      f"{row['currency']} | all exits {row['net_r']}R")
                for i in range(1, row["exit_count"] + 1):
                    print(f"  TP{i} {row[f'tp{i}_price']} | {row[f'tp{i}_lots']} lots | "
                          f"{row[f'tp{i}_source']}")
            continue
        if pools_only:
            confirmed = row["confirmed_close_ny"]
            when = (f"{row['cross_close_ny'][11:16]} NY / {row['cross_close_kigali'][11:16]} Kigali"
                    if row["cross_close_ny"] else f"as of {row['observed_until_ny'][11:16]} NY")
            print(f"{confirmed[:10]} | {row['kind']} {row['band_low']} to {row['band_high']} | "
                  f"confirmed {confirmed[11:16]} NY | {row['tests']} tests | {row['status']} {when}")
            continue
        extra = f" | {row['eq_kind'] or 'EQ'} {row['eq_status']}" if args.equal else ""
        if args.dol:
            if row["dol_count"]:
                extra += (f" | DOL {row['dol_source']} {row['dol_level']} "
                          f"({row['dol_distance']} pts from {row['dol_close']})")
                if row["dol_next_level"] is not None:
                    extra += f" | next {row['dol_next_source']} {row['dol_next_level']}"
            else:
                extra += " | DOL none"
            if row["dol_coverage"] == "observed":
                extra += " | observed bars only"
        event = "confirmed" if basic else "candidate_close"
        local, rwanda = row[event + "_ny"], row[event + "_kigali"]
        if breaker:
            print(f"{local[:10]} | {row['direction']} breaker {row['breaker_low']} to "
                  f"{row['breaker_high']} | swept {row['swept_level']} | "
                  f"break {row['break_close_ny'][11:16]} | retest {row['retest_close_ny'][11:16]} | "
                  f"held {local[11:16]} NY / {rwanda[11:16]} Kigali{extra}")
            continue
        zone = "" if basic else f" (midpoint in {row['gap_zone']})"
        if not basic:
            zone += f" | OB {row['ob_status']}"
            if row['ob_open'] is not None:
                where = "inside" if row['ob_open_in_fvg'] else "outside"
                zone += f", open {row['ob_open']} {where} gap"
        print(f"{local[:10]} | {row['direction']} | swept {row['swept_level']} | "
              f"FVG {row['gap_low']} to {row['gap_high']}{zone} | "
              f"{'confirmed' if basic else 'recorded'} {local[11:16]} NY / {rwanda[11:16]} Kigali{extra}")
    if args.out:
        print(f"Saved {args.out}")
    if args.chart:
        print(f"Saved {args.chart}")


if __name__ == "__main__":
    main()
