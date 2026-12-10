from pathlib import Path

import pandas as pd

from .base import validate


class CsvSource:
    """CSV or CSV.gz with: ts, open, high, low, close, volume, contract.

    `tz` is only used when the timestamps have no UTC offset of their own.
    """

    def __init__(self, path: str | Path, tz: str = "UTC"):
        self.path, self.tz = Path(path), tz

    def load(self) -> pd.DataFrame:
        df = pd.read_csv(self.path, dtype={"contract": str})
        if "ts" in df:
            ts = pd.to_datetime(df.ts)
            df["ts"] = (ts.dt.tz_localize(self.tz) if ts.dt.tz is None else ts).dt.tz_convert("UTC")
        return validate(df)
