"""Entry A (idea 18, ENTRY_A.md) and its looser version (idea 20, IDEA_20.md).

Signals use closed 5m candles. The limit order and exits use 1m candles. Rule numbers in the
comments match ENTRY_A.md. Alerts only: nothing here places an order.
"""

import hashlib
import json
import random
import subprocess
from collections import Counter, defaultdict, deque
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from math import sqrt
from pathlib import Path

import pandas as pd

from .candles import Aggregator
from .clock import ET, et_time, session_date
from .data.base import DataError, is_fake, to_bars, validate
from .indicators import Rsi, SupportZones
from .metrics import summarize
from .models import MINUTE, Bar, Outcome, Side, Trade

FIVE = timedelta(minutes=5)
EVENING = time(18, 0)
HOLDOUT_START = date(2026, 7, 20)
IDEA_COUNT = 18
P_LIMIT = 0.05 / IDEA_COUNT
PATTERN_ORDER = ("morning star", "three white soldiers", "hammer", "bullish harami")


@dataclass(frozen=True)
class EntryAConfig:
    contracts: int = 10  # rule 16
    stop_pts: float = 5.0  # rule 13
    target_pts: float = 12.5  # rule 14
    tick: float = 0.25
    point_value: float = 5.0
    commission_rt: float = 1.22  # rule 17
    slippage_ticks: int = 1
    target_through_ticks: int = 1
    fill_through_ticks: int = 1  # rule 12
    delay_min: int = 1  # rule 12
    last_fill_start_min: int = 24  # B11: the candle must close within 25 minutes
    hold_min: int = 30  # rule 15
    max_alerts: int = 3  # rule 18
    cooldown_min: int = 10  # rule 18
    first_setup: time = time(19, 30)  # rule 1, B4
    last_alert: time = time(23, 30)  # rule 1, B4
    band_sd: float = 3.0  # rule 2
    bounce_pts: float = 15.0  # rule 4
    bounce_bars: int = 6  # rule 4
    proven_bounces: int = 2  # rule 5
    rsi_len: int = 14  # rule 7
    rsi_below: float | None = 20.0  # rule 7. None: no RSI rule, and RSI isn't computed
    vol_recent: int = 6  # rule 8
    vol_prior: int = 12  # rule 8
    push_pts: float = 12.5  # rule 9
    fvg_bars: int = 6  # rule 9
    swing_k: int = 3  # rule 2: V1 zones
    zone_min_pts: float = 1.0
    zone_max_pts: float = 3.0
    zone_life_bars: int = 276
    runs: int = 5000  # B1
    min_trades: int = 100
    idea: int = 18
    scored_ideas: int = 18  # the pass bar is 5% split over this many

    @property
    def p_limit(self) -> float:
        return 0.05 / self.scored_ideas

    @property
    def prefix(self) -> str:
        return "entry_a" if self.idea == 18 else f"idea{self.idea}"

    @property
    def slip(self) -> float:
        return self.slippage_ticks * self.tick

    def net(self, entry: float, exit_price: float) -> float:
        usd = (exit_price - entry) * self.point_value * self.contracts
        return round(usd - self.commission_rt * self.contracts, 2)


def idea_20() -> "EntryAConfig":
    """IDEA_20.md: one bounce, second touch on, no RSI. Everything else as idea 18."""
    from .report import IDEAS_TESTED

    # 5% split over the scored ideas, counting this one. At least 19; stricter if more were scored
    # first (audit 07, problem 2), never easier.
    scored = max(19, IDEAS_TESTED + 1)
    return replace(EntryAConfig(), idea=20, scored_ideas=scored, proven_bounces=1, rsi_below=None)


IDEAS = {18: EntryAConfig, 20: idea_20}


def evening(bar: Bar) -> bool:
    return et_time(bar.ts) >= EVENING


