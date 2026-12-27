"""Closed-candle simulation of frozen Version 6 plans. No trading interface."""
import csv
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal as D, localcontext
from pathlib import Path

ZERO = D(0)
UTC = timezone.utc
EXAMPLES = Path(__file__).with_name("backtest_examples.csv")
SCHEMA = "ict-replay-7"


@dataclass(frozen=True)
class Rules:
    minutes: int = 1
    horizon: int = 30
    wait: int = 5
    end: time = time(11)

    def __post_init__(self):
        if self.minutes not in (1, 3, 5) or any(type(v) is not int or not 1 <= v <= 1440
                                               for v in (self.horizon, self.wait)):
            raise ValueError("Use 1, 3 or 5 minutes and 1 to 1440 bars for each replay limit.")
        if self.end.tzinfo or self.end.second or self.end.microsecond or self.end.minute % self.minutes:
            raise ValueError("Align the backtest end with a New York candle boundary.")


def ratio(numerator, denominator):
    if denominator == 0:
        return None
    return (D(numerator) / D(denominator)).quantize(D("0.000001"))


def stamp(when, zone):
    return when.astimezone(zone).isoformat()


def record(row, policy, rules):
    targets = [dict(price=row[f"tp{i}_price"], lots=row[f"tp{i}_lots"], source=row[f"tp{i}_source"])
               for i in range(1, row["exit_count"] + 1)]
    return dict(symbol=row["symbol"], model="breaker" if "breaker_low" in row else "2022",
                policy=policy, currency=row["currency"], minutes=rules.minutes,
                horizon=rules.horizon, wait_bars=rules.wait, session_end=rules.end.strftime("%H:%M"),
                signal_ny=row["candidate_close_ny"], signal_kigali=row["candidate_close_kigali"],
                direction=row["direction"], entry_basis=row["entry_basis"], reference=row["entry_price"],
                initial_stop=row["stop_price"], planned_lots=row["plan_lots"], risk_budget=row["risk_budget"],
                planned_risk=row["plan_risk"], targets=targets, plan_status=row["plan_status"],
                status="pending", reason="", observed_bars=0, fill_price=None, fill_bar_ny=None,
                fill_bar_kigali=None, fill_risk=None, reached=0, moved_to_entry=False, ambiguous=0,
                gross=ZERO, costs=ZERO, booked=ZERO, remaining=ZERO, net=None, net_r=None,
                last_close_ny=None, last_close_kigali=None, balance=None, drawdown=None, events=[])


