# Entry A (idea 18): rules, version 1

**Written before any Entry A code. Not tested. Nothing has passed.** Full history and Marco's own
answers are in the project's `MARCO_STRATEGY.md`. Audits 02 and 03 checked rules 1 to 19.
Rules B1 to B14 were written by the builder after audit 03 and still need a new auditor's check.

A **reversal** trade, long only, MES. Signals use closed 5m candles from the evening session
(starts 6:00 PM New York). Orders and exits use 1m candles. All times are New York.
**It never places orders.**

## Setup

| # | Rule | Source |
|---:|---|---|
| 1 | **Window:** a setup can complete from 7:30 PM (once 18 evening bars exist) until 11:30 PM | Marco |
| 2 | **Level:** the lower band at 3 standard deviations below session VWAP, or a V1 liquidity zone (a 5m swing low lower than the 3 candles on each side; zone = its lower wick, 1 to 3 points tall; dies when a 5m candle closes below it or after one trading day) | Marco |
| 3 | **Touch:** a 5m candle's low reaches the level: at or below the zone's top, or at or below the band's value on that candle. The candle that creates a zone is not a touch | Researcher |
| 4 | **Bounce:** after a touch, the highest high of the next 6 5m candles is more than 15 points above the touch candle's low. A new touch counts only after the previous bounce is complete | Marco, Researcher |
| 5 | **Proven level:** two touches with completed bounces on the same level, the same evening. The setup is the third touch | Marco |
| 6 | **Pattern:** a morning star, three white soldiers, hammer or bullish harami, with the third touch on one of its candles | Marco, Researcher |
| 7 | **RSI:** RSI(14) of 5m closes is under 20 at the close of at least one candle of the pattern | Marco, Researcher |
| 8 | **Volume:** at the pattern's last close, the average volume of the last 6 evening bars is lower than the average of the 12 evening bars before them | Marco |
| 9 | **Push and FVG:** within the 6 5m candles after the pattern closes, three candles in a row where the third candle's low is above the first candle's high. The first can be the pattern's last candle. The third candle's high must be at least 12.5 points above the pattern's lowest low | Marco, Researcher |
| 10 | **Trend:** none. Tested as a reversal trade | Marco |

## Trade

| # | Rule | Source |
|---:|---|---|
| 11 | **Alert** at the close of the FVG's third candle | Researcher |
| 12 | **Entry:** limit buy at the third candle's low. Filled at the limit only if a later 1m candle trades at least 1 tick below it. Cancelled if not filled within 25 minutes of the alert. Only 1m candles starting at least 1 minute after the alert may fill. On the fill candle, a low at or below the stop counts as a stop, and the target can't count | Marco, Researcher, Audit 03 |
| 13 | **Stop:** 5 points below the fill, plus 1 tick of slippage | Marco |
| 14 | **Target:** 12.5 points above the fill. Fills only if price trades 1 tick past it | Marco, SPEC |
| 15 | **Time exit:** 30 minutes after the fill, at the next 1m open, with 1 tick of slippage | Marco |
| 16 | **Size:** 10 contracts | Marco |
| 17 | **Costs:** $1.22 per contract round trip. A 1m candle touching both stop and target is a loss | SPEC |
| 18 | **Limits:** one trade at a time, at most 3 alerts per evening (unfilled ones count), 10-minute cooldown after a trade closes, no trade on contract-roll evenings | Marco, SPEC |
| 19 | **Delta:** not used | Marco |

## Builder rules (audit 03, problems 3 to 5, plus gaps the builder found)

Approved in principle by Marco on December 10, 2026, 8:33 PM Pacific. Two of them change his method:
the failed-bounce reset (B5) and band touches only from 7:30 PM (B3).

**Marco's decisions, December 10, 2026, 9:02 PM Pacific ("yes go ahead"), after audit 04:** B5 stays
as written (a level qualifies from its third touch on, so later touches count too). The bounce-candle
clarification is approved. The last fix (`80ca6ca`) is accepted without another recheck. One run
on real data is approved. Before that, he was shown the holdout lock date for `mes_2019.csv.gz`:
July 20, 2026, never opened (8:59 PM Pacific).

**Result:** not enough trades (0 alerts). See SPEC section 2c.