def by_last_alert(ts: datetime, c: "EntryAConfig") -> bool:
    """B4: at or before 11:30 PM of the evening that `ts` belongs to. Compares the full date
    and time, so a candle closing at midnight is too late (audit 04)."""
    evening_day = session_date(ts) - timedelta(days=1)
    return ts <= datetime.combine(evening_day, c.last_alert, ET)


# Patterns (definitions in ENTRY_A.md). Each takes its candles, oldest first.

def _body(b: Bar) -> float:
    return abs(b.close - b.open)


def _up(b: Bar) -> bool:
    return b.close > b.open


def _down(b: Bar) -> bool:
    return b.close < b.open


def hammer(b: Bar) -> bool:
    rng = b.high - b.low
    lower = min(b.open, b.close) - b.low
    upper = b.high - max(b.open, b.close)
    return (rng >= 2 and lower >= 2 * _body(b) and upper <= 0.1 * rng
            and b.close >= b.low + rng * 2 / 3)


def harami(a: Bar, b: Bar) -> bool:
    return (_down(a) and a.open - a.close >= 2 and _up(b)
            and b.open >= a.close and b.close <= a.open)


def morning_star(a: Bar, b: Bar, c: Bar) -> bool:
    return (_down(a) and a.open - a.close >= 2 and _body(b) <= (a.open - a.close) / 3
            and _up(c) and c.close > (a.open + a.close) / 2)


def three_white_soldiers(a: Bar, b: Bar, c: Bar) -> bool:
    bars = (a, b, c)
    if not all(_up(x) and x.close - x.open >= 1 and x.high - x.close <= (x.close - x.open) / 3
               for x in bars):
        return False
    return all(p.open <= x.open <= p.close and x.close > p.close
               for p, x in zip(bars, bars[1:], strict=False))


PATTERNS = {"morning star": (3, morning_star), "three white soldiers": (3, three_white_soldiers),
            "hammer": (1, hammer), "bullish harami": (2, harami)}


class Bands:
    """B2: VWAP and its lower band from this evening's 5m candles, current one included."""

    def __init__(self, sd: float):
        self.sd = sd
        self.v = self.pv = self.p2v = 0.0

    def update(self, b: Bar) -> float | None:
        tp = (b.high + b.low + b.close) / 3
        self.v += b.volume
        self.pv += tp * b.volume
        self.p2v += tp * tp * b.volume
        if self.v <= 0:
            return None
        vwap = self.pv / self.v
        return vwap - self.sd * sqrt(max(self.p2v / self.v - vwap * vwap, 0.0))


@dataclass
class Level:
    bounces: int = 0
    watch_low: float | None = None
    left: int = 0


@dataclass
class Waiting:
    index: int  # the pattern's last evening candle
    lowest: float
    name: str


@dataclass
class Signal:
    limit: float
    reason: str


