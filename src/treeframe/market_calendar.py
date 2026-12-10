"""US stock market holidays and half days, worked out from the rules (so known in advance)."""

from datetime import date, time, timedelta
from functools import lru_cache

from dateutil.easter import easter

SPECIAL_CLOSURES = {date(2025, 1, 9)}  # day of mourning for President Carter
MON, THU = 0, 3


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _observed(d: date) -> date:
    return d + timedelta(days={5: -1, 6: 1}.get(d.weekday(), 0))


@lru_cache
def holidays(year: int) -> frozenset[date]:
    new_year = date(year, 1, 1)
    out = {
        _nth(year, 1, MON, 3),  # MLK Day
        _nth(year, 2, MON, 3),  # Presidents' Day
        easter(year) - timedelta(days=2),  # Good Friday
        _nth(year, 6, MON, 1) - timedelta(days=7),  # Memorial Day
        _observed(date(year, 7, 4)),
        _nth(year, 9, MON, 1),  # Labor Day
        _nth(year, 11, THU, 4),  # Thanksgiving
        _observed(date(year, 12, 25)),
    }
    if new_year.weekday() != 5:  # a Saturday New Year's Day is not made up on Friday
        out.add(_observed(new_year))
    if year >= 2022:
        out.add(_observed(date(year, 6, 19)))
    return frozenset(out | {d for d in SPECIAL_CLOSURES if d.year == year})


@lru_cache
def half_days(year: int) -> frozenset[date]:
    days = {_nth(year, 11, THU, 4) + timedelta(days=1), date(year, 12, 24)}
    if date(year, 7, 4).weekday() in (1, 2, 3, 4):
        days.add(date(year, 7, 3))
    return frozenset(d for d in days if d.weekday() < 5 and d not in holidays(year))


def close_time(d: date) -> time | None:
    """Stock market close in New York time, or None if it is shut."""
    if d.weekday() >= 5 or d in holidays(d.year):
        return None
    return time(13) if d in half_days(d.year) else time(16)


def is_full_day(d: date) -> bool:
    return close_time(d) == time(16)
