"""Entry A: rules from ENTRY_A.md, look-ahead checks and the scoring. Made-up prices only."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from entry_a_scene import ALERT, EVENING, LIMIT, after, candles, day_before, five, flat, ones

from treeframe.cli import main
from treeframe.data.base import DataError
from treeframe.entry_a import (
    P_LIMIT,
    Bands,
    EntryAConfig,
    Order,
    Result,
    Signals,
    backtest,
    hammer,
    harami,
    load_before_holdout,
    morning_star,
    random_baseline,
    roll_sessions,
    run,
    score,
    simulate_order,
    three_white_soldiers,
)
from treeframe.models import MINUTE, Bar, Outcome, Side, Trade

C = EntryAConfig()
ZONE = (4996, 4999.0, 7)  # the scene's zone, as Signals names it


def scene(spec=None, tail=None, start=EVENING, cfg=C, before=None):
    bars = (day_before() if before is None else before) + ones(five(start, spec=spec))
    end = start + timedelta(minutes=5 * len(spec or candles()))
    return backtest(bars + after(tail or flat(5009, 5), end), cfg)


def edited(changes: dict[int, tuple]) -> list[tuple]:
    spec = candles()
    for i, x in changes.items():
        spec[i] = x
    return spec


def trade_after_alert(tail) -> Trade | None:
    r = scene(tail=tail)
    assert len(r.alerts) == 1
    return r.trades[0] if r.trades else None


# The scene itself

def test_the_scene_makes_one_alert_at_the_right_time_and_price():
    r = scene()
    assert len(r.alerts) == 1
    a = r.alerts[0]
    assert a.at == ALERT and a.limit == LIMIT
    assert "morning star" in a.reason  # B12: Marco's order, though a hammer is also waiting


def test_signals_see_the_zone_bounce_twice_then_qualify():
    s = Signals(C)
    seen = []
    for b in five():
        s.on_bar(b)
        seen.append(s.levels.get(ZONE, None) and s.levels[ZONE].bounces)
    assert seen[6] is None  # B7: the confirming candles (4 to 6) are not touches
    assert seen[8] == 0 and seen[10] == 1  # touch 1, bounce 1
    assert seen[13] == 1 and seen[14] == 2 == seen[15]  # touch 2, bounce 2


# Money (rules 13 to 17)

def test_a_stop_costs_274_70_and_a_target_pays_612_80():
    stop = trade_after_alert(flat(5009, 2) + [(5009, 5009, 5004.25, 5005), (5005, 5005, 4999,
                                                                          5000)])
    assert stop.outcome is Outcome.STOP and stop.net_usd == -274.70
    win = trade_after_alert(flat(5009, 2) + [(5009, 5009, 5004.25, 5005),
                                             (5005, 5017.25, 5005, 5017)])
    assert win.outcome is Outcome.TARGET and win.net_usd == 612.80


def test_target_must_trade_one_tick_past():
    t = trade_after_alert(flat(5009, 2) + [(5009, 5009, 5004.25, 5005),
                                           (5005, 5017, 5005, 5016)] + flat(5016, 40))
    assert t.outcome is Outcome.TIMEOUT


def test_one_candle_with_stop_and_target_is_a_loss():
    t = trade_after_alert(flat(5009, 2) + [(5009, 5009, 5004.25, 5005),
                                           (5005, 5020, 4999, 5010)])
    assert t.outcome is Outcome.STOP and t.ambiguous


def test_a_gap_below_the_stop_exits_at_the_open():
    t = trade_after_alert(flat(5009, 2) + [(5009, 5009, 5004.25, 5005),
                                           (4990, 4991, 4989, 4990)])
    assert t.exit == 4989.75 and t.net_usd < -274.70


def test_time_exit_at_the_open_30_minutes_after_the_fill():
    t = trade_after_alert(flat(5009, 2) + [(5009, 5009, 5004.25, 5005)] + flat(5006, 40))
    assert t.entry_ts == ALERT + 2 * MINUTE
    assert t.exit_ts == t.entry_ts + timedelta(minutes=30)
    assert t.outcome is Outcome.TIMEOUT and t.exit == 5005.75


# Fill rules (rule 12, B11, audit 03)

def test_the_candle_starting_at_the_alert_cannot_fill():
    r = scene(tail=[(5009, 5009, 5000, 5009)] + flat(5009, 30))
    assert r.trades == [] and r.unfilled == 1


@pytest.mark.parametrize("minute, fills", [(1, True), (24, True), (25, False)])
def test_fill_window(minute, fills):
    tail = flat(5009, minute) + [(5009, 5009, 5004.25, 5005)] + flat(5005, 40)
    assert bool(scene(tail=tail).trades) is fills


def test_price_must_trade_one_tick_below_the_limit():
    r = scene(tail=flat(5009, 2) + [(5009, 5009, LIMIT, 5005)] + flat(5005, 30))
    assert r.trades == []


def test_on_the_fill_candle_a_stop_counts():
    t = trade_after_alert(flat(5009, 2) + [(5009, 5009, 4999, 5000)])
    assert t.outcome is Outcome.STOP and t.entry_ts == t.exit_ts - MINUTE


def test_on_the_fill_candle_a_target_cannot_count():
    # Fills at 5004.5, and the same candle reaches 5020, but the order of the two is unknown.
    t = trade_after_alert(flat(5009, 2) + [(5009, 5020, 5004.25, 5010)] + flat(5010, 40))
    assert t.outcome is Outcome.TIMEOUT


# Look-ahead

def test_changing_later_candles_never_changes_earlier_alerts_or_trades():
    base = day_before() + ones(five()) + after(flat(5009, 2) + [(5009, 5009, 5004.25, 5005)]
                                               + flat(5006, 40))
    full = backtest(base, C)
    for cut in range(len(base) - 60, len(base), 7):
        noisy = base[:cut] + [Bar(b.ts, b.open + 50, b.high + 60, b.low - 60, b.close - 50,
                                  b.volume * 9, b.contract) for b in base[cut:]]
        r = backtest(noisy, C)
        known = base[cut].ts
        assert [a for a in r.alerts if a.at <= known] == [a for a in full.alerts if a.at <= known]
        # A time exit at `known` uses that candle's open, which is known then.
        assert [t for t in r.trades if t.exit_ts < known] == \
            [t for t in full.trades if t.exit_ts < known]


def test_band_uses_this_and_earlier_candles_only():
    bars = five()
    whole = Bands(3.0)
    values = [whole.update(b) for b in bars]
    for k in range(1, len(bars)):
        part = Bands(3.0)
        assert [part.update(b) for b in bars[:k]] == values[:k]


def test_band_formula():
    b = Bands(3.0)
    bars = [Bar(EVENING, 10, 12, 8, 10, 1), Bar(EVENING + 5 * MINUTE, 20, 22, 18, 20, 3)]
    b.update(bars[0])
    v = b.update(bars[1])
    vwap = (10 * 1 + 20 * 3) / 4
    sd = ((100 * 1 + 400 * 3) / 4 - vwap ** 2) ** 0.5
    assert v == pytest.approx(vwap - 3 * sd)


def test_band_touches_count_only_from_7_30_pm():
    quiet = [(5000, 5000.5, 4999.5, 5000, 100)] * 18  # 6:00 to 7:25 PM
    dip = (5000, 5000, 4980, 4999, 100)
    for at, counted in ((quiet + [dip], True), (quiet[:-1] + [dip], False)):
        s = Signals(C)
        for b in five(spec=at):
            s.on_bar(b)
        assert ("band" in s.levels) is counted


def test_the_zone_is_not_touchable_by_its_confirming_candles():
    spec = edited({4: (4999.75, 5000.25, 4998, 5000, 300), 6: (5000.25, 5000.75, 4997, 5000.5,
                                                               300)})
    s = Signals(C)
    for b in five(spec=spec[:7]):
        s.on_bar(b)
    assert not any(isinstance(k, tuple) and k[0] == 4996 for k in s.levels)


def test_volume_window_is_this_evenings_last_18_candles():
    s = Signals(C)
    bars = five()
    for b in day_before() + bars[:53]:
        s.on_bar(b)
    assert list(s.volume) == [b.volume for b in bars[35:53]]


def test_a_new_session_starts_the_evening_over():
    s = Signals(C)
    for b in five():
        s.on_bar(b)
    s.on_bar(Bar(EVENING + timedelta(days=1), 5000, 5000, 5000, 5000, 7, "X"))
    assert list(s.volume) == [7] and s.levels == {} and s.waiting == []


# Each setup rule can stop the alert

def test_a_failed_bounce_resets_the_level():
    s = Signals(C)
    spec = candles()[:14] + [(4999, 5000, 4998.75, 4999.5, 300)] * 6
    for b in five(spec=spec):
        s.on_bar(b)
    assert s.levels[ZONE].bounces == 0


def test_the_bounce_candle_is_not_also_a_new_touch():
    s = Signals(C)
    for b in five(spec=candles()[:16]):
        s.on_bar(b)
    # Candle 14 completes bounce 2 and its low is in the zone, but it isn't touch 3.
    assert s.levels[ZONE].bounces == 2 and s.levels[ZONE].watch_low is None


def test_a_level_needs_the_required_bounces():
    assert scene(cfg=replace(C, proven_bounces=3)).alerts == []


def test_rsi_must_be_under_the_limit():
    assert scene(cfg=replace(C, rsi_below=14)).alerts == []


def test_volume_must_be_shrinking():
    spec = candles()
    spec[40:53] = [(*x[:4], 300) for x in spec[40:53]]
    assert scene(spec=spec).alerts == []


def test_gap_must_clear_the_first_candles_high():
    assert scene(spec=edited({54: (5007.75, 5010, 5004, 5009.75, 100)})).alerts == []


def test_push_must_reach_12_5_points():
    assert scene(spec=edited({54: (5007.75, 5009.25, 5004.5, 5009, 100)})).alerts == []


@pytest.mark.parametrize("minutes, alerts", [(55, 1), (60, 0), (85, 0), (90, 0)])
def test_no_alert_after_11_30_pm(minutes, alerts):
    r = scene(start=EVENING + timedelta(minutes=minutes))
    assert len(r.alerts) == alerts


def test_a_late_release_after_11_30_pm_is_dropped():
    start = EVENING + timedelta(minutes=55)  # the FVG candle closes at exactly 11:30 PM
    bars = day_before() + ones(five(start))
    assert backtest(bars + after(flat(5009, 5), ALERT + timedelta(minutes=55)), C).alerts
    # Without its last minute, that candle is only known at 11:31 PM.
    late = bars[:-1] + after(flat(5009, 5), ALERT + timedelta(minutes=55))
    assert backtest(late, C).alerts == []


@pytest.mark.parametrize("before", [[], day_before("W")])
def test_roll_evenings_and_the_first_session_make_no_alert(before):
    assert scene(before=before).alerts == []


def test_a_contract_change_during_the_evening_skips_it():
    bars = day_before() + ones(five())
    bars[100:] = [Bar(*(getattr(b, k) for k in ("ts", "open", "high", "low", "close",
                                                "volume")), "Y") for b in bars[100:]]
    assert EVENING.date() in {d.replace(day=d.day - 1) for d in roll_sessions(bars)}


# Limits (rule 18)

def every_candle(monkeypatch, limit_offset):
    from treeframe import entry_a

    def always(self, b):
        return entry_a.Signal(b.low + limit_offset, "test")

    monkeypatch.setattr(entry_a.Signals, "on_bar", always)


def test_at_most_three_alerts_and_one_order_at_a_time(monkeypatch):
    every_candle(monkeypatch, -100)  # never fills
    r = scene()
    assert len(r.alerts) == 3 and r.unfilled == 3
    gaps = [b.at - a.at for a, b in zip(r.alerts, r.alerts[1:], strict=False)]
    assert all(g >= timedelta(minutes=25) for g in gaps)


def test_ten_minute_cooldown_after_a_trade(monkeypatch):
    every_candle(monkeypatch, 5)  # fills at once
    bars = day_before() + [Bar(EVENING + i * MINUTE, 5000, 5001, 4980 - i % 7, 5000, 10, "X")
                           for i in range(300)]
    r = backtest(bars, C)
    assert len(r.trades) >= 2
    for t, a in zip(r.trades, r.alerts[1:], strict=False):
        assert a.at - t.exit_ts >= timedelta(minutes=10)


def test_backtest_and_single_order_simulation_agree():
    tail = flat(5009, 2) + [(5009, 5009, 5004.25, 5005), (5005, 5017.25, 5005, 5017)]
    bars = day_before() + ones(five()) + after(tail)
    r = backtest(bars, C)
    start = next(i for i, b in enumerate(bars) if b.ts >= ALERT)
    assert simulate_order(bars, start, r.alerts[0], C) == r.trades[0]


# Patterns

def b(o, h, low, c):
    return Bar(EVENING, o, h, low, c, 1)


def test_patterns():
    assert hammer(b(10, 10.2, 8, 10.1))
    assert not hammer(b(10, 11, 8, 10.1))  # upper wick too long
    assert not hammer(b(10, 10.1, 9, 10.05))  # range under 2 points
    assert harami(b(10, 10, 7, 7.5), b(8, 9.5, 8, 9))
    assert not harami(b(10, 10, 7, 8.5), b(8, 9.5, 8, 9))  # first body under 2
    assert morning_star(b(10, 10, 7, 7.5), b(7.5, 7.6, 6.5, 7.2), b(7.3, 9.5, 7.2, 9))
    assert not morning_star(b(10, 10, 7, 7.5), b(7.5, 7.6, 6.5, 7.2), b(7.3, 8.6, 7.2, 8.5))
    assert three_white_soldiers(b(10, 11.2, 10, 11), b(10.5, 12.2, 10.5, 12),
                                b(11.5, 13.2, 11.5, 13))
    assert not three_white_soldiers(b(10, 11.2, 10, 11), b(9.5, 12.2, 9.5, 12),
                                    b(11.5, 13.2, 11.5, 13))  # opens below the body


# Random comparison (B1)

def test_random_baseline_runs_and_uses_eligible_candles_only():
    tail = flat(5009, 2) + [(5009, 5009, 5004.25, 5005)] + flat(5006, 300)
    bars = day_before() + ones(five()) + after(tail)
    r = backtest(bars, C)
    base = random_baseline(bars, r.trades, replace(C, runs=40))
    assert base.runs == 40 and 0 < base.p_value <= 1 and 0 < base.fill_rate <= 1
    assert random_baseline(day_before() + ones(five()), r.trades, C) is None  # no eligible


def test_random_comparison_never_skips_a_real_trade():
    tail = flat(5009, 2) + [(5009, 5009, 5004.25, 5005)] + flat(5006, 40)
    bars = day_before() + ones(five()) + after(tail)
    r = backtest(bars, C)
    late = replace(r.trades[0], alert_at=r.trades[0].alert_at + timedelta(hours=3))
    with pytest.raises(DataError, match="no random candles"):
        random_baseline(bars, [late], replace(C, runs=5))


def test_default_is_5000_runs_and_the_bar_is_0_28_percent():
    assert C.runs == 5000 and P_LIMIT == pytest.approx(0.05 / 18)


# Scoring

def fake_trade(net, day):
    t = datetime(2020, 1, 1, tzinfo=UTC) + timedelta(days=day)
    return Trade("x", Side.LONG, t.date(), t, t, 1, t, 1, Outcome.TARGET, False, net, "x")


def test_under_100_trades_is_not_enough():
    verdict, _ = score(Result(trades=[fake_trade(600, d) for d in range(99)]), None, C)
    assert verdict == "NOT ENOUGH TRADES"


def test_pass_needs_every_check(monkeypatch):
    from treeframe.entry_a import Baseline

    good = Result(trades=[fake_trade(600 if d % 2 else -200, d) for d in range(200)])
    assert score(good, Baseline(5000, -30, 0.0002, 0.5), C)[0] == "PASS"
    assert score(good, Baseline(5000, -30, 0.01, 0.5), C)[0] == "FAIL"
    assert score(good, None, C)[0] == "FAIL"
    one_lucky = Result(trades=[fake_trade(-1, d) for d in range(199)] + [fake_trade(9999, 300)])
    assert score(one_lucky, Baseline(5000, -30, 0.0002, 0.5), C)[0] == "FAIL"


# Data, holdout and the single run (B13, B14)

def write_csv(path, rows):
    path.write_text("ts,open,high,low,close,volume,contract\n" + "".join(rows))


def test_holdout_rows_are_never_read(tmp_path):
    path = tmp_path / "mes.csv"
    write_csv(path, ["2026-07-19T21:58:00+00:00,1,1,1,1,1,MESU6\n",
                     "2026-07-19T21:59:00+00:00,1,1,1,1,1,MESU6\n",
                     # 18:00 New York on July 19 starts the July 20 session: never parsed,
                     # so even an impossible candle can't cause an error.
                     "2026-07-19T22:00:00+00:00,1,0,9,not a price,1,MESU6\n"])
    bars, fake = load_before_holdout(path)
    assert len(bars) == 2 and not fake


def test_a_lock_file_with_an_earlier_date_wins(tmp_path):
    path = tmp_path / "mes.csv"
    write_csv(path, ["2026-07-10T15:00:00+00:00,1,1,1,1,1,MESU6\n"])
    (tmp_path / "mes.csv.holdout.json").write_text(json.dumps({"holdout_start": "2026-07-01"}))
    with pytest.raises(DataError, match="no data before"):
        load_before_holdout(path)


def real_file(tmp_path):
    path = tmp_path / "mes.csv"
    rows = [f"{(EVENING + i * MINUTE).isoformat()},5000,5001,4999,5000,10,MESH1\n"
            for i in range(30)]
    write_csv(path, rows)
    return path


def test_real_data_needs_an_audit(tmp_path, capsys):
    cmd = ["entry-a", "--csv", str(real_file(tmp_path)), "--out", str(tmp_path / "r"),
           "--results", str(tmp_path / "res")]
    assert main(cmd) == 1
    assert "APPROVE" in capsys.readouterr().err


def test_real_data_runs_only_once(tmp_path):
    path, res = real_file(tmp_path), tmp_path / "res"
    verdict, _ = run(path, tmp_path / "r", res, "UTC", audited=True)
    saved = (res / "entry_a_result.json").read_text()
    again, text = run(path, tmp_path / "r", res, "UTC", audited=True)
    assert again == verdict and "already run" in text
    assert (res / "entry_a_result.json").read_text() == saved
    # Another results folder doesn't get around it (audit 04).
    _, text = run(path, tmp_path / "r", tmp_path / "other", "UTC", audited=True)
    assert "already run" in text and not (tmp_path / "other").exists()


def test_a_crashed_run_still_counts_as_the_one_run(tmp_path, monkeypatch):
    import treeframe.entry_a as m

    path = real_file(tmp_path)
    monkeypatch.setattr(m, "backtest", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run(path, tmp_path / "r", tmp_path / "res", "UTC", audited=True)
    monkeypatch.undo()
    verdict, _ = run(path, tmp_path / "r", tmp_path / "res", "UTC", audited=True)
    assert verdict == "STARTED, NOT FINISHED"


def test_the_saved_result_can_be_checked_later(tmp_path):
    from treeframe.entry_a import sha256

    path = real_file(tmp_path)
    run(path, tmp_path / "r", tmp_path / "res", "UTC", audited=True)
    d = json.loads((tmp_path / "res" / "entry_a_result.json").read_text())
    assert d["data_sha256"] == sha256(path) and d["rows_used"] == 30
    assert d["first_candle"].startswith("2001-01-08T23:00") and len(d["code"]) >= 40


def test_fake_data_saves_no_result(tmp_path):
    verdict, text = run(__import__("pathlib").Path("sample_data/FAKE_mes_1m.csv.gz"),
                        tmp_path / "r", tmp_path / "res", "UTC", audited=False)
    assert "FAKE" in text and not (tmp_path / "res").exists()


def test_orders_are_simulated_never_sent():
    import treeframe.entry_a as m

    source = __import__("inspect").getsource(m)
    assert "smtplib" not in source and "requests" not in source
    assert Order.__module__ == "treeframe.entry_a"


# More edges

def test_a_bounce_must_be_more_than_15_points():
    for high, bounced in ((4998 + 15, 0), (4998 + 15.25, 1)):
        spec = candles()[:9] + [(4999, high, 4998.75, 5007, 300)]
        s = Signals(C)
        for b in five(spec=spec):
            s.on_bar(b)
        assert s.levels[ZONE].bounces == bounced


def test_a_close_below_the_zone_kills_it_and_is_not_a_touch():
    spec = candles()[:16] + [(5010, 5010, 4990, 4995, 300)]  # the zone has 2 bounces here
    s = Signals(C)
    for b in five(spec=spec):
        s.on_bar(b)
    assert ZONE not in s.levels and not any(q for _, q, _ in s.recent)


@pytest.mark.parametrize("prior, alerts", [(47, 1), (48, 0)])
def test_volume_needs_18_evening_candles(prior, alerts):
    # The scene's pattern ends on the 53rd evening candle: 6 + 47 fit, 6 + 48 don't.
    assert len(scene(cfg=replace(C, vol_prior=prior)).alerts) == alerts


@pytest.mark.parametrize("first, alerts", [((22, 25), 1), ((22, 30), 0)])
def test_the_pattern_must_close_after_the_first_setup_time(first, alerts):
    from datetime import time

    assert len(scene(cfg=replace(C, first_setup=time(*first))).alerts) == alerts


def test_morning_star_middle_body_is_small():
    assert not morning_star(b(10, 10, 7, 7.5), b(7.5, 8.6, 6.5, 8.5), b(7.3, 9.5, 7.2, 9))


def test_patterns_never_span_a_data_gap():
    s = Signals(C)
    bars = five()
    for x in bars[:20]:
        s.on_bar(x)
    s.on_bar(Bar(bars[20].ts + timedelta(minutes=5), *candles()[20], "X"))
    assert len(s.recent) == 1


def test_the_95_percent_range_must_be_above_zero():
    from treeframe.entry_a import Baseline

    wide = Result(trades=[fake_trade(1000 if d % 2 else -980, d) for d in range(200)])
    verdict, n = score(wide, Baseline(5000, -30, 0.0002, 0.5), C)
    assert n["avg"] > 0 and n["avg_without_best"] > 0 and n["avg_ci"][0] < 0
    assert verdict == "FAIL"


def test_average_without_the_best_trade():
    _, n = score(Result(trades=[fake_trade(x, d) for d, x in enumerate((10, 20, 600))]), None, C)
    assert n["avg_without_best"] == 15


# Idea 20 (IDEA_20.md): one bounce, no RSI, count gate

def test_idea_20_settings(monkeypatch):
    from treeframe import report
    from treeframe.entry_a import idea_20

    monkeypatch.setattr(report, "IDEAS_TESTED", 18)  # as it was when idea 20 was counted

    c = idea_20()
    assert (c.idea, c.proven_bounces, c.rsi_below) == (20, 1, None)
    assert c.p_limit == pytest.approx(0.05 / 19) and c.prefix == "idea20"
    assert (c.stop_pts, c.target_pts, c.contracts, c.runs) == (5, 12.5, 10, 5000)


def test_idea_20_never_computes_rsi():
    from treeframe.entry_a import idea_20

    s = Signals(idea_20())
    for x in five():
        s.on_bar(x)
    assert s.rsi.value is None and all(r is None for _, _, r in s.recent)


def test_idea_20_qualifies_on_the_second_touch():
    from treeframe.entry_a import idea_20

    for c, want in ((C, False), (idea_20(), True)):
        s = Signals(c)
        for x in five(spec=candles()[:14]):
            s.on_bar(x)
        assert s.recent[-1][1] is want  # candle 13 is touch 2, after one bounce


def test_idea_20_doesnt_need_low_rsi():
    from treeframe.entry_a import idea_20

    assert scene(cfg=replace(C, rsi_below=14)).alerts == []
    assert scene(cfg=replace(idea_20(), rsi_below=None)).alerts


def test_count_only_never_looks_past_the_fill(monkeypatch):
    from treeframe import entry_a

    def forbidden(*a, **k):
        raise AssertionError("the count computed an exit")

    for name in ("_manage", "_close", "_force_exit"):
        monkeypatch.setattr(entry_a.LimitTrader, name, forbidden)
    tail = flat(5009, 2) + [(5009, 5009, 4999, 5000)] + flat(5000, 60)  # would be a stop
    r = backtest(day_before() + ones(five()) + after(tail), C, count_only=True)
    assert r.fills == 1 and r.trades == []


def test_count_and_scored_run_agree_on_fills_in_the_scene():
    tail = flat(5009, 2) + [(5009, 5009, 5004.25, 5005)] + flat(5006, 60)
    bars = day_before() + ones(five()) + after(tail)
    assert backtest(bars, C, count_only=True).fills == len(backtest(bars, C).trades) == 1


def test_count_holds_each_fill_for_the_longest_trade(monkeypatch):
    every_candle(monkeypatch, 5)  # fills at once
    bars = day_before() + [Bar(EVENING + i * MINUTE, 5000, 5001, 4980 - i % 7, 5000, 10, "X")
                           for i in range(300)]
    r = backtest(bars, C, count_only=True)
    assert r.fills >= 2
    for a, b2 in zip(r.alerts, r.alerts[1:], strict=False):
        # fill at the first minute it may, 30 minutes held, then 10 minutes of cooldown
        assert b2.at - a.at >= timedelta(minutes=1 + 30 + 10)


def run_count(tmp_path, audited=True):
    from treeframe.entry_a import count, idea_20

    return count(real_file(tmp_path), tmp_path / "res", "UTC", audited, idea_20())


def test_count_runs_once_and_needs_an_audit(tmp_path, monkeypatch):
    from treeframe import entry_a

    monkeypatch.setattr(entry_a, "code_tree", lambda root=None: "TREE")
    with pytest.raises(DataError, match="APPROVE"):
        run_count(tmp_path, audited=False)
    assert not list(tmp_path.glob("*.idea20_count.json"))  # a refused run leaves no lock
    verdict, text = run_count(tmp_path)
    assert verdict.startswith("NOT ENOUGH") and "No exit, profit or loss" in text
    saved = json.loads((tmp_path / "res" / "idea20_count.json").read_text())
    assert set(saved["numbers"]) == {"alerts", "fills", "unfilled"}
    again, text = run_count(tmp_path)
    assert "already run" in text


def test_a_refused_scored_run_leaves_no_lock(tmp_path):
    path = real_file(tmp_path)
    with pytest.raises(DataError):
        run(path, tmp_path / "r", tmp_path / "res", "UTC", audited=False)
    assert not list(tmp_path.glob("*.entry_a_run.json"))


def test_idea_20_scoring_needs_a_count_of_100_from_the_same_code_and_data(tmp_path,
                                                                          monkeypatch):
    from treeframe import entry_a
    from treeframe.entry_a import idea_20, sha256

    monkeypatch.setattr(entry_a, "code_tree", lambda root=None: "TREE")
    path, res = real_file(tmp_path), tmp_path / "res"

    def try_run():
        return run(path, tmp_path / "r", res, "UTC", True, idea_20())

    with pytest.raises(DataError, match="count of 100"):
        try_run()
    res.mkdir()
    good = {"verdict": "x", "report": "x", "numbers": {"fills": 120}, "code": "abc",
            "code_tree": "TREE", "data_sha256": sha256(path), "rows_used": 30}
    for change, error in (({"numbers": {"fills": 99}}, "count of 100"),
                          ({"code_tree": "OTHER"}, "code changed"),
                          ({"code_tree": None}, "code changed"),
                          ({"data_sha256": "x"}, "different data"),
                          ({"rows_used": 29}, "different data")):
        (res / "idea20_count.json").write_text(json.dumps(good | change))
        with pytest.raises(DataError, match=error):
            try_run()
        assert not list(tmp_path.glob("*.idea20_run.json"))
    (res / "idea20_count.json").write_text(json.dumps(good))
    verdict, _ = try_run()
    assert verdict == "NOT ENOUGH TRADES"
    assert json.loads((res / "idea20_result.json").read_text())["code_tree"] == "TREE"


def test_count_refuses_to_start_with_changed_code(tmp_path, monkeypatch):
    from treeframe import entry_a

    monkeypatch.setattr(entry_a, "code_tree", lambda root=None: None)
    with pytest.raises(DataError, match="uncommitted"):
        run_count(tmp_path)
    assert not list(tmp_path.glob("*.idea20_count.json"))


def test_count_records_the_code_tree(tmp_path, monkeypatch):
    from treeframe import entry_a

    monkeypatch.setattr(entry_a, "code_tree", lambda root=None: "TREE")
    run_count(tmp_path)
    assert json.loads((tmp_path / "res" / "idea20_count.json").read_text())["code_tree"] == "TREE"


def test_code_tree_ignores_commits_outside_src(tmp_path):
    import subprocess

    from treeframe.entry_a import code_tree

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tmp_path,
                       check=True, capture_output=True)

    (tmp_path / "src" / "treeframe").mkdir(parents=True)
    (tmp_path / "src" / "treeframe" / "a.py").write_text("x = 1\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "code")
    first = code_tree(tmp_path)
    assert first
    (tmp_path / "results.json").write_text("{}")  # the count's result and SPEC, committed
    git("add", "-A")
    git("commit", "-qm", "log the count")
    assert code_tree(tmp_path) == first
    (tmp_path / "src" / "treeframe" / "a.py").write_text("x = 2\n")
    assert code_tree(tmp_path) is None  # uncommitted change under src/
    git("add", "-A")
    git("commit", "-qm", "change code")
    assert code_tree(tmp_path) not in (None, first)
    (tmp_path / "src" / "treeframe" / "new.py").write_text("")
    assert code_tree(tmp_path) is None  # an added file counts too


def test_the_bar_is_never_easier_than_5_percent_over_19(monkeypatch):
    from treeframe import report
    from treeframe.entry_a import idea_20

    monkeypatch.setattr(report, "IDEAS_TESTED", 18)
    assert idea_20().scored_ideas == 19
    monkeypatch.setattr(report, "IDEAS_TESTED", 19)  # idea 19 scored first
    assert idea_20().p_limit == pytest.approx(0.05 / 20)


def test_cli_refuses_a_count_for_idea_18(tmp_path, capsys):
    cmd = ["entry-a", "--idea", "18", "--count-only", "--csv", str(real_file(tmp_path)),
           "--results", str(tmp_path / "res"), "--audited"]
    assert main(cmd) == 1 and "only for ideas 20 and 21" in capsys.readouterr().err


def test_idea_18_result_files_keep_their_names():
    from treeframe.entry_a import idea_20

    assert C.prefix == "entry_a" and idea_20().prefix == "idea20"
