"""Idea 21: rules from IDEA_21.md, look-ahead checks, the random comparison and the count gate.
Made-up prices only."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest
from entry_a_scene import EVENING, after, day_before, flat
from idea21_scene import ALERT, DIP, ZONE_SCENE, ZONE_TOP, evening, rest

from treeframe.cli import main
from treeframe.data.base import DataError
from treeframe.entry_a import load_before_holdout
from treeframe.idea21 import (
    VWAP,
    Engine,
    Idea21Config,
    RandomOrder,
    Trader,
    Vwap,
    backtest,
    count,
    idea_21,
    limit_price,
    random_baseline,
    run,
    simulate_random,
)
from treeframe.models import MINUTE, Bar, Outcome

C = Idea21Config()
FAKE = "sample_data/FAKE_mes_1m.csv.gz"


@pytest.fixture(scope="module")
def fake_bars():
    return load_before_holdout(__import__("pathlib").Path(FAKE))[0]


def zone_alerts(r):
    return [a for a in r.alerts if a.level != VWAP]


# The zone scene

def test_zone_scene_alerts_once_at_the_bounce_close():
    r = backtest(evening(), C)
    assert len(r.alerts) == 1
    a = r.alerts[0]
    assert a.at == ALERT and a.limit == ZONE_TOP and a.level[:2] == (4996, 4999)


def test_vwap_proven_on_the_same_candle_is_dropped_c3():
    e = Engine(C, set())
    for b in evening():
        e.on_bar(b)
    # VWAP was touched at 6:45 PM, after the zone's 6:40 PM touch, so the zone goes first.
    assert e.levels[VWAP].proven is False and e.levels[VWAP].watch_low is None


def test_fills_one_tick_below_and_not_during_the_first_minute():
    assert backtest(evening(tail=DIP + flat(5005, 40)), C).trades == []
    t = backtest(evening(tail=flat(5013, 1) + DIP + flat(5005, 40)), C).trades[0]
    assert t.entry == ZONE_TOP and t.entry_ts == ALERT + MINUTE
    assert backtest(evening(tail=flat(5013, 1) + [(5013, 5013, ZONE_TOP, 5001)]
                            + flat(5005, 40)), C).fills == 0


def test_the_order_waits_until_the_line_dies_or_2_59_am():
    late = flat(5013, 120) + DIP + flat(5005, 40)
    assert backtest(evening(tail=late), C).fills == 1  # 2 hours later still fills
    r = backtest(evening(tail=flat(5013, 60 * 9)), C)  # never comes back
    assert r.fills == 0 and r.unfilled == 1


def test_money():
    stop = backtest(evening(tail=flat(5013, 1) + DIP + [(5001, 5001, 4993, 4994)]), C).trades[0]
    win = backtest(evening(tail=flat(5013, 1) + DIP + [(5001, 5011.75, 5001, 5011.5)]), C)
    assert stop.outcome is Outcome.STOP and stop.net_usd == -274.70
    assert win.trades[0].outcome is Outcome.TARGET and win.trades[0].net_usd == 612.80


def test_a_candle_with_stop_and_target_is_a_loss():
    t = backtest(evening(tail=flat(5013, 1) + DIP + [(5001, 5012, 4993, 5005)]), C).trades[0]
    assert t.outcome is Outcome.STOP and t.ambiguous


def test_on_the_fill_candle_a_target_cannot_count():
    t = backtest(evening(tail=flat(5013, 1) + [(5013, 5020, 4998.75, 5005)]
                         + flat(5005, 40)), C).trades[0]
    assert t.outcome is Outcome.TIMEOUT and t.exit_ts == t.entry_ts + timedelta(minutes=30)


def test_on_the_fill_candle_a_stop_counts():
    t = backtest(evening(tail=flat(5013, 1) + [(5013, 5013, 4993, 4994)]), C).trades[0]
    assert t.outcome is Outcome.STOP and t.exit_ts == t.entry_ts + MINUTE


# Proving a level

def test_a_bounce_of_12_25_is_not_enough():
    spec = ZONE_SCENE[:10] + [(5007, 5010.25, 5006.75, 5010, 300)] + rest(5010, 30)
    assert zone_alerts(backtest(evening(spec), C)) == []


def test_a_failed_bounce_resets_and_a_new_touch_can_prove_it():
    no_bounce = ZONE_SCENE[:9] + rest(5004, 30)  # 6 candles without 12.5 points
    e = Engine(C, set())
    for b in evening(no_bounce):
        e.on_bar(b)
    key = next(k for k in e.levels if k != VWAP)
    assert e.levels[key].proven is False and e.levels[key].watch_low is None
    again = no_bounce + ZONE_SCENE[8:11]  # touch and bounce again
    assert len(zone_alerts(backtest(evening(again), C))) == 1


def test_the_bounce_candle_is_not_a_new_touch():
    e = Engine(C, set())
    spec = ZONE_SCENE[:10] + [(5007, 5013.5, 4998.5, 5013.25, 300)]  # bounce and dip together
    for b in evening(spec, tail=[]):
        e.on_bar(b)
    key = next(k for k in e.levels if k != VWAP)
    assert e.levels[key].watch_low is None


def test_zones_are_not_touchable_by_their_confirming_candles():
    # The dips close below VWAP (so VWAP isn't touched) but inside the zone.
    spec = list(ZONE_SCENE[:6])
    spec.append((5000.25, 5000.75, 4997, 4998.5, 300))  # 6: the last confirming candle dips in
    spec += [(4998.5, 5010, 4998.25, 5009.75, 300)] + rest(5009.75, 30)  # 12.5+ above 4997
    assert backtest(evening(spec), C).alerts == []
    spec[7:7] = [(4998.5, 4999, 4997, 4998.5, 300)]  # the same dip one candle later counts
    assert [a.level[:2] for a in backtest(evening(spec), C).alerts] == [(4996, 4999)]


def test_a_touch_closing_below_the_zone_kills_it():
    spec = ZONE_SCENE[:8] + [(5004, 5004.25, 4994, 4995, 300)] + ZONE_SCENE[9:]
    assert zone_alerts(backtest(evening(spec), C)) == []


# VWAP

def vwap_spec(first_touch_at=8):
    """Slowly rising candles that stay above VWAP, then a dip to VWAP that closes back above it,
    then a 12.5-point bounce."""
    spec = [(5000 + i / 2, 5000.75 + i / 2, 5000 + i / 2, 5000.5 + i / 2, 300)
            for i in range(first_touch_at)]
    p = spec[-1][3]
    return spec + [(p, p, 4999.0, p, 300), (p, 4999 + 12.5, p - 0.25, 5011, 50)]


def test_no_vwap_touch_before_6_30_pm():
    e = Engine(C, set())
    early = [(5000, 5001, 4999, 5000.5, 300)] * 6  # each touches VWAP, 6:00 to 6:25 PM
    for b in evening(early, tail=[]):
        e.on_bar(b)
    assert VWAP not in e.levels
    feed(e, [(5000, 5001, 4999, 5000.5, 300)], EVENING + 30 * MINUTE)  # 6:30 PM counts
    assert e.levels[VWAP].watch_low == 4999


def test_vwap_is_touched_only_from_6_30_pm():
    assert [a.level for a in backtest(evening(vwap_spec(6)), C).alerts] == [VWAP]  # 6:30 touch
    assert backtest(evening(vwap_spec(5)), C).alerts == []  # 6:25 touch


def test_vwap_limit_is_rounded_and_moves_with_each_5m_close():
    bars = evening(vwap_spec(6), tail=[])
    e = Engine(C, set())
    for b in bars:
        e.on_bar(b)
    o = e.trader.order
    assert o.level == VWAP and o.limit == limit_price(e.vwap_value, 0.25)
    first, start = o.limit, o.active_from
    for b in after([(5013, 5014, 5012, 5013)] * 5, bars[-1].ts + MINUTE):
        e.on_bar(b)
    assert o.limit != first and o.limit == limit_price(e.vwap_value, 0.25)
    assert o.active_from > start  # the 1-minute delay starts again


def test_limit_price_rounding():
    assert [limit_price(x, 0.25) for x in (5000.12, 5000.125, 5000.13, 5000.0)] == \
        [5000.0, 5000.0, 5000.25, 5000.0]


def test_vwap_uses_this_and_earlier_candles_only():
    bars = [Bar(EVENING + 5 * i * MINUTE, 10 + i, 12 + i, 8 + i, 10 + i, 1 + i, "X")
            for i in range(20)]
    whole = Vwap()
    values = [whole.update(b) for b in bars]
    for k in range(1, 20):
        part = Vwap()
        assert [part.update(b) for b in bars[:k]] == values[:k]


def test_a_close_below_vwap_cancels_its_order_and_vwap_can_be_proven_again():
    e = Engine(C, set())
    for b in evening(vwap_spec(6), tail=[]):
        e.on_bar(b)
    first = e.result.alerts[0]
    assert first.level == VWAP and e.trader.order is first
    # A 5m candle closes below VWAP without trading a tick below the order (it rests 1 tick
    # under the candle's low here), so the order is cancelled, not filled.
    v = e.vwap_value
    t = first.at + 5 * MINUTE
    e.trader.order.limit = v - 20
    e._on_5m(Bar(t, v, v, v - 19.5, v - 19, 10, "X"), t + 5 * MINUTE)
    assert e.trader.order is None and e.trader.unfilled == 1 and not e.levels[VWAP].proven
    v = e.vwap_value
    feed(e, [(v - 18, v + 1, v - 18, v + 0.75, 300)], t + 10 * MINUTE)
    feed(e, vwap_bounce(e.vwap_value), t + 15 * MINUTE)
    assert [a.level for a in e.result.alerts] == [VWAP, VWAP]  # 7c: proven again


# Limits (rule 16, 16a, 16b)

def feed(e, spec, start):
    from entry_a_scene import ones

    for b in ones([Bar(start + timedelta(minutes=5 * i), *x, "X") for i, x in enumerate(spec)]):
        e.on_bar(b)
    return start + timedelta(minutes=5 * len(spec))


def vwap_bounce(v):
    """A dip to VWAP that closes back above it, then a 12.5-point bounce."""
    low = v - 0.5
    return [(v + 2, v + 2.25, low, v + 1, 300), (v + 1, low + 12.75, v + 0.75, low + 12.5, 300)]


def test_a_level_proven_while_an_order_rests_is_dropped_and_reset():
    e = Engine(C, set())
    for b in evening():
        e.on_bar(b)  # the zone alert; its order rests at 4999
    t = ALERT + timedelta(minutes=10)
    assert e.trader.order is not None
    feed(e, vwap_bounce(e.vwap_value), t)
    assert len(e.result.alerts) == 1 and e.levels[VWAP].proven is False
    assert e.trader.order.level != VWAP


def cooldown_case(kill_vwap: bool):
    """The zone fills at 6:56 PM and is stopped at once (closed 6:57 PM). With a 30-minute
    cooldown (to fit the scene), VWAP is touched at 7:00 PM and proven at 7:10 PM, inside it."""
    c = replace(C, cooldown_min=30)
    e = Engine(c, set())
    for b in evening(tail=flat(5013, 1) + [(5013, 5013, 4993, 4994)] + flat(5005, 3)):
        e.on_bar(b)
    assert e.trader.last_exit == ALERT + 2 * MINUTE  # 6:57 PM
    spec = [(5005, 5008.25, 4995, 5008, 300),  # 7:00 PM: touches VWAP, closes above it
            (5008, 5010, 5007.5, 5009.75, 300)]  # 7:05 PM: bounce done at the 7:10 PM close
    spec += [(5009.75, 5010, 5009.5, 5009.75, 300)] * 5  # quiet to 7:40 PM
    if kill_vwap:
        spec[3] = (5009.75, 5009.75, 4990, 4991, 300)  # 7:15 PM: closes below VWAP
    feed(e, spec, ALERT + 5 * MINUTE)
    return e


def test_16a_proven_in_the_cooldown_alerts_after_it():
    e = cooldown_case(kill_vwap=False)
    late = e.result.alerts[1:]
    assert [a.level for a in late] == [VWAP]  # VWAP first on a tie (C3, C4); the zone is dropped
    assert late[0].at == ALERT + timedelta(minutes=35)  # 7:30 PM, the first close after 7:27 PM


def test_16a_a_pending_level_that_dies_never_alerts():
    e = cooldown_case(kill_vwap=True)
    assert e.result.alerts[1:] == []  # VWAP and the zone both closed below before 7:27 PM


def test_16b_a_touch_before_the_trade_closed_doesnt_count():
    # Fill at 6:56 PM (the dip also touches the zone), target at 6:57 PM, closed 6:58 PM. The
    # 6:55 PM 5m candle touched the zone but started before the close, so the 7:00 PM bounce
    # doesn't prove the zone again.
    tail = flat(5013, 1) + DIP + [(5001, 5011.75, 5001, 5011.5)] + flat(5011, 2)
    e = Engine(C, set())
    for b in evening(tail=tail):
        e.on_bar(b)  # up to the close of the 6:55 PM 5m candle, which touched the zone
    zone = next(k for k in e.levels if k != VWAP)
    assert e.levels[zone].touch_from == ALERT + 3 * MINUTE  # closed at 6:58 PM
    assert e.levels[zone].watch_low is None  # that candle's touch didn't start a bounce
    # A touch on the 7:00 PM candle, after the close, then a bounce, does prove it again.
    tail2 = flat(5013, 1) + DIP + [(5001, 5011.75, 5001, 5011.5)] + flat(5011, 2)
    tail2 += [(5011, 5011, 4998.5, 5000)] + flat(5000, 4) + [(5000, 5011.5, 5000, 5011.25)]
    tail2 += flat(5011.25, 30)
    assert len(zone_alerts(backtest(evening(tail=tail2), C))) == 2


def test_16b_a_traded_level_needs_a_new_touch_after_the_trade():
    tail = flat(5013, 1) + DIP + [(5001, 5011.75, 5001, 5011.5)] + flat(5011.5, 60)
    r = backtest(evening(tail=tail), C)
    assert len(r.trades) == 1 and len(zone_alerts(r)) == 1  # no second alert without a touch


def test_no_alert_once_the_evening_has_3():
    e = Engine(C, set())
    e.count[ALERT.astimezone(__import__("treeframe.clock", fromlist=["ET"]).ET).date()
            + timedelta(days=1)] = 3
    for b in evening():
        e.on_bar(b)
    assert e.result.alerts == []


def test_roll_evenings_make_no_alert():
    assert backtest(evening(before=[]), C).alerts == []  # first session in the data
    assert backtest(evening(before=day_before("W")), C).alerts == []


def test_no_alert_after_2_59_am():
    late = EVENING + timedelta(hours=8, minutes=5)  # the scene's alert would be at 3:00 AM
    bars = day_before() + __import__("entry_a_scene").ones(
        [Bar(late + timedelta(minutes=5 * i), *x, "X") for i, x in enumerate(ZONE_SCENE)])
    assert backtest(bars, C).alerts == []


def test_orders_cancelled_at_2_59_am():
    t = Trader(C)
    from treeframe.idea21 import Order

    alert = EVENING + timedelta(hours=8, minutes=50)
    day = (EVENING + timedelta(hours=7)).date()
    t.submit(Order("x", "z", alert, 4999, alert + MINUTE, "X", day))
    t.on_bar(Bar(alert + 9 * MINUTE, 5000, 5000, 4990, 4995, 1, "X"))  # 2:59 AM
    assert t.order is None and t.unfilled == 1 and t.fills == 0


# Look-ahead

def test_changing_later_candles_never_changes_earlier_alerts_or_trades(fake_bars):
    bars = fake_bars[:30000]
    full = backtest(bars, C)
    assert full.alerts
    for cut in (8000, 15000, 22000):
        noisy = bars[:cut] + [Bar(b.ts, b.open + 40, b.high + 50, b.low - 50, b.close - 40,
                                  b.volume * 7, b.contract) for b in bars[cut:]]
        r = backtest(noisy, C)
        known = bars[cut].ts
        assert [(a.id, a.limit) for a in r.alerts if a.at <= known] == \
            [(a.id, a.limit) for a in full.alerts if a.at <= known]
        assert [t for t in r.trades if t.exit_ts < known] == \
            [t for t in full.trades if t.exit_ts < known]


# Count gate

def test_count_never_looks_past_the_fill(monkeypatch, fake_bars):
    from treeframe import idea21

    def forbidden(*a, **k):
        raise AssertionError("the count computed an exit")

    for name in ("_manage", "_close"):
        monkeypatch.setattr(idea21.Trader, name, forbidden)
    r = backtest(fake_bars, C, count_only=True)
    assert r.fills > 0 and r.trades == []


def test_count_holds_each_fill_for_30_minutes():
    e = Engine(C, set(), count_only=True)
    for b in evening(tail=flat(5013, 1) + [(5013, 5013, 4993, 4994)] + flat(5005, 45)):
        e.on_bar(b)
    # Filled at 6:56 PM; held until the candle starting at 7:26 PM, never stopped out.
    assert e.trader.fills == 1 and e.trader.last_exit == ALERT + timedelta(minutes=31)


# Random comparison

def test_random_order_is_cancelled_by_a_5m_close_below_its_limit():
    bars = after(flat(5000, 3) + [(5000, 5000, 5000, 4995)] + flat(4995, 2)
                 + [(4995, 4995, 4985, 4986)] + flat(4986, 40), EVENING)
    r = RandomOrder(0, EVENING - MINUTE, 4990.0, "X", (EVENING + timedelta(hours=7)).date())
    assert simulate_random(bars, {}, r, C)[0] is not None  # fills on the dip at index 6
    assert simulate_random(bars, {4: [4989.5]}, r, C) == (None, None)  # cancelled first
    trade, wait = simulate_random(bars, {}, replace(r, limit=4996.0), C)
    assert trade is not None and wait == 5  # alert 1 minute before, filled 4 minutes in


def test_random_baseline_runs(fake_bars):
    r = backtest(fake_bars, C)
    base, diag = random_baseline(fake_bars, r, replace(C, runs=20))
    assert base.runs == 20 and 0 < base.p_value <= 1 and 0 < base.fill_rate <= 1
    assert diag["random_fill_hours"]


def test_random_baseline_never_skips_a_trade(fake_bars):
    r = backtest(fake_bars, C)
    r.trades[0] = replace(r.trades[0], entry_ts=r.trades[0].entry_ts.replace(hour=15))  # 10 AM
    with pytest.raises(DataError, match="no random candles"):
        random_baseline(fake_bars, r, replace(C, runs=2))


def test_random_draws_one_trade_per_fill_matched_on_the_fill_time(fake_bars, monkeypatch):
    from treeframe import idea21

    r = backtest(fake_bars, C)
    assert len(r.alerts) > len(r.trades)  # some alerts didn't fill, so the counts differ
    picked = []
    original = idea21.random.Random.choice

    def choice(self, seq):
        pick = original(self, seq)
        picked.append(pick.at)
        return pick

    monkeypatch.setattr(idea21.random.Random, "choice", choice)
    base, diag = random_baseline(fake_bars, r, replace(C, runs=3))
    assert base.runs == 3 and diag["random_trades_per_run"] == len(r.trades)
    wanted = {idea21.bucket(t.entry_ts) for t in r.trades}
    assert {idea21.bucket(x) for x in picked} <= wanted
    assert wanted != {idea21.bucket(a.at) for a in r.alerts}  # alert times would differ


# Settings, guards and the command line

def test_settings(monkeypatch):
    from treeframe import report

    monkeypatch.setattr(report, "IDEAS_TESTED", 18)  # as it was when idea 21 ran
    c = idea_21()
    assert (c.contracts, c.stop_pts, c.target_pts, c.bounce_pts, c.bounce_bars) == \
        (10, 5, 12.5, 12.5, 6)
    assert c.p_limit == pytest.approx(0.05 / 19) and c.runs == 5000
    assert c.net(5000, 4995 - 0.25) == -274.70 and c.net(5000, 5012.5) == 612.80


def write_real(tmp_path):
    path = tmp_path / "mes.csv"
    rows = [f"{(EVENING + i * MINUTE).isoformat()},5000,5001,4999,5000,10,MESH1\n"
            for i in range(30)]
    path.write_text("ts,open,high,low,close,volume,contract\n" + "".join(rows))
    return path


def test_count_guards(tmp_path, monkeypatch):
    from treeframe import idea21

    path = write_real(tmp_path)
    with pytest.raises(DataError, match="APPROVE"):
        count(path, tmp_path / "res", "UTC", False, C)
    monkeypatch.setattr(idea21, "code_tree", lambda root=None: None)
    with pytest.raises(DataError, match="uncommitted"):
        count(path, tmp_path / "res", "UTC", True, C)
    assert not list(tmp_path.glob("*.idea21_count.json"))
    monkeypatch.setattr(idea21, "code_tree", lambda root=None: "TREE")
    verdict, text = count(path, tmp_path / "res", "UTC", True, C)
    assert verdict.startswith("NOT ENOUGH") and "No exit, profit or loss" in text
    saved = json.loads((tmp_path / "res" / "idea21_count.json").read_text())
    assert set(saved["numbers"]) == {"alerts", "fills", "unfilled"} and saved["code_tree"] == "TREE"
    assert "already run" in count(path, tmp_path / "res", "UTC", True, C)[1]


def test_scored_run_guards(tmp_path, monkeypatch):
    from treeframe import idea21
    from treeframe.entry_a import sha256

    monkeypatch.setattr(idea21, "code_tree", lambda root=None: "TREE")
    path, res = write_real(tmp_path), tmp_path / "res"

    def go():
        return run(path, tmp_path / "r", res, "UTC", True, C)

    with pytest.raises(DataError, match="count of 100"):
        go()
    res.mkdir()
    good = {"verdict": "x", "report": "x", "numbers": {"fills": 120}, "code_tree": "TREE",
            "data_sha256": sha256(path), "rows_used": 30}
    for change, error in (({"numbers": {"fills": 99}}, "count of 100"),
                          ({"code_tree": "OTHER"}, "code changed"),
                          ({"data_sha256": "x"}, "different data")):
        (res / "idea21_count.json").write_text(json.dumps(good | change))
        with pytest.raises(DataError, match=error):
            go()
    assert not list(tmp_path.glob("*.idea21_run.json"))
    with pytest.raises(DataError, match="APPROVE"):
        run(path, tmp_path / "r", res, "UTC", False, C)


def test_cli_runs_idea_21_on_fake_data(tmp_path, capsys):
    assert main(["entry-a", "--idea", "21", "--count-only", "--results", str(tmp_path)]) == 0
    assert "Idea 21 count gate" in capsys.readouterr().out


def test_after_ideas_21_and_22_the_next_bar_is_stricter():
    from treeframe.idea21 import idea_22

    assert idea_21().p_limit == idea_22().p_limit == pytest.approx(0.05 / 21)


# Idea 22 (IDEA_22.md): zones only

def test_idea_22_settings(monkeypatch):
    from treeframe import report
    from treeframe.idea21 import idea_22

    monkeypatch.setattr(report, "IDEAS_TESTED", 19)
    c = idea_22()
    assert (c.idea, c.use_vwap, c.seed, c.prefix) == (22, False, 22, "idea22")
    assert c.p_limit == pytest.approx(0.05 / 20)
    monkeypatch.setattr(report, "IDEAS_TESTED", 20)  # another idea scored first: stricter
    assert idea_22().p_limit == pytest.approx(0.05 / 21)
    assert (c.stop_pts, c.target_pts, c.contracts, c.bounce_pts) == (5, 12.5, 10, 12.5)
    assert c.runs == 5000
    assert c.net(5000, 4995 - 0.25) == -274.70 and c.net(5000, 5012.5) == 612.80


def test_idea_22_never_makes_a_vwap_level(fake_bars, monkeypatch):
    from treeframe import idea21

    seen = []
    original = idea21.Engine._on_5m

    def watch(self, b, now):
        original(self, b, now)
        seen.append(VWAP in self.levels or self.vwap_value is not None)

    monkeypatch.setattr(idea21.Engine, "_on_5m", watch)
    r = backtest(fake_bars, idea21.idea_22())
    assert r.alerts and not any(seen)
    assert all(a.level != VWAP for a in r.alerts)
    assert all(t.reason.startswith("idea 22: zone") for t in r.trades)
    assert all(a.id.endswith("-22") for a in r.alerts)


def test_idea_22_matches_idea_21_where_vwap_plays_no_part():
    from treeframe.idea21 import idea_22

    # Dips that close below VWAP, so idea 21 never touches VWAP either.
    spec = list(ZONE_SCENE[:6]) + [(5000.25, 5000.75, 4999.5, 5000.5, 300),
                                   (4998.5, 4999, 4997, 4998.5, 300),
                                   (4998.5, 5010, 4998.25, 5009.75, 300)] + rest(5009.75, 30)
    tail = flat(5009.75, 1) + [(5009.75, 5009.75, 4998.75, 5001)] + flat(5003, 40)
    r21 = backtest(evening(spec, tail=tail), C)
    r22 = backtest(evening(spec, tail=tail), idea_22())
    assert [(a.at, a.level, a.limit) for a in r21.alerts] == \
        [(a.at, a.level, a.limit) for a in r22.alerts] and len(r22.alerts) == 1
    assert [(t.entry, t.exit, t.net_usd) for t in r21.trades] == \
        [(t.entry, t.exit, t.net_usd) for t in r22.trades] and len(r22.trades) == 1


def test_idea_22_zone_order_never_moves():
    from treeframe.idea21 import idea_22

    e = Engine(idea_22(), set())
    for b in evening(tail=flat(5013, 40)):
        e.on_bar(b)
    assert e.trader.order.limit == ZONE_TOP and e.trader.order.active_from == ALERT + MINUTE


def test_idea_22_guards_and_files(tmp_path, monkeypatch):
    from treeframe import idea21
    from treeframe.idea21 import idea_22

    c = idea_22()
    path = write_real(tmp_path)
    with pytest.raises(DataError, match="APPROVE"):
        count(path, tmp_path / "res", "UTC", False, c)
    monkeypatch.setattr(idea21, "code_tree", lambda root=None: "TREE")
    verdict, text = count(path, tmp_path / "res", "UTC", True, c)
    assert "Idea 22 count gate" in text and (tmp_path / "res" / "idea22_count.json").exists()
    assert list(tmp_path.glob("*.idea22_count.json")) and not list(tmp_path.glob("*.idea21_*"))
    with pytest.raises(DataError, match="idea 22 needs a count of 100"):
        run(path, tmp_path / "r", tmp_path / "res", "UTC", True, c)


def test_cli_runs_idea_22_on_fake_data(tmp_path, capsys):
    assert main(["entry-a", "--idea", "22", "--count-only", "--results", str(tmp_path)]) == 0
    assert "Idea 22 count gate" in capsys.readouterr().out


def test_idea_22_random_comparison_uses_seed_22(fake_bars):
    from treeframe.idea21 import idea_22

    c = replace(idea_22(), runs=20)
    r = backtest(fake_bars, c)
    default = random_baseline(fake_bars, r, c)[0]
    assert default == random_baseline(fake_bars, r, c, seed=22)[0]
    assert default != random_baseline(fake_bars, r, c, seed=21)[0]
