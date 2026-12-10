from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import pytest

from treeframe.baseline import FastMarket, random_baseline, simulate_one
from treeframe.clock import ET
from treeframe.config import Config
from treeframe.engine import backtest
from treeframe.market_calendar import close_time, half_days, holidays, is_full_day
from treeframe.models import Bar, Outcome
from treeframe.strategy_dip import DipBuyStrategy, dip_config, is_dip_night

CFG = dip_config(Config())


# ---- calendar, checked against published NYSE dates ----

def test_nyse_holidays_2024():
    assert holidays(2024) == {date(2024, m, d) for m, d in [
        (1, 1), (1, 15), (2, 19), (3, 29), (5, 27), (6, 19), (7, 4), (9, 2), (11, 28), (12, 25)]}


def test_nyse_holidays_2026():
    assert holidays(2026) == {date(2026, m, d) for m, d in [
        (1, 1), (1, 19), (2, 16), (4, 3), (5, 25), (6, 19), (7, 3), (9, 7), (11, 26), (12, 25)]}


def test_odd_years():
    assert date(2021, 12, 31) not in holidays(2021) and date(2022, 1, 1) not in holidays(2022)
    assert date(2023, 1, 2) in holidays(2023)
    assert date(2021, 6, 18) not in holidays(2021)  # Juneteenth began in 2022
    assert date(2025, 1, 9) in holidays(2025)


def test_half_days():
    assert half_days(2024) == {date(2024, 7, 3), date(2024, 11, 29), date(2024, 12, 24)}
    assert half_days(2021) == {date(2021, 11, 26)}  # Dec 24 was a full holiday
    assert close_time(date(2024, 11, 29)) == time(13)
    assert close_time(date(2024, 11, 30)) is None


# ---- strategy ----

def at(d: date, h: int, m: int) -> datetime:
    return datetime.combine(d, time(h, m), tzinfo=ET).astimezone(UTC)


def flat(ts, p, contract="A") -> Bar:
    return Bar(ts, p, p, p, p, 10, contract)