class Signals:
    """Rules 1 to 11. Feed closed 5m candles in time order; returns a Signal at an alert."""

    def __init__(self, c: EntryAConfig):
        self.c = c
        self.contract: str | None = None
        self._new_contract()

    def _new_contract(self) -> None:
        c = self.c
        self.rsi = Rsi(c.rsi_len)  # B8: carried across evenings, restarted on a new contract
        self.zones = SupportZones(c.swing_k, c.zone_min_pts, c.zone_max_pts, c.zone_life_bars)
        self.session: date | None = None
        self._new_session()

    def _new_session(self) -> None:
        c = self.c
        self.bands = Bands(c.band_sd)
        self.band: float | None = None
        self.levels: dict = {}
        self.volume: deque[float] = deque(maxlen=c.vol_recent + c.vol_prior)
        self.recent: deque[tuple[Bar, bool, float | None]] = deque(maxlen=3)
        self.waiting: list[Waiting] = []
        self.n = 0  # evening candles so far

    def on_bar(self, b: Bar) -> Signal | None:
        if b.contract != self.contract:
            self.contract = b.contract
            self._new_contract()
        if session_date(b.ts) != self.session:
            self.session = session_date(b.ts)
            self._new_session()
        live = evening(b)
        qualifying = self._touches(b) if live else False  # uses zones confirmed BEFORE b
        self.zones.update(b)
        if live:
            alive = {self._key(z, born) for z, born in self.zones._zones}
            self.levels = {k: v for k, v in self.levels.items() if k == "band" or k in alive}
        use_rsi = self.c.rsi_below is not None  # idea 20: RSI isn't computed at all
        if use_rsi:
            self.rsi.update(b.close)
        if not live:
            return None

        self.n += 1
        self.volume.append(b.volume)
        if self.recent and b.ts - self.recent[-1][0].ts != FIVE:
            self.recent.clear()
        self.recent.append((b, qualifying, self.rsi.value if use_rsi else None))
        signal = self._fvg(b)
        self._patterns(b)
        return signal

    @staticmethod
    def _key(zone, born: int) -> tuple:
        return (zone.low, zone.high, born)

    def _touches(self, b: Bar) -> bool:
        c = self.c
        # Rule 4: bounces being watched see this candle first (it is after their touch).
        bounced = set()
        for key, lv in self.levels.items():
            if lv.watch_low is None:
                continue
            if b.high > lv.watch_low + c.bounce_pts:
                lv.bounces, lv.watch_low = lv.bounces + 1, None
                bounced.add(key)  # B5: this candle can't also be a new touch of this level
            else:
                lv.left -= 1
                if lv.left == 0:  # B5: no bounce, so the level starts over
                    lv.bounces, lv.watch_low = 0, None

        self.band = self.bands.update(b)  # B2: includes this candle
        touched = []
        if self.band is not None and et_time(b.ts) >= c.first_setup and b.low <= self.band:
            touched.append("band")  # B3: band touches only from 7:30 PM
        for zone, born in self.zones._zones:  # B7: only zones confirmed before this candle
            key = self._key(zone, born)
            if b.close < zone.low:  # B6: this candle kills the zone
                self.levels.pop(key, None)
            elif b.low <= zone.high:
                touched.append(key)

        qualifying = False
        for key in touched:
            lv = self.levels.setdefault(key, Level())
            if lv.watch_low is not None or key in bounced:
                continue  # rule 4: still waiting for the last bounce
            qualifying |= lv.bounces >= c.proven_bounces
            lv.watch_low, lv.left = b.low, c.bounce_bars
        return qualifying

    def _patterns(self, b: Bar) -> None:
        c = self.c
        if et_time(b.ts + FIVE) < c.first_setup:  # B4
            return
        vols = list(self.volume)
        if len(vols) < c.vol_recent + c.vol_prior:  # B9
            return
        if sum(vols[-c.vol_recent:]) / c.vol_recent >= sum(vols[:c.vol_prior]) / c.vol_prior:
            return  # rule 8
        for name in PATTERN_ORDER:
            size, test = PATTERNS[name]
            if len(self.recent) < size:
                continue
            group = list(self.recent)[-size:]
            if not test(*(x[0] for x in group)):
                continue
            if not any(q for _, q, _ in group):  # rule 6: includes the third touch
                continue
            if c.rsi_below is not None and not any(
                    r is not None and r < c.rsi_below for _, _, r in group):  # rule 7
                continue
            self.waiting.append(Waiting(self.n, min(x[0].low for x in group), name))

    def _fvg(self, b: Bar) -> Signal | None:
        c = self.c
        found = None
        if len(self.recent) == 3 and by_last_alert(b.ts + FIVE, c):
            first = self.recent[0][0]
            for w in sorted(self.waiting, key=lambda w: PATTERN_ORDER.index(w.name)):
                # The first FVG candle is the pattern's last or later; the third within 6.
                if self.n - 2 >= w.index and self.n <= w.index + c.fvg_bars \
                        and b.low > first.high and b.high >= w.lowest + c.push_pts:
                    found = Signal(b.low, f"Entry A: {w.name} at a proven level, FVG")
                    break
        if found:
            self.waiting = []  # B12
        else:
            self.waiting = [w for w in self.waiting if self.n < w.index + c.fvg_bars]
        return found


