"""Plain data objects shared by every layer."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import IntEnum, StrEnum

MINUTE = timedelta(minutes=1)


class Side(IntEnum):
    LONG = 1
    SHORT = -1


class Outcome(StrEnum):
    TARGET = "target"
    STOP = "stop"
    EARLY = "early"  # took profit on a reversal warning
    TIMEOUT = "timeout"  # max hold time, session end, or contract roll


class AlertStatus(StrEnum):
    PENDING = "pending"
    FILLED = "filled"
    NOT_FILLED = "not_filled"  # expired or price ran away before a human could act


@dataclass(frozen=True, slots=True)
class Bar:
    """A CLOSED candle. `ts` is its OPEN time in UTC."""

    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    contract: str = ""

    def mirrored(self) -> "Bar":
        """Flip the chart upside down, so short logic is exactly the long logic."""
        return Bar(self.ts, -self.open, -self.low, -self.high, -self.close,
                   self.volume, self.contract)


@dataclass(frozen=True, slots=True)
class Zone:
    low: float
    high: float


@dataclass(frozen=True, slots=True)
class Setup:
    """What a strategy saw. It knows nothing about risk limits or money."""

    side: Side
    price: float
    reason: str


@dataclass(slots=True)
class Alert:
    id: str
    side: Side
    created_at: datetime
    expires_at: datetime
    session: date
    entry: float
    stop: float
    target: float
    reason: str
    contract: str = ""
    status: AlertStatus = AlertStatus.PENDING


@dataclass(frozen=True, slots=True)
class Trade:
    """Simulated result of one alert."""

    alert_id: str
    side: Side
    session: date
    alert_at: datetime
    entry_ts: datetime
    entry: float
    exit_ts: datetime
    exit: float
    outcome: Outcome
    ambiguous: bool  # one candle touched both stop and target, so counted as a loss
    net_usd: float
    reason: str
