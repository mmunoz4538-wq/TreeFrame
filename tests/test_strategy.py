from datetime import UTC, datetime

import pytest
from helpers import bar

from treeframe import patterns
from treeframe.config import Config
from treeframe.indicators import SessionVwap, SupportZones, Trend
from treeframe.models import Side
from treeframe.strategy import PullbackStrategy


def test_engulfing():
    down = bar(0, 5002, 5002.25, 5000, 5000.25)
    assert patterns.engulfing([down, bar(1, 5000.25, 5003, 4999, 5002.5)], 1, 0.25) == 4999
    assert patterns.engulfing([down, bar(1, 5000.25, 5002, 4999, 5001.5)], 1, 0.25) is None
    up = bar(0, 5000, c=5002)
    assert patterns.engulfing([up, bar(1, 5000, c=5003)], 1, 0.25) is None


def test_hammer():
    assert patterns.hammer([bar(0, 5002, 5002.5, 4999, 5002.5)], 1.5, 0.25) == 4999
    assert patterns.hammer([bar(0, 5000, 5003, 4999, 5000.5)], 1.5, 0.25) is None  # weak close
    assert patterns.hammer([bar(0, 5000, 5000.5, 4999.5, 5000.5)], 1.5, 0.25) is None  # tiny


def test_inside_break():
    mother, inside = bar(0, 5000, 5004, 4998, 5003), bar(1, 5002, 5003, 5000, 5001)
    assert patterns.inside_break([mother, inside, bar(2, 5001, c=5004.25)]) == 4998
    assert patterns.inside_break([mother, inside, bar(2, 5001, c=5004)]) is None


def test_vwap_is_volume_weighted_and_resets():
    v = SessionVwap()
    v.update(bar(0, 10, v=1), "mon")
    v.update(bar(1, 20, v=3), "mon")
    assert v.value == 17.5
    v.update(bar(2, 50, v=1), "tue")
    assert v.value == 50


def test_trend():
    t = Trend(5, 3)
    for x in range(20):
        t.update(x)
    assert t.up
    for x in range(20, 0, -1):
        t.update(x)
    assert not t.up


def test_zone_dies_when_broken():
    z = SupportZones(3, 1, 3, 100)
    for i, low in enumerate([10, 9, 8, 5, 8, 9, 10]):
        z.update(bar(i * 5, low + 1, low + 2, low, low + 1))
    assert len(z.active) == 1
    z.update(bar(40, 6, c=4.75))
    assert z.active == []


def pullback_chart():
    """Steady climb, a dip that leaves a swing low near 5067, then a return to it."""
    price = [5000 + 0.25 * i for i in range(300)]
    price += [5073, 5071, 5069, 5068, 5067, 5069, 5071, 5073, 5075, 5077]
    price += [5077.5 + 0.25 * i for i in range(30)]
    price += [5083, 5081, 5079, 5077, 5075, 5073, 5071, 5070]
    bars = [bar(i, p if i == 0 else price[i - 1], c=p) for i, p in enumerate(price)]
    n = len(bars)
    bars.append(bar(n, 5070, 5070.5, 5067.5, 5070.5))  # hammer at the zone
    return bars


def test_full_long_setup():
    s = PullbackStrategy(Side.LONG, Config())
    out = [s.on_bar(b) for b in pullback_chart()]
    assert out[-1].reason == "15m uptrend; 1m hammer at 5m support zone 5067.00-5068.00"
    assert out[-1].price == 5070.5


def test_no_trigger_means_no_trade():
    chart = pullback_chart()
    chart[-1] = bar(len(chart) - 1, 5070, c=5069)
    s = PullbackStrategy(Side.LONG, Config())
    assert [s.on_bar(b) for b in chart][-1] is None


def test_short_is_exact_mirror_of_long(fake_bars):
    """Upside-down chart + short rules must equal normal chart + long rules."""
    long, short = PullbackStrategy(Side.LONG, Config()), PullbackStrategy(Side.SHORT, Config())
    hits = 0
    for b in fake_bars:
        x, y = long.on_bar(b), short.on_bar(b.mirrored())
        assert (x is None) == (y is None)
        hits += x is not None
    assert hits > 0


@pytest.mark.parametrize("side", list(Side))
def test_pattern_is_not_read_across_a_gap(side):
    s = PullbackStrategy(side, Config())
    s.on_bar(bar(0, 5000))
    s.on_bar(bar(5, 5000))
    assert len(s.recent) == 1


def test_time_is_utc(fake_bars):
    assert fake_bars[0].ts == datetime(2001, 1, 7, 23, 0, tzinfo=UTC)  # 18:00 New York
