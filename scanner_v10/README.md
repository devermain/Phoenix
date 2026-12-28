# ICT Mentorship 2022 | Demo execution v10

**Open START_HERE.html** to review the simulated order and **MILESTONE_10.md** for installation, limits, preview, activation and recovery. The new command is demo10.py. Its default is preview. The v9 live.py command below remains signals only. No existing script can enable trading by itself.

## Milestone 9 · Read-only MT5 and HFM price feed

**Start with Live_Feed_Review.html.** This standalone example uses fictional prices. Switch between New York and Kigali. Open Details on each row for the sweep, liquidity objective and illustrative plan. The first setup arrived two seconds after confirmation. The other arrived 122 seconds late and was logged as catch-up. The downloaded example stays frozen. A running monitor writes its own updated page.

Version 9 reads completed price bars for both indices, runs an existing v8 setup preset and records local alerts. It has no trade execution functions. It neither stores an account number nor asks for a password. You do not need to enable automated trading, DLL access or WebRequest. No outside notification service is used.

### 1. Try it without a broker

Extract the entire ZIP. Open PowerShell in the folder containing `live.py`. Use Python 3.10 or newer. The demo and chart script route require no extra Python packages.

```powershell
python live.py demo --state first_demo
python live.py watch --help
python -m unittest
```

Use a new directory name to repeat the demo. The script replays two constructed feeds from v8, including a duplicate poll and an interruption. It does not access MT5. The full suite also checks invalid prices, stale clocks, restarts and all 11 v8 rule presets.

### 2. Connect MT5 on Windows using the chart script

1. Open your HFM demo session in MetaTrader 5. In Market Watch, verify the exact instrument and contract for each index. Open one M1 chart for each. The example names below are placeholders for the names on your own server. Avoid mixing cash and futures contracts.
2. In MT5 choose **File → Open Data Folder**, then open **MQL5 → Scripts**. Copy **ICT9Feed.ex5** and **ICT9Feed.mq5** from the ZIP into that folder. The EX5 is the compiled script. To build from the included source, open the MQ5 in MetaEditor and press F7.
3. Refresh Scripts in the MT5 Navigator. Drag **ICT9Feed** onto each chart, one copy per symbol and timeframe. Start with the defaults. Keep the terminal and those charts open. The script prints its output path and clock offset in the terminal log. It writes only after receiving a recent tick. A quiet market can leave the monitor waiting.
4. Run `python live.py list`. This lists locally published snapshots, which can include files from earlier runs. Use the exact names it prints in the next commands. The monitor verifies freshness separately.
5. Run a single health check, then monitor continuously in the same state folder. Replace both example symbols if needed.

```powershell
python live.py list
python live.py watch --symbols USA100 USA500.S --once --state hfm_m1
python live.py watch --symbols USA100 USA500.S --state hfm_m1
```

The first valid snapshot says **primed** and saves context. It deliberately sends no historical alerts. Compare the latest closed price and time against each chart. Confirm the server label, exact instrument and UTC conversion before relying on any later output. Use `--server "YOUR-EXACT-SERVER"` to enforce the server label from the first poll. The monitor already checks for later server changes within the same symbol and state folder.

Open **hfm_m1/Live_Feed_Review.html** while the scanner runs. Refresh manually or select **Every 10s**. Automatic page refresh pauses while Details is open. The page shows its saved time. If a browser restricts local reloads, reopen the file or follow the console. Closing the page does not stop the Python process. Press **Ctrl+C** to stop monitoring, then remove the script from each chart to stop publishing. After restarting MT5, check that the scripts are running again.

**Where the files go.** The script writes snapshots to the terminal's shared `Common\Files\ICT9` folder. On Windows the Python reader defaults to `%APPDATA%\MetaQuotes\Terminal\Common\Files\ICT9`. If your installation differs, supply `--folder "path-to-ICT9"` to list, watch or history. Keep one publisher per symbol and timeframe in that shared folder. Avoid simultaneous writers for the same name from different terminals. The snapshot includes the broker server label and closed OHLC data. Keep local folders private.

### 3. Choose one setup to observe

The default is the core 2022 retest, both directions, M1 and **09:30–11:00 New York**. This is an opening-session default, independent of the fictional v8 winners. New York daylight saving time is handled by the scanner. The default window corresponds to 15:30–17:00 Kigali during New York daylight time and 16:30–18:00 during standard time.

```powershell
python live.py watch --symbols USA100 USA500.S --setup equal-aligned --window 09:30-11:00 --poll 3 --max-delay 30 --state hfm_equal
python live.py watch --symbols USA100 --setup breaker --minutes 5 --window 08:30-11:00 --state hfm_m5
```

Use a matching M1, M3 or M5 chart for each script. The table in milestone 8 explains the presets. The monitor accepts the same setup names, bias, displacement factor, equal-level tolerance and minimum pullback. A confirmed setup is a research observation. No stop policy, orders, fills or returns are simulated by this monitor.

For optional hypothetical sizing, put a matching profile per symbol in a separate directory. For the example above the filenames would be `USA100.json` and `USA500.S.json`. Use the fields described in milestone 6 and replace all fictional assumptions with verified values. Keep account credentials out of these files. Add `--profiles profiles --entry close` or `--profiles profiles --entry midpoint` to a watch command with a fresh state directory. With no profiles, detection still works and the plan field reads **off**. Rejected plans remain visible. Prices and risk estimates are observations at confirmation.

### 4. Record prices for milestone 8

```powershell
python live.py export --state hfm_m1 --symbol USA100 --out nasdaq.csv
python live.py export --state hfm_m1 --symbol USA500.S --out sp500.csv
python live.py history --symbol USA100 --out latest_snapshot.csv
```

**export** writes all closed bars archived in the local database, including initial context. **history** reads one available snapshot only. Historical snapshots can be old or truncated. The command prints the final close time and never arms the monitor. Outputs have UTC bar opens and open, high, low and close columns. Use fresh output filenames. One snapshot seldom contains enough complete days for a useful validation run. After collecting enough matching sessions, use the real profiles with `validate.py` as shown below. Example filenames and symbols must agree with the profiles.

