"""A hand-made evening that meets every Entry A rule, as 5m candles and as 1m candles."""

from datetime import UTC, datetime, timedelta

from treeframe.models import Bar

# 18:00 New York on 2001-01-08 (winter, so UTC-5). Session 2001-01-09.
EVENING = datetime(2001, 1, 8, 23, 0, tzinfo=UTC)


def candles() -> list[tuple]:
    """(open, high, low, close, volume) for each 5m candle from 18:00."""
    s = [
        (5000, 5000.5, 4999.5, 5000.25, 300), (5000.25, 5000.5, 4999.5, 5000, 300),
        (5000, 5000.5, 4999.5, 5000.25, 300),
        (5000.25, 5000.5, 4996, 4999.75, 300),  # 3: swing low, zone 4996 to 4999
        (4999.75, 5000.25, 4999, 5000, 300), (5000, 5000.5, 4999.5, 5000.25, 300),
        (5000.25, 5000.75, 4999.5, 5000.5, 300),  # 6: zone confirmed after this one
        (5000.5, 5004.25, 5000.25, 5004, 300),
        (5004, 5004.25, 4998, 4999, 300),  # 8: touch 1
        (4999, 5007.25, 4998.5, 5007, 300),
        (5007, 5013.5, 5006.75, 5013.25, 300),  # 10: bounce 1 (above 5013)
        (5013.25, 5013.5, 5007.75, 5008, 300), (5008, 5008.25, 5002.75, 5003, 300),
        (5003, 5003.25, 4997.5, 4999, 300),  # 13: touch 2
        (4999, 5015.25, 4998.75, 5015, 300),
        (5015, 5030.25, 5014.75, 5030, 300),  # 15: bounce 2 (above 5012.5)
    ]
    p = 5030.0
    for i in range(32):  # 16 to 47: drifting down, 19:20 to 21:55
        s.append((p, p + 0.25, p - 0.75, p - 0.5, 250 if i < 28 else 100))
        p -= 0.5
    s += [
        (5014, 5014.25, 5008.75, 5009, 100),  # 48: falling
        (5009, 5009.25, 5003.75, 5004, 100),  # 49: falling
        (5004, 5004.25, 4999.25, 4999.5, 100),  # 50: morning star candle 1
        (4999.5, 4999.75, 4997, 4999.25, 100),  # 51: candle 2, touch 3 (also a hammer)
        (4999.25, 5004, 4999, 5003.75, 100),  # 52: candle 3
        (5003.75, 5008, 5003.5, 5007.75, 100),
        (5007.75, 5010, 5004.5, 5009.75, 100),  # 54: FVG done, alert, limit 5004.5
    ]
    return s


def five(start=EVENING, contract="X", spec=None) -> list[Bar]:
    return [Bar(start + timedelta(minutes=5 * i), *x, contract)
            for i, x in enumerate(spec or candles())]


ALERT = EVENING + timedelta(minutes=5 * 55)  # close of candle 54, 22:35 New York
LIMIT = 5004.5


def day_before(contract="X") -> list[Bar]:
    """One candle from the previous session, so the evening isn't the data's first (B10)."""
    return [Bar(EVENING - timedelta(hours=2), 5000, 5000, 5000, 5000, 1, contract)]


def after(spec: list[tuple], start=ALERT, contract="X") -> list[Bar]:
    """1m candles from the alert on: (open, high, low, close)."""
    return [Bar(start + timedelta(minutes=i), *x, 10, contract) for i, x in enumerate(spec)]


def flat(price: float, n: int) -> list[tuple]:
    return [(price, price, price, price)] * n


def ones(bars5: list[Bar]) -> list[Bar]:
    """Each 5m candle as five 1m candles: open, down to the low, up to the high, the close."""
    out = []
    for b in bars5:
        path = [(b.open, b.low), (b.low, b.high), (b.high, b.close), (b.close, b.close),
                (b.close, b.close)]
        for k, (o, c) in enumerate(path):
            out.append(Bar(b.ts + timedelta(minutes=k), o, max(o, c), min(o, c), c,
                           b.volume / 5, b.contract))
    return out
