# ICT 2022 • Milestone 10

This Windows build connects the M1 scanner to a demo-only MT5 Expert Advisor (EA). One EA handles **US100.F** and **US500.F**. It requires a USD hedging demo on **HFMarketsGlobal-Demo**. No password, real account, third-party DLL, Python MT5 package, trading API key or external notification service is needed.

## Start in preview

1. Extract the ZIP into a new directory. Keep the complete folder together including the zones directory. Use Windows Python 3.10 or later. The commands below run in PowerShell from the extracted folder containing demo10.py.
2. For a practice run with no broker connection, run the command below. It uses fictional candles, publishes a preview in a temporary folder, and checks a repeated candle. The test folder is discarded on exit.

~~~powershell
python -B demo10.py replay
~~~

3. Keep the two existing v9 ICT9Feed scripts running, one on **US100.F M1** and one on **US500.F M1**. After a terminal restart, confirm both are still active. If you need to restore them, copy ICT9Feed.ex5 into the data folder under MQL5\Scripts, refresh Scripts in Navigator, and run the script once per chart. Keep the defaults. Both indices must be in Market Watch.
4. From MT5, choose **File → Open Data Folder → MQL5 → Experts**. Copy **ICT10Demo.ex5** into Experts. Right-click Expert Advisors in Navigator and choose Refresh. Attach **one copy to US100.F M1 only**. Keep EnableDemoOrders false, ExpectedDemoLogin at zero, and Algo Trading off. Do not replace either chart's feed script. A source rebuild needs ICT10Demo.mq5 and ICT10Rules.mqh side by side in MetaEditor. The included EX5 is already compiled.
5. Wait a few seconds and run the check. Look for the two latest closes, ICT10Demo PREVIEW and two contract descriptions from your terminal. The probe estimates a 100-tick move using the minimum volume. This verifies price calculation without any request to trade.

~~~powershell
python -B demo10.py check
~~~

6. Run the preview monitor. Leave its terminal open. Press Ctrl+C to stop. A second copy of the scanner can consume the same signals, so use only one instance. When switching modes, stop the old process first.

~~~powershell
python -B demo10.py run
~~~

The first valid snapshot loads history. A new confirmation requires a later consecutive close on the same running scanner. In preview, Python can only send PREVIEW messages. The EA calculates a plan and logs its decision in **Toolbox → Experts**. Preview never sends an order. An empty Trade tab is expected. The phone only shows broker positions and history for the same logged-in demo account.

## Rules used for the demo

| Control | Starting value or behavior |
|---|---|
| Strategy | Core ICT 2022 sweep, displacement, structure shift, FVG and later retest. Both directions. |
| Window | Weekdays on M1, bars opening at or after 09:30 and closing by 11:00 New York. First possible close 09:31. The window is 16:30–18:00 Kigali in New York winter and 15:30–17:00 in summer. |
| Entry | Market on a new confirmation only. Reject signals over 15 seconds old, delayed catch-up or backfill. The EA independently checks the latest closed broker bar, the live quote and the trading window. |
| Stop | Two broker ticks beyond the adverse extreme from the sweep through confirmation. Every submitted leg includes a stop and a target. Stops remain fixed. |
| Targets | Two or three distinct untouched liquidity levels verified by the scanner. Fewer than two eligible targets means skip. Aim for 50/30/20 with three legs or 50/50 with two, rounded in whole broker steps. If three legs are too small, try two. Never increase risk to force a minimum size. |
| Position sizing | 0.25% per setup across all legs. Maximum input 0.50%. Use the lowest of balance, equity and reconstructed opening balance. Cap the total at 1.00 lot by default, never above 5 lots, and respect the symbol maximum. |
| Modeled costs | Reserve two ticks of adverse entry movement and two ticks beyond the stop. CostPerLot defaults to **USD 2.50 round trip per lot as a placeholder**. Verify your account's costs and edit this input before arming. |
| Entry filters | Spread up to 25% of entry-to-stop distance, drift up to 20%, combined projected net reward at least 1× modeled risk, valid volume and price increments, sufficient free margin. Each leg must cover its own cost estimate. |
| Daily limits | A maximum of two reserved setups shared by both indices. Block new entries once the 1% daily loss allowance is spent. Reduce the next budget to the remaining allowance. Configurable maxima are four attempts and 2%. |
| Exposure | Block new baskets if the account has any open position or pending order, including manual trades. For simultaneous eligible closes, the EA checks US100.F first. It never manages unrelated positions. |

The EA uses broker history since **midnight in HFM server time**. It counts negative realized P/L, fees, commissions and swaps across the account without offsetting them against wins. Balance and credit transactions are excluded from trading losses. An account balance change can affect the percentage base. Use a dedicated demo account. The daily limit blocks new entries. It cannot guarantee a maximum loss or liquidate existing positions. Slippage, gaps, conversion, fees and partial fills can all change actual results. The two signal and price checks depend on an accurate Windows clock. Keep automatic time synchronization on.

