"""Early exit: take profit when momentum or a candle says the move is ending.

This copies what Marco does by hand. While a trade is at least `early_min_pts` in profit, leave
at the next candle's open if EITHER of these shows up on a closed 1m candle:

- Candle: a reversal pattern against the trade (the same three patterns V1 uses to enter)
- Momentum: MACD crosses its signal line against the trade
"""

from collections import deque
from collections.abc import Iterable

from . import patterns
from .config import Config
from .indicators import Macd
from .models import MINUTE, Bar, Side


class ReversalSignals:
    """Updated once per closed candle. `against(side)` says if that candle warns that side."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.contract = None
        self.flags = {Side.LONG: False, Side.SHORT: False}

    def _reset(self) -> None:
        self.macd, self.signal = Macd(self.cfg.macd_fast, self.cfg.macd_slow), None
        self.was_above: bool | None = None
        self.recent: deque[Bar] = deque(maxlen=3)

    def update(self, bar: Bar) -> None:
        if bar.contract != self.contract:
            self._reset()
            self.contract = bar.contract
        if self.recent and bar.ts - self.recent[-1].ts != MINUTE:
            self.recent.clear()
        self.recent.append(bar)

        crossed_up, crossed_down = self._macd_cross(bar.close)
        bars = list(self.recent)
        bullish = self._pattern(bars)
        bearish = self._pattern([b.mirrored() for b in bars])
        self.flags = {Side.LONG: bearish or crossed_down, Side.SHORT: bullish or crossed_up}

    def against(self, side: Side) -> bool:
        return self.flags[side]

    def _macd_cross(self, close: float) -> tuple[bool, bool]:
        self.macd.update(close)
        m = self.macd.value
        if m is None:
            return False, False
        alpha = 2 / (self.cfg.macd_signal + 1)
        self.signal = m if self.signal is None else self.signal + alpha * (m - self.signal)
        above, before = m > self.signal, self.was_above
        self.was_above = above
        if before is None:
            return False, False
        return above and not before, before and not above

    def _pattern(self, bars: list[Bar]) -> bool:
        c = self.cfg
        return (
            patterns.engulfing(bars, c.engulf_min_body, c.tick) is not None
            or patterns.hammer(bars, c.hammer_min_range, c.tick) is not None
            or patterns.inside_break(bars) is not None
        )


class RecordedSignals:
    """Signals worked out once and replayed, for simulating trades that start mid-chart."""

    def __init__(self, bars: Iterable[Bar], cfg: Config):
        live = ReversalSignals(cfg)
        self.by_time: dict = {}
        for b in bars:
            live.update(b)
            self.by_time[b.ts] = live.flags
        self.flags = {Side.LONG: False, Side.SHORT: False}

    def update(self, bar: Bar) -> None:
        self.flags = self.by_time[bar.ts]

    def against(self, side: Side) -> bool:
        return self.flags[side]
