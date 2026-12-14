"""Ideas 21 (IDEA_21.md) and 22 (IDEA_22.md): buy limit at a support line after one bounce.

Idea 21 uses V1 zones and session VWAP; idea 22 uses zones only.

Signals use closed 5m candles; the order and exits use 1m candles. Rule numbers in comments match
IDEA_21.md. Alerts only: nothing here places an order.
"""

import random
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

from .candles import Aggregator
from .clock import ET, et_time, session_date
from .data.base import DataError
from .entry_a import (
    Baseline,
    _done,
    _record,
    _start,
    code_tree,
    load_before_holdout,
    report,
    roll_sessions,
    score,
    sha256,
)
from .indicators import SupportZones
from .models import MINUTE, Bar, Outcome, Side, Trade

FIVE = timedelta(minutes=5)
VWAP = "vwap"


@dataclass(frozen=True)
class Idea21Config:
    contracts: int = 10  # rule 14
    stop_pts: float = 5.0  # rule 11
    target_pts: float = 12.5  # rule 12
    tick: float = 0.25
    point_value: float = 5.0
    commission_rt: float = 1.22  # rule 15
    slippage_ticks: int = 1
    target_through_ticks: int = 1
    fill_through_ticks: int = 1  # rule 9
    delay_min: int = 1  # rule 9
    hold_min: int = 30  # rule 13
    max_alerts: int = 3  # rule 16
    cooldown_min: int = 10  # rule 16
    start: time = time(18, 0)  # rule 1
    end: time = time(2, 59)  # rule 1
    vwap_from: time = time(18, 30)  # rule 3
    bounce_pts: float = 12.5  # rule 6
    bounce_bars: int = 6  # rule 6
    swing_k: int = 3  # rule 2: V1 zones
    zone_min_pts: float = 1.0
    zone_max_pts: float = 3.0
    zone_life_bars: int = 276  # C9
    runs: int = 5000  # B1
    min_trades: int = 100
    idea: int = 21
    scored_ideas: int = 19
    use_vwap: bool = True  # idea 22: False, no VWAP level of any kind
    seed: int = 21  # random comparison

    @property
    def slip(self) -> float:
        return self.slippage_ticks * self.tick

    @property
    def p_limit(self) -> float:
        return 0.05 / self.scored_ideas

    @property
    def prefix(self) -> str:
        return f"idea{self.idea}"

    def net(self, entry: float, exit_price: float) -> float:
        usd = (exit_price - entry) * self.point_value * self.contracts
        return round(usd - self.commission_rt * self.contracts, 2)


def idea_21() -> Idea21Config:
    from .report import IDEAS_TESTED

    # 5% split over the scored ideas, counting this one: at least 19, never easier.
    return Idea21Config(scored_ideas=max(19, IDEAS_TESTED + 1))


def idea_22() -> Idea21Config:
    """IDEA_22.md: idea 21 with no VWAP level. The bar is at least 5% / 20, never easier."""
    from .report import IDEAS_TESTED

    return Idea21Config(idea=22, scored_ideas=max(20, IDEAS_TESTED + 1), use_vwap=False, seed=22)


def window(session: date, c: Idea21Config) -> tuple[datetime, datetime]:
    """Rule 1, C1: 6:00 PM the evening before the session date, to 2:59 AM on it."""
    return (datetime.combine(session - timedelta(days=1), c.start, ET),
            datetime.combine(session, c.end, ET))


def in_window(ts: datetime, c: Idea21Config) -> bool:
    first, last = window(session_date(ts), c)
    return first <= ts <= last


def limit_price(x: float, tick: float) -> float:
    """C2: nearest tick, half a tick rounds down."""
    n = x / tick
    whole = int(n)
    return (whole + (1 if n - whole > 0.5 else 0)) * tick


class Vwap:
    """Rule 2b: session VWAP from 6:00 PM, current 5m candle included."""

    def __init__(self):
        self.v = self.pv = 0.0

    def update(self, b: Bar) -> float | None:
        tp = (b.high + b.low + b.close) / 3
        self.v += b.volume
        self.pv += tp * b.volume
        return self.pv / self.v if self.v > 0 else None