## Enable a demo session only after preview

This is an optional, separate step. Before arming, review all inputs and the broker's instrument specifications. Use a dedicated demo terminal with no other trading programs. Any switch that enables platform-wide automated trading can also affect other loaded EAs.

1. Stop preview with Ctrl+C. Inspect the demo account, contract checks, time, lot limits, cost input, stop rules and both targets. Confirm that there are no open positions or pending orders.
2. In the EA's local inputs set ExpectedDemoLogin to the **numeric MT5 demo login** and EnableDemoOrders to true. Never send your login or password in chat. The EA checks the bound demo account, broker server, currency and hedging mode independently of Python. No real-account mode exists.
3. Allow algorithmic trading for this EA and the dedicated demo terminal only when you intend to permit automatic demo orders. No DLL imports, external Python trading permission or WebRequest are required.
4. Run the check. It must show DEMO, both feeds and both contract probes. For one New York calendar day, replace YYYY-MM-DD below with that day's New York date. A future or past date will be refused.

~~~powershell
python -B demo10.py check
python -B demo10.py run --arm-demo YYYY-MM-DD
~~~

A new setup that passes all checks can open two or three separate demo positions. Running the command does not force a test order. Confirm fills in MT5 Trade and History. A published message, successful preflight or order submission alone does not confirm a fill. The scanner stops if the heartbeat expires, EA session changes, or the authorized date rolls over. Restart deliberately for a new day. Never leave a first broker trial unattended.

## Stop and reconcile

Disable Algo Trading in the demo terminal first, then press Ctrl+C in Python and set EnableDemoOrders to false or remove the EA. A previously published message can remain eligible for up to 15 seconds after Python stops. Previously submitted positions keep their broker-side exits. Stopping the app does not close them or cancel in-flight requests.

The EA reserves the setup on disk before the first submission. A reservation counts even if an attempt fails. There is no automatic retry or automatic closing trade after an error. If one leg fails, an earlier leg may still be open. For a partial fill, missing SL/TP, timeout, inconsistent position, or interrupted submission, inspect the **Trade**, **History**, and **Experts** tabs immediately. Check each position and its SL/TP manually. An alert and the file REVIEW_REQUIRED.txt stop further attempts. Do not assume a failed request means zero exposure.

Only after reconciling the incident and confirming there is no remaining exposure should you stop the EA, archive the review marker outside the channel, and restart in preview. Preserve day-*.lock records. They enforce the limits across restarts on this Windows user profile. They cannot coordinate independent computers, remote copies, manual trades or deleted files. Use a single trusted terminal and Windows account. The local file channel and session token prevent accidental replays but do not authenticate untrusted local programs. Keep the shared directory private.

## Find the records

- hfm_v10/Live_Feed_Review.html shows the latest saved market snapshot and signal journal. The review updates while Python runs. It does not report fills.
- hfm_v10/feed.sqlite3 contains the candle archive, signals, and demo_log decisions. PUBLISHED means the file was written only. SKIP describes a rejected signal.
- MT5 Toolbox → Experts and the local journal under %APPDATA%\MetaQuotes\Terminal\Common\Files\ICT10\journal.txt record the EA's separate decisions. Broker history is authoritative.
- The EX5 runs in the Windows desktop terminal. Ubuntu deployment and mobile trade notifications are outside this release.

## Troubleshooting and tests

- If feeds are missing, check both M1 scripts, current market quotes, the HFM server label and the Windows clock. Around a minute boundary, wait for the first tick. A missing EA heartbeat can mean the EA is absent, off the intended chart, in a blocked mode, or waiting for permissions. Inspect Experts. Do not enable trading to troubleshoot preview.
- If the feed source or server UTC offset changes, stop the scanner, archive the full hfm_v10 folder and start with fresh state. Keep the MT5 daily ledger intact.
- When testing offline, use Python's test suite. The optional broker simulation needs a C++17 compiler. On Windows the helper detects a standard Visual Studio Community installation with the C++ workload and Windows 10/11 SDK. These tools are unnecessary for running the precompiled EA.

~~~powershell
python -B -m unittest discover -q
python -B offline\verify_ea.py
~~~

The broker simulator feeds a synthetic Python signal into the EA source compiled against an in-memory mock of MT5 functions. It checks decision paths and sizing. MetaEditor compiles the native EX5 separately. Only an actual demo run can verify the terminal's file handling, broker fills, permissions and server behavior.

## Platform references

[MT5 account types](https://www.mql5.com/en/docs/constants/environment_state/accountinformation) · [OrderCalcProfit](https://www.mql5.com/en/docs/trading/ordercalcprofit) · [OrderCheck](https://www.mql5.com/en/docs/trading/ordercheck) · [OrderSend](https://www.mql5.com/en/docs/trading/ordersend) · [Trade return codes](https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes) · [HFM server clock](https://www.hfm.com/int/en/trading-instruments/trading-hours)