@dataclass
class Order:
    id: str
    at: datetime  # alert time
    limit: float
    contract: str
    session: date
    reason: str


@dataclass
class Position:
    order: Order
    entry_ts: datetime
    entry: float
    stop: float
    target: float


class LimitTrader:
    """Rules 12 to 17 and B11, one 1m candle at a time. Simulated only."""

    def __init__(self, c: EntryAConfig, count_only: bool = False):
        self.c, self.count_only = c, count_only
        self.order: Order | None = None
        self.pos: Position | None = None
        self.last_exit: datetime | None = None
        self.prev: Bar | None = None
        self.unfilled = 0
        self.fills = 0
        self.held: datetime | None = None  # B16: a counted fill, held for the longest trade

    @property
    def busy(self) -> bool:
        return self.order is not None or self.pos is not None or self.held is not None

    def submit(self, order: Order) -> None:
        if self.busy:
            raise RuntimeError("one trade at a time")
        self.order = order

    def on_bar(self, b: Bar) -> Trade | None:
        trade = None
        if self.held is not None:
            prev = self.prev
            new_day = prev and session_date(b.ts) != session_date(prev.ts)
            if new_day or (prev and b.contract != prev.contract):
                self.last_exit, self.held = prev.ts + MINUTE, None  # as a forced exit would
            elif b.ts >= self.held:
                self.last_exit, self.held = b.ts, None  # as the 30-minute time exit would
        if self.pos:
            trade = self._force_exit(b) or self._manage(b)
        elif self.order:
            trade = self._try_fill(b)
        self.prev = b
        return trade

    def _try_fill(self, b: Bar) -> Trade | None:
        o, c = self.order, self.c
        if b.ts < o.at + timedelta(minutes=c.delay_min):
            return None
        if (b.ts > o.at + timedelta(minutes=c.last_fill_start_min) or b.contract != o.contract
                or session_date(b.ts) != o.session):
            self.order, self.unfilled = None, self.unfilled + 1
            return None
        if b.low > o.limit - c.fill_through_ticks * c.tick:
            return None
        self.order = None
        self.fills += 1
        if self.count_only:  # B15: stop at the fill, never look at what came after
            self.held = b.ts + timedelta(minutes=c.hold_min)
            return None
        entry = o.limit
        self.pos = Position(o, b.ts, entry, entry - c.stop_pts, entry + c.target_pts)
        if b.low <= self.pos.stop:  # Audit 03: a stop counts, a target can't
            return self._close(b.ts + MINUTE, min(b.open, self.pos.stop) - c.slip, Outcome.STOP)
        return None

    def _manage(self, b: Bar) -> Trade | None:
        p, c = self.pos, self.c
        if b.ts >= p.entry_ts + timedelta(minutes=c.hold_min):  # rule 15
            return self._close(b.ts, b.open - c.slip, Outcome.TIMEOUT)
        hit_target = b.high - p.target >= c.target_through_ticks * c.tick
        if b.low <= p.stop:  # checked first, so a candle with both is a loss
            return self._close(b.ts + MINUTE, min(b.open, p.stop) - c.slip, Outcome.STOP,
                               hit_target)
        if hit_target:
            return self._close(b.ts + MINUTE, p.target, Outcome.TARGET)
        return None

    def _force_exit(self, b: Bar) -> Trade | None:
        prev = self.prev
        if prev is None or (session_date(b.ts) == session_date(prev.ts)
                            and b.contract == prev.contract):
            return None
        return self._close(prev.ts + MINUTE, prev.close - self.c.slip, Outcome.TIMEOUT)

    def _close(self, ts: datetime, price: float, outcome: Outcome, ambiguous=False) -> Trade:
        p = self.pos
        o = p.order
        self.pos, self.last_exit = None, ts
        return Trade(o.id, Side.LONG, o.session, o.at, p.entry_ts, p.entry, ts, price, outcome,
                     ambiguous, self.c.net(p.entry, price), o.reason)


