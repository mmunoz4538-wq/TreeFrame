"""Would random entries have done just as well?

Each real trade is replaced by one at a RANDOM date, with the same side, the same half-hour of
the evening, the same bracket and the same costs. Repeat many times and see how often luck
matches the strategy.

Why a random date and not the same evening? The strategy goes long after price has started
rising. Random longs from earlier that evening would get that rise for free, using knowledge
nobody had yet.
"""

import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from .clock import et_time, session_date
from .config import Config
from .engine import make_alert
from .models import MINUTE, Bar, Setup, Side, Trade
from .risk import RiskLimits
from .simulator import Simulator


@dataclass(frozen=True)
class BaselineResult:
    runs: int
    mean_avg: float
    mean_win_rate: float
    p_value: float  # share of random runs that did at least as well


def simulate_one(bars: Sequence[Bar], i: int, side: Side, cfg: Config) -> Trade | None:
    """Take a trade at the close of bar i, through the real simulator."""
    sim = Simulator(cfg)
    now = bars[i].ts + MINUTE
    sim.submit(make_alert(Setup(side, bars[i].close, "random"), now, bars[i].contract, cfg))
    for j in range(i + 1, len(bars)):
        if trade := sim.on_bar(bars[j]):
            return trade
        if not sim.busy:
            return None
    return None


def bucket(ts: datetime) -> tuple[int, int]:
    t = et_time(ts)
    return t.hour, t.minute // 30


def random_baseline(bars: Sequence[Bar], trades: Sequence[Trade], cfg: Config, runs: int = 500,
                    seed: int = 11, alerts_from: date | None = None) -> BaselineResult | None:
    if not trades:
        return None
    risk, pool = RiskLimits(cfg), defaultdict(list)
    for i, b in enumerate(bars):
        now = b.ts + MINUTE
        if risk.in_window(now) and (alerts_from is None or session_date(now) >= alerts_from):
            pool[bucket(now)].append(i)

    rng, cache = random.Random(seed), {}
    real_avg = sum(t.net_usd for t in trades) / len(trades)
    avgs, wins, total = [], 0, 0
    for _ in range(runs):
        pnl = []
        for t in trades:
            options = pool[bucket(t.alert_at)]
            for _attempt in range(50):
                key = (rng.choice(options), t.side)
                if key not in cache:
                    r = simulate_one(bars, key[0], t.side, cfg)
                    cache[key] = r.net_usd if r else None
                if cache[key] is not None:
                    pnl.append(cache[key])
                    break
        if not pnl:
            continue
        avgs.append(sum(pnl) / len(pnl))
        wins += sum(x > 0 for x in pnl)
        total += len(pnl)
    if not avgs:
        return None
    p = (1 + sum(a >= real_avg for a in avgs)) / (len(avgs) + 1)
    return BaselineResult(len(avgs), sum(avgs) / len(avgs), wins / total, p)
