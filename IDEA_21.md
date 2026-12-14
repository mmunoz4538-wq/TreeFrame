# Idea 21: Entry A, buy limit at a retested support line. Rules, version 1

**Result: FAIL (December 13, 2026). -$50.99 a trade over 339 trades, worse than random entries.
Idea 21 ends.** Rules written before any idea 21 code. Nothing has passed. Copied from the project's
`IDEA_21_PROPOSAL.md` (researcher, final version about 6:55 PM Pacific, December 11, 2026), after
audit 08, its recheck and Marco's cards 1 to 4. Rules marked "Builder" were added before coding and
need the code auditor's check.

## Honest label (accepted by Marco, card 3)

- **Entry A's third version**, written after idea 18 (0 alerts) and idea 20 (3 alerts, 1 fill) failed
  at the count. Marco's corrections came after seeing both. One cites the result directly ("if it was
  3 then it would not accupy th e99.7% of results so prob tyat why not trades").
- **Every rule that cut trades was removed or loosened**: candle patterns, the volume rule, the push
  and the FVG entry are gone, the bounce is smaller, the window is longer, and VWAP is a level.
- **Close to V1's levels, which lost money** (V1 zone or session VWAP, 2,406 trades, 2019 to 2024).
  This is the main reason to expect no edge.
- **A common setup** (buy a retest of support after a bounce), so the random comparison matters most.
- **Marco's example pictures are from December 11, 2026**, inside the holdout period.
- If scored, the bar is **0.263%** (5% ÷ 19), stricter if another idea is scored first. If it stops at
  the count, the count-only tally becomes **2**.