def roll_sessions(bars: Sequence[Bar]) -> set[date]:
    """B10: sessions with no trades because the contract changed."""
    contracts: dict[date, list[str]] = {}
    for b in bars:
        seen = contracts.setdefault(session_date(b.ts), [])
        if not seen or seen[-1] != b.contract:
            seen.append(b.contract)
    skip, prev = set(), None
    for day, seen in contracts.items():
        if prev is None or len(seen) > 1 or seen[0] != prev:
            skip.add(day)
        prev = seen[0]
    return skip


@dataclass
class Result:
    alerts: list[Order] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    unfilled: int = 0
    fills: int = 0


def backtest(bars: Sequence[Bar], c: EntryAConfig, count_only: bool = False) -> Result:
    """Strictly in time order: each 1m candle first updates the open trade, then may alert."""
    skip = roll_sessions(bars)
    agg, signals, trader = Aggregator(5), Signals(c), LimitTrader(c, count_only)
    count: Counter[date] = Counter()
    result, last = Result(), None
    for bar in bars:
        if last and bar.ts <= last:
            raise ValueError("bars must move forward in time")
        last = bar.ts
        if trade := trader.on_bar(bar):
            result.trades.append(trade)
        for b5 in agg.push(bar):
            sig = signals.on_bar(b5)
            if sig is None:
                continue
            now = bar.ts + MINUTE  # when the 5m candle is known to be closed
            if not by_last_alert(now, c):
                continue  # B4, checked again: a missing minute can delay the release (recheck 04)
            day = session_date(now)
            if (day in skip or trader.busy or count[day] >= c.max_alerts
                    or (trader.last_exit and now - trader.last_exit
                        < timedelta(minutes=c.cooldown_min))):
                continue  # B12: dropped, doesn't count
            count[day] += 1
            order = Order(f"{now:%Y%m%dT%H%MZ}-A", now, sig.limit, bar.contract, day, sig.reason)
            trader.submit(order)
            result.alerts.append(order)
    result.unfilled, result.fills = trader.unfilled, trader.fills
    return result


def simulate_order(bars: Sequence[Bar], start: int, order: Order, c: EntryAConfig) -> Trade | None:
    """The same trader as the backtest, on one order. `start` is the first candle after it."""
    trader = LimitTrader(c)
    trader.submit(order)
    for b in bars[start:]:
        if trade := trader.on_bar(b):
            return trade
        if not trader.busy:
            return None
    return None


def bucket(ts: datetime) -> tuple[int, int]:
    t = et_time(ts)
    return t.hour, t.minute // 30


@dataclass(frozen=True)
class Baseline:
    runs: int
    mean_avg: float
    p_value: float
    fill_rate: float  # share of random orders that filled (report only)


