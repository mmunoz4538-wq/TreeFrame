"""Every tunable number lives here. Items marked ASSUMPTION are explained in SPEC.md."""

from dataclasses import asdict, dataclass
from datetime import time


@dataclass(frozen=True)
class Config:
    # Contract and trade size (your rules)
    tick: float = 0.25
    point_value: float = 5.0
    contracts: int = 10
    stop_usd: float = 300.0
    target_usd: float = 600.0

    # Costs and fills (ASSUMPTIONS: deliberately a little pessimistic)
    commission_rt: float = 1.22  # per contract, entry + exit together
    slippage_ticks: int = 1  # on market entries, stops and time exits
    target_through_ticks: int = 1  # price must trade past a limit target to count as filled
    entry_delay_min: int = 1  # time you need to read the email and act
    alert_expiry_min: int = 3
    max_chase_pts: float = 2.0  # skip if price has moved further than this from the alert
    max_hold_min: int = 240

    # Risk limits, all times are New York time
    max_alerts_per_session: int = 3  # your rule
    window_start: time = time(18, 30)  # ASSUMPTION
    window_end: time = time(23, 30)  # ASSUMPTION
    cooldown_min: int = 10  # ASSUMPTION

    # Strategy V1 (ASSUMPTIONS)
    ema_len: int = 20
    ema_slope_bars: int = 3
    swing_k: int = 3
    zone_min_pts: float = 1.0
    zone_max_pts: float = 3.0
    zone_life_bars: int = 276  # 5m bars, about one full trading day
    near_pts: float = 0.5
    engulf_min_body: float = 1.0
    hammer_min_range: float = 1.5

    # Strategy V2 (ASSUMPTIONS, fixed before its first run on real data)
    rsi_len: int = 14
    macd_fast: int = 12
    macd_slow: int = 26
    tops_within: int = 5  # candles between the RSI, MACD and price tops
    rsi_drop: float = 15.0
    max_giveback: float = 0.40
    rise_bars: int = 30  # how far back the last rise can start
    setup_bars: int = 20  # how long a pullback may take
    min_rise_pts: float = 4.0
    min_drop_pts: float = 1.0

    # Early exit (ASSUMPTIONS, fixed before its first run on real data)
    macd_signal: int = 9
    early_min_pts: float = 3.0  # $150 at 10 contracts

    # Evening dip buy (from the research report, fixed before its first run here)
    dip_rsi: float = 10.0
    dip_warmup_days: int = 20

    # Evaluation
    holdout_frac: float = 0.20
    min_trades: int = 100

    @property
    def stop_pts(self) -> float:
        return self.stop_usd / (self.point_value * self.contracts)

    @property
    def target_pts(self) -> float:
        return self.target_usd / (self.point_value * self.contracts)

    @property
    def slip_pts(self) -> float:
        return self.slippage_ticks * self.tick

    @property
    def commission_usd(self) -> float:
        return self.commission_rt * self.contracts

    @property
    def breakeven_win_rate(self) -> float:
        """Win rate needed to make $0 after costs, if every trade hits stop or target."""
        win = self.target_usd - self.commission_usd
        loss = self.stop_usd + self.commission_usd
        loss += self.slip_pts * self.point_value * self.contracts
        return loss / (win + loss)

    def as_dict(self) -> dict:
        return {k: str(v) if isinstance(v, time) else v for k, v in asdict(self).items()}
