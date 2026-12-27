"""Chronological selection and held-out replay for the ICT 2022 morning scanner."""
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D, localcontext
from itertools import product
import hashlib
import re

import backtest as bt
import breakers
import dol
import ict2022
import liquidity
import trade_plan
from scan import NY, KIGALI, UTC

# Preset flags map directly to scan.py. Keep order for deterministic ties.
PRESETS = {
    "core": ("2022", "2022 retest", ()),
    "equal": ("2022", "2022 + EQ sweep", ("--equal", "require")),
    "aligned": ("2022", "2022 + premium/discount", ("--aligned-only",)),
    "retest": ("2022", "2022 + order block", ("--ob", "retest")),
    "confluence": ("2022", "2022 + OB inside FVG", ("--ob", "confluence")),
    "equal-aligned": ("2022", "2022 + EQ + premium/discount", ("--equal", "require", "--aligned-only")),
    "breaker": ("breaker", "Breaker hold", ()),
    "overlap": ("breaker", "Breaker + FVG overlap", ("--require-overlap",)),
    "equal-retest": ("2022", "2022 + EQ + order block", ("--equal", "require", "--ob", "retest")),
    "equal-breaker": ("breaker", "Breaker + EQ sweep", ("--equal", "require")),
    "draw-breaker": ("breaker", "Breaker + open draw", ("--require-draw",)),
}
DEFAULT_SETUPS = tuple(PRESETS)[:8]
DEFAULT_WINDOWS = ("08:30-11:00", "09:30-11:00", "10:00-11:00")
SCHEMA = "ict-validation-8"


@dataclass(frozen=True)
class Trial:
    setup: str
    start: time
    end: time
    entry: str
    stop: str

    @property
    def key(self):
        return f"{self.setup}/{self.start:%H:%M}-{self.end:%H:%M}/{self.entry}/{self.stop}"

    def info(self):
        model, label, flags = PRESETS[self.setup]
        a, b = self.start.strftime("%H:%M"), self.end.strftime("%H:%M")
        return dict(id=self.key, setup=self.setup, label=label, window=f"{a}-{b}",
                    entry=self.entry, stop=self.stop, model=model,
                    flags=["--model", model, *flags, "--start", a, "--end", b,
                           "--entry", self.entry, "--backtest", self.stop])


def grid(setups=DEFAULT_SETUPS, windows=DEFAULT_WINDOWS, entries=("close",),
         stops=("fixed", "breakeven"), minutes=1):
    """The first configuration is also the predeclared comparison benchmark."""
    for axis, allowed in ((setups, PRESETS), (windows, windows), (entries, ("close", "midpoint")),
                          (stops, ("fixed", "breakeven"))):
        if not axis or len(set(axis)) != len(axis) or not set(axis).issubset(allowed):
            raise ValueError("Use nonempty lists of unique, supported grid values.")
    if minutes not in (1, 3, 5):
        raise ValueError("Use one-, three- or five-minute candles.")
    parsed = []
    for window in windows:
        if not re.fullmatch(r"[0-9]{2}:[0-9]{2}-[0-9]{2}:[0-9]{2}", window):
            raise ValueError("Use New York windows in HH:MM-HH:MM format.")
        a, b = map(time.fromisoformat, window.split("-"))
        if a >= b or a.minute % minutes or b.minute % minutes:
            raise ValueError("Use aligned, increasing same-day New York windows.")
        parsed.append((a,b))
    return tuple(Trial(s, a, b, e, p)
                 for s, (a,b), e, p in product(setups, parsed, entries, stops))


