"""Massive.com download (free "Futures Basic" plan: 2 years of 1m candles, 8+ hours old).

Massive serves each quarterly contract separately, so this file also joins them.
"""

import os
import time
from datetime import date, timedelta
from urllib.parse import urlparse

import pandas as pd

from ..clock import session_date
from .base import DataError, validate

HOST = "api.massive.com"
MONTHS = {3: "H", 6: "M", 9: "U", 12: "Z"}
PAUSE = 12.5  # seconds between calls, because the free plan allows 5 a minute


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def contracts(start: date, end: date, root: str = "MES") -> list[tuple[str, date, date]]:
    """(ticker, from, to) for each quarterly contract. Windows overlap so rolls can be seen."""
    expiries = [third_friday(y, m) for y in range(start.year - 1, end.year + 2) for m in MONTHS]
    out = []
    for prev, exp in zip(expiries, expiries[1:], strict=False):
        lo, hi = max(start, prev - timedelta(days=15)), min(end, exp)
        if lo <= hi:
            out.append((f"{root}{MONTHS[exp.month]}{exp.year % 10}", lo, hi))
    return out


def stitch(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Join contracts, oldest first, with raw prices (no back-adjustment).

    Each session uses whichever contract traded most in the PREVIOUS session, so the choice
    never uses the future. It never switches back, and only switches between sessions.
    """
    df = pd.concat(frames, ignore_index=True)
    df["session"] = [session_date(t) for t in df.ts.dt.to_pydatetime()]
    order = {f.contract.iloc[0]: i for i, f in enumerate(frames)}
    volume = df.groupby(["session", "contract"]).volume.sum()
    sessions = sorted(df.session.unique())
    rank, chosen = 0, {}
    for prev, cur in zip(sessions, sessions[1:], strict=False):
        rank = max(rank, order[volume[prev].idxmax()])
        chosen[cur] = rank
    keep = df.session.map(chosen) == df.contract.map(order)  # first session has no "previous"
    return df[keep].drop(columns="session").sort_values("ts", ignore_index=True)


class MassiveSource:
    def __init__(self, start: date, end: date, http=None, sleep=time.sleep):
        self.start, self.end, self.sleep = start, end, sleep
        self._http, self._calls = http, 0

    @property
    def http(self):
        if self._http is None:
            import requests
            from dotenv import load_dotenv

            load_dotenv()
            key = os.environ.get("MASSIVE_API_KEY")
            if not key:
                raise DataError("set MASSIVE_API_KEY in .env")
            self._http = requests.Session()
            self._http.headers["Authorization"] = f"Bearer {key}"
        return self._http

    def _get(self, url: str, params: dict | None) -> dict:
        if urlparse(url).scheme != "https" or urlparse(url).hostname != HOST:
            raise DataError("refusing to send the API key to an unexpected address")
        for _ in range(4):
            if self._calls:
                self.sleep(PAUSE)
            self._calls += 1
            r = self.http.get(url, params=params, timeout=60, allow_redirects=False)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (401, 403):
                raise DataError(f"Massive refused the request ({r.status_code}): check your key, "
                                "and that the dates are inside your plan's history")
            if r.status_code != 429 and r.status_code < 500:
                raise DataError(f"Massive returned error {r.status_code}")
            self.sleep(60)  # too many calls, or a server problem: wait and retry
        raise DataError("Massive kept failing, try again later")

    def _contract(self, ticker: str, lo: date, hi: date) -> pd.DataFrame:
        url = f"https://{HOST}/futures/v1/aggs/{ticker}"
        params = {"resolution": "1min", "window_start.gte": str(lo),
                  "window_start.lte": str(hi), "limit": 50000, "sort": "window_start.asc"}
        rows = []
        while url:
            page = self._get(url, params)
            rows += page.get("results") or []
            url, params = page.get("next_url"), None
        if not rows:
            raise DataError(f"Massive has no candles for {ticker} from {lo} to {hi}")
        df = pd.DataFrame(rows)
        df["ts"] = pd.to_datetime(df.window_start, unit="ns", utc=True)
        df["contract"] = ticker
        cols = ["ts", "open", "high", "low", "close", "volume", "contract"]
        return df[cols].drop_duplicates("ts")

    def load(self) -> pd.DataFrame:
        frames = []
        for ticker, lo, hi in contracts(self.start, self.end):
            print(f"  {ticker}: {lo} to {hi}", flush=True)
            frames.append(self._contract(ticker, lo, hi))
        return validate(stitch(frames))
