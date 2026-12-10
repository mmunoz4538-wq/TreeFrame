"""Strategy V1: 15m trend, then 5m zone or VWAP, then 1m candlestick trigger.

`on_bar` takes one closed candle at a time. The backtest and the future live feed call the
same method, so there is no second copy of the rules that could drift.
"""

from collections import deque
from typing import Protocol

from . import patterns
from .candles import Aggregator
from .clock import session_date
from .config import Config
from .indicators import SessionVwap, SupportZones, Trend
from .models import MINUTE, Bar, Setup, Side

NAMES = {
    Side.LONG: ("bullish engulfing", "hammer", "inside-bar break up", "uptrend", "support"),
    Side.SHORT: ("bearish engulfing", "shooting star", "inside-bar break down", "downtrend",
                 "resistance"),
}


class Strategy(Protocol):
    def on_bar(self, bar: Bar) -> Setup | None: ...

    def reset(self) -> None: ...


class PullbackStrategy:
    def __init__(self, side: Side, cfg: Config):
        self.side, self.cfg = side, cfg
        self.reset()

    def reset(self) -> None:
        c = self.cfg
        self.agg5, self.agg15 = Aggregator(5), Aggregator(15)
        self.vwap = SessionVwap()
        self.trend = Trend(c.ema_len, c.ema_slope_bars)
        self.zones = SupportZones(c.swing_k, c.zone_min_pts, c.zone_max_pts, c.zone_life_bars)
        self.recent: deque[Bar] = deque(maxlen=3)

    def on_bar(self, raw: Bar) -> Setup | None:
        bar = raw if self.side is Side.LONG else raw.mirrored()
        self.vwap.update(bar, session_date(bar.ts))
        for b in self.agg15.push(bar):
            self.trend.update(b.close)
        for b in self.agg5.push(bar):
            self.zones.update(b)
        if self.recent and bar.ts - self.recent[-1].ts != MINUTE:
            self.recent.clear()  # never read a pattern across a data gap
        self.recent.append(bar)

        if not self.trend.up:
            return None
        trigger = self._trigger()
        if trigger is None:
            return None
        name, low = trigger
        level = self._level(low, bar.close)
        if level is None:
            return None
        return Setup(self.side, raw.close, f"15m {NAMES[self.side][3]}; 1m {name} at {level}")

    def _trigger(self) -> tuple[str, float] | None:
        c, bars, names = self.cfg, list(self.recent), NAMES[self.side]
        for name, low in (
            (names[0], patterns.engulfing(bars, c.engulf_min_body, c.tick)),
            (names[1], patterns.hammer(bars, c.hammer_min_range, c.tick)),
            (names[2], patterns.inside_break(bars)),
        ):
            if low is not None:
                return name, low
        return None

    def _level(self, low: float, close: float) -> str | None:
        """Did the pattern dip into a level and then close back on the right side of it?

        A wick THROUGH the level is allowed: that is the liquidity sweep and reclaim.
        """
        near = self.cfg.near_pts
        for z in reversed(self.zones.active):  # newest zone first
            if low <= z.high + near and close > z.low:
                lo, hi = sorted((z.low * self.side, z.high * self.side))
                return f"5m {NAMES[self.side][4]} zone {lo:.2f}-{hi:.2f}"
        v = self.vwap.value
        if v is not None and low <= v + near and close > v:
            return f"session VWAP {v * self.side:.2f}"
        return None