@dataclass(frozen=True)
class Design:
    minutes: int = 1
    horizon: int = 30
    wait: int = 5
    folds: int = 3
    test_days: int | None = None
    test_from: date | None = None
    min_trades: int = 30
    min_test: int = 20
    objective: str = "expectancy_r"
    factor: D = D("1.5")
    bias: str = "both"
    tolerance: D = D("0.5")
    pullback: D = D("1")

    def __post_init__(self):
        bt.Rules(self.minutes, self.horizon, self.wait)
        liquidity.Rules(tolerance=self.tolerance, min_pullback=self.pullback)
        if self.folds < 1 or self.min_trades < 1 or self.min_test < 1:
            raise ValueError("Folds and minimum trade counts must be positive.")
        if self.test_days is not None and self.test_days < 1:
            raise ValueError("Use a positive number of test days.")
        if self.test_from is not None and (self.folds != 1 or self.test_days is not None):
            raise ValueError("--test-from specifies one holdout. Omit --test-days and use one fold.")
        if not self.factor.is_finite() or self.factor <= 0 or self.bias not in ("both","bullish","bearish"):
            raise ValueError("Check the displacement factor and direction filter.")
        if self.objective not in ("expectancy_r", "net"):
            raise ValueError("Choose expectancy_r or net.")


def partitions(days, design):
    """Partition first, independently of any signals, exits, prices or strategy scores."""
    if list(days) != sorted(set(days)):
        raise ValueError("Use unique, ascending New York session dates.")
    if design.test_from:
        first = bisect_left(days, design.test_from)
        size = len(days)-first
    else:
        size = design.test_days or len(days)//(design.folds+2)
        first = len(days)-size*design.folds
    if first <= 0 or size <= 0:
        raise ValueError("Need more complete sessions for separate training and test blocks. "
                         "Check the date, windows, bar interval, --folds and --test-days.")
    return [(days[:i], days[i:i+size]) for i in range(first, len(days), size)]


class History:
    """Index completed bars once. Only complete dates enter the calendar."""
    def __init__(self, candles, trials, profile, design, cutoff):
        if cutoff.tzinfo is None or not trials:
            raise ValueError("Supply an offset-aware cutoff and a nonempty grid.")
        self.profile, self.design = profile, design
        self.step = timedelta(minutes=design.minutes)
        self.bars, self.times = [], []
        start, end = min(t.start for t in trials), max(t.end for t in trials)
        self.span = f"{start:%H:%M}-{end:%H:%M}"
        expected = ((end.hour-start.hour)*60+end.minute-start.minute)//design.minutes
        counts = Counter()
        digest = hashlib.sha256()
        timeline = hashlib.sha256()
        self.ignored = 0
        shortest = None
        previous = None
        for b in candles:
            if b.opened.tzinfo is None:
                raise ValueError("Bar times require offsets.")
            t = b.opened.astimezone(UTC)
            if previous is not None and t <= previous:
                raise ValueError("Use unique, increasing timestamps.")
            previous = t
            if t+self.step > cutoff:
                self.ignored += 1
                continue
            if t.minute % design.minutes or t.second or t.microsecond:
                raise ValueError("Align bar times to --minutes.")
            if self.times:
                delta = t-self.times[-1]
                shortest = delta if shortest is None else min(shortest, delta)
            prices = (b.open,b.high,b.low,b.close)
            if any(v <= 0 or v % profile.tick_size for v in prices):
                raise ValueError(f"Price off profile tick grid at {t.isoformat()}.")
            digest.update((",".join([t.isoformat(), *map(str,prices)])+"\n").encode("ascii"))
            timeline.update((t.isoformat()+"\n").encode("ascii"))
            self.times.append(t)
            self.bars.append(b)
            local = t.astimezone(NY)
            counts[local.date()] += int(start <= local.time() < end)
        if not self.bars or shortest != self.step:
            raise ValueError("Need completed history at the requested --minutes interval.")
        self.digest = digest.hexdigest()
        self.timeline = timeline.hexdigest()
        self.days, self.excluded = [], {}
        for day, n in sorted(counts.items()):
            # Reject a window spanning a repeated or skipped local hour even
            # when missing rows happen to restore the nominal bar count.
            a, b = (datetime.combine(day, tick, NY) for tick in (start, end))
            same_clock = a.utcoffset() == b.utcoffset() == a.replace(fold=1).utcoffset()
            if n == expected and same_clock and b.utcoffset() == b.replace(fold=1).utcoffset():
                self.days.append(day)
            else:
                self.excluded[day.isoformat()] = n
        self.expected = expected

    def segment(self, days):
        # Expose only these session dates to detectors and fills. DOL may use
        # earlier, already known prices, including the last prior weekday.
        def midnight(day):
            return bisect_left(self.times, datetime.combine(day, time.min, NY).astimezone(UTC))
        lo = midnight(dol.previous_weekday(days[0]))
        hi = midnight(days[-1] + timedelta(days=1))
        bars = []
        for day in days:
            bars.extend(self.bars[midnight(day):midnight(day+timedelta(days=1))])
        return bars, self.bars[lo:hi]


