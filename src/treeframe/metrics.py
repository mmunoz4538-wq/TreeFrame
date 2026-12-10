"""Performance numbers, with uncertainty attached."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import sqrt

import numpy as np

from .models import Trade


def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a win rate. Behaves sensibly with few trades."""
    if n == 0:
        return 0.0, 1.0
    p = wins / n
    denom = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / denom
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, mid - half), min(1.0, mid + half)


def max_drawdown(pnl: list[float]) -> float:
    """Biggest fall from a peak in closed-trade profit. Starts from $0."""
    equity = np.concatenate([[0.0], np.cumsum(pnl)])
    return float(np.max(np.maximum.accumulate(equity) - equity))


def profit_factor(pnl: list[float]) -> float:
    """Dollars won per dollar lost. Above 1 is profitable."""
    won, lost = sum(x for x in pnl if x > 0), -sum(x for x in pnl if x < 0)
    return won / lost if lost else (float("inf") if won else 0.0)


def avg_ci(trades: list[Trade], runs: int = 2000, seed: int = 7) -> tuple[float, float]:
    """95% bootstrap interval for average profit.

    Resamples whole sessions, because trades on the same evening are not independent.
    """
    by_session: dict = defaultdict(list)
    for t in trades:
        by_session[t.session].append(t.net_usd)
    groups = list(by_session.values())
    if len(groups) < 2:
        return float("-inf"), float("inf")
    totals, sizes = np.array([sum(g) for g in groups]), np.array([len(g) for g in groups])
    pick = np.random.default_rng(seed).integers(0, len(groups), (runs, len(groups)))
    lo, hi = np.percentile(totals[pick].sum(1) / sizes[pick].sum(1), [2.5, 97.5])
    return float(lo), float(hi)


@dataclass(frozen=True)
class Summary:
    n: int
    wins: int
    win_rate: float
    win_ci: tuple[float, float]
    avg: float
    avg_ci: tuple[float, float]
    total: float
    profit_factor: float
    max_drawdown: float
    outcomes: dict[str, int]
    ambiguous: int


def summarize(trades: list[Trade]) -> Summary:
    trades = sorted(trades, key=lambda t: t.exit_ts)
    pnl = [t.net_usd for t in trades]
    n, wins = len(pnl), sum(x > 0 for x in pnl)
    return Summary(
        n=n, wins=wins, win_rate=wins / n if n else 0.0, win_ci=wilson(wins, n),
        avg=sum(pnl) / n if n else 0.0, avg_ci=avg_ci(trades), total=sum(pnl),
        profit_factor=profit_factor(pnl), max_drawdown=max_drawdown(pnl),
        outcomes=dict(Counter(str(t.outcome) for t in trades)),
        ambiguous=sum(t.ambiguous for t in trades),
    )
