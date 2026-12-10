"""The contract every data provider must meet, plus checks on what it returns."""

from typing import Protocol

import numpy as np
import pandas as pd

from ..models import Bar

COLUMNS = ["ts", "open", "high", "low", "close", "volume", "contract"]
FAKE_PREFIX = "FAKE"


class HistoricalSource(Protocol):
    """Returns 1m candles with COLUMNS. `ts` is the candle OPEN time in UTC."""

    def load(self) -> pd.DataFrame: ...


class DataError(ValueError):
    pass


def validate(df: pd.DataFrame) -> pd.DataFrame:
    """Fail loudly on bad data. A silent data bug can look exactly like a trading edge."""
    if missing := [c for c in COLUMNS if c not in df]:
        raise DataError(f"missing columns: {missing}")
    if df.empty:
        raise DataError("no rows")
    if not isinstance(df.ts.dtype, pd.DatetimeTZDtype):
        raise DataError("ts must have a timezone")
    prices = df[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if not np.isfinite(prices).all() or not np.isfinite(df.volume.to_numpy(dtype=float)).all():
        raise DataError("prices and volume must be real numbers")
    if not df.ts.is_monotonic_increasing or df.ts.duplicated().any():
        raise DataError("timestamps must be sorted and unique")
    if (df.ts != df.ts.dt.floor("min")).any():
        raise DataError("timestamps must be on whole minutes")
    bad = (df.high < df[["open", "close", "low"]].max(axis=1)) | (
        df.low > df[["open", "close"]].min(axis=1)) | (df.volume < 0)
    if bad.any():
        raise DataError(f"{int(bad.sum())} impossible candles, first at {df.ts[bad].iloc[0]}")
    return df[COLUMNS].reset_index(drop=True)


def to_bars(df: pd.DataFrame) -> list[Bar]:
    ts = df.ts.dt.tz_convert("UTC").dt.to_pydatetime()
    cols = (df[c].astype(float).tolist() for c in ("open", "high", "low", "close", "volume"))
    return [Bar(*row) for row in zip(list(ts), *cols, df.contract.astype(str), strict=True)]


def is_fake(df: pd.DataFrame) -> bool:
    return bool(df.contract.astype(str).str.startswith(FAKE_PREFIX).any())
