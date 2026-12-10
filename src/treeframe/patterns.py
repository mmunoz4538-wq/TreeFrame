"""1-minute bullish candlestick triggers. Bearish versions come from the mirrored chart.

Each returns the lowest low of the pattern if it matched, otherwise None.
"""

from .models import Bar


def engulfing(bars: list[Bar], min_body: float, tick: float) -> float | None:
    """A down candle, then an up candle whose body covers it."""
    if len(bars) < 2:
        return None
    prev, cur = bars[-2:]
    ok = (
        prev.close < prev.open
        and cur.open <= prev.close + tick
        and cur.close > prev.open
        and cur.close - cur.open >= min_body
    )
    return min(prev.low, cur.low) if ok else None


def hammer(bars: list[Bar], min_range: float, tick: float) -> float | None:
    """Long lower wick and a close in the top third: sellers pushed down and got rejected."""
    if not bars:
        return None
    b = bars[-1]
    rng = b.high - b.low
    lower_wick = min(b.open, b.close) - b.low
    ok = (
        rng >= min_range
        and lower_wick >= 2 * max(abs(b.close - b.open), tick)
        and b.close >= b.high - rng / 3
    )
    return b.low if ok else None


def inside_break(bars: list[Bar]) -> float | None:
    """A candle that fits inside the one before it, then a close above both."""
    if len(bars) < 3:
        return None
    mother, inside, cur = bars[-3:]
    ok = inside.high <= mother.high and inside.low >= mother.low and cur.close > mother.high
    return min(mother.low, cur.low) if ok else None
