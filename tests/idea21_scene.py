"""Hand-made evenings for idea 21, as 5m candles (turned into 1m candles by entry_a_scene.ones)."""

from datetime import timedelta

from entry_a_scene import EVENING, after, day_before, flat, ones

from treeframe.models import Bar

# A zone at 4996 to 4999 (swing low on candle 3, confirmed after candle 6), touched on candle 8
# (6:40 PM), bounced 12.5+ points by candle 10, so the alert is at 6:55 PM with a limit of 4999.
ZONE_SCENE = [
    (5000, 5000.5, 4999.5, 5000.25, 300), (5000.25, 5000.5, 4999.5, 5000, 300),
    (5000, 5000.5, 4999.5, 5000.25, 300),
    (5000.25, 5000.5, 4996, 4999.75, 300),  # 3: swing low
    (4999.75, 5000.25, 4999, 5000, 300), (5000, 5000.5, 4999.5, 5000.25, 300),
    (5000.25, 5000.75, 4999.5, 5000.5, 300),  # 6: zone confirmed
    (5000.5, 5004.25, 5000.25, 5004, 300),
    (5004, 5004.25, 4998, 4999, 300),  # 8: touch at 6:40 PM
    (4999, 5007.25, 4998.5, 5007, 300),
    (5007, 5013.5, 5006.75, 5013.25, 300),  # 10: bounce done (5013.5 >= 4998 + 12.5)
]
ALERT = EVENING + timedelta(minutes=55)
ZONE_TOP = 4999.0


def evening(spec=None, tail=None, before=None, contract="X"):
    """1m candles: a candle from the session before, the 5m spec, then a 1m tail."""
    spec = ZONE_SCENE if spec is None else spec
    end = EVENING + timedelta(minutes=5 * len(spec))
    return ((day_before(contract) if before is None else before)
            + ones([Bar(EVENING + timedelta(minutes=5 * i), *x, contract)
                    for i, x in enumerate(spec)])
            + after(tail if tail is not None else flat(5013, 10), end, contract))


def rest(price, minutes):
    """Quiet 5m candles that touch nothing, as 5m specs."""
    return [(price, price + 0.25, price - 0.25, price, 100)] * (minutes // 5)


DIP = [(5013, 5013, 4998.75, 5001)]  # a 1m candle one tick below the zone top: fills
