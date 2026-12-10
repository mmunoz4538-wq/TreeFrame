from collections import Counter
from datetime import timedelta

from helpers import at

from treeframe.engine import backtest
from treeframe.models import Side
from treeframe.risk import RiskLimits
from treeframe.strategy import PullbackStrategy


def test_three_alerts_then_stop(cfg):
    r = RiskLimits(cfg)
    for _ in range(3):
        assert r.allow(at(0), False, None)
        r.record(at(0))
    assert not r.allow(at(0), False, None)
    assert r.allow(at(24 * 60), False, None)  # next session


def test_window_busy_and_cooldown(cfg):
    r = RiskLimits(cfg)
    assert not r.allow(at(-60), False, None)  # 18:00 ET, before the window
    assert not r.allow(at(300), False, None)  # midnight ET, after it
    assert not r.allow(at(0), True, None)
    assert not r.allow(at(0), False, at(-9))
    assert r.allow(at(0), False, at(-10))


def test_limits_hold_in_a_full_backtest(fake_bars, cfg):
    res = backtest(fake_bars, [PullbackStrategy(s, cfg) for s in Side], cfg)
    assert max(Counter(a.session for a in res.alerts).values()) <= 3
    for a, b in zip(res.trades, res.trades[1:], strict=False):
        assert b.alert_at - a.exit_ts >= timedelta(minutes=cfg.cooldown_min)
