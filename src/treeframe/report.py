"""Turns results into a readable report with a cautious verdict."""

import hashlib
import json

from .baseline import BaselineResult
from .config import Config
from .engine import Result
from .metrics import Summary, summarize
from .models import Outcome

# Every idea tested gives luck another chance, so the bar rises with each one. ADD TO THIS COUNT.
# V1 x3, V2 x2, 15/40 x3, 30/60 x3, early x3, dip x2, foreign x1, Entry A x1, ideas 21 and 22
IDEAS_TESTED = 20
P_LIMIT = 0.05 / IDEAS_TESTED


def timeout_avg(trades) -> float:
    nets = [t.net_usd for t in trades if t.outcome == Outcome.TIMEOUT]
    return sum(nets) / len(nets) if nets else 0.0


def avg_without_best(trades) -> float:
    """If one lucky trade carries the result, this shows it."""
    nets = sorted(t.net_usd for t in trades)[:-1]
    return sum(nets) / len(nets) if nets else 0.0


def verdict(s: Summary, base: BaselineResult | None, cfg: Config) -> str:
    if s.n < cfg.min_trades:
        return f"NOT ENOUGH TRADES ({s.n} of {cfg.min_trades})"
    if s.avg_ci[0] > 0 and base and base.p_value < P_LIMIT:
        return "PROMISING, NOT PROVEN: confirm on the holdout, then in forward simulation"
    return "NO EDGE SHOWN"


def build(results: dict[str, tuple[Result, BaselineResult | None]], cfg: Config, *, fake: bool,
          segment: str, sessions: int = 0,
          effects: dict | None = None) -> str:
    digest = hashlib.sha256(json.dumps(cfg.as_dict(), sort_keys=True).encode()).hexdigest()[:8]
    lines = ["# TreeFrame backtest", ""]
    if fake:
        lines += ["> **FAKE DATA.** Random numbers, not the market. "
                  "These results say nothing about trading MES.", ""]
    lines += [f"Segment: {segment} | config `{digest}`", "",
              "| | " + " | ".join(results) + " |", "|---|" + "---:|" * len(results)]
    sums = {k: summarize(r.trades) for k, (r, _) in results.items()}

    def row(label, fn):
        lines.append(f"| {label} | " + " | ".join(fn(k) for k in results) + " |")

    def base(k, fn):
        b = results[k][1]
        return fn(b) if b else "n/a"

    def ci(k):
        lo, hi = sums[k].avg_ci
        return f"{lo:,.0f} to {hi:,.0f}" if sums[k].n and abs(lo) != float("inf") else "n/a"

    row("Alerts", lambda k: str(len(results[k][0].alerts)))
    row("Alerts per session", lambda k: f"{len(results[k][0].alerts) / sessions:.2f}"
        if sessions else "n/a")
    row("Trades (filled)", lambda k: str(sums[k].n))
    row("Win rate", lambda k: f"{sums[k].win_rate:.1%}")
    row("Win rate 95% CI", lambda k: "{:.1%} to {:.1%}".format(*sums[k].win_ci))
    row("Avg profit / trade ($)", lambda k: f"{sums[k].avg:,.2f}")
    row("Avg profit 95% CI ($)", ci)
    row("Avg without best trade ($)", lambda k: f"{avg_without_best(results[k][0].trades):,.2f}")
    row("Total ($)", lambda k: f"{sums[k].total:,.0f}")
    row("Profit factor", lambda k: f"{sums[k].profit_factor:.2f}")
    row("Max drawdown ($)", lambda k: f"{sums[k].max_drawdown:,.0f}")
    row("Target / stop / early / timeout", lambda k: " / ".join(
        str(sums[k].outcomes.get(o, 0)) for o in ("target", "stop", "early", "timeout")))
    row("Avg timeout result ($)", lambda k: f"{timeout_avg(results[k][0].trades):,.0f}")
    row("Both hit in one candle", lambda k: str(sums[k].ambiguous))
    row("Random: avg ($)", lambda k: base(k, lambda b: f"{b.mean_avg:,.2f}"))
    row("Random: win rate", lambda k: base(k, lambda b: f"{b.mean_win_rate:.1%}"))
    row("Chance random does as well", lambda k: base(k, lambda b: f"{b.p_value:.1%}"))
    for name, e in (effects or {}).items():
        if e:
            lines += ["", f"**{name}, same entries:** the early exit changed the average by "
                      f"${e[0]:+,.2f} a trade (95% CI {e[1]:+,.2f} to {e[2]:+,.2f}). "
                      + ("It helped." if e[1] > 0 else "It hurt." if e[2] < 0
                         else "That could be luck.")]
    lines += ["", f"Break-even win rate after costs is about {cfg.breakeven_win_rate:.1%}, "
              "if every trade hits its stop or target.", "", "## Verdict", ""]
    lines += [f"- **{k}:** {verdict(sums[k], results[k][1], cfg)}" for k in results]
    return "\n".join(lines) + "\n"
