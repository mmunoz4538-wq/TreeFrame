"""Databento download. Asks for the exact price first; `load` is what spends credit."""

import os

import pandas as pd

from .base import DataError, validate


class DatabentoSource:
    def __init__(self, start: str, end: str, client=None):
        self.query = dict(dataset="GLBX.MDP3", symbols=["MES.v.0"], stype_in="continuous",
                          schema="ohlcv-1m", start=start, end=end)
        self._client = client

    @property
    def client(self):
        if self._client is None:
            try:
                import databento
                from dotenv import load_dotenv
            except ImportError as e:
                raise DataError('run: pip install -e ".[databento]"') from e
            load_dotenv()
            key = os.environ.get("DATABENTO_API_KEY")
            if not key:
                raise DataError("set DATABENTO_API_KEY in .env")
            self._client = databento.Historical(key)
        return self._client

    def cost_usd(self) -> float:
        return float(self.client.metadata.get_cost(**self.query))

    def load(self) -> pd.DataFrame:
        df = self.client.timeseries.get_range(**self.query).to_df().reset_index()
        # MES.v.0 is the highest-volume contract, unadjusted. instrument_id changes at each
        # roll, which tells the engine to forget the old contract's price levels.
        df = df.rename(columns={"ts_event": "ts", "instrument_id": "contract"})
        df["contract"] = df.contract.astype(str)
        return validate(df)
