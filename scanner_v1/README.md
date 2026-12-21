# ICT Mentorship 2022 · Morning scanner

Replay one instrument at a time. Start with a chart you can check by hand. The default model records a candidate only after a later candle returns to a fair value gap (FVG). It has no account connection, order submission, position sizing or profit calculation.

## Run the example

Extract the ZIP, open the folder containing `scan.py` in PowerShell and use Python 3.10 or newer. No packages or account credentials are needed.

```powershell
python scan.py --trace
python scan.py --trace --aligned-only
python scan.py --out review.csv
python -m unittest -v
```

The first command prints two candidates from three **fictional** mornings in `morning.csv`. The second keeps only the bullish example. The third creates a new CSV for comparing the timestamps with a chart. Choose a new filename for each run.

## Read the bullish example from left to right

All times in the table are New York **close** times. Most charts label each candle by its open. For a one-minute chart, the row reported at 09:31 is the candle marked 09:30.

| Time | What the scanner knows |
| --- | --- |
| 09:30 | A completed 15-minute swing low is at 20,005. The latest unbroken one-minute swing high is 20,025. |
| 09:31 | Price traded down to 20,000, below 20,005. The scanner starts watching for a bullish shift. |
| 09:33 | A strong candle closed at 20,030, above 20,025. The structure shift is visible. |
| 09:34 | The first candle's high was 20,010 and the third candle's low is 20,020. These wicks leave a bullish FVG. |
| 09:35 | A later candle reached 20,015 inside that gap. Only now does a row appear in the report. |

The displacement leg covers 20,000 to 20,040. Its halfway price is 20,020. The **gap** midpoint is 20,015, so it sits in discount. The bearish example has a gap midpoint of 20,034 and equilibrium of 20,035. It passes the default sequence but fails the optional requirement for a bearish gap midpoint in premium. In the last example the wicks meet, leaving zero gap.

## Inspect the Python

Start with `replay_2022()` at the bottom of `ict2022.py`. It processes each closed candle in order. `Swings` tracks the levels, `new_watch()` checks the raid, and `Watch.advance()` follows the shift, gap and return. The first two functions to edit when refining the pattern are `displacement()` and `fresh_gap()`. The loader and command-line options live in `scan.py`.

## How this prototype translates the lessons

The following choices make a discretionary chart reading reproducible. The numerical thresholds and tie-breaking rules are hypotheses for testing. They have no established win rate.

1. **Time and bias.** The default window runs from 08:30 through 11:00 New York time. The sweep must open within the window and the retest must close by the end. Earlier bars can supply context. Both directions are allowed unless you specify a manual bias. Set it before reviewing the outcome. For a different bias each day, run each day separately with its own lead-in data.
2. **Liquidity levels.** Build 15-minute candles from complete, aligned 1-, 3- or 5-minute bars. A three-candle swing high needs a middle high strictly above both neighbors. Reverse that for a low. Only the most recent confirmed pivot on each side is tracked. A newer pivot replaces an older one. Once a wick crosses a level, the level is consumed. This uses price as a proxy for possible stops. There is no order book.
3. **Sweep.** Crossing the 15-minute low starts a bullish watch. Crossing the high starts a bearish watch. Freeze the opposite short-term swing on the input timeframe before the raid. Skip a candle that also crosses that swing or both 15-minute levels because their order is unknown. A same-candle recovery is optional here. Further extremes before the shift move the start of the displacement leg. Only one watch can be active.
4. **Market structure shift (MSS) and displacement.** Within the next six bars require a directional close strictly beyond the frozen swing. The first breaking close needs a body at least 1.5 times the median absolute body of the prior five bars, and a close in the outer quarter of its range in the direction of the break. A weak breaking close ends the watch. Wick-only breaks cannot confirm the shift.
5. **FVG.** Search the leg from the sweep extreme through the shift for the most recent untouched directional gap. Allow one extra candle because the break can be the middle candle. A bullish gap needs candle 1 high below candle 3 low. A bearish gap needs candle 1 low above candle 3 high. The candle colors can differ.
6. **Return.** Once both the gap and the shift are known, allow ten subsequent bars for the first overlap, including an edge touch. Reject a new extreme beyond the origin after the shift, or a close through the far side of the confirmed gap. Invalidation takes priority over a touch on the same bar. The report timestamps the retest candle's close. It cannot establish whether an order filled.
7. **Location and draw.** Freeze the high and low of the leg when the shift and gap are both known. Compare the FVG midpoint with the leg midpoint. `--aligned-only` keeps bullish gaps below equilibrium and bearish gaps above it. A midpoint exactly at equilibrium fails the filter. The opposing 15-minute pivot, if one existed at the sweep, is recorded as context. It may already have traded by the retest.

