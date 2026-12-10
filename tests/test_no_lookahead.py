"""The most important tests here: the future must never change the past."""

from dataclasses import replace

import pytest
from helpers import bar

from treeframe.engine import Engine, backtest
from treeframe.indicators import SupportZones
from treeframe.models import MINUTE, Side
from treeframe.strategy import PullbackStrategy


def run(bars, cfg):
    return backtest(bars, [PullbackStrategy(s, cfg) for s in Side], cfg)


def key(alerts):
    return [(a.id, a.entry, a.reason) for a in alerts]


@pytest.mark.parametrize("cut", [3000, 5555, 9001, 12345])
def test_hiding_the_future_changes_nothing(fake_bars, cfg, cut):
    full = run(fake_bars, cfg)
    part = run(fake_bars[:cut], cfg)
    end = fake_bars[cut - 1].ts + MINUTE
    assert part.alerts, "test is meaningless without alerts"
    assert key(part.alerts) == key(a for a in full.alerts if a.created_at <= end)


def test_corrupting_the_future_changes_nothing(fake_bars, cfg):
    cut = 9001
    broken = fake_bars[:cut] + [
        replace(b, open=b.open * 2, high=b.high * 2, low=b.low * 2, close=b.close * 2)
        for b in fake_bars[cut:]
    ]
    end = fake_bars[cut - 1].ts + MINUTE
    good = [a for a in run(fake_bars, cfg).alerts if a.created_at <= end]
    bad = [a for a in run(broken, cfg).alerts if a.created_at <= end]
    assert key(good) == key(bad) and good


def test_swing_low_is_unknown_until_k_bars_later():
    z = SupportZones(k=3, min_pts=1, max_pts=3, life=100)
    for i, low in enumerate([10, 9, 8, 5, 8, 9]):
        z.update(bar(i * 5, low + 1, low + 2, low, low + 1))
        assert z.active == []
    z.update(bar(30, 11, 12, 10, 11))
    assert z.active[0].low == 5


def test_engine_rejects_time_going_backwards(cfg):
    e = Engine([], cfg)
    e.on_bar(bar(1, 5000))
    with pytest.raises(ValueError):
        e.on_bar(bar(0, 5000))


def test_entry_is_always_after_the_alert(fake_bars, cfg):
    for t in run(fake_bars, cfg).trades:
        assert (t.entry_ts - t.alert_at).total_seconds() >= cfg.entry_delay_min * 60
