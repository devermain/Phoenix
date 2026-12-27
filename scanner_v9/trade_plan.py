"""Offline trade illustrations for confirmed ICT setups. No execution or fill logic."""
from dataclasses import dataclass, fields
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext
import json
from pathlib import Path

DEMO_PROFILE = Path(__file__).with_name("demo_profile.json")
ZERO = D(0)


def number(name, value, *, zero=False):
    if isinstance(value, bool) or not isinstance(value, (int, D)):
        raise ValueError(f"{name} must be a JSON number.")
    n = D(value)
    if not n.is_finite() or n < 0 or (not zero and not n):
        raise ValueError(f"Invalid {name}. Use a finite {'nonnegative' if zero else 'positive'} value.")
    if n.as_tuple().exponent < -10 or n.adjusted() > 14:
        raise ValueError(f"{name} exceeds 15 integer or 10 fractional digits.")
    return n


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate profile field {key}.")
        obj[key] = value
    return obj


@dataclass(frozen=True)
class Profile:
    symbol: str
    currency: str
    equity: D
    risk_percent: D
    tick_size: D
    tick_value_loss: D
    tick_value_profit: D
    volume_min: D
    volume_step: D
    volume_max: D
    round_trip_cost_per_lot: D
    buffer_ticks: int
    min_r: D
    exit_weights: tuple

    def __post_init__(self):
        if not isinstance(self.symbol, str) or not self.symbol.strip() or self.symbol != self.symbol.strip():
            raise ValueError("Supply a nonempty symbol in the profile.")
        if (not isinstance(self.currency, str) or not self.currency.isascii()
                or not self.currency.isalpha() or len(self.currency) != 3 or not self.currency.isupper()):
            raise ValueError("Use a three-letter uppercase account currency.")
        for key in ("equity", "risk_percent", "tick_size", "tick_value_loss", "tick_value_profit",
                    "volume_min", "volume_step", "volume_max", "round_trip_cost_per_lot", "min_r"):
            n = number(key, getattr(self, key), zero=key in ("round_trip_cost_per_lot", "min_r"))
            object.__setattr__(self, key, n)
        if self.risk_percent > 100:
            raise ValueError("Risk percent cannot exceed 100.")
        if type(self.buffer_ticks) is not int or not 1 <= self.buffer_ticks <= 100000:
            raise ValueError("Use 1 to 100000 whole buffer ticks.")
        weights = self.exit_weights
        if (not isinstance(weights, (tuple, list)) or not 1 <= len(weights) <= 3
                or any(type(w) is not int or w < 1 for w in weights) or sum(weights) != 100):
            raise ValueError("Use one to three positive whole exit weights totaling 100.")
        object.__setattr__(self, "exit_weights", tuple(weights))
        if (self.volume_max < self.volume_min or self.volume_min % self.volume_step
                or self.volume_max % self.volume_step):
            raise ValueError("Use ordered volume limits that are whole multiples of volume_step.")

    @classmethod
    def read(cls, path, symbol, **overrides):
        obj = json.loads(Path(path).read_text(encoding="utf-8-sig"),
                         parse_float=D, object_pairs_hook=unique_keys)
        if not isinstance(obj, dict):
            raise ValueError("The profile must be a JSON object.")
        expected = {f.name for f in fields(cls)}
        if set(obj) != expected:
            raise ValueError(f"Check profile fields. Missing {sorted(expected-set(obj))}, "
                             f"unknown {sorted(set(obj)-expected)}.")
        if obj["symbol"] != symbol:
            raise ValueError("Profile symbol does not match the scan. Check --symbol and --profile.")
        if set(overrides) - {"equity", "risk_percent", "min_r", "buffer_ticks"}:
            raise ValueError("Unsupported risk override.")
        obj.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**obj)


PROFILE_FIELDS = tuple(f.name for f in fields(Profile) if f.name != "symbol")
TP_FIELDS = tuple(f"tp{i}_{k}" for i in (1, 2, 3)
                  for k in ("source", "price", "lots", "net", "r"))
