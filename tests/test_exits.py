from dataclasses import replace

import pytest
from helpers import alert, bar

from treeframe.baseline import FastMarket, exit_effect, simulate_one
from treeframe.config import Config
from treeframe.engine import backtest
from treeframe.exits import RecordedSignals, ReversalSignals
from treeframe.models import MINUTE, Outcome, Side
from treeframe.simulator import Simulator
from treeframe.strategy import PullbackStrategy


class WarnsAt:
    """A stand-in that warns both sides on the candle that opens at `minute`."""

    def __init__(self, minute):
        self.ts, self.now = bar(minute, 0).ts, None

    def update(self, b):
        self.now = b.ts

    def against(self, side):
        return self.now == self.ts


def run(bars, warn=None, side=Side.LONG):
    sim = Simulator(Config(), warn)
    sim.submit(alert(side))
    for b in bars:
        if t := sim.on_bar(b):
            return t
    return None


UP = [bar(1, 5000, c=5002), bar(2, 5002, c=5004), bar(3, 5003.75, c=5003)]


def test_leaves_at_the_next_open_with_slippage():
    t = run(UP, WarnsAt(2))
    assert t.outcome is Outcome.EARLY
    assert (t.entry, t.exit) == (5000.25, 5003.50)
    assert t.net_usd == 3.25 * 50 - 12.20


def test_short_leaves_early_too():
    down = [bar(1, 5000, c=4998), bar(2, 4998, c=4996), bar(3, 4996.25, c=4997)]
    t = run(down, WarnsAt(2), Side.SHORT)
    assert (t.outcome, t.exit) == (Outcome.EARLY, 4996.50)


def test_small_profit_is_not_enough():
    assert run(UP, WarnsAt(1)) is None  # only 1.75 points ahead


def test_warning_while_losing_is_ignored():
    bars = [bar(1, 5000, c=4998), bar(2, 4998, c=4997), bar(3, 4997, c=4998)]
    assert run(bars, WarnsAt(2)) is None


def test_old_warnings_are_forgotten():
    """A warning before there was profit must not trigger an exit later."""
    assert run([*UP, bar(4, 5004, c=5005)], WarnsAt(1)) is None


def test_stop_on_the_warning_candle_still_counts_as_a_stop():
    t = run([bar(1, 5000, c=5002), bar(2, 5002, 5004, 4990, 5004), bar(3, 5004)], WarnsAt(2))
    assert t.outcome is Outcome.STOP


def test_bearish_candle_warns_longs_only():
    r = ReversalSignals(Config())
    r.update(bar(0, 5000, 5001, 5000, 5000.75))
    r.update(bar(1, 5000.75, 5001, 4998, 4998.25))  # bearish engulfing
    assert r.against(Side.LONG) and not r.against(Side.SHORT)


def test_macd_cross_warns_longs():
    r, warned = ReversalSignals(Config()), []
    for i in range(60):
        r.update(bar(i, 5000 + i, c=5000.5 + i))
    for i in range(60, 75):  # flat: no patterns, but momentum fades
        r.update(bar(i, 5059.5))
        warned.append(r.against(Side.LONG))
    assert any(warned)


def test_signals_mirror(fake_bars):
    a, b, hits = ReversalSignals(Config()), ReversalSignals(Config()), 0
    for x in fake_bars[:4000]:
        a.update(x)
        b.update(x.mirrored())
        assert a.against(Side.LONG) == b.against(Side.SHORT)
        hits += a.against(Side.LONG)
    assert hits


def strategies(cfg):
    return [PullbackStrategy(s, cfg) for s in Side]


def test_future_never_changes_the_past(fake_bars):
    cfg, cut = Config(), 9001
    end = fake_bars[cut - 1].ts

    def trades(bars):
        out = backtest(bars, strategies(cfg), cfg, reversal=ReversalSignals(cfg)).trades
        return [t for t in out if t.exit_ts <= end]

    broken = fake_bars[:cut] + [replace(b, open=b.open * 2, high=b.high * 2, low=b.low * 2,
                                        close=b.close * 2) for b in fake_bars[cut:]]
    full = trades(fake_bars)
    assert any(t.outcome is Outcome.EARLY for t in full)
    assert full == trades(fake_bars[:cut]) == trades(broken)


def test_fixed_exits_are_unchanged(fake_bars):
    cfg = Config()
    trades = backtest(fake_bars, strategies(cfg), cfg).trades
    assert not any(t.outcome is Outcome.EARLY for t in trades)


@pytest.mark.parametrize("changes", [{}, {"max_hold_min": 30}, {"early_min_pts": 0.5}])
def test_fast_baseline_equals_real_simulator(fake_bars, changes):
    bars = [b if i < 8000 else replace(b, contract="NEXT")
            for i, b in enumerate(fake_bars) if i % 97 and not 4000 < i < 4010]
    cfg = replace(Config(), **changes)
    rec = RecordedSignals(bars, cfg)
    fast, early = FastMarket(bars, cfg, rec), 0
    spots = [*range(0, len(bars), 23), *range(7890, 7930), *range(1360, 1380),
             *range(len(bars) - 40, len(bars))]
    for i in spots:
        for side in Side:
            slow = simulate_one(bars, i, side, cfg, rec)
            assert fast.net(i, side) == (slow.net_usd if slow else None), (i, side)
            early += slow is not None and slow.outcome is Outcome.EARLY
    assert early > 20


def test_exit_effect_uses_the_same_entries(fake_bars):
    cfg = Config()
    trades = backtest(fake_bars, strategies(cfg), cfg).trades
    market = FastMarket(fake_bars, cfg, RecordedSignals(fake_bars, cfg))
    index = {b.ts + MINUTE: i for i, b in enumerate(fake_bars)}
    want = [market.net(index[t.alert_at], t.side) - t.net_usd for t in trades]
    avg, lo, hi = exit_effect(fake_bars, trades, market)
    assert avg == pytest.approx(sum(want) / len(want)) and lo <= avg <= hi
    # With no early exit, the effect is exactly zero.
    assert exit_effect(fake_bars, trades, FastMarket(fake_bars, cfg)) == (0, 0, 0)
