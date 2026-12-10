import json
from types import SimpleNamespace

import pandas as pd
import pytest

from treeframe.cli import main
from treeframe.clock import session_date
from treeframe.data.base import DataError, is_fake, validate
from treeframe.data.csv_source import CsvSource
from treeframe.data.databento_source import DatabentoSource
from treeframe.data.synthetic import make


@pytest.fixture
def df():
    return make(sessions=1)


def break_it(df, how):
    if how == "duplicate":
        return pd.concat([df.head(1), df], ignore_index=True)
    if how == "unsorted":
        return df.iloc[::-1].reset_index(drop=True)
    if how == "no timezone":
        return df.assign(ts=df.ts.dt.tz_localize(None))
    if how == "missing column":
        return df.drop(columns="volume")
    if how == "nan":
        return df.assign(close=float("nan"))
    if how == "half minute":
        return df.assign(ts=df.ts + pd.Timedelta(seconds=30))
    if how == "empty":
        return df.head(0)
    return df.assign(high=df.low - 1)


@pytest.mark.parametrize("how", ["duplicate", "unsorted", "no timezone", "missing column", "nan",
                                 "half minute", "empty", "high below low"])
def test_bad_data_is_rejected(df, how):
    with pytest.raises(DataError):
        validate(break_it(df, how))


def test_csv_round_trip(df, tmp_path):
    df.to_csv(tmp_path / "x.csv", index=False)
    back = CsvSource(tmp_path / "x.csv").load()
    assert (back.ts == df.ts).all() and (back.close == df.close).all() and is_fake(back)


def test_csv_local_time_is_converted(tmp_path):
    (tmp_path / "x.csv").write_text(
        "ts,open,high,low,close,volume,contract\n2026-01-06 18:00,1,1,1,1,1,H\n")
    ts = CsvSource(tmp_path / "x.csv", "America/New_York").load().ts[0]
    assert str(ts) == "2026-01-06 23:00:00+00:00"


class FakeDatabento:
    """Stands in for the real client, so tests need no key and spend no money."""

    def __init__(self, df):
        raw = df.rename(columns={"ts": "ts_event"}).assign(instrument_id=123)
        raw = raw.drop(columns="contract").set_index("ts_event")
        self.metadata = SimpleNamespace(get_cost=lambda **q: 1.5)
        self.timeseries = SimpleNamespace(
            get_range=lambda **q: SimpleNamespace(to_df=lambda: raw))


def test_databento_adapter(df):
    src = DatabentoSource("2026-01-01", "2026-01-02", FakeDatabento(df))
    assert src.cost_usd() == 1.5
    assert src.load().contract.unique().tolist() == ["123"]


def test_holdout_stays_hidden_and_does_not_move(tmp_path, capsys):
    path = tmp_path / "FAKE.csv"
    args = ["backtest", "--csv", str(path), "--runs", "5", "--out", str(tmp_path / "r")]
    make(sessions=15).to_csv(path, index=False)
    assert main(args) == 0
    lock = json.loads((tmp_path / "FAKE.csv.holdout.json").read_text())
    cut = lock["holdout_start"]

    make(sessions=25).to_csv(path, index=False)  # newer data arrives
    main(args)
    trades = pd.read_csv(tmp_path / "r" / "trades_both.csv")
    assert (trades.session < cut).all()
    assert json.loads((tmp_path / "FAKE.csv.holdout.json").read_text()) == lock

    main([*args, "--unlock-holdout"])
    trades = pd.read_csv(tmp_path / "r" / "trades_both.csv")
    assert len(trades) and (trades.session >= cut).all()
    assert len(pd.read_csv(tmp_path / "r" / "experiments.csv")) == 9  # 3 runs x 3 variants
    capsys.readouterr()
    main([*args, "--unlock-holdout"])
    assert "no longer truly unseen" in capsys.readouterr().out


def test_missing_file_is_a_clean_error(capsys):
    assert main(["backtest", "--csv", "nope.csv"]) == 1
    assert "error" in capsys.readouterr().err


def test_fetch_never_spends_without_yes(monkeypatch, capsys):
    monkeypatch.setattr(DatabentoSource, "cost_usd", lambda self: 9.99)
    monkeypatch.setattr(DatabentoSource, "load", lambda self: pytest.fail("spent money"))
    args = ["fetch", "--source", "databento", "--start", "2026-01-01", "--end", "2026-02-01"]
    assert main(args) == 0
    assert "$9.99" in capsys.readouterr().out


def test_committed_sample_is_fake_and_predates_mes():
    sample = CsvSource("sample_data/FAKE_mes_1m.csv.gz").load()
    assert is_fake(sample) and session_date(sample.ts.iloc[-1]).year < 2019