**What a pass earns:** only a forward test (paper alerts or Marco's trade log), never real money. The
holdout can be opened for idea 21 only with Marco's separate yes, once. A pass must not be described
as an edge. **If idea 21 also stops at the count**, a fourth version must take its rules from
Marco's own logged trades, not from more corrections.

## Rules

Long only, MES. Signals use closed 5m candles from the session that starts at 6:00 PM New York.
Orders and exits use 1m candles. Times are New York unless marked Pacific. **It never places
orders.** No delta, no trend filter.

### Setup

| # | Rule | Source |
|---:|---|---|
| 1 | **Window:** an alert can be sent from 6:00 PM to 2:59 AM (3:00 PM to 11:59 PM Pacific). Every trade must close by 3:29 AM, within the 30-minute exit | Marco, Dec 11; Researcher |
| 2 | **Levels:** (a) a V1 zone: a 5m swing low lower than the 3 candles on each side; zone = its lower wick, 1 to 3 points tall; dies when a 5m candle closes below it or after one trading day. (b) Session VWAP from 6:00 PM, using 5m candles up to and including the current one. **No VWAP bands** | Marco, round 4; Marco, Dec 11 and card 1 |
| 3 | **VWAP warm-up:** VWAP can be touched only on 5m candles starting at 6:30 PM or later | Researcher |
| 4 | **Zones:** can be touched only on 5m candles after their 3 confirming candles. Zones can come from earlier candles, as in V1 | Audit 03, builder B7, B3 |
| 5 | **Touch:** a 5m candle's low reaches the level: at or below the zone's top, or at or below VWAP's value on that candle | Researcher; Marco, Dec 11 |
| 6 | **Bounce:** after a touch, the highest high of the next 6 5m candles is **at least 12.5 points** above the touch candle's low. Complete at the first candle that reaches it. The candle that completes a bounce can't also be a new touch of that level. While a bounce is being watched, more touches of that level are ignored | Marco, Dec 11 and round 2; builder B5 |
| 7 | **Proven level:** **one** earlier touch with a completed bounce of 12.5+ points, the same evening | Marco, card 1 |
| 7a | **Failed bounce resets:** a touch that doesn't reach a 12.5-point bounce within its 6 candles resets that level to unproven | Researcher; Marco, card 3 |
| 7b | **Touch closing below the level:** a zone touch candle that closes below the zone's bottom kills the zone, and that touch doesn't count. A VWAP touch candle that closes below VWAP doesn't count as a touch and resets VWAP to unproven | Builder B6; Researcher; Marco, card 3 |
| 7c | **VWAP can be proven again:** after VWAP is reset or its order is cancelled, it can be proven again the same evening by a new touch and a new 12.5-point bounce. A dead zone can't come back | Marco, card 3; V1 |

### Trade

| # | Rule | Source |
|---:|---|---|
| 8 | **Alert:** at the close of the 5m candle that completes the bounce. It names the level, the limit price and the stop | Researcher |
| 9 | **Entry:** buy limit at the line: the zone's top, or for VWAP, VWAP's value at the latest 5m close (the order moves with VWAP at each 5m close). Filled at the limit only if a 1m candle starting at least 1 minute after the alert (or after the latest move) trades at least 1 tick below it. On the fill candle, a low at or below the stop counts as a stop, and the target can't count | Marco, card 1; Researcher; Audit 03 |
| 9a | **The filling touch comes after the proof:** the order exists only once the proving bounce is complete, so the fill always comes from a 1m candle after the bounce-completing 5m candle | Researcher; Marco, card 3 |
| 10 | **Order cancelled** when the line dies: for a zone, a 5m candle closes below its bottom, or the zone's day ends; for VWAP, a 5m candle closes below VWAP. Also cancelled at 2:59 AM. A 5m candle closing below the line ends the setup, even if price comes back. A wick below the line that closes back above is fine | Marco, card 2 and card 3; Researcher |
| 11 | **Stop:** 5 points below the fill, plus 1 tick of slippage | Marco, card 2 |
| 12 | **Target:** 12.5 points above the fill. Fills only if price trades 1 tick past it | Marco, card 2; SPEC |
| 13 | **Time exit:** 30 minutes after the fill, at the next 1m open, with 1 tick of slippage | Marco, card 2 |
| 14 | **Size:** 10 contracts | Marco, card 2 |
| 15 | **Costs:** $1.22 per contract round trip. A 1m candle touching both stop and target is a loss | SPEC |
| 16 | **Limits:** one resting order or open trade at a time; at most 3 alerts per evening (unfilled ones count); 10-minute cooldown after a trade closes; no trade on contract-roll evenings (builder B10) | SPEC, Marco; Researcher |
| 16a | **Several proven levels:** a level proven while another order is resting or a trade is open is **dropped**: no alert, it doesn't count toward the 3, and its proof resets. A level proven **during the 10-minute cooldown is not dropped**: it stays proven and alerts at the first 5m close after the cooldown ends, if the line is still alive, the window is open and the evening still has an alert left | Marco, cards 3 and 4; Researcher |
| 16b | **After a trade:** once a level's order fills and that trade closes, the level is unproven. It needs a new touch and a new 12.5-point bounce before it can alert again. The new touch must be on a 5m candle that starts after the trade closes | Marco, card 4; Researcher |
| 17 | **Volume:** not a rule | Marco, card 2 |
| 18 | **Patterns, FVG and push:** not used | Marco, card 1 |

### Money per trade (checked by audit 08)

Stopped at 5 points: **-$274.70**. Target at 12.5 points: **+$612.80**. Break-even about 31% if every
trade hits stop or target. 11 contracts would lose $302.17. A gap past the stop can lose more.

### Random comparison (B1 for idea 21)

- **Changed after audit 09 (response 2), before any result, with Marco's yes (December 11, 2026,
  about 7:35 PM Pacific, on a question card in the builder chat, before rules commit `3c7bfee`
  at 7:37 PM; the time was first written wrongly as 8:05 PM and corrected after the 09 recheck):** for each **filled** real trade, one random trade per run: a buy limit at
  the low of a random 5m candle that closes in the same half-hour as the real trade's **fill**, on
  any eligible evening (not a roll evening, before the holdout), anywhere in the 6:00 PM to 2:59 AM
  window. Was: one per real alert, matched on the alert's half-hour. Reason: with unfilled alerts,
  random runs averaged more trades than the real result, so luck passed the bar too often, and real
  orders wait for a pullback, so they fill later than their alert.
