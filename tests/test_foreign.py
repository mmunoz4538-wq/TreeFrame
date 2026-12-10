import json

import numpy as np
import pandas as pd
import pytest

from treeframe import foreign as f
from treeframe.cli import main
from treeframe.data.base import DataError


def fake(seed, bounce=0.0, end="2025-12-31"):
    """A random index. With `bounce`, the day after any dip gets that much extra return."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2009-06-01", end)
    close, rsi, prices = 10000.0, f.Rsi(2), []
    for r in rng.normal(0, 0.011, len(days)):
        extra = bounce if rsi.value is not None and rsi.value < 10 else 0
        opened = close * (1 + rng.normal(0, 0.002))
        close *= 1 + r + extra
        rsi.update(close)
        prices.append((opened, max(opened, close) * 1.001, min(opened, close) * 0.999, close))
    return pd.DataFrame(prices, columns=["open", "high", "low", "close"],
                        index=pd.DatetimeIndex(days, name="date"))


def frames(seed=1, bounce=0.0):
    return {k: fake(seed * 10 + i, bounce) for i, k in enumerate(f.MARKETS)}


def test_rules_are_the_ones_agreed():
    assert (f.RSI_LIMIT, f.T_PASS, f.TRIM) == (10, 2, 0.01)
    assert (f.START, f.SPLIT, f.END) == ("2010-01-01", "2018-01-01", "2025-12-31")
    assert list(f.MARKETS) == ["Nikkei 225", "DAX", "FTSE 100"]


def small(closes, start="2024-01-01", opens=None):
    days = pd.bdate_range(start, periods=len(closes))
    opens = opens or closes
    return pd.DataFrame({"open": opens, "high": closes, "low": closes, "close": closes},
                        index=days, dtype=float)


def test_buys_the_signal_close_and_sells_the_next_close():
    closes = [100 + i for i in range(30)] + [120, 110, 121, 122]
    opens = [c - 1 for c in closes]
    df = small(closes, opens=opens)
    t = f.trades(df)
    row = t.loc[df.index[31]]  # closed at 110 after two drops (a Tuesday)
    assert row.dip
    assert row.close_to_close == pytest.approx(10.0)  # 110 to 121
    assert row.open_to_close == pytest.approx((121 / 120 - 1) * 100)


def test_friday_and_holiday_gaps_are_never_held():
    df = fake(3)
    holiday = df.index[df.index.day_of_week == 2][200]  # remove one Wednesday
    t = f.trades(df.drop(holiday))
    assert set(t.index.day_of_week) == {0, 1, 2, 3}
    assert holiday - pd.Timedelta(days=1) not in t.index


def test_dates_stay_inside_2010_to_2025():
    t = f.trades(fake(3, end="2026-03-01"))
    assert t.index.min() >= pd.Timestamp("2010-01-01")
    assert t.index.max() < pd.Timestamp("2025-12-31")


def test_future_never_changes_a_signal():
    df = fake(4)
    full, part = f.trades(df), f.trades(df.iloc[:2000])
    assert (full.dip.reindex(part.index) == part.dip).all()
    broken = df.copy()
    broken.iloc[2000:] *= 3
    cut = f.trades(broken).dip
    assert (cut[cut.index < df.index[2000]] == full.dip[full.index < df.index[2000]]).all()


def test_same_day_signals_count_once():
    d = pd.Timestamp("2015-03-03")
    one = pd.DataFrame({"dip": [True], "close_to_close": [1.0]}, index=[d])
    two = pd.DataFrame({"dip": [True], "close_to_close": [3.0]}, index=[d])
    three = pd.DataFrame({"dip": [False], "close_to_close": [9.0]}, index=[d])
    dip, rest = f.pool({"a": one, "b": two, "c": three}, "close_to_close")
    assert dip.tolist() == [2.0] and rest.tolist() == [9.0]


def test_welch_t():
    a, b = pd.Series([1.0, 2, 3, 4]), pd.Series([0.0, 1, 0, 1, 0, 1])
    from scipy import stats
    assert f.compare(a, b).t == pytest.approx(stats.ttest_ind(a, b, equal_var=False).statistic)


def test_a_real_bounce_passes():
    r = f.run(frames(bounce=0.006))
    assert r["test"]["passed"] and r["test"]["All years"]["t"] > 2


def test_random_prices_rarely_pass():
    passed = [f.run(frames(seed))["test"]["passed"] for seed in range(2, 8)]
    assert sum(passed) <= 1


def test_lucky_trades_alone_fail():
    """A few giant wins must not be enough."""
    idx = pd.bdate_range("2010-01-04", "2025-12-30")
    rng = np.random.default_rng(0)
    dip = pd.Series(rng.random(len(idx)) < 0.1, index=idx)
    ret = pd.Series(rng.normal(0, 1, len(idx)), index=idx)
    ret[dip] -= 0.1
    ret[ret[dip].index[:: int(dip.sum() / 4)][:4]] = 60.0
    r = f.evaluate({"x": pd.DataFrame({"dip": dip, "close_to_close": ret})}, "close_to_close")
    assert not r["checks"]["Still ahead without its best 1%"] and not r["passed"]


def test_failing_in_one_period_fails():
    df = {k: v for k, v in frames(bounce=0.006).items()}
    m = {k: f.trades(v) for k, v in df.items()}
    for v in m.values():
        late = v.index >= pd.Timestamp("2018-01-01")
        v.loc[late & v.dip, "close_to_close"] -= 0.8
    r = f.evaluate(m, "close_to_close")
    assert r["checks"]["Beats ordinary days in 2010-17"] and not r["passed"]


def test_holiday_copies_are_removed():
    df = fake(5)
    day = pd.Timestamp("2015-05-06")
    before = df.close[df.index < day].iloc[-1]
    df.loc[day, ["open", "high", "low", "close"]] = before
    assert day not in f.clean(df, "x").index


def test_missing_opens_only_affect_the_reference():
    good = frames()
    bad = {k: v.copy() for k, v in good.items()}
    bad["FTSE 100"].iloc[100:400, 0] = 0.0
    a, b = f.run(good), f.run(bad)
    assert a["test"] == b["test"] and np.isfinite(b["reference"]["All years"]["t"])


@pytest.mark.parametrize("how", ["short", "spike", "zero"])
def test_bad_data_stops_before_any_result(how, tmp_path):
    df = fake(6)
    if how == "short":
        df = df[df.index.year != 2016]
    elif how == "spike":
        df.iloc[2000] *= 1.5
    else:
        df.iloc[2000] = 0
    with pytest.raises(DataError):
        f.run_once(tmp_path, lambda t: df)
    assert not list(tmp_path.iterdir())  # the one run is still available


def test_scores_only_once(tmp_path):
    good = dict(zip(f.MARKETS.values(), frames().values(), strict=True))
    first, fresh = f.run_once(tmp_path, good.get)
    assert fresh

    def never(ticker):
        pytest.fail("downloaded again")

    again, fresh = f.run_once(tmp_path, never)
    assert again == first and not fresh
    json.loads((tmp_path / "foreign_result.json").read_text())


def test_report_names_the_deciding_test():
    text = f.report(f.run(frames()))
    assert "Close to close (decides the result)" in text and "for reference only" in text


def test_a_saved_pass_can_no_longer_be_reported_as_one():
    result = f.run(frames(bounce=0.006))
    assert result["test"]["passed"]
    text = f.report(result)
    assert "VOID, treated as FAIL" in text and "Result: PASS" not in text


def test_why_it_is_void_markets_that_follow_each_other():
    """No dip effect here. Tokyo just reacts to the previous day's world news."""
    days, passes = pd.bdate_range("2009-06-01", "2025-12-31"), 0
    for seed in range(20):
        r = np.random.default_rng(seed)
        world, tokyo, dax, ftse = r.normal(0, 0.01, (4, len(days)))
        moves = {"N": 0.5 * np.roll(world, 1) + np.sqrt(0.75) * tokyo,
                 "D": 0.85 * world + 0.5 * dax, "F": 0.85 * world + 0.5 * ftse}
        markets = {}
        for k, m in moves.items():
            p = 1e4 * np.cumprod(1 + m)
            markets[k] = f.trades(pd.DataFrame({"open": p, "close": p}, index=days))
        passes += f.evaluate(markets, "close_to_close")["passed"]
    assert passes >= 4  # a sound test would pass about 0 or 1 time


def test_command(monkeypatch, tmp_path, capsys):
    good = dict(zip(f.MARKETS.values(), frames().values(), strict=True))
    monkeypatch.setattr(f, "download", good.get)
    assert main(["foreign", "--out", str(tmp_path)]) == 0
    assert main(["foreign", "--out", str(tmp_path)]) == 0
    assert "already been scored" in capsys.readouterr().out
