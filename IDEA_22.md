# Idea 22: buy limit at a retested support zone (no VWAP, no RSI). Rules, version 1

**Result: FAIL (December 13, 2026). -$50.84 a trade over 209 trades, worse than random entries.
Idea 22 ends.** Rules written before any idea 22 code. Nothing has passed. Builder's rules from the project's
`IDEA_22_PROPOSAL.md`, written out in full after audit 10 (`claude/audits/10-idea-22-rules-response.md`).

## Marco's decisions (exact)

- December 13, 2026, about 10:08 PM Pacific: "what id we instead weilt one only looking at the bouce in a
  resistance point, no. rsi check or vwap level go"
- About 10:09 PM, question card: level = "Support zone"; data = "Same 2019-2026 data".
- **About 10:21 PM, question card, after audit 10 advised not running it:** asked "the auditor and I
  advise not running it, since it's a slice of idea 21 chosen right after idea 21 failed. Go ahead
  anyway, labeled as weak evidence?", answered **"Go ahead anyway"**. Asked whether "only looking at the
  bounce" means idea 21's entry or buying the bounce itself, answered **"Retest entry (as idea 21)"**.

**Before the count (December 13, 2026, 10:53 PM Pacific):** audit 11 approved the code (tree
`c925b70`). Marco answered "lets do it just to see": his yes to running the count once. He did not
answer the question about idea 21's trades in words; the trade file
`reports/idea21/idea21_trades.csv` exists only in the builder's cloud workspace, was never sent to him,
and the builder has not opened it.

**Count gate, December 13, 2026:** 373 alerts, 197 filled. **Marco's yes to the one scored run,
December 13, 2026, 10:56 PM Pacific.**

## Honest label

- **A rescue attempt: chosen about 5 minutes after idea 21 failed.** Idea 21 lost $50.99 a trade over 339
  trades, worse than random (SPEC 2c). Idea 22 is idea 21 with its VWAP level removed. **The auditor and
  the builder advised not running it.** It is weak evidence whatever it shows.