```powershell
python validate.py nasdaq.csv --symbol USA100 --profile profiles/USA100.json --save nasdaq_check
python validate.py sp500.csv --symbol USA500.S --profile profiles/USA500.S.json --save sp500_check
python compare_runs.py nasdaq_check/Validation_Summary.json sp500_check/Validation_Summary.json --out comparison.csv
```

### Alternative connection using the MetaQuotes Python package

This route skips the chart script. Use a compatible 64-bit Windows Python environment with access to PyPI. Check the intended terminal and active demo account first. MetaQuotes initialization can open the terminal and use its last session. Specify the executable with `--terminal "C:\Program Files\MetaTrader 5\terminal64.exe"` if multiple copies exist. The monitor reads the server label for consistency and uses symbols already visible in Market Watch. It never switches accounts or modifies Market Watch.

```powershell
python -m pip install -r requirements-mt5.txt
python live.py list --source mt5 --match USA
python live.py watch --source mt5 --symbols USA100 USA500.S --once --state direct_m1
python live.py watch --source mt5 --symbols USA100 USA500.S --state direct_m1
python live.py history --source mt5 --symbol USA100 --count 20000 --out history.csv
```

The terminal controls available history. The default request is 1,600 closed bars plus the current bar. The Python adapter treats MetaQuotes API times as UTC. The native script estimates server minus UTC using the terminal clock and rounds to 15 minutes. Confirm the shift against a known simultaneous quote. Set DetectClock to false and supply UTCOffsetMinutes only after verifying a different server offset. For direct Python only, `--mt5-offset=+02:00` subtracts two hours from raw timestamps **only if you have established that they are two hours ahead of UTC**. A broker chart displaying server time alone does not establish that the Python API needs a correction.

Both paths use one offset per snapshot. If the source changes its offset, use a new state folder after verifying it. Do not rely on a single fixed correction across an offset transition. Limit a snapshot to the appropriate period or use timestamped UTC exports for longer tests. Synchronize the PC clock. Keep the earlier folder for audit.

### Monitoring behavior and recovery

| Observation | Meaning and response |
| --- | --- |
| primed | Only history was loaded. Wait for a later completed setup. |
| unchanged | Duplicate polling is normal. The detector does not run again. |
| advanced | Previously unseen closes were evaluated. No signal means the selected rules did not confirm. |
| NEW SETUP | The latest closed bar confirmed a setup within the delay limit, 30 seconds by default. |
| CATCH-UP RECORD | An older or late confirmation was recovered. Only the journal and labeled console record are updated. |
| gap | Missing intervals reset watch state. The scanner never fills the missing candles. |
| resynced | The snapshot starts after the saved boundary. The monitor loads new context without reporting signals from that missed interval. |
| paused | Read the reason in the console. Other symbols continue. Missing files, stale quotes, changed history or a different server can cause this state. |

A closed candle must be earlier than the current bar. A fresh monitor requires a heartbeat no older than 30 seconds, a tick no older than 90 seconds and an active candle consistent with the tick and observation clock. A quiet interval, holiday or weekend may therefore pause the feed. The script only provides the timestamp of the current bar. Once a new bar begins, the preceding bar becomes eligible. The scanner needs enough continuous intraday history to confirm 15-minute swings. Strict liquidity checks can exclude prior levels when earlier data is missing.

- **feed.sqlite3** holds bar history, the per-symbol cursor, settings and full confirmation evidence. Each accepted update commits together. Restart with the same directory to avoid duplicate confirmations. Use a separate state directory if you change transport, clock offset, profile, interval or setup settings. A revised archived price or a backfilled gap also pauses that symbol. Inspect the data before starting a separate archive.
- **Live_Signals.csv** contains the complete journal for that state folder. When a spreadsheet locks it, the continuous monitor retains database records and retries the export. Close the viewer to allow file replacement.
- **Live_Feed_Review.html** shows the currently watched symbols, the last 40 consecutive completed bars per symbol and up to 100 recent confirmations. It is a local snapshot. The console is the immediate monitor. A live browser tab and a broker terminal are unnecessary for the included fictional review.

### Verification and implementation

The release includes the native source and compiled script, Python adapters, detector, SQLite archive and review template. **test_feed.py** exercises representative native files and a simulated MetaQuotes API. **test_monitor.py** checks restarts, duplicate snapshots, partial updates, recovery, both clocks, trade-plan isolation, all presets and exports. An end-to-end session with live HFM quotes remains to be verified on an active terminal. No actual account connection was used for this release.