def evaluate(history, days, trials):
    """Replay one bounded block. Cache shared rule paths, never cached outcomes from later dates."""
    d, p = history.design, history.profile
    bars, context = history.segment(days)
    cutoff = bars[-1].opened + history.step
    args = dict(as_of=cutoff, minutes=d.minutes, ny=NY, kigali=KIGALI)
    rules = liquidity.Rules(tolerance=d.tolerance, min_pullback=d.pullback)
    targets = dol.History(context, d.minutes, NY, KIGALI, rules=rules)
    # The matching rule uses only crossings on the sweep bar, so one pool
    # pass covers every window. Lookback resets at each gap and NY midnight.
    pools = []
    if any("--equal" in PRESETS[t.setup][2] for t in trials):
        pools = list(liquidity.replay_liquidity(bars, **args, rules=rules,
                     start=min(t.start for t in trials), end=max(t.end for t in trials)))
    ledger = {}
    for a,b in dict.fromkeys((t.start,t.end) for t in trials):
        group = [t for t in trials if (t.start,t.end) == (a,b)]
        options = dict(**args, start=a, end=b, factor=d.factor, bias=d.bias)
        replay_rules = bt.Rules(d.minutes, d.horizon, d.wait, b)
        scans = {}
        for setup, entry in dict.fromkeys((t.setup,t.entry) for t in group):
            model, _, flags = PRESETS[setup]
            # Alignment and EQ are post-filters. OB and breaker rules change
            # the watch itself, so they need their own detector pass.
            ob = flags[1+flags.index("--ob")] if "--ob" in flags else "report"
            overlap, draw = "--require-overlap" in flags, "--require-draw" in flags
            key = (model, ob, overlap, draw)
            if key not in scans:
                if model == "2022":
                    raw = ict2022.replay_2022(bars, **options, ob_mode=ob)
                else:
                    raw = breakers.replay_breakers(bars, **options, require_overlap=overlap,
                                                   require_draw=draw)
                scans[key] = targets.annotate([dict(hit, symbol=p.symbol) for hit in raw], "report")
            rows = scans[key]
            if "--aligned-only" in flags:
                rows = [r for r in rows if r["gap_zone"] == (
                    "discount" if r["direction"] == "bullish" else "premium")]
            if "--equal" in flags:
                rows = liquidity.match_sweeps(rows, pools, "require")
            plans = trade_plan.annotate(bars, rows, d.minutes, p, entry=entry)
            batch = [t for t in group if (t.setup,t.entry) == (setup,entry)]
            mode = "compare" if len(batch) == 2 else batch[0].stop
            runs = bt.replay(bars, plans, rules=replay_rules, profile=p, as_of=cutoff,
                             ny=NY, kigali=KIGALI, mode=mode)
            for run in runs:
                t = next(t for t in batch if t.stop == run["policy"])
                ledger[t] = run["records"]
    return ledger


def totals(records, equity):
    """Summarize on private ledger copies. Backtest.summarize writes balances."""
    with localcontext() as ctx:
        ctx.prec = 120
        return bt.summarize(records, equity)


def ranking(archive, equity, design):
    """Score earlier outcomes only. Preserve excluded trials and tie reasons."""
    rows = []
    for trial, records in archive.items():
        stats = totals([r.copy() for r in records], equity)
        if stats["statuses"].get("incomplete"):
            reason = "incomplete"
        elif stats["closed"] < design.min_trades:
            reason = "too few trades"
        elif stats[design.objective] <= 0:
            reason = "nonpositive score"
        else:
            reason = "eligible"
        rows.append(dict(id=trial.key, reason=reason, rank=None, stats=stats))
    def order(row):
        s = row["stats"]
        score = s[design.objective]
        return (row["reason"] != "eligible", score is None, -score if score is not None else 0,
                s["max_drawdown"], -s["closed"])
    rows.sort(key=order)
    for i, row in enumerate(rows,1):
        if row["reason"] == "eligible":
            row["rank"] = i
    return rows