- **Mostly a subset of idea 21's trades.** Idea 21's zone trades exist in
  `reports/idea21/idea21_trades.csv` (builder's workspace, gitignored). **The builder has not opened it.**
  No one may open it, or filter idea 21's trades by level, before idea 22's scored run or after it to
  design another idea. Without VWAP, the limits free up room, so some zone setups that idea 21 dropped
  will alert here.
- **No rule forbids it.** Idea 21's "next version from Marco's logged trades" applied only if idea 21
  stopped at the count, which it didn't (SPEC corrected after audit 10). Builder and auditor still
  recommend the trade log.
- **Close to V1's levels, which lost money.** Same data as V1, V2, the dip buy and ideas 18, 20, 21.
- **Bar:** 5% ÷ 20 scored ideas = **0.25%**, stricter if another idea is scored first. If it stops at the
  count, the count-only tally becomes 3.

**What a pass earns:** only a forward test (paper alerts or Marco's trade log), never real money. A pass
must not be described as an edge. The holdout opens only with Marco's separate yes, once.

## Rules

Long only, MES. Signals use closed 5m candles from the session that starts at 6:00 PM New York. Orders
and exits use 1m candles. Times are New York unless marked Pacific. **It never places orders.** No
VWAP, no RSI, no delta, no trend filter, no patterns, no volume rule.

### Setup

| # | Rule |
|---:|---|
| 1 | **Window:** an alert can be sent from 6:00 PM to 2:59 AM (3:00 PM to 11:59 PM Pacific). Every trade must close by 3:29 AM, within the 30-minute exit |
| 2 | **Level: a V1 zone only.** A 5m swing low lower than the 3 candles on each side; zone = its lower wick, 1 to 3 points tall; dies when a 5m candle closes below it or after 276 5m candles (about one trading day). **No VWAP level of any kind** |
| 3 | **Zones** can be touched only on 5m candles after their 3 confirming candles. Zones can come from earlier candles, including the day session |
| 4 | **Touch:** a 5m candle whose low is at or below the zone's top and whose close is at or above the zone's bottom. A candle closing below the zone's bottom kills the zone, and its touch doesn't count |
| 5 | **Bounce:** after a touch, the highest high of the next 6 5m candles is **at least 12.5 points** above the touch candle's low. Complete at the first candle that reaches it. That candle can't also be a new touch of the zone. While a bounce is being watched, more touches of the zone are ignored |
| 6 | **Proven zone:** one touch with a completed bounce, the same evening |
| 6a | **Failed bounce resets:** a touch that doesn't reach a 12.5-point bounce within its 6 candles resets the zone to unproven |

### Trade

| # | Rule |
|---:|---|
| 7 | **Alert** at the close of the 5m candle that completes the bounce. It names the zone, the limit price and the stop |
| 8 | **Entry:** a buy limit at the zone's top. **It never moves.** Filled at the limit only if a 1m candle starting at least 1 minute after the alert trades at least 1 tick below it. On the fill candle, a low at or below the stop counts as a stop, and the target can't count. The order exists only once the bounce is complete |
| 9 | **Order cancelled** when the zone dies (a 5m candle closes below its bottom, or its 276 candles end), at 2:59 AM, or by a 1m candle from a new session or contract. The zone becomes unproven |
| 10 | **Stop:** 5 points below the fill, minus 1 tick of slippage, or the 1m open minus 1 tick if price opened below the stop |
| 11 | **Target:** 12.5 points above the fill. Fills only if price trades 1 tick past it |
| 12 | **Time exit:** at the open of the first 1m candle starting 30 or more minutes after the fill, minus 1 tick |
| 13 | **Size:** 10 contracts |
| 14 | **Costs:** $1.22 per contract round trip. A 1m candle touching both stop and target is a loss |
| 15 | **Limits:** one resting order or open trade at a time; at most 3 alerts per evening (unfilled ones count); 10-minute cooldown after a trade closes; no trade on contract-roll evenings (a session whose contract differs from the previous session's, or changes during it; the first session in the data too) |
| 15a | **Several proven zones:** a zone proven while another order is resting or a trade is open is dropped: no alert, it doesn't count toward the 3, and its proof resets. A zone proven during the cooldown stays proven and alerts at the first 5m close at or after the cooldown's end, if it's still alive, the window is open and the evening has an alert left. Pending zones are tried in the order they were proven; the first alerts and the rest are dropped |
| 15b | **After a trade:** the zone is unproven. It needs a new touch, on a 5m candle starting at or after the trade's close, and a new bounce |
| 15c | **Same candle:** zones proven on the same 5m candle are handled in the order of their proving touch, then oldest zone first. Each later one is dropped under 15a |
| 15d | **Other times a proven zone can't alert:** a roll evening, the evening's 3 alerts used, or after 2:59 AM. Its proof resets |
| 15e | A touch on the zone of a resting order starts no bounce; after a fill, the zone takes no touches until its trade closes |

Money per trade: stopped at 5 points **-$274.70**, target **+$612.80**, break-even about 31%. A gap past
the stop can lose more (idea 21 had 3 such trades, the worst -$499.70).

### Random comparison

- For each **filled** real trade, one random trade per run: a buy limit at the low of a random 5m candle
  that closes in the same half-hour as the real trade's fill, on any eligible evening (not a roll evening,
  before the holdout), between 6:00 PM and 2:59 AM.
- Same 1-minute delay, fill rule, cancels (a 5m candle closing below the limit, 2:59 AM), stop, target,
  time exit, size and costs. If it doesn't fill, draw again, up to 50 times.
- **5,000 runs, random seed 22.** Odds = (1 + runs whose average is at least the real average) ÷
  (runs + 1). Reported for diagnosis only: median wait to fill and fill hours, real and random.

### Count gate

- **Same code** (the `src/treeframe` git tree, nothing under `src/` changed or added) and **same data**
  (file hash and row count) for the count and the scored run. The count refuses to start with
  uncommitted changes under `src/`.
- The count stops at the fill and never computes exits. It reports only alerts and fills, runs once, and
  is locked (`results/idea22_count.json` and a lock beside the data file) and committed.
- In the count, each fill holds its slot until the open of the first 1m candle starting 30+ minutes
  after the fill, then the cooldown; rule 15b uses that time as the trade's close.
- **Under 100 fills ends idea 22.** Between the count and the scored run, nothing under `src/` changes,
  no other idea is scored, and no one looks at idea 21's trades.

## The test

- **Data:** `mes_2019.csv.gz` (Databento), sessions before July 20, 2026 only; rows from July 20 on are
  never loaded. The holdout stays closed.
- **PASS** needs all of: 100+ filled trades; a 95% range for the average profit (bootstrap by evening)
  above $0; random-match odds below 0.25%; average still above $0 without the best trade. A by-year
  table is reported.
- **Fewer than 100 fills** (at the count or the scored run): "not enough trades". No rule is loosened.
- **Anything else with 100+ fills is a FAIL.** That ends idea 22.
- Files and names: `idea22_count.json`, `idea22_result.json`, locks `<data file>.idea22_count.json` and
  `<data file>.idea22_run.json`, command `treeframe entry-a --idea 22`.
