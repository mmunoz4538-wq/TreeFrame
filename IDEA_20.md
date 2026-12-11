# Idea 20: Entry A, one bounce, no RSI. Rules, version 1

**Result: count gate, NOT ENOUGH TRADES (3 alerts, 1 fill; December 10, 2026). Idea 20 ends.**
Rules written before any idea 20 code. Nothing has passed. Copied from the project's
`IDEA_20_PROPOSAL.md` (researcher, revised 9:55 PM Pacific, December 10, 2026), after audit 06.
Marco approved the two changes at 9:39 PM and the label and what a pass earns at 9:51 PM.
Rule B16 was added by the builder before coding and still needs a new auditor's check.

## Honest label (accepted by Marco)

**Both changes reverse Marco's own pre-test answers, chosen because the idea 18 counts showed those
rules blocked every trade.** He chose "two bounces, then enter on the third touch" and "RSI under 20"
before any test. This is how a backtest gets fitted to data already seen, so it is allowed only as
a new, labeled idea. The same May 2019 to July 2026 data was already used for V1, V2, the dip buy and
idea 18. The researcher expects it to stop at the count gate.

**What a pass earns:** only a forward test (paper alerts or Marco's trade log), never real money. The
holdout can be opened for idea 20 only with Marco's separate yes, once. A pass must not be described
as an edge.

## What changes from idea 18 (`ENTRY_A.md`)

| Rule | Idea 18 | Idea 20 |
|---|---|---|
| 5, B5 | Two completed bounces, setup from the third touch | **One** completed bounce, setup from the **second** touch on |
| 6 | Pattern includes "the third touch" | Pattern includes **the qualifying touch** (wording only) |
| 7, B8 | RSI(14) under 20 on a pattern candle | **Removed.** RSI isn't computed or used |
| B15, B16 | none | **New:** count gate, and how the count handles limits |

**Every other rule in `ENTRY_A.md` applies word for word**: rules 1 to 4 and 8 to 19, B1 to B4, B6,
B7 and B9 to B14, the pattern definitions, and the money table (-$274.70 stopped, +$612.80 at
target). The B5 text is the same except "1 or more" completed bounces, so a level qualifies from its
second touch on. The failed-bounce reset and the bounce-candle clarification stay.

## Count gate (B15)

1. **Same code for both runs.** The count and any scored run use the same commit, with no changes in
   between.
2. **The count can't see exits.** It stops at the fill. Stops, targets and time exits are never
   computed or saved. It reports only alerts and fills. Its output is committed, and a lock makes it
   run once.
3. **Under 100 fills ends idea 20.** Logged in SPEC 2c as "idea 20: count only, not enough trades".
   No rule is loosened, and the number 20 isn't reused.
4. **100 or more fills:** the scored test runs once (B14).
5. **Counting:** a count-only stop doesn't use up a scored idea, so the bar stays 5% ÷ 19 = 0.263% if
   idea 20 is scored. SPEC section 4 keeps a separate tally of count-only runs. This is count-only
   run 1.

## B15 clarified after audit 07 (before any run; needs Marco's yes)

- **"Same code"** means the same contents of `src/treeframe`, using the git tree hash, with nothing
  under `src/` changed or added. It doesn't mean the same commit, because the count's result and the
  SPEC log have to be committed between the two runs.
- **The count refuses to start** if `src/` has uncommitted changes, so it can always be matched later.
- **The scored run also checks the data:** the same file hash and row count as the count.
- **The bar** is 5% ÷ 19 = 0.263%, or stricter if another idea (such as 19) is scored first. Never
  easier.
- **`--count-only`** is refused for idea 18.
- **Order (recheck 07):** between idea 20's count and its scored run, nothing under `src/` changes
  and no other idea is scored. If idea 19 is ever scored first, that happens before the count, and
  `IDEAS_TESTED` is updated before the count too.
- **Audited code:** the count must run from `src/treeframe` tree
  `da6d258af124b9ae98cca407f1db14db79a01a90` (commit `7995516`, approved by recheck 07). Its record
  must show that tree.

**Marco's yes, December 10, 2026, 10:06 PM Pacific:** to "same code" meaning the same
`src/treeframe` contents, to the order rule, and to running idea 20's count once on `mes_2019.csv.gz`.

## B16 (builder, before code): limits in the count

Rule 18's limits depend on when a trade ends (one trade at a time, then a 10-minute cooldown), but
the count may not compute exits. So in the count, **every filled trade is treated as lasting the
longest it can**: it ends at the open of the first 1m candle starting 30 or more minutes after the
fill (rule 15, B11), and the cooldown runs from then. Nothing about the trade's prices after the fill
is looked at.

Each filled trade holds its slot at least as long as it would in the scored run, so the count is
usually lower than the scored run's fills (the order of later alerts can shift, so it isn't
guaranteed). It never depends on anything a trade earned or lost. If the count reaches 100 but the
scored run fills fewer than 100, the scored verdict is "not enough trades", as SPEC requires.

## The test

- **Data:** MES 1m candles, May 2019 to July 19, 2026, `mes_2019.csv.gz`. The holdout stays closed.
- **Pass:** 100+ filled trades, a 95% range for average profit above $0, odds of random entries
  matching it below **0.263%**, still above $0 without the best trade, plus a by-year table.
- **Fewer than 100 fills at the count gate:** "not enough trades". No rule is loosened.
- A new auditor checks the rules and the code together before any run.
