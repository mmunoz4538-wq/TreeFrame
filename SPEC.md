# TreeFrame spec (V1)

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

## 2. Strategy rules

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

## 3. Simulation rules

- Decisions use closed candles only. A swing low is known only after 3 more candles close.
- **Entry is at the open 1 minute after the alert** `[A]`, because you have to read the email first.
  Skipped if price has moved more than 2 points or 3 minutes have passed.
- Entry, stop and time exits each lose 1 tick. A target fills only if price trades 1 tick past it.
- Costs are $1.22 per contract round trip (Topstep's published MES rate) `[A]`.
- Stop and target are measured from the real fill, as a platform bracket order would.
- If one candle hits both stop and target, it counts as a loss.

Break-even win rate: 33.3% before costs, **about 35.6% after**.

## 4. Evaluation rules

- The last 20% of sessions is the **holdout**. Its start date is saved on the first run, and every
  time it is opened gets recorded.
- **Baseline:** random entries with the same side, half-hour of day, bracket and costs, 500 times.
- Verdict is "promising" only with 100+ trades, an average-profit 95% CI above $0, **and** less than
  1.7% odds of random matching it (5% split over 3 tests: long, short, both). Otherwise the report
  says there is no edge.

## 5. Folder structure

```
src/treeframe/
  config.py      every tunable number
  models.py      Bar, Zone, Setup, Alert, Trade
  clock.py       session times, daylight saving
  candles.py     1m to 5m and 15m
  indicators.py  VWAP, trend, zones
  patterns.py    candlestick triggers
  strategy.py    the rules in section 2
  risk.py        the limits in section 1
  simulator.py   section 3
  engine.py      connects them; the live system will call Engine.on_bar too
  metrics.py  baseline.py  holdout.py  report.py    section 4
  data/          swappable sources: CSV, Massive, Databento, fake
  cli.py         sample | fetch | backtest
```

## 6. Data models

| Model | Fields |
|---|---|
| Bar | ts (open time, UTC), open, high, low, close, volume, contract |
| Setup | side, price, reason |
| Alert | id, side, created_at, expires_at, session, entry, stop, target, reason, contract, status (pending, filled, not_filled) |
| Trade | alert_id, side, session, alert_at, entry_ts, entry, exit_ts, exit, outcome (target, stop, timeout), ambiguous, net_usd, reason |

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
