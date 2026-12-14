# TreeFrame spec

Finds long and short setups in MES, alerts by email, and records how each one turns out.
**It never places orders.** `[A]` marks an assumption to confirm or change. Every number lives in
`src/treeframe/config.py`.

## 1. Trade rules

| Rule | Value |
|---|---|
| Size, stop, target | 10 MES, $300 (6 points), $600 (12 points) |
| Alerts | At most 3 per session, one trade at a time. Unfilled alerts count too `[A]` |
| Session | 18:00 to 17:00 New York time (CME's trading day) |
| Alert window | 18:30 to 23:30 New York, which is 3:30 to 8:30 pm Pacific `[A]` |
| Cooldown | 10 minutes after a trade closes `[A]` |
| Max hold | 4 hours, never across the daily break or a contract roll `[A]` |

## 2. Strategy V1: trend pullback

All three steps must be true when a 1-minute candle closes. This is the long version.
**Short is the same code run on an upside-down chart**, so the two can't drift apart.

**Step 1. Trend (15m)** `[A]`: the last closed candle is above its 20 EMA, and that EMA is higher
than it was 3 candles ago.

**Step 2. Trigger (1m)** `[A]`, any one of:
- *Engulfing:* a down candle, then an up candle that opens no more than 1 tick above its close,
  closes above its open, and has a body of at least 1 point.
- *Hammer:* range at least 1.5 points, lower wick at least twice the body, close in the top third.
- *Inside-bar break:* a candle fits inside the previous one, then the next closes above both.

**Step 3. Level** `[A]`: the pattern's low comes within 0.5 points of a level (or wicks through it)
and price closes back above it. Levels are:
- *Liquidity zone (5m):* a swing low, lower than the 3 candles on each side. The zone is its lower
  wick, 1 to 3 points tall. It dies when a 5m candle closes below it, or after one trading day.
- *Session VWAP*, restarted at 18:00 New York.

## 2b. Strategy V2: weak pullback (longs only)

From Marco's VWAP essay. Every number is `[A]` and was fixed **before** V2's first real-data run.
Uses 1-minute candles, with the same exits, alert window and limits as V1.

1. **Direction:** every close since the high is above session VWAP.
2. **High:** price makes a top, higher than the 2 candles on each side, after rising at least
   4 points within 30 candles.
3. **Weak dip:** within 20 candles, price falls at least 1 point but gives back less than 40% of
   that rise, without making a new high.
4. **Trigger:** a 1m candle closes above the previous candle's high. One alert per top.

**The RSI+MACD version also needs:** RSI(14) and MACD(12, 26) to top within 5 candles of each other
(RSI within 5 of the price top), then RSI to fall at least 15 points.

Both versions run so we can see whether RSI and MACD add anything.

## 2c. Results log (holdout unopened)

**Status: nothing has passed.** V1, V2, the dip buy, Entry A (ideas 18, 20, 21, 22) are all retired.

**Entry A (idea 18): NOT ENOUGH TRADES (December 10, 2026, one run).** Rules in
[ENTRY_A.md](ENTRY_A.md), audits 02 to 04, approved by Marco. Databento MES, May 6, 2019 to July 17,
2026 (holdout not opened). Result in `results/entry_a_result.json`.

**Code that ran:** local commit `3b95821`, which also held unpushed Phase 2 email code that Entry A
doesn't use. GitHub has the same Entry A code without Phase 2: `src/treeframe/entry_a.py` is
identical (git blob `0322565`), and so are its tests and `ENTRY_A.md`. Data file SHA-256
`eb0f2f4d...7b7`, 2,537,219 rows. Holdout lock date July 20, 2026, never opened.

| Alerts | Filled trades | Verdict |
|---:|---:|---|
| 0 | 0 | Not enough trades. No rule is loosened |

Checked after the run, to rule out a bug (diagnostic only, it doesn't change the result). Across 1,863
sessions, 161 evenings had a level bounce once, 22 twice, and 9 had a third touch (13 touches). None
of those touches also had a pattern with RSI under 20 and shrinking volume. Each rule fires on its own:
over the evening 5m candles there were 1,543 hammers, 3,521 haramis, 974 morning stars, 163 three
white soldiers, 421 closes with RSI under 20, and 767 FVGs with a 12.5-point push. The rules are
too strict together, as audit 03 warned. **No profit or loss was computed for any partial setup.**
Audit 05 agreed: with only 22 evenings holding two bounces and at most 3 alerts each, no bug or
reading of a rule could have reached 100 trades. A looser version is a new idea (20 or later, since 19
is the flip), and its rules must say these counts were already seen.

**Idea 20 (Entry A, one bounce, no RSI):** rules in [IDEA_20.md](IDEA_20.md), labeled as chosen after
seeing idea 18's counts. **Count gate: NOT ENOUGH TRADES (December 10, 2026, one run).** Same data
as idea 18, holdout not opened. **3 alerts, 1 filled, 2 not filled**, against 100 needed. No exit,
profit or loss was computed. Audits 06, 07 and the 07 recheck approved it; it ran from the audited
code tree `da6d258`. Result in `results/idea20_count.json`. Idea 20 ends here; no rule is loosened,
and the number 20 isn't reused. No diagnostics were run after it, so nothing new was seen.

**Idea 21 (buy limit at a retested support line, a V1 zone or session VWAP):** rules in
[IDEA_21.md](IDEA_21.md), written after Marco's corrections of December 11 and labeled as Entry A's
third version, close to V1's levels. Audit 09 (response 2) rejected the random comparison as too easy
to pass by luck; before any result, Marco approved one random trade per fill, matched on the fill's
half-hour (about 7:35 PM Pacific). SPEC section 1's alert window and hold don't apply to idea 21 (its
rule C11). Audits 08, 09 and the 09 recheck approved the rules and code (tree `def4fe2`).
**Count gate: ENOUGH FILLS (December 12, 2026, one run).** Same data as ideas 18 and 20, holdout not
opened: **567 alerts, 326 filled, 241 not filled.** No exit, profit or loss was computed. Result in
`results/idea21_count.json`.

**Scored run: FAIL (December 13, 2026, one run, Marco's yes at 10:00 PM Pacific).** Same code tree
`def4fe2` and data as the count. Result in `results/idea21_result.json`.

| | Idea 21 |
|---|---:|
| Alerts / filled trades | 581 / 339 |
| Win rate | 35.4% |
| Average per trade, after fees and slippage | **-$50.99** |
| 95% range | -$84.10 to -$18.53 |
| Total | -$17,285.80 |
| Average without the best trade | -$52.95 |
| Random entries, same half-hours | -$36.06 a trade; odds random does as well 0.94 (needed under 0.0026) |
| Outcomes | 193 stops, 35 targets, 111 time exits |
| Worst trade | -$499.70 (3 trades lost more than $300 on gaps past the stop) |

By year, only 2020 (+$9.60, 82 trades) and 2021 (+$37.26, 23) were positive. 2025 and 2026 were the
worst (-$57.64 and -$113.40). **It lost more than random entries at the same times.** Diagnostic: real
orders waited a median 47 minutes to fill, random ones 6.

The scored run made more alerts and fills (581, 339) than the count (567, 326), as rule B16 allowed:
the count held each fill for the longest trade, so it blocked some alerts that the scored run made.

**Idea 21 ends here.** No rule is loosened. Its rules said a fourth version must come from Marco's
logged trades only *if idea 21 stopped at the count*, which it didn't, so that rule doesn't formally
apply (corrected after audit 10; this line first misquoted it). Builder and auditors still recommend
Marco's trade log next.

**Idea 22 (idea 21 with zones only, no VWAP):** rules in [IDEA_22.md](IDEA_22.md). Chosen about 5
minutes after idea 21 failed; audit 10 and the builder advised not running it, and Marco chose to go
ahead (December 13, 2026, about 10:21 PM Pacific). Weak evidence whatever it shows. Idea 21's trades
haven't been looked at by level and won't be. Audit 11 approved the code (tree `c925b70`).
**Count gate: ENOUGH FILLS (December 13, 2026, one run, Marco: "lets do it just to see").** Same data,
holdout not opened: **373 alerts, 197 filled, 176 not filled.** No exit, profit or loss was computed.
Result in `results/idea22_count.json`.

**Scored run: FAIL (December 13, 2026, one run, Marco's yes at 10:56 PM Pacific).** Same code tree
`c925b70` and data as the count. Result in `results/idea22_result.json`.

| | Idea 22 |
|---|---:|
| Alerts / filled trades | 385 / 209 |
| Win rate | 34.0% |
| Average per trade, after fees and slippage | **-$50.84** |
| 95% range | -$93.48 to -$7.75 |
| Total | -$10,624.80 |
| Average without the best trade | -$54.03 |
| Random entries, same half-hours | -$35.59 a trade; odds random does as well 0.88 (needed under 0.0025) |
| Outcomes | 124 stops, 26 targets, 59 time exits |
| Worst trade | -$499.70 (3 trades lost more than $300) |

By year, only 2020 (+$47.49, 49 trades) and 2021 (+$27.22, 13) were positive; 2025 and 2026 were the
worst (-$76.42 and -$125.45). **Like idea 21, it lost more than random entries at the same times.**
Real orders waited a median 44 minutes to fill, random ones 6. **Idea 22 ends here.** No rule is
loosened. Idea 21's trades were never split by level.

Dip buy (both data sets were also used by the research it came from):

| Dip buy | Period | Trades | Win rate | Avg per trade | Verdict |
|---|---|---:|---:|---:|---|
| 20/40 stop, 3 contracts | 2019 to 2024 | 105 | 36.2% | $1.55 | No edge shown |
| 20/40 stop, 3 contracts | 2024 to 2026 | 27 | 14.8% | -$173.52 | Not enough trades |
| No stop, 1 contract | 2019 to 2024 | 105 | 56.2% | $52.76 | No edge shown |
| No stop, 1 contract | 2024 to 2026 | 27 | 51.9% | $113.97 | Not enough trades |

By year, the no-stop version was flat in 2023-24 ($0.31 a trade). A second review agreed that V1
and V2 should be retired.

First look, December 2024 to July 2026:

| Strategy | Trades | Win rate | Avg per trade | Verdict |
|---|---:|---:|---:|---|
| V1 long | 429 | 40.3% | -$9.78 | No edge shown |
| V1 short | 359 | 35.4% | -$37.58 | No edge shown |
| V1 both | 730 | 38.4% | -$21.69 | No edge shown |
| V2 long | 587 | 36.1% | -$49.10 | No edge shown |
| V2 long with RSI+MACD | 224 | 38.8% | -$41.27 | No edge shown |
| V1 long, 15/40 point exits | 344 | 50.3% | -$20.52 | No edge shown |
| V1 short, 15/40 point exits | 284 | 43.0% | -$36.50 | No edge shown |
| V1 both, 15/40 point exits | 555 | 46.3% | -$32.99 | No edge shown |
| V1 long, 30/60 point exits | 341 | 53.7% | -$24.92 | No edge shown |
| V1 short, 30/60 point exits | 268 | 44.8% | -$38.88 | No edge shown |
| V1 long, early exit | 519 | 54.5% | -$29.97 | No edge shown |
| V1 short, early exit | 399 | 49.4% | -$42.71 | No edge shown |
| V1 both, early exit | 846 | 52.5% | -$34.07 | No edge shown |

Unseen years, May 2019 to December 2024 (Databento). **V1 is retired.**

| Strategy | Trades | Win rate | Avg per trade | Random entries | Verdict |
|---|---:|---:|---:|---:|---|
| V1 long | 1,425 | 42.7% | -$26.89 | -$35.74 | No edge shown |
| V1 short | 1,188 | 34.8% | -$58.60 | -$50.55 | No edge shown |
| V1 both | 2,406 | 39.2% | -$41.82 | -$43.06 | No edge shown |

## 2d. Early exit

Marco often leaves by hand when the move looks finished, so this tests that. Every number is `[A]`
and was fixed **before** its first real-data run. The stop and target stay at $300 and $600.

While a trade is at least **3 points ($150) in profit**, leave at the **next 1m candle's open** (with
1 tick of slippage) if a closed candle shows **either**:
- *Candle:* a V1 pattern against the trade (engulfing, hammer/shooting star, inside-bar break)
- *Momentum:* MACD(12, 26, 9) crosses its signal line against the trade

The main result is the **same-entry comparison**: identical entries, with and without early exit.
It assumes Marco is at the chart during a trade. An emailed exit would be slower.

## 2e. Evening dip buy (longs only, dropped)

From the research report in the project. Fixed **before** its first run here.

1. **Dip:** at the 4:00 PM New York close, Monday to Thursday, the 2-day Wilder RSI of daily closes
   is under 10. MES's price at 4:00 PM stands in for the S&P's. Needs 20 days of history.
2. **Skip** if the next day is a stock market holiday or half day.
3. **Buy** at 6:01 PM New York (3:01 PM Pacific), just after the reopen.
4. **Exit** at a 20-point stop, a 40-point target, or 3:55 PM the next day.
5. **Size:** 3 contracts ($300 risk, $600 target).

A no-stop version with 1 contract runs beside it **for reference only**, to show whether the idea
works before the stop changes it. Random comparisons use other eligible nights.

**Caveats:** the report already studied most of these years on SPY, so they are not truly unseen.
Only a forward test can confirm it. The report scaled its stop with price; this one is a fixed 20
points. Price gaps at contract rolls are removed, so a roll can't look like a dip.

## 2f. Foreign index dip test (void)

MES gives about 18 dip trades a year, too few to judge. If buying dips really works, it should
show up in other countries too. Command: `treeframe foreign`.

| Item | Rule |
|---|---|
| Markets | Nikkei 225, DAX, FTSE 100, 2010 to 2025 |
| Signal | 2-day Wilder RSI under 10 at the close, Monday to Thursday, after 20 days of history |
| Trade | Buy that close, sell the next close. Skipped if the next day is not a trading day |
| Compare with | All other Monday to Thursday closes, held the same way |
| Counting | Same-date markets are averaged into one, for dips and for ordinary days |
| Pass | Average beats ordinary days in **both** 2010-17 and 2018-25, **and** the gap's Welch t is 2 or more overall |
| Luck check | Still ahead of ordinary days after removing the best 1% of dip trades |

**If it fails, the dip buy is dropped, and no setting is changed to save it.** If it passes, the dip
buy earns a simulated MES trial with a 59-point stop. It does not prove an edge.

Buying the next open and selling that close is reported for reference only. It misses the overnight
move, and some free data copies the prior close into the open.

### Result: VOID, treated as FAIL (audit, December 10, 2026)

**The dip buy is dropped.** The test first scored a pass (gap +0.170%, t 3.05), but the audit found
that its counting rule looked ahead. Tokyo closes 9 to 10 hours before Europe, so averaging same-date
markets weighted each Nikkei trade by European closes that had not happened yet. Losing Nikkei trades
were shrunk after the fact.

The builder reproduced this: on made-up prices with no dip effect, the test wrongly passed 2% of the
time when Tokyo ignored the previous day's world news, 20% when it followed it moderately (0.35), and
39% when strongly (0.5). Without the Nikkei, it stayed at 1%.

The by-market rows never mix markets, so they still stand:

| Close to close, 2010-25, before costs | Dip trades | Dip avg | Ordinary avg | Gap | t |
|---|---:|---:|---:|---:|---:|
| Nikkei 225 | 324 | +0.223% | +0.028% | +0.195% | 1.88 |
| DAX | 314 | +0.127% | +0.037% | +0.091% | 0.95 |
| FTSE 100 | 345 | -0.002% | +0.024% | -0.026% | -0.38 |
| **Equal average** | | | | **+0.087%** | **at most 1.7** |

That misses the required t of 2, even before allowing for markets that move together. **The test is not
fixed and rerun**, because these numbers are already known. This does not prove that buying dips never
works, only that it has no valid pass here.

The builder's earlier caution, that shared selloffs returned -0.04%, came from the same flaw and is
withdrawn.

## 3. Simulation rules

- Decisions use closed candles only. A swing low is known only after 3 more candles close.
- **Entry is at the open 1 minute after the alert** `[A]`, because you have to read the email first.
  Skipped if price has moved more than 2 points or 3 minutes have passed.
- Entry, stop and time exits each lose 1 tick. A target fills only if price trades 1 tick past it.
- Costs are $1.22 per contract round trip (Topstep's published MES rate) `[A]`.
- Stop and target are measured from the real fill, as a platform bracket order would.
- If one candle hits both stop and target, it counts as a loss.

Break-even win rate: 33.3% before costs, **about 35.6% after**, if every trade hits its stop or
target. Timeouts make the true figure higher.

## 4. Evaluation rules

- The last 20% of sessions is the **holdout**. Its start date is saved on the first run, and every
  time it is opened gets recorded.
- **Baseline:** random entries with the same side, half-hour of day, bracket and costs, 500 times
  (5,000 for Entry A).
- Verdict is "promising" only with 100+ trades, an average-profit 95% CI above $0, **and** less than
  0.25% odds of random matching it (5% split over the 20 ideas tested so far). Each new idea raises the
  bar: the next one needs 0.24% (5% ÷ 21). Otherwise the report says there is no edge.
- **Count of ideas:** V1 x3, V2 x2, V1 15/40 x3, V1 30/60 x3, V1 early exit x3, dip buy x2, foreign
  dip x1, Entry A x1, idea 21 x1, idea 22 x1 = **20**. A separate review also estimated 150 V1 entry filters and 27 exits. The 59-point
  dip stop is one of those 27, so it was picked from the same data. The research report behind the
  dip buy tried **100+** more combinations. Counting those, the 0.28% bar is too easy for any idea
  taken from that report.
- Entry A's data, 2019 to July 2026, is not fully unseen: V1, V2 and the dip buy used those years.
- **Count-only runs** (no profit or loss seen, so they don't raise the bar): **3** (idea 20, not
  enough trades; ideas 21 and 22, enough fills). Listed so a search through variants stays visible.
- **Risk limit:** at most $300 a trade, costs included. V1's 10 contracts break this (about $325 when
  stopped). One contract with a 59-point stop loses $297.47.

## 5. Folder structure

```
src/treeframe/
  config.py      every tunable number
  models.py      Bar, Zone, Setup, Alert, Trade
  clock.py       session times, daylight saving
  candles.py     1m to 5m and 15m
  indicators.py  VWAP, trend, zones
  patterns.py    candlestick triggers
  strategy.py    V1 rules (section 2)
  strategy_v2.py V2 rules (section 2b)
  strategy_dip.py dip buy rules (section 2e)
  entry_a.py     Entry A, ideas 18 (ENTRY_A.md) and 20 (IDEA_20.md)
  idea21.py      ideas 21 (IDEA_21.md) and 22 (IDEA_22.md)
  market_calendar.py  holidays and half days
  foreign.py     foreign index test (section 2f)
  risk.py        the limits in section 1
  simulator.py   section 3
  exits.py       early exit (section 2d)
  engine.py      connects them; the live system will call Engine.on_bar too
  metrics.py  baseline.py  holdout.py  report.py    section 4
  data/          swappable sources: CSV, Massive, Databento, fake
  cli.py         sample | fetch | backtest | entry-a | foreign
```

## 6. Data models

| Model | Fields |
|---|---|
| Bar | ts (open time, UTC), open, high, low, close, volume, contract |
| Setup | side, price, reason |
| Alert | id, side, created_at, expires_at, session, entry, stop, target, reason, contract, status (pending, filled, not_filled) |
| Trade | alert_id, side, session, alert_at, entry_ts, entry, exit_ts, exit, outcome (target, stop, early, timeout), ambiguous, net_usd, reason |

Alert and Trade become database tables in Phase 2 and 3. `alert_id` links prediction to result.

## 7. Architecture choices I'd change

| Planned | Suggestion |
|---|---|
| Postgres now | SQLite in Phase 2. Switch when the dashboard is hosted |
| FastAPI + Next.js | Keep, but not before Phase 4 |
| Docker | Phase 2, when something runs all day |
| ML filter | Likely too little data: at most ~750 alerts a year. Start with logistic regression |

## 8. Known limits

- More trades or a higher win rate are goals to measure, never settings to force. A smaller
  target wins more often but pays less each time, so it doesn't create an edge.
- 1-minute candles hide the order of moves inside a minute, so ties count as losses.
- No news filter yet. Fills around news will be worse than simulated.
- Massive data switches contract at 18:00 New York, the session after the new one trades more.
  Databento's continuous contract may switch mid-evening on roll days (about 4 a year). The engine
  then closes any trade and starts fresh, so ignore those evenings.
