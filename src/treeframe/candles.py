"""Build 5m and 15m candles from 1m candles, releasing each one only once it has closed."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from .models import MINUTE, Bar


class Aggregator:
    def __init__(self, minutes: int):
        self.span = timedelta(minutes=minutes)
        self.cur: Bar | None = None

    def push(self, bar: Bar) -> list[Bar]:
        """Feed one closed 1m bar and get back any higher-timeframe bars that just closed."""
        start = bar.ts - (bar.ts - datetime(2000, 1, 1, tzinfo=UTC)) % self.span
        out: list[Bar] = []
        # A missing minute at the end of a bucket: close it when the next bucket starts.
        if self.cur and start != self.cur.ts:
            out.append(self.cur)
            self.cur = None
        if self.cur is None:
            self.cur = replace(bar, ts=start)
        else:
            c = self.cur
            self.cur = Bar(c.ts, c.open, max(c.high, bar.high), min(c.low, bar.low),
                           bar.close, c.volume + bar.volume, c.contract)
        if bar.ts + MINUTE == start + self.span:
            out.append(self.cur)
            self.cur = None
        return out