| # | Rule |
|---:|---|
| B1 | **Random comparison:** for each filled Entry A trade, one random trade. Pick a random 5m candle that closes in the same half-hour as the real alert, on any eligible evening (not a roll evening, before the holdout), between 7:30 and 11:30 PM. Place a limit buy at that candle's low, then use the real trade's exact rules (rules 12 to 17 and B11). If it doesn't fill, draw again, up to 50 times. **5,000 runs.** Odds = (1 + runs whose average is at least the real average) ÷ (runs + 1). |
| B2 | **Band:** from this evening's 5m candles since 6:00 PM, up to and including the current one. Typical price = (high + low + close) ÷ 3. VWAP = Σ(typical × volume) ÷ Σ volume. SD = √(Σ(typical² × volume) ÷ Σ volume − VWAP²). Lower band = VWAP − 3 × SD. |
| B3 | **Early touches:** band touches count only on 5m candles starting at 7:30 PM or later. Zone touches count on any 5m candle of this evening. Zones themselves can come from earlier candles, as in V1. |
| B4 | **Times:** the pattern's last candle must close at 7:30 PM or later, and the alert must be at 11:30 PM or earlier, in the same evening. |
| B5 | **Bounce:** complete at the first of the next 6 candles whose high is more than 15 points above the touch candle's low. If none of the 6 does, that level's bounce count goes back to 0. While a bounce is being watched, more touches of that level are ignored. The candle that completes a bounce can't also be a new touch of that level, because a 5m candle doesn't show whether its low or its high came first (added while coding, before any run). A touch qualifies for a setup if its level already has 2 or more completed bounces this evening. |
| B6 | **Same level:** all band touches are one level. Each zone is its own level, and its count is lost when it dies. A candle touching both counts for both. A candle that closes below a zone's bottom kills it, so its touch of that zone doesn't count. |
| B7 | **Zones:** can be touched only on candles after their 3 confirming candles. |
| B8 | **RSI:** Wilder's RSI(14) of all 5m closes, day session included, carried across evenings like TradingView. Starts again when the contract changes. |
| B9 | **Volume:** the 18 bars are this evening's last 18 5m candles, ending with the pattern's last candle. Fewer than 18 means no setup. |
| B10 | **Roll evenings:** a session is skipped if its first candle's contract differs from the previous session's first candle, or the contract changes during it. The first session in the data is skipped too. Indicators keep running, but no alert is made. |
| B11 | **Fill details:** a 1m candle may fill if it starts between 1 and 24 minutes after the alert, so it closes within 25. The fill is at the limit, even if price opened lower. The fill time is that candle's start. The time exit is at the open of the first 1m candle starting 30 or more minutes after it. A stop exits at the stop, or at the open if price opened below it, minus 1 tick. |
| B12 | **FVG and overlaps:** the three FVG candles must be back to back in this evening. Each pattern makes at most one alert. If several patterns are waiting, they are checked in Marco's order (morning star, three white soldiers, hammer, harami), and when one alerts, the others are dropped. An alert blocked by the limits in rule 18 is dropped and doesn't count toward the 3. |
| B13 | **Data:** `mes_2019.csv.gz` (Databento), sessions before July 20, 2026 only. The file's dates are read first, and rows from July 20 on are never loaded. |
| B14 | **One run:** the real-data run needs a recorded auditor APPROVE, saves its result, and refuses to run again. Fake data can run any number of times. |

## Money per trade (arithmetic, checked by audit 03)

| Outcome | 10 contracts |
|---|---:|
| Stopped at 5 points | -$274.70 |
| Target at 12.5 points | +$612.80 |
| Break-even win rate, if every trade hits stop or target | about 31% |

## Patterns

Body is open to close, range is high to low.

| Pattern | Rule |
|---|---|
| Hammer | Range at least 2 points. Lower wick at least 2 times the body. Upper wick no more than 10% of the range. Close in the top third of the range |
| Bullish harami | Candle 1 down, body at least 2 points. Candle 2 up, its whole body inside candle 1's body |
| Morning star | Candle 1 down, body at least 2 points. Candle 2's body at most one third of candle 1's. Candle 3 up, closing above the middle of candle 1's body |
| Three white soldiers | Three up candles in a row, each body at least 1 point. Each opens inside the previous body and closes above the previous close. Each upper wick at most one third of its body |

## The test

- **Data:** MES 1m candles, May 2019 to July 19, 2026. The holdout stays closed.
- **Pass:** 100+ filled trades, a 95% range for average profit above $0, odds of random entries
  matching it below 0.28% (5% ÷ 18 ideas), still above $0 without the best trade, plus a by-year table.
- **Fewer than 100 filled trades:** "not enough trades". No rule is loosened.
- A new auditor checks the rules and the code together before the single run.
