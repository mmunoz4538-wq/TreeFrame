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

import numpy as np

from .clock import et_time, session_date
from .config import Config
from .engine import make_alert
from .exits import RecordedSignals
from .models import MINUTE, Bar, Setup, Side, Trade
from .risk import RiskLimits
from .simulator import Simulator


@dataclass(frozen=True)
class BaselineResult:
    runs: int
    mean_avg: float
    mean_win_rate: float
    p_value: float  # share of random runs that did at least as well


def simulate_one(bars: Sequence[Bar], i: int, side: Side, cfg: Config,
                 reversal=None) -> Trade | None:
    """Take a trade at the close of bar i, through the real simulator."""
    sim = Simulator(cfg, reversal)
    now = bars[i].ts + MINUTE
    sim.submit(make_alert(Setup(side, bars[i].close, "random"), now, bars[i].contract, cfg))
    for j in range(i + 1, len(bars)):
        if trade := sim.on_bar(bars[j]):
            return trade
        if not sim.busy:
            return None
    return None


class FastMarket:
    """Same answer as `simulate_one`, much faster. A test checks the two always agree."""

    def __init__(self, bars: Sequence[Bar], cfg: Config,
                 recorded: RecordedSignals | None = None):
        self.cfg, self.bars, self.n = cfg, bars, len(bars)
        self.o, self.h, self.low, self.c = (
            np.array([getattr(b, k) for b in bars]) for k in ("open", "high", "low", "close"))
        self.t = np.array([b.ts.timestamp() for b in bars]) / 60  # minutes
        groups = [(session_date(b.ts), b.contract) for b in bars]
        new = np.array([i > 0 and groups[i] != groups[i - 1] for i in range(self.n)])
        starts = np.flatnonzero(new)
        # For each bar, where the next session or contract begins.
        pos = np.searchsorted(starts, np.arange(self.n), side="right")
        self.end = np.append(starts, self.n)[pos]
        self.warn = recorded and {
            s: np.array([recorded.by_time[b.ts][s] for b in bars]) for s in Side}
        self.cache: dict[tuple[int, Side], float | None] = {}

    def net(self, i: int, side: Side) -> float | None:
        key = (i, side)
        if key not in self.cache:
            self.cache[key] = self._net(i, side)
        return self.cache[key]

    def _net(self, i: int, s: Side) -> float | None:
        c, t = self.cfg, self.t
        created = t[i] + 1
        j = i + 1
        while j < self.n and t[j] < created + c.entry_delay_min:
            j += 1
        if (j >= self.n or t[j] > created + c.alert_expiry_min
                or self.bars[j].contract != self.bars[i].contract
                or abs(self.o[j] - self.c[i]) > c.max_chase_pts):
            return None
        entry = self.o[j] + s * c.slip_pts
        stop, target = entry - s * c.stop_pts, entry + s * c.target_pts
        end = int(self.end[j])
        m = min(end, j + c.max_hold_min)
        worst, best = (self.low, self.h) if s > 0 else (self.h, self.low)
        through = c.target_through_ticks * c.tick
        stopped = s * (worst[j:m] - stop) <= 0
        hit = s * (best[j:m] - target) >= through
        late = t[j:m] + 1 - t[j] >= c.max_hold_min
        done = stopped | hit | late
        if self.warn:
            # A warning on candle k means leaving at the open of candle k + 1.
            early = self.warn[s][j:m] & (s * (self.c[j:m] - entry) >= c.early_min_pts)
            k = int(early.argmax()) if early.any() else None
            if k is not None and not done[: k + 1].any() and j + k + 1 < end:
                price = self.o[j + k + 1] - s * c.slip_pts
                return self._usd(s, price, entry)
        if done.any():
            k = int(done.argmax())
            if stopped[k]:
                price = min(s * self.o[j + k], s * stop) * s - s * c.slip_pts
            elif hit[k]:
                price = target
            else:
                price = self.c[j + k] - s * c.slip_pts
        elif m == end and end < self.n:
            price = self.c[end - 1] - s * c.slip_pts
        else:
            return None  # the data ran out first
        return self._usd(s, price, entry)

    def _usd(self, s: Side, price: float, entry: float) -> float:
        c = self.cfg
        return round(float(s * (price - entry) * c.point_value * c.contracts - c.commission_usd), 2)


def bucket(ts: datetime) -> tuple[int, int]:
    t = et_time(ts)
    return t.hour, t.minute // 30


def random_baseline(bars: Sequence[Bar], trades: Sequence[Trade], cfg: Config, runs: int = 500,
                    seed: int = 11, alerts_from: date | None = None,
                    market: FastMarket | None = None,
                    pool_filter=None) -> BaselineResult | None:
    if not trades:
        return None
    market = market or FastMarket(bars, cfg)
    risk, pool = RiskLimits(cfg), defaultdict(list)
    for i, b in enumerate(bars):
        now = b.ts + MINUTE
        if not risk.in_window(now) or (alerts_from and session_date(now) < alerts_from):
            continue
        if pool_filter is None or pool_filter(now):
            pool[bucket(now)].append(i)

    rng = random.Random(seed)
    real_avg = sum(t.net_usd for t in trades) / len(trades)
    avgs, wins, total = [], 0, 0
    for _ in range(runs):
        pnl = []
        for t in trades:
            options = pool[bucket(t.alert_at)]
            if not options:
                continue
            for _attempt in range(50):
                net = market.net(rng.choice(options), t.side)
                if net is not None:
                    pnl.append(net)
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


def exit_effect(bars: Sequence[Bar], trades: Sequence[Trade], market: FastMarket,
                runs: int = 2000, seed: int = 7) -> tuple[float, float, float] | None:
    """Average dollars per trade gained by the early exit on EXACTLY the same entries.

    Returns (average, low, high), with a 95% interval that resamples whole sessions.
    """
    index = {b.ts + MINUTE: i for i, b in enumerate(bars)}
    diffs = defaultdict(list)
    for t in trades:
        early = market.net(index[t.alert_at], t.side)
        if early is not None:
            diffs[t.session].append(early - t.net_usd)
    if len(diffs) < 2:
        return None
    sums = np.array([sum(d) for d in diffs.values()])
    sizes = np.array([len(d) for d in diffs.values()])
    pick = np.random.default_rng(seed).integers(0, len(sums), (runs, len(sums)))
    lo, hi = np.percentile(sums[pick].sum(1) / sizes[pick].sum(1), [2.5, 97.5])
    return float(sums.sum() / sizes.sum()), float(lo), float(hi)