@dataclass
class LevelState:
    proven: bool = False
    watch_low: float | None = None
    left: int = 0
    watch_at: datetime | None = None  # when the proving touch happened (C3)
    busy: bool = False  # its order is resting or its trade is open (C8)
    touch_from: datetime | None = None  # 16b: touches only on candles starting at or after this


@dataclass
class Order:
    id: str
    level: object
    at: datetime  # alert time
    limit: float
    active_from: datetime  # rule 9: 1 minute after the alert or the latest move
    contract: str
    session: date


@dataclass
class Position:
    order: Order
    entry_ts: datetime
    entry: float
    stop: float
    target: float


@dataclass
class Result:
    alerts: list[Order] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    unfilled: int = 0
    fills: int = 0
    waits: list[float] = field(default_factory=list)  # minutes from alert to fill (diagnostic)
    fill_hours: Counter = field(default_factory=Counter)  # New York hour of each fill


class Trader:
    """Rules 9 to 15 and C6, one 1m candle at a time. Reports what happened to its level."""

    def __init__(self, c: Idea21Config, count_only: bool = False):
        self.c, self.count_only = c, count_only
        self.order: Order | None = None
        self.pos: Position | None = None
        self.held: tuple[Order, datetime] | None = None  # count mode: (order, slot end)
        self.last_exit: datetime | None = None
        self.prev: Bar | None = None
        self.unfilled = self.fills = 0
        self.waits: list[float] = []
        self.fill_hours: Counter = Counter()
        self.events: list[tuple] = []  # ("filled"|"closed"|"cancelled", level, time)

    @property
    def busy(self) -> bool:
        return self.order is not None or self.pos is not None or self.held is not None

    def submit(self, order: Order) -> None:
        if self.busy:
            raise RuntimeError("one order or trade at a time")
        self.order = order

    def cancel(self, ts: datetime) -> None:
        if self.order:
            self.events.append(("cancelled", self.order.level, ts))
            self.order, self.unfilled = None, self.unfilled + 1

    def move(self, price: float, now: datetime) -> None:
        """Rule 9, C2: the VWAP order follows VWAP; the delay restarts if the price changes."""
        if self.order and price != self.order.limit:
            self.order.limit = price
            self.order.active_from = now + timedelta(minutes=self.c.delay_min)

    def on_bar(self, b: Bar) -> Trade | None:
        trade = None
        new_day = self.prev is not None and (session_date(b.ts) != session_date(self.prev.ts)
                                             or b.contract != self.prev.contract)
        if self.held is not None:
            order, end = self.held
            if new_day:
                self._release(order, self.prev.ts + MINUTE)
            elif b.ts >= end:
                self._release(order, b.ts)
        if self.pos:
            if new_day:
                trade = self._close(self.prev.ts + MINUTE, self.prev.close - self.c.slip,
                                    Outcome.TIMEOUT)
            else:
                trade = self._manage(b)
        elif self.order:
            trade = self._try_fill(b)
        self.prev = b
        return trade

    def _release(self, order: Order, ts: datetime) -> None:
        self.held, self.last_exit = None, ts
        self.events.append(("closed", order.level, ts))  # C7

    def _try_fill(self, b: Bar) -> Trade | None:
        o, c = self.order, self.c
        _, last = window(o.session, c)
        if (b.contract != o.contract or session_date(b.ts) != o.session
                or b.ts >= last):  # C1, C6
            self.cancel(b.ts)
            return None
        if b.ts < o.active_from or b.low > o.limit - c.fill_through_ticks * c.tick:
            return None
        self.order = None
        self.fills += 1
        self.waits.append((b.ts - o.at).total_seconds() / 60)
        self.fill_hours[et_time(b.ts).hour] += 1
        self.events.append(("filled", o.level, b.ts))
        if self.count_only:  # B15: stop at the fill, never look at what came after
            self.held = (o, b.ts + timedelta(minutes=c.hold_min))
            return None
        entry = o.limit
        self.pos = Position(o, b.ts, entry, entry - c.stop_pts, entry + c.target_pts)
        if b.low <= self.pos.stop:  # rule 9: a stop counts on the fill candle, a target can't
            return self._close(b.ts + MINUTE, min(b.open, self.pos.stop) - c.slip, Outcome.STOP)
        return None

    def _manage(self, b: Bar) -> Trade | None:
        p, c = self.pos, self.c
        if b.ts >= p.entry_ts + timedelta(minutes=c.hold_min):  # rule 13
            return self._close(b.ts, b.open - c.slip, Outcome.TIMEOUT)
        hit_target = b.high - p.target >= c.target_through_ticks * c.tick
        if b.low <= p.stop:  # rule 15: a candle with both is a loss
            return self._close(b.ts + MINUTE, min(b.open, p.stop) - c.slip, Outcome.STOP,
                               hit_target)
        if hit_target:
            return self._close(b.ts + MINUTE, p.target, Outcome.TARGET)
        return None

    def _close(self, ts: datetime, price: float, outcome: Outcome, ambiguous=False) -> Trade:
        p = self.pos
        o = p.order
        self.pos, self.last_exit = None, ts
        self.events.append(("closed", o.level, ts))
        return Trade(o.id, Side.LONG, o.session, o.at, p.entry_ts, p.entry, ts, price, outcome,
                     ambiguous, self.c.net(p.entry, price), f"idea {self.c.idea}: {_name(o.level)}")