def simulate(row, rec, future, rules, ny, kigali):
    """Inspect at most horizon completed bars, starting strictly after confirmation.

    OHLC has no intrabar ordering. Honor known opens first, then take the adverse
    extreme first when both barriers are possible. Record ambiguous candles.
    """
    step = timedelta(minutes=rules.minutes)
    signal = datetime.fromisoformat(rec["signal_ny"]).astimezone(UTC)
    deadline = datetime.combine(signal.astimezone(ny).date(), rules.end, ny).astimezone(UTC)
    stop = rec["initial_stop"]
    initial = rec["reference"]
    targets = rec["targets"]
    side = 1 if row["direction"] == "bullish" else -1
    tick = row["tick_size"]
    lot_cost = row["round_trip_cost_per_lot"]
    limit = row["entry_basis"] == "midpoint"
    fill = None

    def finish(status, why):
        rec.update(status=status, reason=why)
        if status == "closed":
            if rec["remaining"] != 0:
                raise ArithmeticError("Exit volumes do not cover the position.")
            rec.update(net=rec["booked"], net_r=ratio(rec["booked"], rec["planned_risk"]))
        return rec

    def log(action, price=None, lots=None, net=None):
        rec["events"].append(dict(bar=n, open_ny=stamp(bar.opened, ny), open_kigali=stamp(bar.opened, kigali),
                                  action=action, price=price, lots=lots, net=net))

    def exit_leg(action, price, lots):
        if not 0 < lots <= rec["remaining"]:
            raise ArithmeticError("Invalid exit volume.")
        ticks = side * (price - fill) / tick
        value = row["tick_value_profit"] if ticks > 0 else row["tick_value_loss"]
        gross, fee = ticks * value * lots, lot_cost * lots
        rec["gross"] += gross
        rec["costs"] += fee
        rec["booked"] += gross - fee
        rec["remaining"] -= lots
        log(action, price, lots, gross-fee)

    def reaches(price, target):
        return side * (price-target) >= 0

    def hit_stop(price):
        return side * (price-stop) <= 0

    def pay_targets(price):
        while rec["reached"] < len(targets):
            target = targets[rec["reached"]]
            if not reaches(price, target["price"]):
                break
            rec["reached"] += 1
            exit_leg("TP" + str(rec["reached"]), target["price"], target["lots"])

    if signal + step > deadline:
        return finish("no_window", "No complete candle left in session")
    available = min(rules.horizon, (deadline-signal)//step)
    for n in range(1, available+1):
        if n > len(future) or future[n-1].opened != signal + (n-1)*step:
            return finish("incomplete", "History ended" if n > len(future) else "Missing candle")
        bar = future[n-1]
        end = bar.opened + step
        rec.update(observed_bars=n, last_close_ny=stamp(end, ny), last_close_kigali=stamp(end, kigali))
        if any(v <= 0 or v % tick for v in (bar.open, bar.high, bar.low, bar.close)):
            raise ValueError(f"Price off the profile tick grid at {bar.opened.isoformat()}.")
        adverse, favorable = (bar.low, bar.high) if side == 1 else (bar.high, bar.low)
        wick_fill = False
        if fill is None:
            if hit_stop(bar.open) or reaches(bar.open, targets[0]["price"]):
                return finish("missed", "Open outside the planned entry and exit range")
            if limit and side * (adverse-initial) > 0:
                if reaches(favorable, targets[0]["price"]):
                    return finish("missed", "First target reached before entry")
                if n >= min(rules.wait, available):
                    return finish("expired", "Midpoint not reached")
                continue
            wick_fill = limit and side * (bar.open-initial) > 0
            fill = initial if wick_fill else bar.open
            lots = rec["planned_lots"]
            risk = (abs(fill-stop)/tick * row["tick_value_loss"] + lot_cost) * lots
            rec.update(fill_price=fill, fill_bar_ny=stamp(bar.opened, ny),
                       fill_bar_kigali=stamp(bar.opened, kigali), remaining=lots, fill_risk=risk)
            log("midpoint" if wick_fill else "open", fill, lots)
        elif hit_stop(bar.open):
            reason = "gap_stop" if bar.open != stop else "stop"
            exit_leg(reason, bar.open, rec["remaining"])
            return finish("closed", reason)

        # A price at the open precedes both intrabar extremes. Do not give a
        # target any favorable gap improvement, only its original limit price.
        if not wick_fill:
            pay_targets(bar.open)
        if not rec["remaining"]:
            return finish("closed", "targets")
        next_target = targets[rec["reached"]]["price"]
        two_sided = hit_stop(adverse) and reaches(favorable, next_target)
        uncertain_fill = wick_fill and any(reaches(favorable, t["price"]) and
                                           not reaches(bar.close, t["price"]) for t in targets)
        if two_sided or uncertain_fill:
            rec["ambiguous"] += 1
            log("stop_first" if two_sided else "uncertain_wick")
        if hit_stop(adverse):
            exit_leg("stop", stop, rec["remaining"])
            return finish("closed", "stop")

        # For a limit first touched intrabar, the close is the only guaranteed
        # later price. A favorable wick could have preceded entry.
        pay_targets(bar.close if wick_fill else favorable)
        if not rec["remaining"]:
            return finish("closed", "targets")
        if n == available:
            reason = "session_end" if end == deadline else "time_exit"
            exit_leg(reason, bar.close, rec["remaining"])
            return finish("closed", reason)
        if rec["policy"] == "breakeven" and rec["reached"] and not rec["moved_to_entry"]:
            stop = fill
            rec["moved_to_entry"] = True
            log("move_next_bar", stop, rec["remaining"])
    raise AssertionError("Replay ended without a terminal state.")


def summarize(records, initial):
    """Performance is based only on fully closed trades in decision order."""
    closed = [r for r in records if r["status"] == "closed"]
    total = len(closed)
    pnl = [r["net"] for r in closed]
    wins, losses = [v for v in pnl if v > 0], [v for v in pnl if v < 0]
    pos, neg = sum(wins, ZERO), -sum(losses, ZERO)
    equity = peak = initial
    largest = relative = ZERO
    streak = worst = 0
    for r in closed:
        equity += r["net"]
        peak = max(peak, equity)
        dd = peak - equity
        largest = max(largest, dd)
        relative = max(relative, dd * 100 / peak)
        r.update(balance=equity, drawdown=dd)
        streak = streak + 1 if r["net"] < 0 else 0
        worst = max(worst, streak)
    result = dict(signals=len(records), statuses=dict(Counter(r["status"] for r in records)),
                  closed=total, wins=len(wins), losses=len(losses), flat=total-len(wins)-len(losses),
                  win_pct=ratio(len(wins)*100, total), initial=initial, ending=equity, net=pos-neg,
                  return_pct=ratio((pos-neg)*100, initial), winning_net=pos, losing_net=neg,
                  costs=sum((r["costs"] for r in closed), ZERO), profit_factor=ratio(pos, neg),
                  expectancy=ratio(pos-neg, total),
                  expectancy_r=ratio(sum((r["net"]/r["planned_risk"] for r in closed), ZERO), total),
                  max_drawdown=largest, max_drawdown_pct=ratio(relative, 1),
                  max_loss_streak=worst, ambiguous_bars=sum(r["ambiguous"] for r in records),
                  moved_stops=sum(r["moved_to_entry"] for r in closed),
                  above_budget=sum(r["fill_risk"] is not None and r["fill_risk"] > r["risk_budget"]
                                   for r in records),
                  loss_over_budget=sum(-r["net"] > r["risk_budget"] for r in closed))
    for i in (1, 2, 3):
        eligible = sum(len(r["targets"]) >= i for r in closed)
        hits = sum(r["reached"] >= i for r in closed)
        target_net = sum((e["net"] for r in closed for e in r["events"] if e["action"] == f"TP{i}"), ZERO)
        result[f"tp{i}"] = dict(hits=hits, eligible=eligible, pct=ratio(hits*100, eligible), net=target_net)
    return result


def replay(candles, plans, *, rules, profile, as_of, ny, kigali, mode="compare", trace=None):
    if mode not in ("fixed", "breakeven", "compare") or as_of.tzinfo is None:
        raise ValueError("Choose a valid replay policy and an offset-aware cutoff.")
    step = timedelta(minutes=rules.minutes)
    times = {}
    bars = []
    for b in candles:
        if b.opened.tzinfo is None or (bars and b.opened <= bars[-1].opened):
            raise ValueError("Use strictly increasing times with offsets.")
        if b.opened + step > as_of:
            break
        times[b.opened+step] = len(bars)
        bars.append(b)
    runs = []
    policies = ("fixed", "breakeven") if mode == "compare" else (mode,)
    for policy in policies:
        until = previous = None
        ledger = []
        with localcontext() as ctx:
            ctx.prec = 120
            for row in plans:
                signal = datetime.fromisoformat(row["candidate_close_ny"])
                if signal > as_of:
                    continue
                if signal not in times or (previous is not None and signal < previous):
                    raise ValueError("Plan timestamps must match completed bars in chronological order.")
                previous = signal
                if row["symbol"] != profile.symbol or row["currency"] != profile.currency:
                    raise ValueError("Plans and profile must share one symbol and currency.")
                rec = record(row, policy, rules)
                rec["id"] = len(ledger)+1
                if row["plan_status"] != "planned":
                    rec.update(status="rejected", reason=row["plan_note"])
                elif until is not None and signal < until:
                    rec.update(status="overlap", reason="A prior position or entry is still active")
                else:
                    start = times[signal]+1
                    simulate(row, rec, bars[start:start+rules.horizon], rules, ny, kigali)
                    until = signal + rec["observed_bars"]*step
                if trace:
                    trace(f"{rec['signal_ny']} | {policy} | {rec['status']} | {rec['reason']} | net {rec['net']}")
                ledger.append(rec)
            stats = summarize(ledger, profile.equity)
        runs.append(dict(policy=policy, stats=stats, records=ledger))
    return runs


def serialize(obj):
    return json.dumps(obj, default=str, allow_nan=False, separators=(",", ":"))


def display(v):
    return "n/a" if v is None else format(v, ".6f").rstrip("0").rstrip(".")


def export(runs, *, args, profile, demo, bars, ny, kigali):
    """Build a summary, auditable CSV and optional self-contained review."""
    timeline = hashlib.sha256()
    for bar in bars:
        timeline.update(stamp(bar.opened, UTC).encode("ascii") + b"\n")
    meta = dict(schema=SCHEMA, demo=demo, symbol=profile.symbol, currency=profile.currency,
                timeline_sha256=timeline.hexdigest(),
                first_open=bars[0].opened.isoformat() if bars else None,
                last_close=(bars[-1].opened+timedelta(minutes=args.minutes)).isoformat() if bars else None,
                bar_count=len(bars), profile=vars(profile), settings={
                    k:v for k,v in vars(args).items() if k not in
                    {"file","symbol","profile","out","chart","summary","trace","offset","backtest",
                     "risk_pct","equity","min_r","buffer_ticks"}})
    summary = dict(**meta, runs={run["policy"]:run["stats"] for run in runs})
    print(f"{profile.symbol} | {args.model} | {len(bars)} completed bars | {profile.currency}")
    for run in runs:
        s = run["stats"]
        print(f"{run['policy']} | {s['closed']} closed of {s['signals']} setups | "
              f"{s['wins']} wins, {s['losses']} losses, {s['flat']} flat | net {display(s['net'])}")
        print(f"  win % {display(s['win_pct'])} | profit factor {display(s['profit_factor'])} | "
              f"expectancy {display(s['expectancy'])} | max closed drawdown {display(s['max_drawdown'])} "
              f"({display(s['max_drawdown_pct'])}%) | longest loss streak {s['max_loss_streak']}")
        print("  "+" | ".join(f"TP{i} {s[f'tp{i}']['hits']}/{s[f'tp{i}']['eligible']}" for i in (1,2,3)))
        print(f"  {s['statuses']} | ambiguous bars {s['ambiguous_bars']} | losses over budget {s['loss_over_budget']}")
    if args.out:
        with args.out.open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
            writer.writeheader()
            for run in runs:
                for rec in run["records"]:
                    writer.writerow(dict(rec, events=serialize(rec["events"]), targets=serialize(rec["targets"])))
    if args.summary:
        with args.summary.open("x", encoding="utf-8") as f:
            json.dump(summary, f, default=str, indent=2, allow_nan=False)
    if args.chart:
        page = render(meta, runs, bars, ny, kigali)
        with args.chart.open("x", encoding="utf-8") as f:
            f.write(page)
    for path in (args.out, args.summary, args.chart):
        if path:
            print("Saved", path)


LEDGER_FIELDS = (
    "id","symbol","model","policy","currency","minutes","horizon","wait_bars","session_end",
    "signal_ny","signal_kigali","direction","entry_basis","reference","initial_stop","planned_lots",
    "risk_budget","planned_risk","targets","plan_status","status","reason","observed_bars",
    "fill_price","fill_bar_ny","fill_bar_kigali","fill_risk","reached","moved_to_entry","ambiguous",
    "gross","costs","booked","remaining","net","net_r","last_close_ny","last_close_kigali",
    "balance","drawdown","events",
)


def render(meta, runs, bars, ny, kigali):
    step = timedelta(minutes=meta["settings"]["minutes"])
    lookup = {b.opened+step:i for i,b in enumerate(bars)}
    clips = {}
    for run in runs:
        for r in run["records"]:
            idx = lookup[datetime.fromisoformat(r["signal_ny"])]
            last = idx + r["observed_bars"]
            start = idx
            while (start > max(idx-5, 0) and bars[start].opened-bars[start-1].opened == step
                   and bars[start-1].opened.astimezone(ny).date()==bars[idx].opened.astimezone(ny).date()):
                start -= 1
            clips[f"{run['policy']}-{r['id']}"] = dict(signal=idx-start, bars=[
                [b.opened.astimezone(ny).strftime("%H:%M"), b.opened.astimezone(kigali).strftime("%H:%M"),
                 b.open,b.high,b.low,b.close] for b in bars[start:last+1]])
    data = serialize(dict(meta=meta, runs=runs, clips=clips))
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = Path(__file__).with_name("backtest_template.html").read_text(encoding="utf-8")
    return template.replace("__REVIEW_DATA__", data)
