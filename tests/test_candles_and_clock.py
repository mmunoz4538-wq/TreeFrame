from datetime import UTC, date, datetime

import pandas as pd
import pytest
from helpers import bar

from treeframe.candles import Aggregator
from treeframe.clock import session_date


@pytest.mark.parametrize("n", [5, 15])
def test_matches_pandas(fake_bars, n):
    sample = fake_bars[:1380]
    agg = Aggregator(n)
    ours = [x for b in sample for x in agg.push(b)]
    df = pd.DataFrame([(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in sample],
                      columns=["ts", "open", "high", "low", "close", "volume"]).set_index("ts")
    theirs = df.resample(f"{n}min").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    assert [(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in ours] == \
        list(theirs.itertuples(name=None))


def test_candle_is_released_only_when_closed():
    agg = Aggregator(5)
    assert [len(agg.push(bar(i, 100))) for i in range(5)] == [0, 0, 0, 0, 1]


def test_missing_last_minute():
    agg = Aggregator(5)
    for i in range(4):
        agg.push(bar(i, 100 + i))
    (done,) = agg.push(bar(5, 200))
    assert done.close == 103


@pytest.mark.parametrize("utc, expected", [
    (datetime(2026, 1, 6, 22, 59, tzinfo=UTC), date(2026, 1, 6)),  # 17:59 ET, winter
    (datetime(2026, 1, 6, 23, 0, tzinfo=UTC), date(2026, 1, 7)),   # 18:00 ET, new session
    (datetime(2026, 7, 6, 21, 59, tzinfo=UTC), date(2026, 7, 6)),  # 17:59 ET, summer
    (datetime(2026, 7, 6, 22, 0, tzinfo=UTC), date(2026, 7, 7)),   # 18:00 ET, summer
])
def test_session_boundary_handles_daylight_saving(utc, expected):
    assert session_date(utc) == expected