Technical references include [MT5 data folders](https://www.metatrader5.com/en/terminal/help/start_advanced/start), [MQL5 CopyRates](https://www.mql5.com/en/docs/series/copyrates), [shared file access](https://www.mql5.com/en/docs/files/fileopen), [Python initialization](https://www.mql5.com/en/docs/python_metatrader5/mt5initialize_py), [bar numbering](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesfrompos_py), [UTC and history limits](https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py), [HFM US Tech 100](https://www.hfm.com/int/en/trading-instruments/single-product?symbol=USA100) and [HFM US SPX500](https://www.hfm.com/int/en/trading-instruments/single-product?symbol=USA500.S).

---

## Milestone 8 · Strategy validation and optimization

Open **Validation_Review.html** to explore the fictional run. The review works offline. Select a block, compare the top training row with its later trades and switch the journal to Baseline. In **Block 3**, the highest-ranked rule finds zero trades. Select **Kigali** to change the journal clock. The chart and date boundaries always use New York.

This milestone answers a specific question. If we picked a configuration using only earlier results, how did that choice perform during the next group of sessions? The answer is compared with one rule set kept constant over all the same test dates.

### Quick start

Extract the entire folder and open a terminal alongside `validate.py`. Use Python 3.10 or newer. The scanner uses only the standard library. On Ubuntu, use `python3` if that is the name of your Python command. All v7 scanner commands still work.

```powershell
python validate.py
python validate.py --save my_review
python validate.py --test-from 2026-11-02 --save one_holdout
python validate.py --help
python -m unittest
```

The second command creates a new directory. Open its HTML file in your browser. The third uses one fixed split of the same fictional series. Each save needs a fresh directory name. The new code places no orders and needs no login.

### What the demonstration checks

The 6,300 invented one-minute candles span 30 weekday mornings, 07:30–11:00 New York. The generator reuses two v7 setup patterns, shifts sweep times, varies equal levels and scripts the later price paths. This includes a stop gap, a quiet day and a change in the New York offset. Repeated patterns make this a software test only. These are neither NASDAQ-100 nor S&P 500 quotes. No claim about a real market follows from these outcomes.

| Test block | Earlier sessions | Later NY dates | Rule selected using earlier data | Closed | Selected net, USD | Baseline net, USD |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| 1 | 12 | Oct 21–28 | Premium/discount, 09:30–11:00 | 2 | +7.00 | +15.33 |
| 2 | 18 | Oct 29–Nov 5 | Equal sweep and premium/discount, 09:30–11:00 | 3 | +64.00 | +115.15 |
| 3 | 24 | Nov 6–13 | Equal sweep and premium/discount, 10:00–11:00 | 0 | 0.00 | +39.18 |
| All test dates | | 18 sessions | Three frozen choices | **5** | **+71.00** | **+169.65** |

Each selection used a fixed stop and the setup close as the reference for a next-open entry. Totals use unrounded amounts. In this example the selection earned more per closed trade in risk units (0.284R versus 0.200R) while earning 98.65 USD less in total. It participated in fewer trades (5 versus 17). Its largest closed balance decline was 50.00 USD versus 99.50 USD. Check the sample warning. The selected results rest on five exits.

### What gets compared

Each default run evaluates **48 configurations** per training period. The grid contains eight setup rules, three New York windows and two stop policies. The initial reference is the setup close. `--entries close midpoint` adds a second entry alternative, taking the grid to 96.

| Setup name | Rule in addition to the shared planning and replay engine |
| --- | --- |
| core | 2022 sweep, displacement, market structure shift, fresh FVG and later retest |
| equal | Core plus a matching equal-high or equal-low sweep |
| aligned | Core with bullish FVG midpoint in discount or bearish midpoint in premium |
| retest | Core plus an order block opening-price retest |
| confluence | Order block retest with its opening price inside the FVG |
| equal-aligned | Both equal-level and premium/discount conditions |
| breaker | Breaker block confirmation and hold |
| overlap | Breaker retest in the overlap with its earlier FVG |
| equal-retest, equal-breaker, draw-breaker | Optional presets for the equal sweep with order block or breaker, or a breaker with an untouched opposing 15-minute draw |

Every trial uses the existing draw-on-liquidity targets, cost assumptions, lot sizing and model-specific confirmation. Equal levels and alignment are filters. The scanner replays order block and breaker watches separately because those conditions can change confirmation timing. The benchmark is **the first combination** in the specified grid. By default this is core, 08:30–11:00, close reference, fixed stop. Keep the grid order unchanged for comparable runs.

The windows 08:30–11:00, 09:30–11:00 and 10:00–11:00 cover the wider morning, the opening period and the later hour. The sweep must occur inside the selected window. Earlier bars supply context. The session end also caps exits. An earlier end therefore changes how long a position may remain open. The DOL reference range remains 08:30–09:30 NY throughout.

```powershell
python validate.py --setups core equal aligned equal-aligned --windows 08:30-11:00 09:30-11:00 10:00-11:00 --entries close midpoint --stops fixed breakeven --save focused
python validate.py --setups core breaker overlap equal-breaker draw-breaker --objective net --folds 2 --test-days 5 --save breaker_check
```

### How the selection stays chronological

1. Use completed bars and one date calendar for every trial. A date needs a complete span from the earliest start to the latest end across the grid. This includes any space between disjoint windows. One missing minute in that span excludes the whole date for every rule. Full dates with zero signals still count. Excluded dates and the number of observed bars appear in the report. Dates missing entirely from the source are invisible. Check your export against the expected trading calendar.
2. By default, reserve three consecutive test blocks at the end. Each block has `N // (folds + 2)` eligible dates, rounded down, leaving the rest for initial training. Use `--test-days` for a fixed block length, or `--test-from YYYY-MM-DD` for a single holdout beginning on the first eligible NY date on or after that date. A holdout requires earlier and later coverage. Precommit a date for a stable boundary as new data arrives.
3. Rank earlier results only. A trial needs at least 30 closed training trades by default on external data, four on the small demo, no incomplete replays and a positive score. `--min-trades` changes the count. The default score is mean net R, where each closed result is divided by that trade's planned cash risk before averaging. The alternative `--objective net` ranks total net cash. Mean R uses the v7 six-decimal result. Ties favor smaller closed drawdown in cash, then more closed trades, then earlier grid order. If none qualifies, stay flat. All rejected trials remain visible.
4. Lock the first eligible rule and replay only that choice and the predeclared baseline on the next dates. Time-limited positions cannot carry across New York dates. Prior weekday information may supply an already-known target. Trades are never included in their own selection. Later blocks may train on completed earlier tests. The final test never feeds a decision within the run.
5. Combine only disjoint test records in time order for each account. This recalculates fees, drawdown, streaks and average R across the whole test instead of averaging block ratios. The chart shows cumulative net at each session close. Trade balances carry over across blocks. Lot sizing uses fixed profile equity. A no-trade block contributes zero. A review warning appears below 20 closed test trades by default. `--min-test` changes this warning only. Neither sample threshold establishes statistical significance.

The method follows the earlier-data-only principle in [Forecasting: Principles and Practice, section 5.10](https://otexts.com/fpp3/tscv.html). The grid, scores, cutoffs and trade thresholds are project choices. A large search can select a rule that benefited from chance. If you change the rules after seeing the test, reserve fresh dates before drawing conclusions. The software cannot check whether you have seen the underlying market history before.

### Independent runs for your two indices

Start with a historical CSV or MT5-style TSV and a matching JSON profile for each instrument. See **Replay your own exports** and **Risk management and trade planning** below. Confirm instrument names, account currency, tick values, contract sizes, volume steps and round-trip costs for the exact account. Use the fictional profile as a field guide. Avoid credentials. Use UTC or timestamps with explicit offsets when the source clock changes. For a verified fixed server offset on naive timestamps, add an option such as `--offset=+02:00`.

Include warm-up candles before the earliest window so the scanner can confirm 15-minute pivots. Include the preceding weekday and available intervening history for previous-session levels. The full-window test does not certify pre-window coverage. Price gaps still reset watches, and strict DOL rules can remove levels after missing data. One-, three- and five-minute bars are supported. All prices must match the instrument's tick grid.

These are example filenames and symbols. Use the actual export labels. The example needs more than 60 complete dates for three 20-session tests and a useful preceding training sample.

```powershell
python validate.py nasdaq.csv --symbol NASDAQ100 --profile nasdaq.json --minutes 1 --folds 3 --test-days 20 --save nasdaq_run
python validate.py sp500.csv --symbol SP500 --profile sp500.json --minutes 1 --folds 3 --test-days 20 --save sp500_run
python compare_runs.py nasdaq_run/Validation_Summary.json sp500_run/Validation_Summary.json --out index_comparison.csv
```

The comparison checks test dates, session calendar, strategy settings, grid order and risk rules. Check `same_candle_times` for possible differences outside the windows. Account values and costs can differ. Compare R and percentage metrics when accounts differ. Each instrument has its own frozen choices and independent baseline. There is no portfolio simulation. Use v7 summaries together or v8 summaries together.

### Audit and reproduce

- **Validation_Review.html** is self-contained. The window and eligibility filters change only the displayed rankings. Select a block for its training table and later journal. The top chart covers every test date.
- **Validation_Rankings.csv** has one training row per configuration per block and two test rows per block. The phase and role distinguish them. Avoid summing alternative training runs or combining the two accounts.
- **Validation_Journal.csv** contains separate selected and baseline test records. The same trade can legitimately appear under both roles. Events and targets are JSON arrays. Empty blocks have rows in the rankings file and zero journal entries.
- **Validation_Summary.json** includes the grid, decision flags, profile, cutoffs, calendar, input digests, both journals and precise scores. Decimal quantities are strings. The HTML also embeds simulation details. Review these before sharing.
- **validation.py** handles session selection, detector reuse, ranking and frozen replays. **validate.py** provides the command line and exports. **make_validation_demo.py** documents the fictional cases. **test_validation.py** checks time boundaries, changed holdout prices, sample exclusions, baseline independence and export consistency.

All v7 fill assumptions below still apply, including stops first on ambiguous bars, fees on partial exits and no fills on a signal candle. The simulator has no live price feed or execution interface.

---

## Milestone 7 · Historical backtesting

Open `Backtest_Review.html` in a browser. The example is entirely fictional. It tests how the program accounts for trades. It cannot establish profitability for NASDAQ100, S&P 500 or any other market. The scanner runs offline and has no order interface.

In the journal, keep **setup 1** selected and switch between **Fixed stop** and **Break-even after TP1**. The target takes 0.20 lots off the original 0.40. The fixed stop eventually gives a net loss of 3.50 USD. Moving the remaining stop to the entry price gives a net gain of 21.00 USD after costs. Check **setup 6** for the opposite effect. The earlier exit misses TP2. Use **Kigali** to switch the execution log and the candle clock. Setup dates in the selector follow New York.

### Run the same experiment

Extract the entire folder. Open a terminal there and use Python 3.10 or newer. The project uses the standard library. Use fresh output filenames on each run.

```powershell
python scan.py --backtest compare
python scan.py --backtest compare --out journal.csv --summary stats.json --chart review.html
python scan.py --backtest breakeven --model breaker --entry midpoint --wait-bars 5 --horizon 30 --trace
python -m unittest
```

The first two commands use `backtest_examples.csv` with 11,687 invented one-minute bars across separate scenarios, the 2022 model and the fictional profile. The third tests the alternative breaker model. Earlier commands still run without enabling a backtest. The original plan examples stop at confirmation and lack the later bars needed for replay.

| Fictional verification results | Fixed stop | Break-even after TP1 |
| --- | ---: | ---: |
| Signals / closed trades / rejected plans | 9 / 8 / 1 | 9 / 8 / 1 |
| Wins / losses / flat | 5 / 3 / 0 | 6 / 2 / 0 |
| Win rate | 62.50% | 75.00% |
| Net after costs in USD | +172.15 | +165.65 |
| Profit factor | 2.558 | 2.548 |
| Mean net per trade in USD | +21.52 | +20.71 |
| Largest closed balance drawdown in USD | 107.00 | 107.00 |
| Longest run of losses | 2 | 2 |
| TP1 / TP2 / TP3 exits | 5 / 3 / 0 | 5 / 2 / 0 |

These outcomes were deliberately constructed. Setup 3 gaps through the planned stop, losing 57 USD on a 50 USD budget. Setup 4 touches both barriers. Setup 7 reaches the 30-bar limit. Setup 9 has no eligible target and stays out of performance statistics. The win rate and the net result rank the two policies differently.

### Compare independent index histories

Prepare one price file and one matching instrument profile for each market. See **Replay your own exports** for timestamps and **Risk management and trade planning** for the profile fields. The file names and symbols below are examples. Use the symbol names and tick and volume specifications verified for your account. The program never fetches prices or broker settings.

1. Use one symbol per file, oldest candle first, with the bar opening time and open, high, low and close prices. One-minute, three-minute and five-minute bars are supported. Each run requires a single interval.
2. Include enough history for the higher-timeframe swing and prior reference levels, plus the entire replay window. Strict draw-on-liquidity coverage can remove prior levels across data gaps or scheduled closures. Use UTC or offsets per row if the server clock changes. A constant `--offset` applies to every naive timestamp.
3. Create separate JSON profiles using the fields in `demo_profile.json`. Replace every illustrative value as appropriate. Model all round-trip costs in account currency per lot. Do not include credentials. The HTML and JSON outputs embed profile assumptions.
4. Use identical strategy options and the same time span. The example below starts at 09:30 New York. The demo keeps the wider 08:30–11:00 window to include all nine cases.

```powershell
python scan.py nasdaq.csv --symbol NASDAQ100 --profile nasdaq.json --minutes 1 --start 09:30 --backtest compare --out nasdaq_trades.csv --summary nasdaq_stats.json --chart nasdaq_review.html
python scan.py sp500.csv --symbol SP500 --profile sp500.json --minutes 1 --start 09:30 --backtest compare --out sp500_trades.csv --summary sp500_stats.json --chart sp500_review.html
python compare_runs.py nasdaq_stats.json sp500_stats.json --out comparison.csv
```

The comparison lists one row per instrument and policy. Check `same_candle_times` before interpreting differences. A timestamp digest catches mismatched coverage even when the first and last bars agree. The comparison rejects duplicate symbols, mixed bundled-demo and external runs, different scanner options, stop policies, risk percentages, target weights, stop buffers or minimum R. It accepts instrument-specific contract values and costs. Use identical option spelling and explicit defaults across both runs. Cash is reported in each account's currency. Use R and percentage metrics to compare accounts of different sizes. There is no combined portfolio result.

### Replay assumptions

- **Decision time.** The 2022 scanner or breaker scanner produces a confirmed setup. The existing target and sizing code freezes entry reference, stop, target levels and quantities. Backtests use `--plan report` automatically. Rejected plans remain visible. Strategy filters such as `--equal require` can remove candidates before planning.
- **Entry.** With `--entry close` the setup close is the reference. The earliest simulated fill is the following candle's open. The signal candle can never trigger its own targets. An open at or beyond the stop or first target invalidates a pending entry. Planned lot size stays fixed. A worse fill can raise cash risk above budget.
- **Limit entry.** With `--entry midpoint`, a favorable open inside the bracket can improve the fill. Otherwise a touch fills at the midpoint. If TP1 arrives on a bar with no fill, the entry is cancelled. When the first fill is inside a candle and the high–low order is uncertain, only targets proved by the subsequent close earn credit on that bar. The default wait is five complete candles.
- **Exits.** Known opening prices come first. An existing position that gaps through a stop exits at that open. Targets always pay their specified price. A candle that could touch both the stop and next target counts as ambiguous and pays the stop first. A price can clear several targets. Each leg pays its volume share of the estimated round-trip cost once.
- **Policies.** `fixed` retains the original stop. `breakeven` moves the remaining stop to the actual fill price starting on the next bar after TP1. This is price break-even. Fees and gaps still apply. `compare` replays both independently with one pending or open position at a time per policy. A new signal at the close of an exit bar is eligible.
- **Deadline.** `--horizon` counts from confirmation and includes time waiting for entry. The default is 30 bars. At the earlier of that limit or the New York session end the engine closes any remaining lots at the final candle close. A pending midpoint expires after the shorter of the wait and remaining window. If a required bar is missing or history stops early the record is incomplete. No synthetic close is inserted. Other records can resume once the interrupted replay has ended.
- **Scope.** Sizing uses the profile equity for every plan without compounding. No bid/ask stream, market depth, latency, variable slippage, margin calls, dynamic conversion, broker rejections or cross-symbol exposure are modeled. External data is limited to completed bars at run time. The engine trusts the supplied timestamp and instrument mapping.

### Audit results

- `Backtest_Journal.csv` records each setup once per policy. Read `status`, `reason`, `fill_risk`, `remaining` and the JSON arrays `targets` and `events`. Event timestamps denote the opening of the candle containing the event. Intrabar event times are unknown. An incomplete trade can have a nonzero `booked` amount from partial exits while `net` stays blank.
- `Backtest_Summary.json` includes scanner options, profile, history coverage, status counts and metrics. Only fully closed trades affect performance totals, costs, balance and target statistics. Inspect incomplete counts and ambiguous candles before comparing results. Dashboard values are rounded for display. CSV and JSON preserve underlying decimal amounts as text.
- Win rate divides profitable trades by all closed trades, including flat outcomes. Profit factor divides summed positive net by absolute summed negative net. It is undefined without losses. Expectancy averages net cash or individual net divided by each trade's original planned cash risk (1R). Flat trades break a loss streak.
- Drawdown measures the decline from a running balance peak after each whole trade closes. Maximum cash and maximum percentage drawdown are tracked separately. The curve omits open-position losses and interim partial balances. Each target's denominator counts closed trades that actually had that target. Target net covers only those exit legs.
- The core is in `backtest.py`. The regression cases live in `test_backtest.py`. For background on simulated order timing and reporting conventions, see [TradingView’s strategy documentation](https://www.tradingview.com/pine-script-docs/concepts/strategies/) and [MetaTrader’s testing report](https://www.metatrader5.com/en/terminal/help/algotrading/testing_report). The specific collision, waiting and cost rules above belong to this project.

---

## Risk management and trade planning

**Open `Trade_Plan_Review.html` in a browser.** In the first setup, switch between **Stop first**, **TP1 then stop**, **TP2 then stop** and **All targets**. The candles end at confirmation. Each button answers a hypothetical question about what could happen later. The four examples are fictional. The scanner has no broker connection and places no orders.

Select the next example to see a short plan. The third has one eligible price. The fourth has no eligible target, so its planned size is zero. The clock buttons switch between New York and Kigali. The date selector follows New York. Expand **How the size and risk were calculated** for the assumptions in each case.

### Run the examples

Extract the whole ZIP, open PowerShell in the folder with `scan.py`, and run Python 3.10 or newer. No additional packages are needed.

```powershell
python scan.py --plan report --equal report
python scan.py --model breaker --entry midpoint --plan require --trace
python scan.py --plan report --equal report --out my_plans.csv --chart my_plans.html
python -m unittest
```

Use new output names. The first command reproduces the four rows in `Trade_Plans.csv`. The second uses a future breaker midpoint as an entry hypothesis. The third creates the report and interactive review. The code starts in `trade_plan.py`. The examples use `draw_examples.csv` and `demo_profile.json`.

### Follow the first example

In this bullish case, sell-side liquidity was swept at the 09:31 New York close. The market structure shift, fair value gap and retest were known by 09:35. The planner uses the close of 20,024. The lowest low from the sweep through that close is 20,000. Two ticks of 0.25 put the stop at 19,999.50. There are 98 ticks between entry and stop.

| Calculation | Result |
| --- | ---: |
| Fictional equity × 0.50% | 10,000 × 0.005 = 50.00 USD |
| Loss for one lot including estimated costs | 98 × 1.25 + 2.50 = 125.00 USD |
| Volume rounded down to a 0.01 step | 50 ÷ 125 = 0.40 lots |
| Planned risk, or 1R | 0.40 × 125 = 50.00 USD |

| Exit | Source | Price | Lots | Net gain for this portion |
| --- | --- | ---: | ---: | ---: |
| TP1 | Equal highs | 20,046 | 0.20 | 21.50 USD |
| TP2 | Session high and opposing 15-minute high | 20,060 | 0.12 | 21.30 USD |
| TP3 | Previous weekday high | 20,082 | 0.08 | 23.00 USD |

**Why can a partial profit still end in a loss?** TP1 closes 0.20 lots for 21.50 USD after modeled costs. The remaining 0.20 lots can still lose 25.00 USD at the unchanged stop. The combined result is −3.50 USD. The model charges the round-trip allowance once per lot, proportional to the volume closed.

| Hypothetical path | Net result | Multiple of planned risk |
| --- | ---: | ---: |
| Stop first | −50.00 USD | −1R |
| TP1 then stop | −3.50 USD | −0.07R |
| TP2 then stop | +32.80 USD | +0.656R |
| All three targets | +65.80 USD | +1.316R |

### What the planner checks

1. The 2022 or breaker model must confirm a setup. `--plan` enables `--dol report` automatically. All prices are frozen at the candidate close. The entry, stop and output rules here are software assumptions for study. They do not imply an official ICT risk formula.
2. `--entry close` uses the closing price as a reference. `--entry midpoint` uses the fair value gap midpoint for 2022 or the breaker midpoint for a breaker. It rounds a bullish price down or a bearish price up to the tick grid. A subsequent retracement must improve the entry relative to the close. A previous touch cannot fill a later order. This version never simulates a fill.
3. The stop is a whole number of ticks beyond the lowest low for a bullish setup or the highest high for a bearish setup. The window includes every candle from the original raid through confirmation. It must be continuous.
4. Choose up to three distinct opposing targets, nearest first. Only eligible DOL sources with complete coverage qualify. A partial source is excluded even if `--dol-coverage observed` displays it in the DOL audit. Another fully verified source can independently support the same price.
5. Divide the cash budget by modeled loss per lot. Round down to whole volume steps and cap at the profile maximum. Skip a plan if the minimum volume exceeds its budget. Each setup uses the same standalone equity. There is no compounding or cross-trade risk limit.
6. Allocate integer volume steps by the requested percentages. Give leftover steps to the largest fractional remainders, with earlier targets winning ties. If fewer prices are available or a leg falls below the minimum, merge the last share into the preceding one and recalculate. Every planned leg must be large enough to close separately. With two targets, 50/30/20 becomes 50/50.
7. Recheck combined net reward after allocation. Divide the sum of the gains at the selected targets by the risk of the actual rounded position. The threshold uses unrounded amounts. For one lot of volume, gross target gain equals the distance in ticks times the profit tick value. Subtract the round-trip cost per lot, then multiply by that exit's lots.
8. A skipped setup reports zero planned volume and a reason. Some candidate prices may remain visible in the CSV for diagnosis. Only `plan_status=planned` has an exit schedule. The CSV stores per-exit gains and the JSON field `scenarios` for every exit path. The per-exit R value is that leg's reward divided by its own risk. The combined R value uses the whole position.

### Compare the settings

```powershell
python scan.py --plan require --min-r 2
python scan.py --plan report --equity 250 --risk-pct 0.50
python scan.py --plan report --entry midpoint --buffer-ticks 4
```

In the first run only one of the four original examples qualifies. In the second, the first setup can only support a single 0.01-lot exit. TP1 alone would return 0.86R, below the example minimum of 1R. The planner excludes that setup. The third command changes both entry and stop assumptions. Override flags affect only the current run.

| Option | Behavior |
| --- | --- |
| `--plan report` | Include qualified and excluded setups, subject to any earlier scanner filters. |
| `--plan require` | Keep qualified plans only. |
| `--equal require` | Also require a matching equal-level raid. |
| `--profile` | Read account, cost and contract assumptions from a JSON file. |
| `--risk-pct` | Percentage of equity per independent example, such as 0.50 for one half of one percent. |
| `--min-r` | Minimum combined net reward if all scheduled exits fill, in units of planned risk. |

### Use a separate profile for your own data

The included numbers are fictional. They do not describe HFM, NASDAQ100 or S&P 500 contracts. For an external CSV, make a separate JSON file for the instrument and replace the assumptions with the verified values for that instrument and account. Use the exact symbol label from the profile in the command. No account number, password, API key or login belongs in this file.

| JSON field | Meaning |
| --- | --- |
| `symbol`, `currency` | Exact scan label and three-letter uppercase account currency. |
| `equity`, `risk_percent` | Modeled starting funds and percentage budget. |
| `tick_size` | Smallest price increment in chart units. |
| `tick_value_loss`, `tick_value_profit` | Account-currency loss and profit for a one-tick move in one full lot. Check both values. |
| `volume_min`, `volume_step`, `volume_max` | Lot limits and increment. This model requires both limits to be whole multiples of the step. |
| `round_trip_cost_per_lot` | One nonnegative cash allowance per lot for entry and exit combined. Include estimated spread, commission and slippage only once. |
| `buffer_ticks`, `min_r` | Positive whole stop buffer and nonnegative minimum combined reward. |
| `exit_weights` | One to three positive whole percentages totaling 100, in nearest-target order. |

Use JSON numbers without currency symbols or thousands separators. The following command assumes a matching profile and a single-symbol history with time offsets.

```powershell
python scan.py nasdaq.csv --symbol NASDAQ100 --profile nasdaq.json --minutes 1 --plan report --out study.csv --chart study.html
```

For MT5 timestamps without a zone, see **Replay your own exports** below. Use the server's verified time offset. Exports include the equity and profile settings, so treat the resulting files as private.

**Scope.** The scanner models linear tick values and a fixed cost. It does not check available margin, broker-specific stop distances, suspended markets, changing currency conversions, financing, existing positions or the actual order path. A stop can execute at a worse price. Modeled cash risk is an estimate. These examples provide no evidence of historical profitability.

For further reading, see [MetaQuotes symbol properties](https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants) for the tick and volume fields and [CME Group on position sizing](https://www.cmegroup.com/education/courses/trade-and-risk-management/proper-position-size) for the relationship between stop distance and size.

Omit `--plan` to retain Version 5 behavior. The earlier models and study guides follow below.

## Draw on Liquidity

**Start with `Draw_on_Liquidity_Review.html`.** Open it in a browser. In the first example select **Sweep**, use the arrow beside the slider to advance, then choose **Setup close**. Click each potential target to move the green line. **Level checks** shows the original candle opens, the confirmation time and any later contact. Switch between New York and Kigali for the event times. The selector and the definition of the reference ranges stay in New York time.

In the first example the 09:31 sweep takes the equal lows. The 09:35 setup closes at 20,024. Earlier highs at 20,046 and 20,045.75 were confirmed as a pair at 09:03. Subsequent candles have stayed below the band. The scanner lists the outer high at 20,046, **22 points above the setup close**. Select the second target to see why a session high and a 15-minute swing at 20,060 count as a single price.

The lesson behind this exercise is [ICT 2022 Mentorship Episode 27](https://www.youtube.com/watch?v=gLK4Qm6jte8&t=120s), where relative equal highs are considered an upside objective after a sell-side raid. [Episode 7](https://www.youtube.com/watch?v=G8-z91acgG4) discusses daily bias. This program takes direction from an already confirmed setup. The reference hours, contact rules and nearest-first ranking are implementation choices. Ranking measures distance only. No probability or profit is estimated.

### Run Version 5

Extract the ZIP and open PowerShell in the folder with `scan.py`. Python 3.10 or later is sufficient. The scanner uses local files, has no broker connection and places no orders.

```powershell
python scan.py --dol report --equal report --trace
python scan.py --dol require --equal require --model breaker
python scan.py --dol report --equal report --out my_draws.csv --chart my_draws.html
python -m unittest
```

Use fresh export filenames. With `--dol` and no filename, both models use the same 4,400 fictional one-minute candles in `draw_examples.csv`. The included `Draw_Results.csv` and HTML review use the 2022 model with both report flags. The examples deliberately include uninterrupted overnight bars to test coverage. They are synthetic teaching data.

| Example | Direction | Setup close | Eligible prices, nearest first | Why |
| --- | --- | ---: | --- | --- |
| July 14 | Bullish | 20,024 | 20,046 · 20,060 · 20,082 | The equal highs are closest. Two sources share the second price. |
| July 16 | Bearish | 20,026 | 19,995 · 19,978 | The 09:34 candle already reached the equal-low band. |
| December 15 | Bullish | 20,024 | 20,082 | The 09:34 high exactly touched 20,060. Only the previous-day high remains. |
| December 17 | Bearish | 20,026 | None | The local lows have been reached and the previous session is missing. |

Both the 2022 and breaker models keep three of these four setups with `--dol require`. They can confirm at different times. On July 14 the breaker holds at 09:34 with a close of 20,026, leaving 20 points to the same equal highs. Later candles cannot change either map.

### How the target map works

1. **Freeze the evidence** at the first qualifying FVG or order block retest for the 2022 model, or the first qualifying hold for a breaker. Use the actual candle close as the distance reference. The chart ends here. A potential entry fill is never assumed.
2. **Choose the side.** Look for highs strictly above a bullish setup or lows strictly below a bearish setup. Scan the four sources below.
3. **Check every completed candle after the source became known**, including the setup candle if the level was known earlier. Exact contact eliminates a target. A candle wholly beyond the price is marked as having gapped past it. The code makes no assumption about the path within a candle.
4. **Merge identical prices** using decimal arithmetic. Sort the remaining prices by absolute distance from the setup close. The CSV gives the first two directly. The interactive review and the JSON in `dol_audit` cover every source, including rejected levels.

| Source | How the scanner defines it |
| --- | --- |
| PDH or PDL | High or low of the previous Monday–Friday date, using the complete 09:30–16:00 New York window. The scanner skips weekends. It has no holiday or early-close calendar and never substitutes an older day for a missing window. |
| Session H or L | High or low of a complete same-day reference window. The default is 08:30–09:30 New York. The window can only contribute after it closes. |
| 15m H or L | Opposing 15-minute pivot known at the original raid. The test starts at the close of its right-hand 15-minute candle, so a pre-raid touch also counts. |
| EQH or EQL | Confirmed pairs on the input timeframe in the current continuous New York date. The outer edge supplies the target. Any later touch of the near edge removes the whole band from the untouched list. |

**A touch and a sweep answer different questions.** In the Version 4 level study, an exact touch keeps a level active until price crosses its outer edge. Here that same touch disqualifies it as an untouched target. In the source column, the session's first extreme, the 15-minute candle's open, or both equal-level pivot opens can precede the time at which the scanner knew the result.

### Choose the filters

| Option | Effect |
| --- | --- |
| `--dol report` | Keep every candidate and explain the available targets. A setup can have zero targets. |
| `--dol require` | Keep a candidate only when at least one target qualifies from any source. |
| `--equal require` | Require a confirmed equal-level sweep on the original raid. This checks the opposite side from the proposed draw. |
| `--require-draw` | The existing breaker-only filter requires the original opposing 15-minute level to remain untouched from raid to hold. It can be combined with the new filter. |
| `--range-start`, `--range-end` | Change the DOL reference window. The separate `--start` and `--end` options control the setup window. |
| `--dol-coverage strict` | Default. Missing bars from the end of a completed reference range to the setup remove that source, even for a scheduled pause or weekend. |
| `--dol-coverage observed` | For previous-day levels only, allow gaps after the completed prior range. All available candles still count. The audit marks incomplete coverage as partial. Missing candles could hide a touch. |

The standalone level detector and both models retain the Version 4 behavior when `--dol` is omitted. A DOL chart includes completed candidates only. To study a breaker that failed to hold, use the ordinary breaker chart without the DOL flag.

### Check your own historical export

Use one instrument and one timeframe per file. Choose 1, 3 or 5 minutes for either setup model. Include the prior reference window and as much intervening data as possible. See **Replay your own exports** below for the CSV and MT5-style formats and server time offsets.

```powershell
python scan.py nasdaq.csv --symbol NASDAQ100 --minutes 1 --start 09:30 --dol report --equal report --chart nasdaq_draw.html --out nasdaq_draw.csv
python scan.py sp500.csv --symbol SP500 --minutes 5 --model breaker --dol require --range-start 02:00 --range-end 05:00 --trace
```

The second command tests a different reference range. Use `--tolerance`, `--min-pullback`, `--min-bars` and `--pool-lookback` to control equal pairs on both sides. Keep a record of the settings when comparing instruments. The CSV stores distances in price points. A blank target field means no qualifying price at that rank.

To follow the code, start in `dol.py` with `History.snapshot`, then `History.annotate`. The tests in `test_dol.py` cover timing, price touches, gaps, matching targets and both setup models. To check your interpretation, mark the next untouched level yourself at the setup close, compare it to **Level checks**, and record any disagreement before revealing later prices.

## Equal highs and equal lows

Open `Equal_Levels_Review.html` in a browser to replay **five fictional sessions**. On the first chart, select **First swing**, then **Pair confirmed**, then **Last observation**. Use the arrows below the chart to advance one closed candle at a time. The side panel shows only tests confirmed by that step. Select **Kigali** for the local clock. Chart labels are candle opens and the replay buttons show closes.

The first two sessions show why the closing price matters. Both have lows at **20,005** and **20,005.25** and a later low of **20,000**. In the first, price closes at **20,008**, above the whole band. In the second, price closes on the upper edge at **20,005.25**. Only the first meets this scanner's sweep rule.

| Example | Level | First crossing or last observation in New York | Result |
| --- | --- | --- | --- |
| 1 · July 14 | EQL 20,005–20,005.25 | 09:31 close at 20,008 | Sweep and return |
| 2 · July 15 | EQL 20,005–20,005.25 | 09:31 close at 20,005.25 | In the band |
| 3 · December 14 | EQH 20,049.50–20,050 | 09:31 close at 20,047 | Sweep and return |
| 4 · December 15 | EQH 20,049.50–20,050 | 09:31 close at 20,052 | Closed beyond |
| 5 · December 16 | EQH 20,050 | Third test confirmed at 09:32, still active at 09:35 | No breach |

The review is retrospective. You choose a known pair to study when each swing was visible. The input is `liquidity_examples.csv` and the included output is `Liquidity_Results.csv`. These examples test the logic. They cannot establish a win rate. The program reads local files and has no order execution or broker connection.

### Run the scanner

Extract the ZIP, open PowerShell in the folder with `scan.py`, and use Python 3.10 or later. The code uses the standard library. Use a new filename for each export.

```powershell
python scan.py --model liquidity --trace
python scan.py --model liquidity --tolerance 0
python scan.py --model liquidity --out levels.csv --chart levels.html
python -m unittest
```

The first run finds all five pairs. The second keeps the exact match in example 5. The third writes a CSV and a self-contained HTML review.

### How a level forms

In [ICT 2022 Mentorship Episode 27, around 2:00](https://www.youtube.com/watch?v=gLK4Qm6jte8&t=120s), look for the discussion of relative equal highs and lows. The working idea is to mark possible areas of buy-side liquidity above similar highs and sell-side liquidity below similar lows. OHLC candles cannot show which orders are actually resting there. The numerical thresholds and closing rules below are choices for this prototype.

1. A swing high has a higher wick than both neighbors. A swing low has a lower wick than both neighbors. A tied neighbor fails this strict test. We learn a swing only when its right neighbor closes. Example 1 has swing candles opening at 09:09 and 09:22, so the pair first exists at **09:24 New York** or **15:24 Kigali**.
2. Compare two confirmed swings on the same side. The default maximum absolute price difference is **0.50 points**. The swing centers must be 3 to 60 bars apart, inclusive. The intervening candles must move at least 1 point away from the inner edge. For highs, measure down from the lower high to the lowest intervening low. For lows, measure up from the higher low to the highest intervening high.
3. Reject the pair if an intervening wick already exceeded both highs or fell below both lows. If several first swings qualify, choose the closest price, then the most recent. Freeze the band at confirmation. Later confirmed swings within tolerance of the outer edge may count as additional tests if they meet the separation and pullback minimums. They never move the band.
4. Stop at the **first strict crossing** of the higher high or lower low. An exact touch alone leaves the level active. The report records one outcome per pool, even if price returns later.

| CSV status | What the scanner observed |
| --- | --- |
| `active` | No strict crossing through `observed_until_ny`. Check `end_reason` for the cutoff or missing data. |
| `swept` | The wick crossed the outer edge and the close returned past the opposite edge of the band. |
| `in_band` | Price crossed the outer edge and closed between the two levels or exactly on either edge. |
| `closed_beyond` | Price traded back to or through the edge during the bar and closed beyond it. |
| `gap_beyond` | The entire candle lay beyond the edge. A trade at the boundary cannot be inferred. |

### Combine the level with a setup

```powershell
python scan.py liquidity_examples.csv --model 2022 --equal report
python scan.py liquidity_examples.csv --model 2022 --equal require --trace
python scan.py liquidity_examples.csv --model breaker --equal require --chart filtered.html
```

`report` keeps the existing candidates and adds the matching level and outcome, including `none` when a level is absent. `require` keeps a bullish setup only if a confirmed **EQL** was swept on the original 15-minute low raid. A bearish setup needs an **EQH** sweep on the original high raid. The 15-minute swing price must be inside the frozen band, the pair must be known before the raid, and the first crossing must occur on that same execution candle. A later crossing cannot qualify an earlier setup.

Both models find four candidates in this example file. Each keeps examples 1 and 3 with `--equal require`. The breaker chart can also illustrate invalidations, which are excluded from candidate counts. Omit `--equal` to run the previous logic with its original demo. Running `python scan.py` still selects the 2022 model.

### Try a historical export

```powershell
python scan.py nasdaq.csv --symbol NASDAQ100 --model liquidity --minutes 1 --start 09:30 --tolerance 0.50 --min-pullback 1 --min-bars 3 --pool-lookback 60 --chart nasdaq_levels.html
python scan.py sp500.csv --symbol SP500 --model 2022 --minutes 1 --equal report --out sp500_levels.csv
```

Use one instrument per file. The distances are absolute **price points** in that file. Choose settings that suit the price increments of that instrument. See **Replay your own exports** below for timestamps and MT5 formatting.

The standalone level scan accepts 1, 3, 5 or 15 minute candles. The combined scans accept 1, 3 or 5 minutes and build their 15-minute context internally. The level scan uses the input timeframe for both swings. The default review covers 08:30–11:00 New York. Earlier continuous candles on the same New York date can establish a pair. Levels already crossed before the window are skipped. A new date or missing candle clears the book. An active row describes the final observed close only.

To inspect or change the rules, start in `liquidity.py` with `Rules`, `Book.add_pivot`, `Pool.crossing`, and `match_sweeps`. See `test_liquidity.py` for examples that stop before and after confirmation.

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