def _name(level) -> str:
    if level == VWAP:
        return "VWAP"
    return f"zone {level[0]:.2f} to {level[1]:.2f}" if isinstance(level, tuple) else str(level)


class Engine:
    """Rules 1 to 16b. Feed 1m candles in time order."""

    def __init__(self, c: Idea21Config, skip: set[date], count_only: bool = False):
        self.c, self.skip = c, skip
        self.agg = Aggregator(5)
        self.trader = Trader(c, count_only)
        self.result = Result()
        self.contract: str | None = None
        self.count: Counter[date] = Counter()
        self.last: datetime | None = None
        self._new_contract()

    def _new_contract(self) -> None:
        c = self.c
        self.zones = SupportZones(c.swing_k, c.zone_min_pts, c.zone_max_pts, c.zone_life_bars)
        self.session: date | None = None
        self._new_session()

    def _new_session(self) -> None:
        self.vwap = Vwap()
        self.vwap_value: float | None = None
        self.levels: dict = {}
        self.pending: list = []  # 16a: proven during a cooldown, waiting (C4)

    def on_bar(self, bar: Bar) -> None:
        if self.last and bar.ts <= self.last:
            raise ValueError("bars must move forward in time")
        self.last = bar.ts
        if trade := self.trader.on_bar(bar):
            self.result.trades.append(trade)
        self._trader_events()
        for b5 in self.agg.push(bar):
            self._on_5m(b5, bar.ts + MINUTE)  # known once this 1m candle has closed
            self._trader_events()

    def _trader_events(self) -> None:
        for kind, level, ts in self.trader.events:
            lv = self.levels.get(level)
            if lv is None:
                continue
            if kind == "filled":
                lv.busy = True  # C8: no touches until the trade has closed
            elif kind == "closed":  # 16b
                lv.busy, lv.proven, lv.touch_from = False, False, ts
            else:  # C6: cancelled, so the level is unproven
                lv.busy, lv.proven = False, False
        self.trader.events.clear()

    def _on_5m(self, b: Bar, now: datetime) -> None:
        c = self.c
        if b.contract != self.contract:
            self.contract = b.contract
            self._new_contract()
        if session_date(b.ts) != self.session:
            self.session = session_date(b.ts)
            self._new_session()
        first, last = window(self.session, c)
        if not first <= b.ts <= last:  # C1: levels are tracked inside the window only
            self.zones.update(b)
            return

        self.vwap_value = v = self.vwap.update(b) if c.use_vwap else None  # idea 22: no VWAP
        before = {self._zkey(z, born): z for z, born in self.zones._zones}  # confirmed earlier
        proven_now = self._bounces(b)
        self._deaths(b, v, before)
        self._touches(b, v, before, proven_now)
        self.zones.update(b)
        alive = {self._zkey(z, born) for z, born in self.zones._zones}
        for key in [k for k in self.levels if k != VWAP and k not in alive]:
            self._kill(key, now)  # rule 2a, 10: closed below, or its day ended
        order = self.trader.order
        if order and order.level == VWAP and v is not None:
            self.trader.move(limit_price(v, c.tick), now)  # rule 9
        self._decide(proven_now, now)

    @staticmethod
    def _zkey(zone, born: int) -> tuple:
        return (zone.low, zone.high, born)

    def _bounces(self, b: Bar) -> list:
        """Rule 6, 7a: bounces being watched see this candle first (it comes after their touch)."""
        done = []
        for key, lv in self.levels.items():
            if lv.watch_low is None:
                continue
            if b.high >= lv.watch_low + self.c.bounce_pts:
                lv.proven, lv.watch_low = True, None
                done.append(key)
            else:
                lv.left -= 1
                if lv.left == 0:
                    lv.proven, lv.watch_low = False, None  # 7a
        return done

    def _deaths(self, b: Bar, v: float | None, before: dict) -> None:
        if v is not None and b.close < v and VWAP in self.levels:
            lv = self.levels[VWAP]  # 7b, rule 10: a close below VWAP resets it
            if not lv.busy or self._order_on(VWAP):
                self._reset(VWAP)
        for key, z in before.items():
            if b.close < z.low:  # 7b: the zone dies, this touch doesn't count
                self._kill(key, b.ts)

    def _order_on(self, key) -> bool:
        return self.trader.order is not None and self.trader.order.level == key

    def _reset(self, key) -> None:
        if self._order_on(key):
            self.trader.cancel(self.last)
            self._trader_events()
        lv = self.levels.get(key)
        if lv and not lv.busy:
            lv.proven, lv.watch_low = False, None

    def _kill(self, key, ts) -> None:
        if self._order_on(key):
            self.trader.cancel(ts)
            self._trader_events()
        lv = self.levels.get(key)
        if lv is None or not lv.busy:  # a traded zone's state stays until its trade closes
            self.levels.pop(key, None)
            self.pending = [p for p in self.pending if p != key]

    def _touches(self, b: Bar, v: float | None, before: dict, proven_now: list) -> None:
        touched = []
        if v is not None and _after_vwap_start(b, self.c) and b.low <= v and b.close >= v:
            touched.append(VWAP)  # rule 3, 5, 7b
        for key, z in before.items():
            if b.low <= z.high and b.close >= z.low:  # rule 4, 5, 7b
                touched.append(key)
        for key in touched:
            lv = self.levels.setdefault(key, LevelState())
            if (lv.busy or lv.watch_low is not None or key in proven_now  # rule 6, C8
                    or (lv.touch_from and b.ts < lv.touch_from)):  # 16b
                continue
            if lv.proven:
                continue  # already proven (waiting under 16a): a touch doesn't restart it
            lv.watch_low, lv.left, lv.watch_at = b.low, self.c.bounce_bars, b.ts

    def _decide(self, proven_now: list, now: datetime) -> None:
        c, t = self.c, self.trader
        cooldown_over = t.last_exit is None or now >= t.last_exit + timedelta(
            minutes=c.cooldown_min)
        # C4: levels proven during the cooldown go first, in the order they were proven.
        order_now = sorted((k for k in proven_now if k in self.levels),
                           key=lambda k: (self.levels[k].watch_at, k != VWAP,
                                          -1 if k == VWAP else k[2]))  # C3
        queue = [k for k in self.pending if k in self.levels and self.levels[k].proven]
        self.pending = []
        candidates = (queue if cooldown_over else []) + order_now
        if not cooldown_over:
            self.pending = queue + order_now  # 16a: kept, not dropped
            return
        for key in candidates:
            lv = self.levels.get(key)
            if lv is None or not lv.proven:
                continue
            day = session_date(now)
            _, last = window(day, c)
            if (t.busy or day in self.skip or self.count[day] >= c.max_alerts or now > last
                    or not in_window(now, c)):
                lv.proven = False  # 16a, C5: dropped, its proof resets
                continue
            self._alert(key, now)

    def _alert(self, key, now: datetime) -> None:
        c = self.c
        price = limit_price(self.vwap_value, c.tick) if key == VWAP else key[1]
        day = session_date(now)
        self.count[day] += 1
        order = Order(f"{now:%Y%m%dT%H%MZ}-{c.idea}", key, now, price,
                      now + timedelta(minutes=c.delay_min), self.contract, day)
        self.trader.submit(order)
        self.levels[key].busy = True
        self.result.alerts.append(order)


