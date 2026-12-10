"""Evening dip buy, from the research report in the project.

After a sharp two-day drop (2-day RSI under 10 at the 4:00 PM New York close, Monday to
Thursday), buy just after the 6:00 PM reopen and leave by 3:55 PM the next day.
Skipped when the next day is a holiday or half day. Long only.
"""

from dataclasses import replace
from datetime import date, datetime, time, timedelta

from .clock import ET
from .config import Config
from .indicators import Rsi
from .market_calendar import close_time, is_full_day
from .models import Bar, Setup, Side

OPEN, REOPEN, REOPEN_END = time(9, 30), time(18), time(18, 5)


def dip_config(base: Config, *, stop: bool = True) -> Config:
    """Settings fixed before the first run on real data."""
    sized = (
        dict(contracts=3, stop_usd=300.0, target_usd=600.0)  # 20 and 40 points
        if stop
        else dict(contracts=1, stop_usd=1e6, target_usd=1e6)  # far enough to never be hit
    )
    return replace(
        base, **sized,
        entry_delay_min=0,  # the email goes out 2 hours earlier, so you are ready
        max_hold_min=21 * 60 + 54,  # 6:01 PM to 3:55 PM
        window_start=REOPEN, window_end=REOPEN_END,
    )


def is_dip_night(ts: datetime) -> bool:
    """Could a dip buy happen at this moment? Also decides which nights count as 'random'."""
    et = ts.astimezone(ET)
    return (
        et.time() == time(18, 1)
        and et.weekday() < 4
        and is_full_day(et.date())
        and is_full_day(et.date() + timedelta(days=1))
    )


class DipBuyStrategy:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.rsi, self.days = Rsi(2), 0
        self.contract, self.prev_close, self.offset = None, None, 0.0
        self.today: tuple[date, float] | None = None
        self.armed: date | None = None

    def reset(self) -> None:
        """The engine calls this on a contract roll. Daily history must survive it."""

    def on_bar(self, bar: Bar) -> Setup | None:
        # A new contract trades at a different price. Without this, every roll would look like
        # a big one-day move and could fake a dip.
        if self.contract is not None and bar.contract != self.contract:
            self.offset += bar.open - self.prev_close
        self.contract, self.prev_close = bar.contract, bar.close

        et = bar.ts.astimezone(ET)
        day, now = et.date(), et.time()
        if now < OPEN or now > REOPEN_END:
            return None
        close = close_time(day)
        if close and now < close:
            self.today = (day, bar.close - self.offset)
        elif self.today and self.today[0] == day:
            self._finish_day(day, self.today[1])
            self.today = None

        if now >= REOPEN and self.armed == day:
            self.armed = None
            return Setup(Side.LONG, bar.close,
                         f"2-day RSI {self.rsi.value:.1f}, under {self.cfg.dip_rsi:.0f}")
        return None

    def _finish_day(self, day: date, close: float) -> None:
        self.rsi.update(close)
        self.days += 1
        ready = self.days >= self.cfg.dip_warmup_days and self.rsi.value is not None
        ok = (day.weekday() < 4 and is_full_day(day) and is_full_day(day + timedelta(days=1)))
        self.armed = day if ready and ok and self.rsi.value < self.cfg.dip_rsi else None