def trading_days(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if close_time(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def chart(days, closes, contracts=None):
    """A few candles a day: into the close, after it, and at the reopen."""
    bars = []
    for i, (d, p) in enumerate(zip(days, closes, strict=True)):
        c = contracts[i] if contracts else "A"
        bars += [flat(at(d, 15, 58), p, c), flat(at(d, 15, 59), p, c), flat(at(d, 16, 0), p, c)]
        bars += [flat(at(d, 18, m), p, c) for m in (0, 1, 2)]
    return bars


def up_then_drop(days, drop=100.0):
    n = len(days)
    return [5000 + (3 if i % 2 else 0) + i for i in range(n - 2)] + [5000 + n - drop / 2,
                                                                  5000 + n - drop]


def signals(bars, cfg=CFG):
    s = DipBuyStrategy(cfg)
    return [(b.ts, x) for b in bars if (x := s.on_bar(b))]


DAYS = trading_days(date(2024, 4, 1), 27)  # ends Tuesday May 7


def test_days_used_here_are_ordinary():
    assert DAYS[-1].weekday() < 4 and is_full_day(DAYS[-1] + timedelta(days=1))


def test_drop_signals_at_the_reopen():
    ((ts, setup),) = signals(chart(DAYS, up_then_drop(DAYS)))[-1:]
    assert ts == at(DAYS[-1], 18, 0)
    assert "under 10" in setup.reason


def test_no_drop_no_signal():
    assert signals(chart(DAYS, [5000 + 5 * i for i in range(len(DAYS))])) == []


def test_needs_warm_up_days():
    few = DAYS[-10:]
    assert signals(chart(few, up_then_drop(few))) == []


def test_friday_is_skipped():
    days = trading_days(date(2024, 4, 1), 25)
    assert days[-1].weekday() == 4
    assert all(ts.astimezone(ET).date() != days[-1]
               for ts, _ in signals(chart(days, up_then_drop(days))))


def test_night_before_a_holiday_is_skipped():
    days = [d for d in trading_days(date(2024, 5, 1), 60) if d <= date(2024, 6, 18)]
    assert days[-1] == date(2024, 6, 18)  # a Tuesday, and June 19 is a holiday
    assert all(ts.astimezone(ET).date() != days[-1]
               for ts, _ in signals(chart(days, up_then_drop(days))))


def test_contract_roll_is_not_mistaken_for_a_dip():
    """The new contract is 100 points cheaper, but the market itself kept rising."""
    closes = [5000.0 + 5 * i for i in range(len(DAYS))]
    contracts = ["A"] * (len(DAYS) - 1) + ["B"]
    bars = chart(DAYS[:-1], closes[:-1], contracts[:-1])
    d = DAYS[-1]
    bars += [flat(at(d, 9, 45), closes[-2] - 100, "B")]  # the roll
    bars += chart([d], [closes[-1] - 100], ["B"])
    assert signals(bars) == []


def test_uses_the_4pm_close_not_later_prices():
    """A crash after 4 PM must not count."""
    bars = chart(DAYS, [5000 + 5 * i for i in range(len(DAYS))])
    cut = next(j for j, b in enumerate(bars) if b.ts == at(DAYS[-1], 18, 0))
    late = [flat(at(DAYS[-1], 16, 30), 4000), flat(at(DAYS[-1], 16, 59), 4000)]
    assert signals(bars[:cut] + late + [replace_price(b, 4000) for b in bars[cut:]]) == []


def replace_price(b: Bar, p: float) -> Bar:
    return Bar(b.ts, p, p, p, p, b.volume, b.contract)


def full_trade(cfg, after):
    """Signal, then one candle a minute from 18:03 until 16:10 the next day at price `after`."""
    bars = chart(DAYS, up_then_drop(DAYS))
    start, p = bars[-1].ts, bars[-1].close
    for k in range(1, 22 * 60 + 8):
        bars.append(flat(start + timedelta(minutes=k), p + after(k)))
    return backtest(bars, [DipBuyStrategy(cfg)], cfg).trades[-1]


def test_enters_just_after_reopen_and_leaves_by_355():
    t = full_trade(CFG, lambda k: 5)
    assert t.entry_ts == at(DAYS[-1], 18, 1)
    assert t.exit_ts == at(DAYS[-1] + timedelta(days=1), 15, 55)
    assert t.outcome is Outcome.TIMEOUT
    assert t.net_usd == round((5 - 0.5) * 15 - 3.66, 2)  # 3 contracts at $5 a point


def test_bracket_is_20_and_40_points():
    assert (CFG.contracts, CFG.stop_pts, CFG.target_pts) == (3, 20, 40)
    assert full_trade(CFG, lambda k: 41 if k > 60 else 0).net_usd == 600 - 3.66
    assert full_trade(CFG, lambda k: -19.75 if k > 60 else 0).net_usd == -300 - 3.75 - 3.66


def test_no_stop_version_holds_through_a_big_drop():
    t = full_trade(dip_config(Config(), stop=False), lambda k: -90 if k < 600 else 10)
    assert t.outcome is Outcome.TIMEOUT and t.net_usd > 0


def test_future_never_changes_the_past():
    bars = chart(DAYS, up_then_drop(DAYS))
    want = [ts for ts, _ in signals(bars)]
    assert want
    for cut in range(10, len(bars), 7):
        broken = bars[:cut] + [replace_price(b, b.close * 2) for b in bars[cut:]]
        got = [ts for ts, _ in signals(broken) if ts <= bars[cut - 1].ts]
        assert got == [ts for ts in want if ts <= bars[cut - 1].ts]


# ---- fake data ----

def test_runs_on_fake_data_and_baseline_agrees(fake_bars):
    cfg = replace(CFG, dip_rsi=60.0, dip_warmup_days=2)  # loose, so a short sample has trades
    trades = backtest(fake_bars, [DipBuyStrategy(cfg)], cfg).trades
    assert trades
    market = FastMarket(fake_bars, cfg)
    index = {b.ts + timedelta(minutes=1): i for i, b in enumerate(fake_bars)}
    for t in trades:
        i = index[t.alert_at]
        assert market.net(i, t.side) == t.net_usd == simulate_one(fake_bars, i, t.side, cfg).net_usd
    b = random_baseline(fake_bars, trades, cfg, 20, market=market, pool_filter=is_dip_night)
    assert b is not None


@pytest.mark.parametrize("d, h, m, ok", [
    (date(2024, 5, 7), 18, 1, True),
    (date(2024, 5, 7), 18, 2, False),
    (date(2024, 5, 10), 18, 1, False),  # Friday
    (date(2024, 5, 12), 18, 1, False),  # Sunday reopen
    (date(2024, 6, 18), 18, 1, False),  # holiday tomorrow
    (date(2024, 12, 23), 18, 1, False),  # half day tomorrow
])
def test_random_nights_are_comparable_nights(d, h, m, ok):
    assert is_dip_night(at(d, h, m)) is ok