def _after_vwap_start(b: Bar, c: Idea21Config) -> bool:
    """Rule 3: VWAP touches only on candles starting 6:30 PM or later."""
    first, _ = window(session_date(b.ts), c)
    start = datetime.combine(first.date(), c.vwap_from, ET)
    return b.ts >= start


def backtest(bars: Sequence[Bar], c: Idea21Config, count_only: bool = False) -> Result:
    e = Engine(c, roll_sessions(bars), count_only)
    for bar in bars:
        e.on_bar(bar)
    t = e.trader
    e.result.unfilled, e.result.fills = t.unfilled, t.fills
    e.result.waits, e.result.fill_hours = t.waits, t.fill_hours
    return e.result


# Random comparison (B1 for idea 21)

def bucket(ts: datetime) -> tuple[int, int]:
    t = et_time(ts)
    return t.hour, t.minute // 30


@dataclass
class RandomOrder:
    """A random buy limit at a 5m candle's low, with idea 21's fill, cancel and exit rules."""

    start: int  # first 1m candle after the alert
    at: datetime
    limit: float
    contract: str
    session: date


def simulate_random(bars: Sequence[Bar], closes: dict[int, list[float]], r: RandomOrder,
                    c: Idea21Config) -> tuple[Trade | None, float | None]:
    """Returns the trade and the minutes it waited to fill, or (None, None) if cancelled."""
    t = Trader(c)
    t.submit(Order("random", "random", r.at, r.limit, r.at + timedelta(minutes=c.delay_min),
                   r.contract, r.session))
    for i in range(r.start, len(bars)):
        trade = t.on_bar(bars[i])
        if trade:
            return trade, t.waits[0]
        if t.order and any(x < t.order.limit for x in closes.get(i, ())):
            t.cancel(bars[i].ts)  # rule 10: a 5m candle closed below the limit
        if not t.busy:
            return None, None
    return None, None