FIELDS = PROFILE_FIELDS + (
    "plan_mode", "entry_basis", "plan_status", "plan_note", "risk_budget", "entry_price",
    "stop_anchor", "stop_price", "stop_ticks", "loss_per_lot", "plan_lots", "plan_risk",
    "net_if_all", "net_r", "exit_count",
) + TP_FIELDS + ("scenarios",)


def split_steps(steps, minimum, weights, available):
    """Round percentage shares in whole steps. Combine later exits when too small."""
    for n in range(min(len(weights), available, steps // minimum), 0, -1):
        shares = list(weights[:n-1]) + [sum(weights[n-1:])]
        pieces = [steps * share // 100 for share in shares]
        # Largest fractional remainders first, earliest target breaks a tie.
        order = sorted(range(n), key=lambda i: -(steps * shares[i] % 100))
        for i in order[:steps - sum(pieces)]:
            pieces[i] += 1
        if min(pieces) >= minimum:
            return pieces
    return []


def verified_targets(row, sign):
    """Use distinct, full-coverage DOL prices known by the setup close."""
    groups = {}
    cutoff = datetime.fromisoformat(row["candidate_close_ny"])
    for item in json.loads(row["dol_audit"]):
        if item["state"] != "eligible" or item["partial"] or not item["rank"]:
            continue
        if not item["known_ny"] or datetime.fromisoformat(item["known_ny"]) > cutoff:
            continue
        price = D(item["price"])
        if sign * (price - row["dol_close"]) > 0:
            groups.setdefault(price, []).append(item["source"])
    return [(price, " + ".join(dict.fromkeys(groups[price])))
            for price in sorted(groups, reverse=sign < 0)]


def ratio(net, risk):
    # Round only for reporting. The minimum-R filter compares unrounded amounts.
    return (net / risk).quantize(D("0.000001"))


def plan(row, anchor, profile, entry="close", mode="report"):
    """Build an independent illustration, even when the rule rejects this setup."""
    if entry not in ("close", "midpoint") or mode not in ("report", "require"):
        raise ValueError("Unknown entry basis or plan mode.")
    if row["direction"] not in ("bullish", "bearish"):
        raise ValueError("Unknown direction.")
    if row.get("symbol", profile.symbol) != profile.symbol:
        raise ValueError("Instrument and profile symbol differ.")
    with localcontext() as ctx:
        ctx.prec = 120
        return _calculate(row, anchor, profile, entry, mode)


def _calculate(row, anchor, p, entry, mode):
    sign = 1 if row["direction"] == "bullish" else -1
    tick = p.tick_size
    budget = p.equity * p.risk_percent / 100
    out = dict.fromkeys(FIELDS)
    out.update({key: getattr(p, key) for key in PROFILE_FIELDS})
    out.update(plan_mode=mode, entry_basis=entry, risk_budget=budget, stop_anchor=anchor,
               plan_lots=ZERO, plan_risk=ZERO, exit_count=0, scenarios="[]",
               exit_weights="/".join(map(str, p.exit_weights)))

    def skip(code, note):
        out.update(plan_status=code, plan_note=note)
        return out

    close = row["dol_close"]
    if close <= 0 or anchor <= 0 or close % tick or anchor % tick:
        return skip("price_grid", "Check the tick size against the close and stop anchor.")
    price = close
    if entry == "midpoint":
        mid = row["breaker_midpoint"] if "breaker_midpoint" in row else row["gap_midpoint"]
        if mid is None or mid <= 0:
            return skip("no_midpoint", "No positive zone midpoint.")
        # Round a future buy limit down and a future sell limit up.
        price = (mid // tick) * tick
        if sign == -1 and price < mid:
            price += tick
        if sign * (close - price) <= 0:
            return skip("no_pullback", "A midpoint retracement must improve on the setup close.")
    stop = anchor - sign * tick * p.buffer_ticks
    out.update(entry_price=price, stop_price=stop)
    distance = sign * (price - stop)
    if stop <= 0 or price <= 0 or distance <= 0 or sign * (price - anchor) < 0:
        return skip("bad_stop", "Entry and buffered stop do not bracket a valid risk interval.")

    ticks = distance // tick
    loss = ticks * p.tick_value_loss + p.round_trip_cost_per_lot
    out.update(stop_ticks=ticks, loss_per_lot=loss)
    targets = verified_targets(row, sign)
    if not targets:
        return skip("no_target", "No untouched target with complete evidence.")
    if any(level <= 0 or level % tick for level, _ in targets[:len(p.exit_weights)]):
        return skip("price_grid", "Check the tick size against the target prices.")
    if sign * (targets[0][0] - price) / tick * p.tick_value_profit <= p.round_trip_cost_per_lot:
        return skip("costs", "The closest target does not cover estimated costs.")
    cap = int(p.volume_max // p.volume_step)
    steps = min(cap, int(budget // (loss * p.volume_step)))
    smallest = int(p.volume_min // p.volume_step)
    if steps < smallest:
        return skip("below_minimum", "The minimum volume would exceed the risk budget.")
    allocations = split_steps(steps, smallest, p.exit_weights, len(targets))
    lots = steps * p.volume_step
    risk = lots * loss
    if not allocations or sum(allocations) != steps or risk > budget:
        raise ArithmeticError("The plan failed its volume or budget check.")

    legs = []
    for (level, source), units in zip(targets, allocations):
        volume = units * p.volume_step
        gain = sign * (level - price) / tick * p.tick_value_profit - p.round_trip_cost_per_lot
        legs.append((source, level, volume, volume * gain, ratio(gain, loss)))
    net = sum(leg[3] for leg in legs)
    if net < p.min_r * risk:
        note = (f"Volume permits only {len(legs)} of {min(len(targets), len(p.exit_weights))} exits. "
                if len(legs) < min(len(targets), len(p.exit_weights)) else "")
        return skip("below_min_r", note + f"Combined net reward of {ratio(net, risk)}R falls below {p.min_r}R.")

    # k exits reached in sequence, all remaining volume stopped at the original stop.
    # The cost allowance is charged once per lot regardless of the exit path.
    scenarios = []
    realized, remaining = ZERO, lots
    for k in range(len(legs)+1):
        if k:
            realized += legs[k-1][3]
            remaining -= legs[k-1][2]
        pnl = realized - remaining * loss
        scenarios.append(dict(reached=k, realized=realized, remaining=remaining,
                              stop_loss=-remaining * loss if remaining else ZERO, net=pnl,
                              r=ratio(pnl, risk)))
    for i, (source, level, volume, profit, r) in enumerate(legs, 1):
        for key, v in zip(("source", "price", "lots", "net", "r"), (source, level, volume, profit, r)):
            out[f"tp{i}_{key}"] = v
    notes = []
    if steps == cap:
        notes.append("Volume capped at profile maximum.")
    if len(legs) < len(p.exit_weights):
        notes.append("Later shares merged to fit available targets and volume rules.")
    if entry == "midpoint":
        notes.append("A new retracement would be needed after confirmation.")
    out.update(plan_status="planned", plan_note=" ".join(notes) or "Within modeled budget.",
               plan_lots=lots, plan_risk=risk, net_if_all=net, net_r=ratio(net, risk),
               exit_count=len(legs), scenarios=json.dumps(scenarios, default=str, separators=(",", ":")))
    return out


def annotate(candles, rows, minutes, profile, *, mode="report", entry="close", trace=None):
    """The stop anchor is the adverse extreme from raid through decision, inclusive."""
    step = timedelta(minutes=minutes)
    index = {b.opened + step: i for i, b in enumerate(candles)}
    results = []
    for row in rows:
        start = datetime.fromisoformat(row["sweep_close_ny"])
        end = datetime.fromisoformat(row["candidate_close_ny"])
        if (start not in index or end not in index or start > end or
                (index[end] - index[start]) * step != end - start):
            raise ValueError("Planning needs an uninterrupted sweep-to-setup history.")
        window = candles[index[start]:index[end]+1]
        if row["dol_close"] != window[-1].close:
            raise ValueError("Setup close does not match the target snapshot.")
        anchor = (min(b.low for b in window) if row["direction"] == "bullish"
                  else max(b.high for b in window))
        result = plan(row, anchor, profile, entry, mode)
        if trace:
            trace(f"{row['candidate_close_ny']} | plan {result['plan_status']} | {result['plan_note']}")
        if mode == "report" or result["plan_status"] == "planned":
            results.append(dict(row, **result))
    return results
