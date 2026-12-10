from datetime import date, timedelta

import pytest
from helpers import trade

from treeframe.baseline import BaselineResult, random_baseline, simulate_one
from treeframe.config import Config
from treeframe.metrics import avg_ci, max_drawdown, profit_factor, summarize, wilson
from treeframe.models import Side
from treeframe.report import build, verdict
from treeframe.risk import RiskLimits


def test_wilson_matches_published_value():
    assert wilson(8, 10) == pytest.approx((0.4902, 0.9433), abs=1e-4)
    assert wilson(0, 0) == (0, 1)


def test_drawdown_counts_losses_from_the_start():
    assert max_drawdown([-300, 600, -300, -300]) == 600
    assert max_drawdown([-300, -300]) == 600
    assert max_drawdown([]) == 0


def test_profit_factor():
    assert profit_factor([600, -300]) == 2
    assert profit_factor([]) == 0


def test_break_even():
    assert Config().breakeven_win_rate == pytest.approx(324.70 / 912.50)


def test_empty_summary_does_not_crash():
    assert summarize([]).n == 0
    assert "NOT ENOUGH" in verdict(summarize([]), None, Config())


def many(nets):
    return [trade(x, date(2001, 1, 1) + timedelta(days=i)) for i, x in enumerate(nets)]


def test_bootstrap_brackets_the_mean():
    lo, hi = avg_ci(many([588, -325] * 100))
    assert lo < 131.5 < hi


def test_verdict_needs_every_condition():
    good, cfg = summarize(many([588, -325] * 100)), Config()
    assert verdict(good, BaselineResult(500, 0, 0, 0.001), cfg).startswith("PROMISING")
    assert verdict(good, BaselineResult(500, 0, 0, 0.04), cfg) == "NO EDGE SHOWN"  # many tries
    bad = summarize(many([588, -325, -325] * 100))
    assert verdict(bad, BaselineResult(500, 0, 0, 0.001), cfg) == "NO EDGE SHOWN"


def test_baseline_detects_a_planted_edge(fake_bars, cfg):
    """Positive control: hand it trades picked by cheating. It must notice."""
    risk = RiskLimits(cfg)
    idx = [i for i, b in enumerate(fake_bars) if risk.in_window(b.ts)][::40]
    tried = [simulate_one(fake_bars, i, Side.LONG, cfg) for i in idx]
    winners = [t for t in tried if t and t.net_usd > 0]
    assert len(winners) > 5
    assert random_baseline(fake_bars, winners, cfg, runs=100).p_value < 0.05


def test_baseline_is_repeatable(fake_bars, cfg):
    t = [x for i in (100, 1500, 3000) if (x := simulate_one(fake_bars, i, Side.LONG, cfg))]
    assert random_baseline(fake_bars, t, cfg, 20) == random_baseline(fake_bars, t, cfg, 20)


def test_fake_report_is_labelled(cfg):
    from treeframe.engine import Result
    assert "FAKE DATA" in build({"Long": (Result(), None)}, cfg, fake=True, segment="x")
    assert "FAKE DATA" not in build({"Long": (Result(), None)}, cfg, fake=False, segment="x")
