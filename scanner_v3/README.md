# ICT Mentorship 2022 · Morning scanner v3

## Breaker blocks

Open `Breaker_Block_Review.html` for four fictional sessions. Select **Prior block**, then step through **Sweep**, **Break**, **Retest** and **Hold**. The fourth example shows an invalidation. Switch between New York and Kigali to compare the event clocks. A candle marked 09:34 on a one-minute chart closes at 09:35.

Extract the ZIP and open PowerShell in the folder containing `scan.py`. Use Python 3.10 or newer. No installation, internet connection or broker account is needed.

```powershell
python scan.py --model breaker --trace
python scan.py --model breaker --require-overlap --require-draw --trace
python scan.py --model breaker --out my_results.csv --chart my_review.html
python -m unittest
```

Use a fresh filename for each export. Without a file argument the breaker model loads `breaker_examples.csv`. The original order block scanner remains the default. Pass `--model basic` for the introductory three-candle exercise.

### Follow the bullish example

| New York close | Evidence available at the close |
| --- | --- |
| 09:30 | A run of up candles began at 20,011. A close at 20,009 established the earlier bearish block under our rule. The pivot candle spanned 20,020–20,025. |
| 09:31 | Price swept the earlier 15-minute low of 20,005. |
| 09:33 | A strong close at 20,030 broke the pivot high. The prior bearish block failed. |
| 09:34 | A bullish fair value gap (FVG) formed from 20,010 to 20,027. It overlaps the whole pivot candle. |
| 09:35 | The low reached 20,023 and the close was 20,024. Price returned to the zone but closed inside it. |
| 09:36 | The close at 20,029 cleared the upper edge. This is when the scanner first records the candidate. |

The amber area shows the pivot candle and extends right once price breaks through. The dotted gray line marks the level swept. Blue shading marks the FVG when one is present. A ring appears on the first valid return. The last price badge marks the decision close.

### Compare all four sessions

| Date in 2026 | Zone | Result | With `--require-overlap` |
| --- | --- | --- | --- |
| July 14 | Bullish 20,020–20,025 | Retest at 09:35, hold at 09:36 | Included |
| December 14 | Bearish 20,030–20,035 | Retest and hold at 09:35 | Included |
| December 15 | Bullish 20,020–20,025 | Hold at 09:34 without a fresh gap | Excluded |
| December 16 | Bearish 20,030–20,035 | Close of 20,037 invalidated the zone | Excluded |

A hold is a chart event. These examples do not measure trading performance. The CSV contains only qualifying holds. For comparison the chart also shows watches rejected for a close through the far edge of a breaker. Other reasons for rejection appear in `--trace`.

### How the detector works

