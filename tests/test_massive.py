from datetime import date, timedelta

import pandas as pd
import pytest

from treeframe.cli import main
from treeframe.data.base import DataError
from treeframe.data.massive_source import MassiveSource, contracts, stitch, third_friday


class Reply:
    def __init__(self, body=None, status=200):
        self.body, self.status_code = body or {}, status

    def json(self):
        return self.body


class FakeHttp:
    """Stands in for the real API, so tests need no key."""

    def __init__(self, *replies):
        self.replies, self.urls = list(replies), []

    def get(self, url, **kw):
        assert kw["allow_redirects"] is False
        self.urls.append(url)
        return self.replies.pop(0)


def candle(ts, volume=10):
    return {"window_start": pd.Timestamp(ts, tz="UTC").value, "open": 5000, "high": 5001,
            "low": 4999, "close": 5000.5, "volume": volume, "ticker": "x"}


def source(*replies):
    waits = []
    http = FakeHttp(*replies)
    s = MassiveSource(date(2026, 1, 5), date(2026, 1, 7), http, waits.append)
    return s, http, waits


def test_third_friday():
    assert third_friday(2026, 12) == date(2026, 12, 18)
    assert third_friday(2026, 3) == date(2026, 3, 20)


def test_contract_list():
    got = contracts(date(2024, 12, 10), date(2026, 12, 9))
    names = [t for t, _, _ in got]
    assert names == ["MESZ4", "MESH5", "MESM5", "MESU5", "MESZ5", "MESH6", "MESM6", "MESU6",
                     "MESZ6", "MESH7"]
    assert got[0][1] == date(2024, 12, 10) and got[-1][2] == date(2026, 12, 9)
    for (_, _, end), (_, nxt, _) in zip(got, got[1:], strict=False):
        assert nxt <= end  # windows overlap, no hole between contracts


def frame(contract, volumes):
    """One candle per session, at 19:00 New York time."""
    t0 = pd.Timestamp("2026-03-10", tz="UTC")
    return pd.DataFrame([
        {"ts": t0 + timedelta(days=d), "open": 1, "high": 1, "low": 1, "close": 1,
         "volume": v, "contract": contract} for d, v in volumes.items()])


def test_roll_happens_the_session_after_volume_moves():
    old = frame("OLD", {0: 100, 1: 90, 2: 40, 3: 30})
    new = frame("NEW", {0: 1, 1: 20, 2: 80, 3: 99})
    # Session 0 is dropped (no history). Volume moves in session 2, so session 3 uses NEW.
    assert stitch([old, new]).contract.tolist() == ["OLD", "OLD", "NEW"]


def test_roll_never_switches_back():
    old, new = frame("OLD", {0: 1, 1: 99, 2: 99}), frame("NEW", {0: 100, 1: 5, 2: 5})
    assert stitch([old, new]).contract.tolist() == ["NEW", "NEW"]


def test_pages_are_joined():
    s, http, waits = source(
        Reply({"results": [candle("2026-01-06 00:00")],
               "next_url": "https://api.massive.com/page2"}),
        Reply({"results": [candle("2026-01-07 00:00")]}))
    df = s.load()
    assert len(http.urls) == 2 and len(waits) == 1
    assert df.contract.tolist() == ["MESH6"]
    assert str(df.ts[0]) == "2026-01-07 00:00:00+00:00"


@pytest.mark.parametrize("url", ["https://evil.example/x", "http://api.massive.com/x"])
def test_key_is_never_sent_elsewhere(url):
    s, http, _ = source(Reply({"results": [candle("2026-01-06 00:00")], "next_url": url}))
    with pytest.raises(DataError, match="unexpected address"):
        s.load()
    assert len(http.urls) == 1


def test_rate_limit_waits_then_retries():
    s, _, waits = source(Reply(status=429), Reply({"results": [
        candle("2026-01-06 00:00"), candle("2026-01-07 00:00")]}))
    assert len(s.load()) == 1 and 60 in waits


@pytest.mark.parametrize("status", [401, 403, 400])
def test_refusals_are_clean_errors(status):
    with pytest.raises(DataError):
        source(Reply(status=status))[0].load()


def test_empty_contract_is_an_error():
    with pytest.raises(DataError, match="no candles"):
        source(Reply({"results": []}))[0].load()


def test_missing_key_is_a_clean_error(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("MASSIVE_API_KEY", "")
    assert main(["fetch", "--out", str(tmp_path / "x.csv")]) == 1
    assert "MASSIVE_API_KEY" in capsys.readouterr().err
