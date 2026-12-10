"""Indicators that update one closed candle at a time, so they cannot see the future.

All are written from the LONG point of view. Shorts use an upside-down chart.
"""

from collections import deque

from .models import Bar, Zone


class SessionVwap:
    """Average price weighted by volume since the 18:00 ET open."""

    def __init__(self):
        self.session = None
        self.pv = self.v = 0.0
        self.value: float | None = None

    def update(self, bar: Bar, session) -> None:
        if session != self.session:
            self.session, self.pv, self.v, self.value = session, 0.0, 0.0, None
        self.pv += (bar.high + bar.low + bar.close) / 3 * bar.volume
        self.v += bar.volume
        if self.v > 0:
            self.value = self.pv / self.v


class Trend:
    """Up when the close is above a rising EMA."""

    def __init__(self, length: int, slope_bars: int):
        self.length = length
        self.seed: list[float] = []
        self.history: deque[float] = deque(maxlen=slope_bars + 1)
        self.up = False

    def update(self, close: float) -> None:
        if not self.history:
            self.seed.append(close)
            if len(self.seed) == self.length:
                self.history.append(sum(self.seed) / self.length)
            return
        alpha = 2 / (self.length + 1)
        self.history.append(alpha * close + (1 - alpha) * self.history[-1])
        ready = len(self.history) == self.history.maxlen
        self.up = ready and close > self.history[-1] > self.history[0]


class SupportZones:
    """Support zones at confirmed swing lows.

    A swing low needs `k` higher lows on BOTH sides, so it is only known `k` bars later.
    Using it earlier would be look-ahead, which is a very common backtest bug.
    """

    def __init__(self, k: int, min_pts: float, max_pts: float, life: int):
        self.k, self.min_pts, self.max_pts, self.life = k, min_pts, max_pts, life
        self.window: deque[Bar] = deque(maxlen=2 * k + 1)
        self._zones: list[tuple[Zone, int]] = []
        self.n = 0

    @property
    def active(self) -> list[Zone]:
        return [z for z, _ in self._zones]

    def update(self, bar: Bar) -> None:
        self.n += 1
        # A close below the zone breaks it.
        self._zones = [(z, born) for z, born in self._zones
                       if bar.close >= z.low and self.n - born <= self.life]
        self.window.append(bar)
        if len(self.window) < self.window.maxlen:
            return
        bars = list(self.window)
        mid, before, after = bars[self.k], bars[: self.k], bars[self.k + 1 :]
        if all(mid.low < b.low for b in before) and all(mid.low <= b.low for b in after):
            wick = min(mid.open, mid.close) - mid.low
            zone = Zone(mid.low, mid.low + min(max(wick, self.min_pts), self.max_pts))
            if all(b.close >= zone.low for b in after):
                self._zones.append((zone, self.n))
