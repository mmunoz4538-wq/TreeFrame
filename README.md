# TreeFrame

Detects long and short setups in MES futures and tests honestly whether they work.
**Alerts only. It never places orders.**

**Status: Phase 1 (backtester).** No strategy has shown an edge yet. V1 was retired after losing
money on 5½ unseen years of real MES data (2,406 trades, -$41.82 average). An evening dip buy
passed a test on foreign indexes, but an audit found that the test looked ahead, so it was dropped. See the results log in [SPEC.md](SPEC.md).

## Run it

Needs Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

pytest                           # run the tests
treeframe backtest               # backtest on FAKE data, a few seconds
```

The report goes to `reports/report.md`, with a CSV of trades for each variant.

## Use real data

1. Make a free [Massive](https://massive.com/futures) account (Futures Basic plan).
2. Copy `.env.example` to `.env` and paste your API key into it. Never commit `.env`.

```bash
treeframe fetch                                  # about 2 years, 5 to 10 minutes
treeframe backtest --csv data/mes_1m.csv.gz
```

Have a CSV already? It needs the columns `ts,open,high,low,close,volume,contract`, where `ts` is
each candle's **open** time. Add `--tz America/New_York` if the times have no UTC offset.

Options worth trying:
- `--strategy v2`: the weak-pullback strategy.
- `--strategy dip`: the evening dip buy.
- `treeframe foreign`: the one-time dip test on Japan, Germany and the UK (void, kept as a record).
- `--strategy early-exit`: V1 that takes profit when momentum or a candle turns.
- `--entry-delay 0` or `2`: how much does being slower cost?
- `--stop 300 --target 300`: try other exits. Every run is logged in `reports/experiments.csv`.
- `--unlock-holdout`: the final exam. Use it **once**, when you have finished changing rules.

## How it works

```
1m candles -> strategy -> risk limits -> alert -> simulator -> report
```

**One candle at a time.** The engine is handed each candle after it closes, so it can't peek at the
future. The live system will call the same function, so there is only one copy of the rules.

**One set of rules for both sides.** Shorts flip the chart upside down and run the long rules.

**Compared with luck.** The same number of trades is taken at random times, 500 times over. If
random does as well, there is no edge.

## The sample data is fake on purpose

It's a random walk, so **no strategy can have an edge on it**. If the backtester finds one, the
backtester has a bug. Over 29,041 trades on such data (45 generated datasets):

| | Avg per trade | Win rate |
|---|---:|---:|
| Strategy | -$35.69 | 32.0% |
| Random entries | -$36.47 | 31.9% |

They match, and both lose roughly what costs predict. That is the correct answer.

Smaller samples are less kind. On the 120-session sample included here, shorts "earn" **+$3,653 on
pure noise**. That is why the report has confidence intervals and a minimum trade count.

## Roadmap

- [x] 1. Backtester
- [ ] 2. Live data and email alerts
- [ ] 3. Forward simulator
- [ ] 4. Dashboard
- [ ] 5. ML filter, only if it beats the rules on unseen data
- [ ] 6. More strategies, news filter, weekly report

*Educational project, not financial advice.*