def random_baseline(bars: Sequence[Bar], trades: Sequence[Trade], c: EntryAConfig,
                    seed: int = 18) -> Baseline | None:
    """B1: random 5m candles in the same half-hour, entered exactly like Entry A."""
    if not trades:
        return None
    skip, agg = roll_sessions(bars), Aggregator(5)
    options: list[tuple[int, Order]] = []
    groups: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, bar in enumerate(bars):
        for b5 in agg.push(bar):
            now = bar.ts + MINUTE
            day = session_date(now)
            if (day in skip or not evening(b5)
                    or et_time(now) < c.first_setup or not by_last_alert(now, c)):
                continue
            groups[bucket(now)].append(len(options))
            options.append((i + 1, Order("random", now, b5.low, bar.contract, day, "random")))
    cache: dict[int, float | None] = {}

    def net(k: int) -> float | None:
        if k not in cache:
            start, order = options[k]
            t = simulate_order(bars, start, order, c)
            cache[k] = t.net_usd if t else None
        return cache[k]

    for t in trades:
        if not groups.get(bucket(t.alert_at)):  # audit 04: never skip a real trade silently
            raise DataError(f"no random candles in the half-hour of trade {t.alert_id}")
    rng, real = random.Random(seed), sum(t.net_usd for t in trades) / len(trades)
    avgs, tries, fills = [], 0, 0
    for _ in range(c.runs):
        pnl = []
        for t in trades:
            choices = groups[bucket(t.alert_at)]
            for _attempt in range(50):
                tries += 1
                if (x := net(rng.choice(choices))) is not None:
                    fills += 1
                    pnl.append(x)
                    break
        if pnl:
            avgs.append(sum(pnl) / len(pnl))
    if not avgs:
        return None
    p = (1 + sum(a >= real for a in avgs)) / (len(avgs) + 1)
    return Baseline(len(avgs), sum(avgs) / len(avgs), p, fills / tries)


def score(result: Result, base: Baseline | None, c: EntryAConfig) -> tuple[str, dict]:
    trades = result.trades
    s = summarize(trades)
    pnl = sorted(t.net_usd for t in trades)
    without_best = sum(pnl[:-1]) / (len(pnl) - 1) if len(pnl) > 1 else None
    years: dict[int, list[float]] = defaultdict(list)
    for t in trades:
        years[t.session.year].append(t.net_usd)
    if s.n < c.min_trades:
        verdict = "NOT ENOUGH TRADES"
    elif (s.avg_ci[0] > 0 and base and base.p_value < c.p_limit
          and without_best is not None and without_best > 0):
        verdict = "PASS"
    else:
        verdict = "FAIL"
    numbers = {
        "alerts": len(result.alerts), "filled": s.n, "unfilled": result.unfilled,
        "win_rate": s.win_rate, "avg": s.avg, "avg_ci": list(s.avg_ci), "total": s.total,
        "avg_without_best": without_best, "outcomes": s.outcomes, "ambiguous": s.ambiguous,
        "worst": pnl[0] if pnl else None, "over_300": sum(x < -300 for x in pnl),
        "fill_rate": s.n / len(result.alerts) if result.alerts else None,
        "random": asdict(base) if base else None, "p_limit": c.p_limit,
        "by_year": {y: {"trades": len(v), "avg": sum(v) / len(v)}
                    for y, v in sorted(years.items())},
    }
    return verdict, numbers


def report(verdict: str, n: dict, data: str, idea: int = 18) -> str:
    def usd(x):
        return "n/a" if x is None else f"${x:,.2f}"

    def pct(x):
        return "n/a" if x is None else f"{x:.1%}"

    lo, hi = n["avg_ci"]
    rnd = n["random"]
    lines = [
        f"# Entry A (idea {idea}): {verdict}", "",
        f"Data: {data}. Fees and slippage included. Holdout not opened.", "",
        "| | |", "|---|---:|",
        f"| Alerts | {n['alerts']} |", f"| Filled trades | {n['filled']} |",
        f"| Win rate | {n['win_rate']:.1%} |", f"| Average per trade | {usd(n['avg'])} |",
        f"| 95% range | {usd(lo)} to {usd(hi)} |", f"| Total | {usd(n['total'])} |",
        f"| Average without the best trade | {usd(n['avg_without_best'])} |",
        f"| Worst trade | {usd(n['worst'])} |",
        f"| Trades that lost more than $300 | {n['over_300']} |",
        f"| Alerts filled | {pct(n['fill_rate'])} |",
        f"| Random orders filled | {pct(rnd and rnd['fill_rate'])} |",
        f"| Random entries, average | {usd(rnd and rnd['mean_avg'])} |",
        f"| Odds random does as well | {rnd['p_value']:.4f} (needs under {n['p_limit']:.4f}) |"
        if rnd else "| Odds random does as well | n/a |", "",
        "| Year | Trades | Average |", "|---|---:|---:|",
        *(f"| {y} | {v['trades']} | {usd(v['avg'])} |" for y, v in n["by_year"].items()), "",
        f"Outcomes: {n['outcomes']}. Candles with both stop and target: {n['ambiguous']}.",
    ]
    if verdict == "NOT ENOUGH TRADES":
        lines += ["", "Fewer than 100 filled trades. No rule is loosened to get more."]
    return "\n".join(lines) + "\n"


