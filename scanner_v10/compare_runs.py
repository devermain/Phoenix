"""Compare like-for-like replay or validation summaries without pooling accounts."""
import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

from backtest import SCHEMA
from trade_plan import unique_keys


def validation_comparison(summaries):
    """Keep each symbol's selection separate and insist on matching dates."""
    from validation import SCHEMA as VALIDATION
    rows, seen = [], set()
    first = None
    same = len({s["meta"]["timeline_sha256"] for s in summaries}) == 1
    for s in summaries:
        m, folds = s["meta"], s["folds"]
        p, symbol = m["profile"], m["symbol"]
        if m["schema"] != VALIDATION or not folds or not m["calendar"]:
            raise ValueError("Use matching validation summaries with test blocks.")
        if (not symbol.strip() or symbol.casefold() in seen or symbol != p["symbol"]
                or m["currency"] != p["currency"]):
            raise ValueError("Use distinct symbols matching each profile.")
        seen.add(symbol.casefold())
        periods = [(f["train"], f["test"]) for f in folds]
        key = (m["demo"], m["calendar"], periods, m["design"], m["grid"], m["baseline"],
               p["exit_weights"], p["buffer_ticks"], Decimal(p["risk_percent"]), Decimal(p["min_r"]))
        if first is not None and key != first:
            raise ValueError("Match session dates, test blocks, grid order, demo flag, settings and risk rules.")
        first = key
        for role in ("selected", "baseline"):
            stats = s[role]
            row = dict(symbol=symbol, role=role, currency=m["currency"], demo=m["demo"],
                       same_candle_times=same, test_start=periods[0][1]["first"],
                       test_end=periods[-1][1]["last"], blocks=len(folds),
                       test_sessions=sum(f["test"]["sessions"] for f in folds),
                       choices=" | ".join((f["chosen"] or "flat") if role=="selected"
                                          else m["baseline"] for f in folds),
                       incomplete=stats["statuses"].get("incomplete",0),
                       below_min_test=stats["closed"] < m["design"]["min_test"])
            for name in ("closed","wins","losses","flat","win_pct","net","return_pct","costs",
                         "profit_factor","expectancy_r","max_drawdown","max_drawdown_pct",
                         "max_loss_streak","loss_over_budget"):
                row[name] = stats[name]
            rows.append(row)
    return rows


def comparison(summaries):
    if len(summaries) < 2:
        raise ValueError("Provide summaries for at least two distinct symbols.")
    if any("meta" in s for s in summaries):
        if not all("meta" in s for s in summaries):
            raise ValueError("Use only replays or only validations in a comparison.")
        return validation_comparison(summaries)
    rows, seen = [], set()
    baseline = None
    same = len({item["timeline_sha256"] for item in summaries}) == 1
    for item in summaries:
        if item["schema"] != SCHEMA or not item["bar_count"]:
            raise ValueError("Use Version 7 summaries with completed candles.")
        profile, runs, symbol = item["profile"], item["runs"], item["symbol"]
        if (not symbol.strip() or symbol.casefold() in seen or symbol != profile["symbol"]
                or item["currency"] != profile["currency"]):
            raise ValueError("Each symbol must match its profile and appear once.")
        seen.add(symbol.casefold())
        if not runs or not set(runs) <= {"fixed", "breakeven"}:
            raise ValueError("Unknown or missing stop policy.")
        key = (item["demo"], item["settings"], set(runs), profile["exit_weights"],
               profile["buffer_ticks"], Decimal(profile["risk_percent"]), Decimal(profile["min_r"]))
        if baseline is not None and key != baseline:
            raise ValueError("Match the demo flag, scanner settings, stop policies, risk %, minimum R, buffer and exit weights.")
        baseline = key
        for policy, stats in runs.items():
            row = dict(symbol=symbol, policy=policy, currency=item["currency"], demo=item["demo"],
                       same_candle_times=same, first_open=item["first_open"], last_close=item["last_close"],
                       bars=item["bar_count"], risk_pct=profile["risk_percent"],
                       incomplete=stats["statuses"].get("incomplete", 0))
            for k in ("signals", "closed", "wins", "losses", "flat", "win_pct", "initial", "net",
                      "return_pct", "profit_factor", "expectancy", "expectancy_r", "max_drawdown",
                      "max_drawdown_pct", "max_loss_streak", "costs", "ambiguous_bars", "loss_over_budget"):
                row[k] = stats[k]
            for i in range(1, 4):
                for k in ("hits", "eligible", "pct", "net"):
                    row[f"tp{i}_{k}"] = stats[f"tp{i}"][k]
            rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summaries", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, help="new comparison CSV, otherwise print to console")
    args = parser.parse_args()
    try:
        rows = comparison([json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
                           for p in args.summaries])
        if not rows[0]["same_candle_times"]:
            print("Warning: candle timestamps differ. Check date ranges and missing bars.", file=sys.stderr)
        def write(f):
            writer = csv.DictWriter(f, fieldnames=tuple(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        if args.out:
            if args.out.suffix.lower() != ".csv":
                parser.error("Use a new .csv filename.")
            with args.out.open("x", encoding="utf-8", newline="") as f:
                write(f)
            print("Saved", args.out)
        else:
            write(sys.stdout)
    except (KeyError, TypeError, AttributeError, ArithmeticError) as error:
        parser.error(f"Invalid or incomplete summary ({error}).")
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