The starting points are [2022 Mentorship Episode 10 at 40:20](https://www.youtube.com/watch?v=S9ORTYmXwdE&t=2420s) and [Episode 39 at 20:19](https://www.youtube.com/watch?v=yFpHbBnsK_c&t=1219s). The mechanical choices below make that interpretation reproducible. They are provisional rules for review, including the candle selection, thresholds and time limits.

1. **Find the earlier block.** For a bullish breaker, require an earlier 15-minute low followed by a confirmed short-term high on an up-close candle. Use the consecutive up closes around that pivot as the old bearish block. A later candle must close below the run's first opening price before the raid. For a bearish breaker, reverse the directions. The pivot must occur after the original 15-minute candle ends.
2. **Check the sweep.** A bullish watch starts when a wick passes below the prior 15-minute low. A bearish watch requires a wick above the prior high. Skip candles that simultaneously cross both sides or the short-term pivot. Only previously confirmed swings qualify. The scanner detects the earlier block from the raw candles even if the original order block model did not produce an entry candidate.
3. **Confirm failure.** Within six subsequent candles, the first closing break must clear the pivot's far wick in the direction of the reversal. Require a body at least 1.5 times the median body of the previous five candles and a close in the outer quarter of its range. Use `--factor` to adjust the multiple. A wick alone cannot confirm a break.
4. **Test the new role.** Use the pivot candle's entire low-to-high range as the breaker zone. Wait for a later candle to intersect it. An edge touch counts. A bullish hold requires a close strictly above that range. A bearish hold requires a close strictly below. The retest itself can supply that close. Both events must occur within ten bars of the break.
5. **Reject failures first.** A new extreme beyond the sweep after the break, or a close through the far edge of the breaker, cancels the watch. This takes priority over a touch on the same candle. A missing bar, session end or new New York day resets pending sequences.
6. **Test context separately.** `--require-overlap` requires a fresh directional FVG with a positive-width intersection with the zone. The gap must be known before the first retest and that retest must reach the intersection. Closing through the far side of the gap also cancels this stricter setup. `--require-draw` requires the opposing 15-minute swing known at the raid to remain untouched from the sweep through the hold. This is only a proxy for a possible destination. Use `--bias bullish` or `--bias bearish` to supply your own directional view.

The scanner tracks one pending watch at a time and the latest unbroken swing on each side. It uses one instrument per file. It does not infer a daily narrative, retrieve prices, measure order flow or execute trades.

### Run your own chart review

```powershell
python scan.py nasdaq.csv --model breaker --symbol NASDAQ100 --minutes 1 --start 09:30 --trace --chart nasdaq.html --out nasdaq_review.csv
python scan.py sp500.csv --model breaker --symbol SP500 --minutes 5 --require-overlap --out sp500_review.csv
```

The same CSV and MT5-style input rules explained below apply to all models. Use one-, three- or five-minute candles. Include at least 45 minutes of uninterrupted lead-in data and preferably several hours of pre-session history. The default session runs from 08:30 to 11:00 New York time. A chart starting at 09:30 cannot supply earlier swings at the open.

In the CSV, `prior_ob_start_ny` and `pivot_open_ny` label opening times. `sweep_close_ny`, `break_close_ny`, `retest_close_ny` and `candidate_close_ny` are decision times. The retest and candidate clocks are also supplied in Kigali time. `bars_to_hold` counts candles after the first touch. Zero means the retest candle itself confirmed the hold. Blank FVG or overlap columns mean no corresponding range was identified.

Start reading the Python at `replay_breakers()` in `breakers.py`. The pre-sweep checks live in `after_sweep()`, and the later event sequence is in `Breaker.advance()`. The shared session, displacement and swing rules live in `ict2022.py`. See `test_breakers.py` for examples of rejected sequences and tests that compare every prefix with a replay stopped at the same close.

## Original order block model

### Order block review

Open `Order_Block_Review.html` in a browser to inspect the two fictional examples offline. Use the arrows beside the date to switch examples. Click **Sweep** and step forward with the slider. Select **Kigali** to see the corresponding local clock. The selector always identifies a session by its New York date and time.

The gold rectangle encloses the candles in the opposing run. Its dashed line marks the first opening price. A ring marks a later candle that traded at that price. Blue shading shows the fair value gap (FVG). The swept level is the gray dashed line. Move the pointer over a candle to read its open, high, low and close. The chart is for reviewing completed candidates, so the event buttons reveal the overall sequence. The range ends at the decision candle.

### Compare the rules

Extract this folder, then run the following commands with Python 3.10 or newer. They need no additional packages.

```powershell
python scan.py --trace
python scan.py --ob retest --trace
python scan.py --ob confluence --chart strict.html --out strict.csv
```

| Mode | When a row is recorded | Included demo |
| --- | --- | --- |
| `--ob report` (default) | The first valid FVG return. Record what is known about the order block at that point. | Both examples |
| `--ob retest` | The FVG and a confirmed block's opening price have both been revisited after confirmation, in either order. | Both examples |
| `--ob confluence` | The retest rule also requires the opening price to be inside the FVG, including its edges. | Bearish example only |

| Fictional setup | Opposing candles | First open | FVG | Why the strict rule matters |
| --- | --- | --- | --- | --- |
| July 14, bullish | Five down closes | 20,024 | 20,010–20,020 | Price revisits both levels but the opening price is above the gap. |
| December 14, bearish | Five up closes | 20,031 | 20,028–20,040 | The opening price is inside the gap. |

The premium/discount switch is independent. Adding `--aligned-only` to `--ob confluence` leaves zero candidates in this dataset. The bearish gap midpoint sits below equilibrium. A zero count can be a valid result.

### How an order block qualifies

The design draws on [2022 Mentorship Episode 3 at 15:09](https://www.youtube.com/watch?v=nQfHZ2DEJ8c&t=909s) and [23:50](https://www.youtube.com/watch?v=nQfHZ2DEJ8c&t=1430s), and [Episode 12 at 43:56](https://www.youtube.com/watch?v=8GkQfdAXZP0&t=2636s). These examples discuss consecutive candles and the opening price that began the move. The steps below are my mechanical interpretation for testing.

1. Begin with a 15-minute sweep, a displaced market structure shift (MSS) and a fresh FVG. The scanner uses the most extreme candle from the sweep through the shift as its anchor.
2. For a bullish reversal, look for consecutive down closes at the extreme. For a bearish reversal, look for up closes. If the extreme candle is a reversal or a doji, try the run ending immediately before it. A doji breaks a run. A single candle is allowed. Ignore a run whose start is cut off by the beginning of the available history.
3. Use the **first open** of that run as the reference. Keep the entire wick range for chart review. The MSS candle must close strictly above the opening price for a bullish block or below it for a bearish block. A wick-only cross does not confirm a block under this rule.
4. Freeze the block only once both the MSS and FVG are known. Count a return only if a later completed candle has a low at or below the opening price and a high at or above it. A jump over the price cannot supply a touch. No intrabar order is assumed.
5. Strict modes allow ten bars from confirmation for both returns. A broken sweep extreme, a close through the FVG, or a close past the block's far wick invalidates the applicable setup before a touch can qualify. Data gaps, day changes and session expiry reset pending watches. A later return never edits an earlier report.

The 2022 scanner keeps one active watch at a time. Different modes can release that watch at different times. Running a stricter mode can therefore change which later sweeps are considered.

### Read the CSV

- `ob_status` is `unavailable` when there is no complete opposing run, `unconfirmed` when the close fails the opening-price rule, `untouched` while waiting for a return, `retested` after contact, or `invalidated` after a close through the block.
- `ob_start_ny` and `ob_last_open_ny` are candle **open** times. `ob_candles`, `ob_low`, `ob_high`, `ob_open` and `ob_open_in_fvg` describe the run.
- `ob_confirmed_close_ny` timestamps confirmation. `retest_close_ny` marks the FVG return. `ob_retest_close_ny` marks the block return. A blank timestamp means that event was not recorded.
- `candidate_close_ny` and `candidate_close_kigali` timestamp the first decision the chosen mode allowed. For example, a gap touched at 09:35 and a block touched at 09:36 can qualify at 09:36 in retest mode. The report mode stops at 09:35.

For an MT5-style export, see the instructions below. To create a review, append `--chart your-review.html` to a 2022 scan. Use a fresh filename. The HTML embeds the displayed price history and report data locally. No account connection is made. Edit `order_blocks.py` to change the run, confirmation or touch rules. The chart renderer is in `chart.py` and `review_template.html`.

## Original morning model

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
