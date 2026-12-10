"""Decides whether a setup may become an alert."""

from collections import Counter
from datetime import date, datetime, timedelta

from .clock import et_time, session_date
from .config import Config


class RiskLimits:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.count: Counter[date] = Counter()

    def in_window(self, ts: datetime) -> bool:
        return self.cfg.window_start <= et_time(ts) <= self.cfg.window_end

    def allow(self, now: datetime, busy: bool, last_exit: datetime | None) -> bool:
        if busy or not self.in_window(now):
            return False
        if last_exit and now - last_exit < timedelta(minutes=self.cfg.cooldown_min):
            return False
        return self.count[session_date(now)] < self.cfg.max_alerts_per_session

    def record(self, now: datetime) -> None:
        self.count[session_date(now)] += 1