def random_baseline(bars: Sequence[Bar], result: Result, c: Idea21Config,
                    seed: int | None = None) -> tuple[Baseline | None, dict]:
    if not result.alerts or not result.trades:
        return None, {}
    skip, agg = roll_sessions(bars), Aggregator(5)
    closes: dict[int, list[float]] = defaultdict(list)
    groups: dict[tuple[int, int], list[RandomOrder]] = defaultdict(list)
    for i, bar in enumerate(bars):
        for b5 in agg.push(bar):
            now = bar.ts + MINUTE
            closes[i].append(b5.close)
            day = session_date(now)
            first, last = window(day, c)
            if day in skip or not first <= b5.ts or not first <= now <= last:
                continue
            groups[bucket(now)].append(RandomOrder(i + 1, now, b5.low, bar.contract, day))
    # B1 (changed after audit 09): one random trade per FILLED real trade, matched on the
    # half-hour of that trade's fill.
    for t in result.trades:
        if not groups.get(bucket(t.entry_ts)):
            raise DataError(f"no random candles in the half-hour of trade {t.alert_id}'s fill")
    cache: dict[int, tuple] = {}

    def sim(r: RandomOrder):
        if id(r) not in cache:
            cache[id(r)] = simulate_random(bars, closes, r, c)
        return cache[id(r)]

    rng = random.Random(c.seed if seed is None else seed)
    real = sum(t.net_usd for t in result.trades) / len(result.trades)
    avgs, tries, fills, waits, hours = [], 0, 0, [], Counter()
    for _ in range(c.runs):
        pnl = []
        for real_trade in result.trades:
            for _attempt in range(50):
                tries += 1
                trade, wait = sim(rng.choice(groups[bucket(real_trade.entry_ts)]))
                if trade is not None:
                    fills += 1
                    pnl.append(trade.net_usd)
                    waits.append(wait)
                    hours[et_time(trade.entry_ts).hour] += 1
                    break
        if pnl:
            avgs.append(sum(pnl) / len(pnl))
    if not avgs:
        return None, {}
    p = (1 + sum(x >= real for x in avgs)) / (len(avgs) + 1)
    diag = {"random_trades_per_run": fills / len(avgs),
            "random_wait_median": float(pd.Series(waits).median()) if waits else None,
            "random_fill_hours": dict(sorted(hours.items()))}
    return Baseline(len(avgs), sum(avgs) / len(avgs), p, fills / tries), diag


