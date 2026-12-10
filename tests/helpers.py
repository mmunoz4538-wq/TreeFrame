from datetime import UTC, date, datetime, timedelta

from treeframe.models import Alert, Bar, Outcome, Side, Trade

# 2001-01-09 00:00 UTC = 19:00 New York, inside the alert window.
T0 = datetime(2001, 1, 9, 0, 0, tzinfo=UTC)


def at(minute: int) -> datetime:
    return T0 + timedelta(minutes=minute)


def bar(minute, o, h=None, low=None, c=None, v=100, contract="X") -> Bar:
    c = o if c is None else c
    return Bar(at(minute), o, max(o, c) if h is None else h, min(o, c) if low is None else low,
               c, v, contract)


def alert(side=Side.LONG, entry=5000.0, minute=0) -> Alert:
    return Alert("a", side, at(minute), at(minute + 3), date(2001, 1, 9), entry,
                 entry - side * 6, entry + side * 12, "test", "X")


def trade(net, session=date(2001, 1, 9), minute=0, side=Side.LONG) -> Trade:
    return Trade("a", side, session, at(minute), at(minute), 5000, at(minute + 1), 5000,
                 Outcome.TARGET if net > 0 else Outcome.STOP, False, net, "test")