A missing bar or a new New York calendar day clears the history. No model of holidays, scheduled news, fees, slippage or execution is included. The daily bias remains a manual chart judgment.

## Replay your own exports

Use one symbol and timeframe per file. Supply at least 45 minutes of complete history before the window, preferably several hours, so a 15-minute swing can form. Include the entire session you want to check. Use genuine instrument data for each index. The symbol flag labels the report and never downloads prices.

```powershell
python scan.py nasdaq.csv --symbol NASDAQ100 --minutes 1 --start 09:30 --trace --out nasdaq-review.csv
python scan.py sp500.csv --symbol SP500 --minutes 5 --bias bearish --factor 2 --out sp500-review.csv
```

Use UTF-8 CSV or tab-separated text, sorted oldest first. Input timestamps mark **opens**. This example uses UTC. ISO timestamps with explicit offsets also work.

```csv
time,open,high,low,close
2026-07-14T13:30:00Z,20009,20010,20000,20008
2026-07-14T13:31:00Z,20008,20010,20006,20009
```

For an MT5-style file, the reader also accepts separate `<DATE>` and `<TIME>` columns such as `2026.07.14` and `13:30:00`, plus `<OPEN>`, `<HIGH>`, `<LOW>`, `<CLOSE>` and optional extra columns. For timestamps with no time zone, pass the file's verified server offset. For example, use the command below only for a file known to use UTC+02:00 throughout.

```powershell
python scan.py prices.tsv --offset=+02:00 --minutes 1 --trace
```

A fixed offset cannot follow server clock changes. Split the export at offset changes or put the correct offset on each timestamp. New York and Kigali display times are converted automatically. The program prefers local IANA time zone data and includes two fallback TZif files from the PostgreSQL 18 time zone distribution for systems without that data.

## Compare with the basic scanner

```powershell
python scan.py --model basic --require-break
```

This separate exercise in `strategy.py` and `example.csv` uses five-minute candles, a rolling five-bar range and 10:00–11:00 New York time. Candle 1 must sweep exactly one side and close strictly inside the range. Candle 3 must leave a matching wick gap. `--require-break` adds a candle 2 close beyond the other boundary. The basic exercise reports the gap immediately. It has no 15-minute context or retest requirement.

## Original lessons for reviewing the rules

- [2022 Mentorship, Episode 3](https://www.youtube.com/watch?v=nQfHZ2DEJ8c) covers internal range liquidity and market structure shifts.
- [Episode 5, around 10:49](https://www.youtube.com/watch?v=N29ZJ-o31xs&t=649s) discusses the morning window. The 15-minute swing example follows around 14:14.
- [Episode 6, around 18:38](https://www.youtube.com/watch?v=Bkt8B3kLATQ&t=1118s) develops the relationship between the liquidity run, displacement, structure shift and fair value gap. The Nasdaq walkthrough begins around 25:15.
- [Episode 7](https://www.youtube.com/watch?v=G8-z91acgG4) discusses daily bias and consolidation.

The next useful check is to compare the trace with a chart you marked before running the scanner. Record both missed setups and false positives, including the first timestamp where your reading differs from the code.
