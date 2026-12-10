"""FAKE data: a pure random walk with no edge in it, by construction.

It is a negative control. A trustworthy backtester should find NOTHING here, so an "edge" on
this data means there is a bug. Dated 2001, before MES existed, so it can't pass for real data.
"""

from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd

from ..clock import ET
from .base import FAKE_PREFIX, validate

STEPS = 12  # price moves inside each minute, giving realistic highs and lows


def make(sessions: int = 120, seed: int = 42, start: date = date(2001, 1, 8)) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    price, frames, day = 5000.0, [], start
    for _ in range(sessions):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        first = datetime.combine(day - timedelta(days=1), time(18), tzinfo=ET)
        ts = pd.date_range(pd.Timestamp(first).tz_convert("UTC"), periods=23 * 60, freq="min")
        hour = ts.tz_convert(ET).hour.to_numpy()
        busy = (hour >= 9) & (hour < 16)
        vol = np.where(busy, 2.2, 1.0) * rng.lognormal(0, 0.35, len(ts))
        steps = rng.standard_normal((len(ts), STEPS)) * (vol / np.sqrt(STEPS))[:, None]
        path = price + np.cumsum(steps.ravel())
        price = path[-1]
        grid = np.round(path.reshape(len(ts), STEPS) * 4) / 4
        frames.append(pd.DataFrame({
            "ts": ts, "open": grid[:, 0], "high": grid.max(1), "low": grid.min(1),
            "close": grid[:, -1],
            "volume": rng.poisson(np.where(busy, 1500, 150)),
        }))
        day += timedelta(days=1)
    df = pd.concat(frames, ignore_index=True)
    df["contract"] = f"{FAKE_PREFIX}-MES"
    return validate(df)
