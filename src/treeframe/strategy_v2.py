"""Strategy V2: weak pullback, from Marco's VWAP essay.

Above VWAP, price makes a high and pulls back. If sellers take back little of the last rise,
buyers are still in control, so buy when price turns up again.

With `use_momentum`, RSI and MACD must also have topped together, and RSI must have dropped
a lot while price barely fell. Running both versions shows whether RSI and MACD add anything.

Written from the LONG side. Shorts would use the upside-down chart, as in V1.
"""

from collections import deque
from dataclasses import dataclass

from .clock import session_date
from .config import Config
from .indicators import Macd, Rsi, SessionVwap
from .models import MINUTE, Bar, Setup, Side

K = 2  # a top needs this many lower candles on each side


@dataclass(slots=True)
class Candle:
    bar: Bar
    above_vwap: bool
    rsi: float | None
    macd: float | None


def is_top(values: list[float | None], i: int) -> bool:
    """Is values[i] a local top? Needs K values after it, so it is only known K candles late."""
    if i < K or i + K >= len(values):
        return False
    window = values[i - K : i + K + 1]
    if any(v is None for v in window):
        return False
    before, top, after = window[:K], window[K], window[K + 1 :]
    return all(top > v for v in before) and all(top >= v for v in after)


class WeakPullbackStrategy:
    def __init__(self, side: Side, cfg: Config, use_momentum: bool):
        self.side, self.cfg, self.use_momentum = side, cfg, use_momentum
        self.reset()

    def reset(self) -> None:
        c = self.cfg
        self.vwap, self.session = SessionVwap(), None
        self.rsi, self.macd = Rsi(c.rsi_len), Macd(c.macd_fast, c.macd_slow)
        self.candles: deque[Candle] = deque(maxlen=c.rise_bars + c.setup_bars + K + 1)
        self.used_peak = None

    def on_bar(self, raw: Bar) -> Setup | None:
        bar = raw if self.side is Side.LONG else raw.mirrored()
        session = session_date(bar.ts)
        self.vwap.update(bar, session)
        self.rsi.update(bar.close)
        self.macd.update(bar.close)
        gap = self.candles and bar.ts - self.candles[-1].bar.ts > 5 * MINUTE
        if session != self.session or gap:
            self.candles.clear()
            self.session = session
        above = self.vwap.value is not None and bar.close > self.vwap.value
        self.candles.append(Candle(bar, above, self.rsi.value, self.macd.value))

        # Cheap check first: the trigger is a close above the previous candle's high.
        if len(self.candles) < 2 or bar.close <= self.candles[-2].bar.high or not above:
            return None
        return self._check(list(self.candles), raw)

    def _check(self, cs: list[Candle], raw: Bar) -> Setup | None:
        c, last = self.cfg, len(cs) - 1
        highs = [x.bar.high for x in cs]
        peak = next((i for i in range(last - K, max(K, last - c.setup_bars) - 1, -1)
                     if is_top(highs, i)), None)
        if peak is None or cs[peak].bar.ts == self.used_peak:
            return None
        high, pullback = highs[peak], cs[peak + 1 :]
        if max(x.bar.high for x in pullback) > high:
            return None  # already broke out, so there is no pullback left to buy
        if not all(x.above_vwap for x in cs[peak:]):
            return None
        rise = high - min(x.bar.low for x in cs[max(0, peak - c.rise_bars) : peak + 1])
        drop = high - min(x.bar.low for x in pullback)
        if rise < c.min_rise_pts or drop < c.min_drop_pts or drop >= c.max_giveback * rise:
            return None
        note = ""
        if self.use_momentum:
            fall = self._rsi_fall(cs, peak)
            if fall is None or fall < c.rsi_drop:
                return None
            note = f", RSI fell {fall:.0f}"
        self.used_peak = cs[peak].bar.ts
        where, what = ("above", "dip") if self.side is Side.LONG else ("below", "bounce")
        return Setup(self.side, raw.close,
                     f"{where} VWAP; weak {what} gave back {drop / rise:.0%}{note}")

    def _rsi_fall(self, cs: list[Candle], peak: int) -> float | None:
        """Points RSI fell from its top, if RSI and MACD topped together near the price high."""
        near = self.cfg.tops_within
        rsi, macd = [x.rsi for x in cs], [x.macd for x in cs]
        spots = range(max(0, peak - near), min(len(cs), peak + near + 1))
        tops = [i for i in spots if is_top(rsi, i)]
        macd_tops = [j for j in range(len(cs)) if is_top(macd, j)]
        tops = [i for i in tops if any(abs(i - j) <= near for j in macd_tops)]
        if not tops:
            return None
        best = max(tops, key=lambda i: rsi[i])
        return rsi[best] - min(rsi[best + 1 :])
