"""Compare ICT configurations on earlier sessions and test frozen choices on later ones."""
import argparse
import csv
from datetime import date, datetime
import json
from pathlib import Path

import backtest as bt
import scan
from trade_plan import Profile, DEMO_PROFILE
import validation as v

DEMO = Path(__file__).with_name("validation_examples.csv")
METRICS = ("signals","closed","wins","losses","flat","win_pct","net","costs","return_pct",
           "profit_factor","expectancy_r","max_drawdown","max_drawdown_pct","max_loss_streak",
           "ambiguous_bars","loss_over_budget")


def render(result):
    text = bt.serialize(result).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    template = Path(__file__).with_name("validation_template.html").read_text(encoding="utf-8")
    return template.replace("__VALIDATION__", text)


def table_rows(result):
    m = result["meta"]
    for f in result["folds"]:
        fields = dict(symbol=m["symbol"], currency=m["currency"], demo=m["demo"], fold=f["fold"],
                      train_start=f["train"]["first"], train_end=f["train"]["last"],
                      test_start=f["test"]["first"], test_end=f["test"]["last"])
        for row in f["training"]:
            s = row["stats"]
            yield dict(fields, phase="train", trial=row["id"], rank=row["rank"],
                       selected=row["id"]==f["chosen"], reason=row["reason"],
                       **{k:s[k] for k in METRICS}, statuses=bt.serialize(s["statuses"]))
        for role,key in (("selected", f["chosen"]), ("baseline",m["baseline"])):
            s = f[role]
            yield dict(fields, phase="test", trial=key, rank=None, selected=role=="selected",
                       reason=role if key else "no eligible trial",
                       **{k:s[k] for k in METRICS}, statuses=bt.serialize(s["statuses"]))


def export(result, folder):
    """Use a new directory, and never overwrite individual reports."""
    html = render(result)
    folder.mkdir()
    with (folder/"Validation_Review.html").open("x", encoding="utf-8") as file:
        file.write(html)
    with (folder/"Validation_Summary.json").open("x", encoding="utf-8") as file:
        json.dump(result, file, default=str, indent=2, allow_nan=False)
    with (folder/"Validation_Rankings.csv").open("x", encoding="utf-8", newline="") as file:
        rows = list(table_rows(result))
        writer = csv.DictWriter(file, fieldnames=tuple(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with (folder/"Validation_Journal.csv").open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=("role","fold","trial",*bt.LEDGER_FIELDS))
        writer.writeheader()
        for role, key in (("selected","journal"), ("baseline","reference")):
            for r in result[key]:
                writer.writerow(dict(r, role=role, targets=bt.serialize(r["targets"]),
                                     events=bt.serialize(r["events"])))


def report(result):
    m = result["meta"]
    print(f"{m['symbol']} | {len(m['calendar'])} full NY sessions | {len(m['grid'])} configurations "
          f"| {m['currency']} | {'FICTIONAL' if m['demo'] else 'OFFLINE REPLAY'}")
    print(f"Baseline {m['baseline']} | objective {m['design']['objective']}")
    for f in result["folds"]:
        dates = f["test"]
        print(f"Block {f['fold']} | {f['train']['sessions']} earlier sessions | "
              f"{dates['first']} to {dates['last']} | {f['chosen'] or 'flat'}")
        print(f"  {f['eligible']} eligible | {f['selected']['closed']} closed | "
              f"net {bt.display(f['selected']['net'])} | baseline {bt.display(f['baseline']['net'])}")
    for role in ("selected","baseline"):
        s = result[role]
        print(f"Test {role} | {s['closed']} closed | net {bt.display(s['net'])} | "
              f"mean R {bt.display(s['expectancy_r'])} | max drawdown {bt.display(s['max_drawdown'])}")
    for warning in m["warnings"]:
        print("Note:",warning)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", nargs="?", type=Path, help="OHLC CSV/TSV. Omit for the fictional cases.")
    ap.add_argument("--profile", type=Path, help="Instrument profile, required for your own export")
    ap.add_argument("--symbol", help="Exact profile symbol, defaults to the export's file stem")
    ap.add_argument("--minutes", type=int, choices=(1,3,5), default=1)
    ap.add_argument("--offset", type=scan.parse_offset, help="Constant offset for naive timestamps")
    ap.add_argument("--setups", nargs="+", choices=tuple(v.PRESETS), default=v.DEFAULT_SETUPS)
    ap.add_argument("--windows", nargs="+", default=v.DEFAULT_WINDOWS, help="NY windows as HH:MM-HH:MM")
    ap.add_argument("--entries", nargs="+", choices=("close","midpoint"), default=["close"])
    ap.add_argument("--stops", nargs="+", choices=("fixed","breakeven"), default=["fixed","breakeven"])
    ap.add_argument("--objective", choices=("expectancy_r","net"), default="expectancy_r")
    ap.add_argument("--folds", type=int, help="Number of expanding tests, default 3 or 1 with --test-from")
    ap.add_argument("--test-days", type=int, help="Complete NY sessions per test, default N // (folds+2)")
    ap.add_argument("--test-from", type=date.fromisoformat, help="One fixed holdout starting YYYY-MM-DD NY")
    ap.add_argument("--min-trades", type=int, help="Minimum training closes per trial, default 30 or demo 4")
    ap.add_argument("--min-test", type=int, help="Warn below this many total test closes, default 20")
    ap.add_argument("--factor", type=scan.point_distance, default="1.5")
    ap.add_argument("--tolerance", type=scan.point_distance, default="0.50")
    ap.add_argument("--min-pullback", type=scan.point_distance, default="1.00")
    ap.add_argument("--bias", choices=("both","bullish","bearish"), default="both")
    ap.add_argument("--horizon", type=int, default=30)
    ap.add_argument("--wait-bars", type=int, default=5)
    ap.add_argument("--save", type=Path, help="New directory for HTML, JSON, rankings and journal")
    args = ap.parse_args()
    path = args.file or DEMO
    demo = path.resolve() in (DEMO, bt.EXAMPLES, scan.DRAWS, scan.MORNING, scan.BREAKERS,
                               scan.POOLS, scan.EXAMPLE)
    if not demo and (not args.profile or args.profile.resolve() == DEMO_PROFILE):
        ap.error("Use --profile with matching instrument specifications for an external export.")
    if args.save and args.save.exists():
        ap.error("Use a new output directory for --save.")
    try:
        symbol = args.symbol or ("DEMO" if demo else path.stem)
        profile = Profile.read(args.profile or DEMO_PROFILE, symbol)
        trials = v.grid(args.setups, args.windows, args.entries, args.stops, args.minutes)
        design = v.Design(minutes=args.minutes, horizon=args.horizon, wait=args.wait_bars,
                          folds=(1 if args.test_from else 3) if args.folds is None else args.folds,
                          test_days=args.test_days, test_from=args.test_from,
                          min_trades=(4 if demo else 30) if args.min_trades is None else args.min_trades,
                          min_test=20 if args.min_test is None else args.min_test,
                          objective=args.objective, bias=args.bias, factor=args.factor,
                          tolerance=args.tolerance, pullback=args.min_pullback)
        cutoff = datetime.max.replace(tzinfo=scan.UTC) if demo else datetime.now(scan.UTC)
        result = v.validate(scan.load_candles(path,args.offset), trials, profile, design,
                            cutoff=cutoff, demo=demo)
        report(result)
        if args.save:
            export(result,args.save)
            print("Saved",args.save)
    except (ValueError, OSError, ArithmeticError, csv.Error, OverflowError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
