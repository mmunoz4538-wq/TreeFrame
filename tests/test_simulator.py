from dataclasses import replace

import pytest
from helpers import alert, bar

from treeframe.config import Config
from treeframe.models import AlertStatus, Outcome, Side
from treeframe.simulator import Simulator


def run(bars, side=Side.LONG, cfg=None):
    """Alert at minute 0, ref 5000. Default 1-minute delay, so entry is minute 1's open."""
    sim, a = Simulator(cfg or Config()), alert(side)
    sim.submit(a)
    for b in bars:
        if t := sim.on_bar(b):
            return t, a
    return None, a


def test_dollar_rules_become_points():
    assert (Config().stop_pts, Config().target_pts) == (6, 12)


def test_long_target():
    t, _ = run([bar(0, 5000), bar(1, 5000), bar(2, 5000, h=5013)])
    assert t.outcome is Outcome.TARGET
    assert (t.entry, t.exit) == (5000.25, 5012.25)  # bought one tick worse
    assert t.net_usd == 600 - 12.20


def test_long_stop_costs_more_than_300():
    t, _ = run([bar(1, 5000), bar(2, 5000, low=4990)])
    assert t.outcome is Outcome.STOP
    assert t.net_usd == -300 - 12.50 - 12.20  # stop + slippage + commission


def test_short_mirrors_long():
    win, _ = run([bar(1, 5000), bar(2, 5000, low=4987)], Side.SHORT)
    loss, _ = run([bar(1, 5000), bar(2, 5000, h=5010)], Side.SHORT)
    assert (win.net_usd, loss.net_usd) == (587.80, -324.70)


@pytest.mark.parametrize("side", list(Side))
def test_both_hit_in_one_candle_is_a_loss(side):
    t, _ = run([bar(1, 5000), bar(2, 5000, h=5020, low=4980)], side)
    assert t.outcome is Outcome.STOP and t.ambiguous


def test_entry_candle_can_stop_you_out():
    t, _ = run([bar(1, 5000, low=4990)])
    assert t.outcome is Outcome.STOP


def test_just_touching_target_is_not_a_fill():
    t, _ = run([bar(1, 5000), bar(2, 5000, h=5012.25)])
    assert t is None


def test_gap_through_stop_fills_at_worse_price():
    t, _ = run([bar(1, 5000), bar(2, 4980)])
    assert t.exit == 4979.75


def test_chased_price_is_skipped():
    t, a = run([bar(1, 5002.25)])
    assert t is None and a.status is AlertStatus.NOT_FILLED


def test_alert_expires_if_data_is_missing():
    t, a = run([bar(4, 5000)])
    assert a.status is AlertStatus.NOT_FILLED


def test_timeout():
    t, _ = run([bar(i, 5000) for i in range(1, 12)], cfg=replace(Config(), max_hold_min=10))
    assert t.outcome is Outcome.TIMEOUT and t.net_usd == -12.50 - 12.50 - 12.20


def test_never_holds_into_next_session():
    t, _ = run([bar(1, 5000), bar(2, 5001), bar(24 * 60, 5100)])
    assert t.outcome is Outcome.TIMEOUT and t.exit == 5000.75


def test_never_holds_through_contract_roll():
    t, _ = run([bar(1, 5000), bar(2, 5001), bar(3, 5060, contract="Y")])
    assert t.outcome is Outcome.TIMEOUT and t.exit == 5000.75


def test_one_position_at_a_time():
    sim = Simulator(Config())
    sim.submit(alert())
    with pytest.raises(RuntimeError):
        sim.submit(alert())
