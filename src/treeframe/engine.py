"""Feeds closed candles through strategy, risk limits and simulator, strictly in time order."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .clock import session_date
from .config import Config
from .models import MINUTE, Alert, Bar, Setup, Trade
from .risk import RiskLimits
from .simulator import Simulator
from .strategy import Strategy


@dataclass
class Result:
    alerts: list[Alert] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)


def make_alert(setup: Setup, now: datetime, contract: str, cfg: Config) -> Alert:
    s = setup.side
    return Alert(
        id=f"{now:%Y%m%dT%H%MZ}-{s.name}",
        side=s,
        created_at=now,
        expires_at=now + timedelta(minutes=cfg.alert_expiry_min),
        session=session_date(now),
        entry=setup.price,
        stop=setup.price - s * cfg.stop_pts,
        target=setup.price + s * cfg.target_pts,
        reason=setup.reason,
        contract=contract,
    )


class Engine:
    """One bar in, zero or one alert out. Phase 2's live loop will call `on_bar` too."""

    def __init__(self, strategies: Sequence[Strategy], cfg: Config,
                 alerts_from: date | None = None, reversal=None):
        self.strategies, self.cfg, self.alerts_from = strategies, cfg, alerts_from
        self.risk, self.sim, self.result = RiskLimits(cfg), Simulator(cfg, reversal), Result()
        self.contract: str | None = None
        self.last_ts: datetime | None = None

    def on_bar(self, bar: Bar) -> Alert | None:
        if self.last_ts and bar.ts <= self.last_ts:
            raise ValueError(f"bars must move forward in time: {bar.ts} after {self.last_ts}")
        self.last_ts = bar.ts
        if bar.contract != self.contract:
            for s in self.strategies:
                s.reset()  # old price levels mean nothing on a new contract
            self.contract = bar.contract

        # 1) Trades from EARLIER alerts see this bar first.
        if trade := self.sim.on_bar(bar):
            self.result.trades.append(trade)

        # 2) Only then may this bar, now closed, create a new alert.
        now = bar.ts + MINUTE
        setups = [x for s in self.strategies if (x := s.on_bar(bar))]
        if not setups or (self.alerts_from and session_date(now) < self.alerts_from):
            return None
        if not self.risk.allow(now, self.sim.busy, self.sim.last_exit):
            return None
        alert = make_alert(setups[0], now, bar.contract, self.cfg)
        self.risk.record(now)
        self.sim.submit(alert)
        self.result.alerts.append(alert)
        return alert


def backtest(bars: Iterable[Bar], strategies: Sequence[Strategy], cfg: Config,
             alerts_from: date | None = None, reversal=None) -> Result:
    engine = Engine(strategies, cfg, alerts_from, reversal)
    for bar in bars:
        engine.on_bar(bar)
    return engine.result
