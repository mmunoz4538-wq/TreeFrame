"""Pretends to take each alert and records what would have happened. No real orders, ever."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .clock import session_date
from .config import Config
from .models import MINUTE, Alert, AlertStatus, Bar, Outcome, Trade


@dataclass(slots=True)
class Position:
    alert: Alert
    entry_ts: datetime
    entry: float
    stop: float
    target: float


class Simulator:
    def __init__(self, cfg: Config, reversal=None):
        self.cfg = cfg
        self.reversal = reversal  # None means fixed stop and target only
        self.exit_next = False
        self.pending: Alert | None = None
        self.position: Position | None = None
        self.last_exit: datetime | None = None
        self.prev: Bar | None = None

    @property
    def busy(self) -> bool:
        return self.pending is not None or self.position is not None

    def submit(self, alert: Alert) -> None:
        if self.busy:
            raise RuntimeError("one simulated trade at a time")
        self.pending = alert

    def on_bar(self, bar: Bar) -> Trade | None:
        """Process one closed bar. Returns a Trade if a position closed on it."""
        trade = None
        if self.position:
            trade = self._force_exit_if_new_session(bar) or self._early_exit(bar)
        if self.pending:
            self._try_fill(bar)
        if self.position:
            trade = self._check_exit(bar)
        self._watch_for_reversal(bar)
        self.prev = bar
        return trade

    def _try_fill(self, bar: Bar) -> None:
        a, c = self.pending, self.cfg
        if bar.ts < a.created_at + timedelta(minutes=c.entry_delay_min):
            return
        self.pending = None
        if (
            bar.ts > a.expires_at
            or bar.contract != a.contract
            or abs(bar.open - a.entry) > c.max_chase_pts
        ):
            a.status = AlertStatus.NOT_FILLED
            return
        a.status = AlertStatus.FILLED
        entry = bar.open + a.side * c.slip_pts
        # The bracket is measured from the real fill, so dollar risk stays at $300 / $600.
        self.position = Position(a, bar.ts, entry, entry - a.side * c.stop_pts,
                                 entry + a.side * c.target_pts)

    def _check_exit(self, bar: Bar) -> Trade | None:
        p, c, s = self.position, self.cfg, self.position.alert.side
        worst, best = (bar.low, bar.high) if s > 0 else (bar.high, bar.low)
        hit_stop = s * (worst - p.stop) <= 0
        hit_target = s * (best - p.target) >= c.target_through_ticks * c.tick
        if hit_stop:  # checked first: if both were hit, count a loss
            level = min(s * bar.open, s * p.stop) * s  # a gap through the stop fills at the open
            return self._close(bar.ts + MINUTE, level - s * c.slip_pts, Outcome.STOP, hit_target)
        if hit_target:
            return self._close(bar.ts + MINUTE, p.target, Outcome.TARGET)
        if bar.ts + MINUTE - p.entry_ts >= timedelta(minutes=c.max_hold_min):
            return self._close(bar.ts + MINUTE, bar.close - s * c.slip_pts, Outcome.TIMEOUT)
        return None

    def _early_exit(self, bar: Bar) -> Trade | None:
        if not self.exit_next:
            return None
        exit_price = bar.open - self.position.alert.side * self.cfg.slip_pts
        return self._close(bar.ts, exit_price, Outcome.EARLY)

    def _watch_for_reversal(self, bar: Bar) -> None:
        """Runs after the candle closes, so the exit can only happen on the NEXT candle."""
        if self.reversal is None:
            return
        self.reversal.update(bar)
        if self.position:
            s = self.position.alert.side
            profit = s * (bar.close - self.position.entry)
            self.exit_next = profit >= self.cfg.early_min_pts and self.reversal.against(s)

    def _force_exit_if_new_session(self, bar: Bar) -> Trade | None:
        """Never hold through the daily break or a contract roll."""
        prev = self.prev
        if prev is None or (
            session_date(bar.ts) == session_date(prev.ts) and bar.contract == prev.contract
        ):
            return None
        exit_price = prev.close - self.position.alert.side * self.cfg.slip_pts
        return self._close(prev.ts + MINUTE, exit_price, Outcome.TIMEOUT)

    def _close(self, ts: datetime, price: float, outcome: Outcome, ambiguous=False) -> Trade:
        p, c = self.position, self.cfg
        a = p.alert
        net = a.side * (price - p.entry) * c.point_value * c.contracts - c.commission_usd
        self.position, self.last_exit, self.exit_next = None, ts, False
        return Trade(a.id, a.side, a.session, a.created_at, p.entry_ts, p.entry, ts, price,
                     outcome, ambiguous, round(net, 2), a.reason)