def load_before_holdout(path: Path, tz: str = "UTC") -> tuple[list[Bar], bool]:
    """B13: reads the dates first, then loads only rows before the holdout."""
    cut = HOLDOUT_START
    lock = Path(f"{path}.holdout.json")
    if lock.exists():
        cut = min(cut, date.fromisoformat(json.loads(lock.read_text())["holdout_start"]))
    ts = pd.to_datetime(pd.read_csv(path, usecols=["ts"]).ts)
    ts = ts.dt.tz_localize(tz) if ts.dt.tz is None else ts
    days = (ts.dt.tz_convert(ET).dt.tz_localize(None) + pd.Timedelta(hours=6)).dt.date
    if not days.is_monotonic_increasing:
        raise DataError("timestamps must be sorted")
    keep = int((days < cut).sum())
    if keep == 0:
        raise DataError(f"no data before the holdout ({cut})")
    frame = pd.read_csv(path, dtype={"contract": str}, nrows=keep)
    ts = pd.to_datetime(frame.ts)
    frame["ts"] = (ts.dt.tz_localize(tz) if ts.dt.tz is None else ts).dt.tz_convert("UTC")
    frame = validate(frame)
    return to_bars(frame), is_fake(frame)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def code_version() -> str:
    """The git commit, marked "+changes" if files differ from it."""
    root = Path(__file__).resolve().parents[2]
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                              text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                               cwd=root, capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return head + ("+changes" if dirty else "")


def _done(paths: Sequence[Path]) -> dict | None:
    for p in paths:
        if p.exists():
            return json.loads(p.read_text())
    return None


def _record(path: Path, bars: Sequence[Bar], verdict: str, numbers: dict, text: str,
            tree: str | None = None) -> str:
    return json.dumps({
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"), "verdict": verdict,
        "code": code_version(), "code_tree": tree, "data_file": path.name,
        "data_sha256": sha256(path),
        "rows_used": len(bars), "first_candle": bars[0].ts.isoformat(),
        "last_candle": bars[-1].ts.isoformat(), "numbers": numbers, "report": text},
        indent=2, default=str)


def _start(lock: Path) -> None:
    """Written before the run, so a crash part way through still counts as the one run."""
    lock.write_text(json.dumps({
        "verdict": "STARTED, NOT FINISHED", "code": code_version(),
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "report": "The run started but didn't finish. Tell Marco; don't rerun it.\n"}))