# One count and at most one scored run

def count(path: Path, results: Path, tz: str, audited: bool, c: Idea21Config) -> tuple[str, str]:
    """B15: alerts and fills only, once. Nothing after a fill is computed."""
    bars, fake = load_before_holdout(path, tz)
    saved, lock = results / f"{c.prefix}_count.json", Path(f"{path}.{c.prefix}_count.json")
    if not fake:
        if d := _done((saved, lock)):
            return d["verdict"], "This count has already run. Saved result:\n\n" + d["report"]
        if not audited:
            raise DataError("real data needs an auditor's APPROVE first. "
                            "Add --audited only after one is recorded.")
        if code_tree() is None:
            raise DataError("src/ has uncommitted changes (or isn't in git). Commit first.")
        _start(lock)
    r = backtest(bars, c, count_only=True)
    verdict = ("ENOUGH FILLS, SCORED RUN ALLOWED" if r.fills >= c.min_trades
               else "NOT ENOUGH TRADES (count only)")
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


def run(path: Path, out: Path, results: Path, tz: str, audited: bool,
        c: Idea21Config) -> tuple[str, str]:
    bars, fake = load_before_holdout(path, tz)
    saved, lock = results / f"{c.prefix}_result.json", Path(f"{path}.{c.prefix}_run.json")
    if not fake:
        if d := _done((saved, lock)):
            return d["verdict"], "This test has already run. Saved result:\n\n" + d["report"]
        if not audited:
            raise DataError("real data needs an auditor's APPROVE first. "
                            "Add --audited only after one is recorded.")
        gate = _done((results / f"{c.prefix}_count.json", Path(f"{path}.{c.prefix}_count.json")))
        if gate is None or gate["numbers"].get("fills", 0) < c.min_trades:
            raise DataError(f"idea {c.idea} needs a count of {c.min_trades}+ fills first")
        tree = code_tree()
        if tree is None or gate.get("code_tree") != tree:
            raise DataError("the code changed since the count, so it can't be scored (B15)")
        if (gate.get("data_sha256"), gate.get("rows_used")) != (sha256(path), len(bars)):
            raise DataError("the count used different data, so it can't be scored (B15)")
        _start(lock)
    result = backtest(bars, c)
    base, diag = random_baseline(bars, result, c)
    verdict, numbers = score(result, base, c)
    numbers |= diag | {
        "real_wait_median": float(pd.Series(result.waits).median()) if result.waits else None,
        "real_fill_hours": dict(sorted(result.fill_hours.items()))}
    label = f"{'FAKE' if fake else 'real MES'}, {bars[0].ts:%Y-%m-%d} to {bars[-1].ts:%Y-%m-%d}"
    text = report(verdict, numbers, label, c.idea) + (
        "\nDiagnostic only. Median wait to fill, minutes: real "
        f"{numbers['real_wait_median']}, random {numbers.get('random_wait_median')}. "
        f"Fill hours (New York), real {numbers['real_fill_hours']}, random "
        f"{numbers.get('random_fill_hours')}.\n")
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
