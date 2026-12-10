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


class Rsi:
    """Wilder's RSI: 0 to 100, how much of recent movement was upward."""

    def __init__(self, length: int):
        self.length, self.prev = length, None
        self.seed: list[float] = []
        self.gain = self.loss = 0.0
        self.value: float | None = None

    def update(self, close: float) -> None:
        if self.prev is None:
            self.prev = close
            return
        change, self.prev = close - self.prev, close
        n = self.length
        if self.value is None:
            self.seed.append(change)
            if len(self.seed) < n:
                return
            self.gain = sum(x for x in self.seed if x > 0) / n
            self.loss = -sum(x for x in self.seed if x < 0) / n
        else:
            self.gain = (self.gain * (n - 1) + max(change, 0.0)) / n
            self.loss = (self.loss * (n - 1) + max(-change, 0.0)) / n
        total = self.gain + self.loss
        self.value = 100 * self.gain / total if total else 50.0


class Macd:
    """Fast EMA minus slow EMA."""

    def __init__(self, fast: int, slow: int):
        self.a, self.b, self.slow = 2 / (fast + 1), 2 / (slow + 1), slow
        self.f = self.s = 0.0
        self.n = 0
        self.value: float | None = None

    def update(self, close: float) -> None:
        self.n += 1
        if self.n == 1:
            self.f = self.s = close
        else:
            self.f += self.a * (close - self.f)
            self.s += self.b * (close - self.s)
        if self.n >= self.slow:
            self.value = self.f - self.s
