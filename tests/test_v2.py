from dataclasses import replace

import pytest
from helpers import bar

from treeframe.baseline import FastMarket, simulate_one
from treeframe.config import Config
from treeframe.engine import backtest
from treeframe.indicators import Macd, Rsi
from treeframe.models import MINUTE, Side
from treeframe.strategy_v2 import WeakPullbackStrategy, is_top


def v2(momentum=False, side=Side.LONG, **changes):
    return WeakPullbackStrategy(side, replace(Config(), **changes), momentum)


def test_rsi_matches_published_example():
    """The well-known StockCharts worked example, where the first RSI is about 70.5."""
    r = Rsi(14)
    for x in [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89,
              46.03, 45.61, 46.28, 46.28]:
        r.update(x)
    assert r.value == pytest.approx(70.5, abs=0.1)


def test_rsi_extremes():
    up, flat = Rsi(14), Rsi(14)
    for i in range(30):
        up.update(i)
        flat.update(5)
    assert up.value == 100 and flat.value == 50


def test_macd_is_positive_in_an_uptrend():
    m = Macd(12, 26)
    for i in range(25):
        m.update(i)
    assert m.value is None
    m.update(25)
    assert m.value > 0


def test_top_needs_candles_after_it():
    assert is_top([1, 2, 5, 3, 2], 2)
    assert not is_top([1, 2, 5, 3], 2)  # only one candle after: not known yet
    assert not is_top([1, 2, 5, 6, 2], 2)


def closes_to_bars(closes):
    """Candles with a quarter-point wick on each side."""
    out = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        out.append(bar(i, o, max(o, c) + 0.25, min(o, c) - 0.25, c))
    return out


RISE = [5000 + 0.25 * i for i in range(40)]  # up to 5009.75
WEAK = [5009, 5008.5, 5008, 5007.5]  # gives back a little
DEEP = [5008.5, 5007.25, 5006, 5005.5]  # gives back more than half
TURN = [5008.5]  # closes above the previous high


def signals(closes, **kw):
    s = v2(**kw)
    return [x for b in closes_to_bars(closes) if (x := s.on_bar(b))]


def test_weak_dip_then_turn_is_a_signal():
    (s,) = signals(RISE + WEAK + TURN)
    assert s.price == 5008.5 and s.reason.startswith("above VWAP; weak dip gave back 3")


def test_no_signal_before_the_turn():
    assert signals(RISE + WEAK) == []


def test_deep_dip_is_rejected():
    chart = RISE + DEEP + [5006.5]
    assert signals(chart) == []
    assert len(signals(chart, max_giveback=0.9)) == 1  # the 40% limit is what blocked it


def test_below_vwap_is_rejected():
    falling = [5100 - 2 * i for i in range(30)]
    bounce = [5042 + 0.25 * i for i in range(40)]
    closes = falling + bounce + [x - 5009.75 + bounce[-1] for x in WEAK + TURN]
    assert signals(closes) == []


def test_one_signal_per_high():
    again = [5007.75, 5007.25, 5008.25]
    assert len(signals(RISE + WEAK + TURN + again)) == 1


def test_momentum_version_is_stricter(fake_bars):
    plain, strict = v2(False), v2(True)
    a = [b.ts for b in fake_bars if plain.on_bar(b)]
    b = [b.ts for b in fake_bars if strict.on_bar(b)]
    assert 0 < len(b) < len(a)


@pytest.mark.parametrize("momentum", [False, True])
def test_short_mirrors_long(fake_bars, momentum):
    x, y = v2(momentum), v2(momentum, Side.SHORT)
    for b in fake_bars:
        assert (x.on_bar(b) is None) == (y.on_bar(b.mirrored()) is None)


@pytest.mark.parametrize("momentum", [False, True])
def test_future_never_changes_the_past(fake_bars, momentum):
    cut = 9001
    cfg = Config()

    def run(bars):
        return backtest(bars, [WeakPullbackStrategy(Side.LONG, cfg, momentum)], cfg).alerts

    end = fake_bars[cut - 1].ts + MINUTE
    broken = fake_bars[:cut] + [replace(b, open=b.open * 2, high=b.high * 2, low=b.low * 2,
                                        close=b.close * 2) for b in fake_bars[cut:]]
    full = [(a.id, a.reason) for a in run(fake_bars) if a.created_at <= end]
    assert full
    assert full == [(a.id, a.reason) for a in run(fake_bars[:cut])]
    assert full == [(a.id, a.reason) for a in run(broken) if a.created_at <= end]


@pytest.mark.parametrize("changes", [{}, {"max_hold_min": 30}, {"entry_delay_min": 0},
                                     {"target_usd": 150.0}])
def test_fast_baseline_equals_real_simulator(fake_bars, changes):
    # Remove some minutes and add a contract roll, to cover the awkward cases.
    bars = [b if i < 8000 else replace(b, contract="NEXT")
            for i, b in enumerate(fake_bars) if i % 97 and not 4000 < i < 4010]
    cfg = replace(Config(), **changes)
    fast = FastMarket(bars, cfg)
    checked = [0, 0]
    for i in [*range(0, len(bars), 23), *range(7890, 7930), *range(len(bars) - 40, len(bars))]:
        for side in Side:
            slow = simulate_one(bars, i, side, cfg)
            assert fast.net(i, side) == (slow.net_usd if slow else None), (i, side)
            checked[slow is not None] += 1
    assert min(checked) > 5