def period(days):
    return dict(first=days[0].isoformat(), last=days[-1].isoformat(), sessions=len(days))


def record_block(rows, fold, trial):
    return [dict(r, fold=fold, trial=trial.key) for r in rows]


def validate(candles, trials, profile, design, *, cutoff, demo=False):
    """Train, lock, then evaluate. Even the last detector pass sees no bar after its block."""
    if len(set(trials)) != len(trials):
        raise ValueError("Duplicate strategy in the grid.")
    history = History(candles, trials, profile, design, cutoff)
    blocks = partitions(history.days, design)
    baseline = trials[0]
    archive = {t: [] for t in trials}
    folds, selected, reference = [], [], []
    seen = 0
    for i, (train, test) in enumerate(blocks, 1):
        # Previously tested dates become history only for the next decision.
        prior = evaluate(history, train[seen:], trials)
        for t in trials:
            archive[t].extend(prior[t])
        seen = len(train)
        table = ranking(archive, profile.equity, design)
        pick = next(t for t in trials if t.key == table[0]["id"]) if table[0]["rank"] else None
        frozen = (baseline,) if not pick or pick == baseline else (baseline, pick)
        # No alternative trial can be promoted using this block's outcomes.
        tested = evaluate(history, test, frozen)
        current = record_block(tested[pick], i, pick) if pick else []
        bench = record_block(tested[baseline], i, baseline)
        stats = totals(current, profile.equity)
        base = totals(bench, profile.equity)
        selected.extend(current)
        reference.extend(bench)
        folds.append(dict(fold=i, train=period(train), test=period(test),
                          chosen=pick.key if pick else None, training=table,
                          eligible=sum(r["rank"] is not None for r in table),
                          selected=stats, baseline=base, difference=stats["net"]-base["net"]))
    for ledger in (selected, reference):
        for i, row in enumerate(ledger, 1):
            row["id"] = i
    result = totals(selected, profile.equity)
    compare = totals(reference, profile.equity)
    flags = []
    if demo:
        flags.append("Fictional scenarios reuse patterns. Results only check software behavior.")
    if history.excluded:
        flags.append(f"{len(history.excluded)} dates lacked a full comparison window and were excluded.")
    if history.ignored:
        flags.append(f"{history.ignored} bars beyond the completed history cutoff were ignored.")
    skipped = sum(not f["chosen"] for f in folds)
    if skipped:
        flags.append(f"No eligible strategy in {skipped} test block(s). The selected account stayed flat there.")
    if result["closed"] < design.min_test:
        flags.append(f"Limited sample. {result['closed']} closed test trades, below the review threshold of {design.min_test}.")
    for title, stats in (("Selection", result), ("Baseline", compare)):
        if stats["statuses"].get("incomplete"):
            flags.append(f"{title} has incomplete replays outside performance totals.")
        if stats["loss_over_budget"]:
            flags.append(f"{title} had {stats['loss_over_budget']} loss(es) beyond the planned budget.")
    meta = dict(schema=SCHEMA, demo=demo, symbol=profile.symbol, currency=profile.currency,
                profile=vars(profile), design=vars(design), grid=[t.info() for t in trials],
                baseline=baseline.key, bar_count=len(history.bars), ignored=history.ignored,
                timeline_sha256=history.timeline, first_open=history.times[0].isoformat(),
                last_close=(history.times[-1]+history.step).isoformat(), ohlc_sha256=history.digest,
                coverage=history.span, expected_bars=history.expected, excluded=history.excluded,
                calendar=[day.isoformat() for day in history.days], warnings=flags)
    return dict(meta=meta, folds=folds, selected=result, baseline=compare,
                difference=result["net"]-compare["net"], journal=selected, reference=reference)