def count(path: Path, results: Path, tz: str, audited: bool, c: EntryAConfig) -> tuple[str, str]:
    """B15: alerts and fills only, once. Nothing after a fill is computed."""
    bars, fake = load_before_holdout(path, tz)
    saved = results / f"{c.prefix}_count.json"
    lock = Path(f"{path}.{c.prefix}_count.json")
    if not fake:
        if d := _done((saved, lock)):
            return d["verdict"], "This count has already run. Saved result:\n\n" + d["report"]
        if not audited:
            raise DataError("real data needs an auditor's APPROVE first. "
                            "Add --audited only after one is recorded.")
        if code_tree() is None:  # audit 07: otherwise the scored run could never match it
            raise DataError("src/ has uncommitted changes (or isn't in git). Commit first.")
        _start(lock)
    r = backtest(bars, c, count_only=True)
    verdict = "ENOUGH FILLS, SCORED RUN ALLOWED" if r.fills >= c.min_trades \
        else "NOT ENOUGH TRADES (count only)"
    label = f"{'FAKE' if fake else 'real MES'}, {bars[0].ts:%Y-%m-%d} to {bars[-1].ts:%Y-%m-%d}"
    text = (f"# Idea {c.idea} count gate: {verdict}\n\nData: {label}. Holdout not opened. "
            "No exit, profit or loss was computed.\n\n| | |\n|---|---:|\n"
            f"| Alerts | {len(r.alerts)} |\n| Filled | {r.fills} |\n"
            f"| Not filled | {r.unfilled} |\n| Needed | {c.min_trades} |\n")
    numbers = {"alerts": len(r.alerts), "fills": r.fills, "unfilled": r.unfilled}
    if not fake:
        record = _record(path, bars, verdict, numbers, text, code_tree())
        lock.write_text(record)
        results.mkdir(parents=True, exist_ok=True)
        saved.write_text(record)
    return verdict, text


def code_tree(root: Path | None = None) -> str | None:
    """B15.1 (audit 07): the code that runs is the git tree of src/treeframe, with nothing under
    src/ changed or added. None if that can't be shown. Committing results or SPEC doesn't change
    it."""
    root = root or Path(__file__).resolve().parents[2]
    try:
        tree = subprocess.run(["git", "rev-parse", "HEAD:src/treeframe"], cwd=root,
                              capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "src"], cwd=root,
                               capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return None if dirty or not tree else tree


def run(path: Path, out: Path, results: Path, tz: str, audited: bool,
        c: EntryAConfig | None = None) -> tuple[str, str]:
    c = c or EntryAConfig()
    bars, fake = load_before_holdout(path, tz)
    saved = results / f"{c.prefix}_result.json"
    # B14: a second lock beside the data file, so another --results folder can't rerun it.
    lock = Path(f"{path}.{c.prefix}_run.json")
    if not fake:
        if d := _done((saved, lock)):
            return d["verdict"], "This test has already run. Saved result:\n\n" + d["report"]
        if not audited:
            raise DataError("real data needs an auditor's APPROVE first (B14). "
                            "Add --audited only after one is recorded.")
        if c.idea != 18:  # B15: only after a count of 100+ fills, from the same code
            gate = _done((results / f"{c.prefix}_count.json",
                          Path(f"{path}.{c.prefix}_count.json")))
            if gate is None or gate["numbers"].get("fills", 0) < c.min_trades:
                raise DataError(f"idea {c.idea} needs a count of {c.min_trades}+ fills first")
            tree = code_tree()
            if tree is None or gate.get("code_tree") != tree:
                raise DataError("the code changed since the count, so it can't be scored (B15)")
            if (gate.get("data_sha256"), gate.get("rows_used")) != (sha256(path), len(bars)):
                raise DataError("the count used different data, so it can't be scored (B15)")
        _start(lock)
    result = backtest(bars, c)
    base = random_baseline(bars, result.trades, c)
    verdict, numbers = score(result, base, c)
    label = f"{'FAKE' if fake else 'real MES'}, {bars[0].ts:%Y-%m-%d} to {bars[-1].ts:%Y-%m-%d}"
    text = report(verdict, numbers, label, c.idea)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{c.prefix}_report.md").write_text(text)
    rows = [asdict(t) | {"side": t.side.name} for t in result.trades]
    pd.DataFrame(rows).to_csv(out / f"{c.prefix}_trades.csv", index=False)
    if not fake:
        record = _record(path, bars, verdict, numbers, text, code_tree())
        lock.write_text(record)
        results.mkdir(parents=True, exist_ok=True)
        saved.write_text(record)
    return verdict, text