- Same 1-minute delay, same fill rule, same cancel rules as rule 10 (cancelled when a 5m candle closes
  below the limit price, and at 2:59 AM), same stop, target, time exit, size and costs.
- If it doesn't fill, draw again, up to 50 times. **5,000 runs.** Odds = (1 + runs whose average is at
  least the real average) ÷ (runs + 1).
- Diagnostic only: report how long real and random orders waited, and the hour of their fills. The
  real VWAP order moves and the random order doesn't.

### Count gate (B15 and B16 from idea 20)

- Same code (`src/treeframe` tree) and same data for the count and any scored run.
- The count stops at the fill and never computes exits. It reports only alerts and fills, runs once,
  and is locked and committed. **Under 100 fills ends idea 21.** No rule is loosened.
- In the count, each fill holds its slot for the longest trade: until the open of the first 1m candle
  starting 30+ minutes after the fill, then the 10-minute cooldown.
- Between the count and the scored run, nothing under `src/` changes and no other idea is scored.

**Marco's yes, December 12, 2026, 8:46 PM Pacific:** he confirmed the 7:35 PM yes to the random
comparison change, and approved running idea 21's count once on `mes_2019.csv.gz`, after the 09
recheck approved the code (tree `def4fe2`).

**Count gate, December 12, 2026:** 567 alerts, 326 filled. **Marco's yes to the one scored run,
December 13, 2026, 10:00 PM Pacific.**

## Builder rules (added before code, for the code auditor)

| # | Rule |
|---:|---|
| C1 | **Window details:** levels are tracked on 5m candles that start between 6:00 PM and 2:59 AM. An alert's time is when its 5m candle is known to be closed, and it must be at or before 2:59 AM. A resting order is cancelled from the 1m candle that starts at 2:59 AM. A 5m candle starting at 2:55 AM closes at 3:00 AM, so it can't alert |
| C2 | **VWAP order price:** VWAP isn't a tick price, so the limit is VWAP rounded to the nearest 0.25 (half a tick rounds down). A zone order uses the zone's top. The 1-minute delay restarts only when the rounded price changes |
| C3 | **Several levels proven on the same 5m candle:** the one whose proving touch came first is handled first; on a tie, VWAP first, then zones from oldest to newest. Each later one is then dropped under 16a, since an order is now resting |
| C4 | **Pending levels after a cooldown (16a):** they are tried in the order they were proven, at the first 5m close at or after the cooldown's end. The first one still alive and proven alerts. The rest are dropped under 16a. A pending level that dies before then never alerts |
| C5 | **Other times a proven level can't alert:** on a roll evening, after the evening's 3 alerts are used, or after 2:59 AM. Its proof resets |
| C6 | **Order ended by the trader:** a 1m candle from a new session or contract, or the 2:59 AM cutoff, cancels the order. The level becomes unproven. A zone stays alive if it hasn't died |
| C7 | **16b in the count:** the count doesn't know when a trade closed, so it uses the end of the held slot (see the count gate) as the close time |
| C8 | **A touch on the order's own level while it rests** doesn't start a new bounce. The fill decides. After a fill, the level takes no touches until its trade has closed |
| C9 | **Zone life:** as in V1, 276 5m candles, about one trading day |
| C10 | **VWAP reset (audit 09, response 2):** any 5m candle closing below VWAP resets it, including while its bounce is being watched or while it waits out a cooldown (rule 10's reading). A VWAP level with an open trade isn't reset |
| C11 | **SPEC section 1** (the 6:30 to 11:30 PM alert window, the 4-hour hold) doesn't apply to idea 21. Its own window, exits and limits above do |
