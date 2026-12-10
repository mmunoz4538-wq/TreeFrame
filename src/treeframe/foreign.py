"""VOID: a one-time test of dip buying outside the US (SPEC 2f).

An audit found that averaging same-date markets looks ahead, because Tokyo closes hours before
Europe. Kept as a record. Do not use `pool` for markets that close at different times.

MES gives too few dip trades to judge. If the effect is real, it should also show up in
Japan, Germany and the UK.
"""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import ceil, sqrt
from pathlib import Path

import pandas as pd

from .data.base import DataError
from .indicators import Rsi

MARKETS = {"Nikkei 225": "^N225", "DAX": "^GDAXI", "FTSE 100": "^FTSE"}
WARMUP_START, START, SPLIT, END = "2009-06-01", "2010-01-01", "2018-01-01", "2025-12-31"
RSI_LIMIT, WARMUP_DAYS, T_PASS, TRIM = 10.0, 20, 2.0, 0.01


def download(ticker: str) -> pd.DataFrame:
    try:
        import yfinance
    except ImportError as e:
        raise DataError('run: pip install -e ".[foreign]"') from e
    df = yfinance.Ticker(ticker).history(start=WARMUP_START, end="2026-01-01", auto_adjust=False)
    if df.empty:
        raise DataError(f"Yahoo returned no data for {ticker}, try again later")
    df = df.rename(columns=str.lower)[["open", "high", "low", "close"]]
    df.index = pd.DatetimeIndex(df.index.date, name="date")
    return df


def clean(df: pd.DataFrame, name: str) -> pd.DataFrame:
    """Check the data BEFORE any result exists, so a bad download can't use up the one run."""
    df = df.dropna(subset=["close"]).sort_index()
    # Yahoo sometimes fills holidays with a copy of the last close. Those are not trading days.
    copy = (df.close == df.close.shift()) & (df.high == df.low) & (df.open == df.close)
    df = df[~copy]
    df = df.assign(open=df.open.where(df.open > 0))  # the open is only used for reference
    if df.index.duplicated().any() or (df.close <= 0).any():
        raise DataError(f"{name}: duplicate dates or impossible prices")
    if df.close.pct_change().abs().max() > 0.20:
        raise DataError(f"{name}: a one-day move over 20%, so the data looks wrong")
    for year in range(2010, 2026):
        n = int((df.index.year == year).sum())
        if not 235 <= n <= 262:
            raise DataError(f"{name}: {n} trading days in {year}, expected about 250")
    return df


def trades(df: pd.DataFrame) -> pd.DataFrame:
    """One row per eligible Monday-Thursday close. Returns are in percent."""
    rsi, values = Rsi(2), []
    for n, close in enumerate(df.close, 1):
        rsi.update(close)
        values.append(rsi.value if n >= WARMUP_DAYS else None)
    out = pd.DataFrame({"rsi": pd.Series(values, index=df.index, dtype=float)})
    out["close_to_close"] = (df.close.shift(-1) / df.close - 1) * 100
    out["open_to_close"] = (df.close.shift(-1) / df.open.shift(-1) - 1) * 100
    dates = df.index.to_series()
    next_day = (dates.shift(-1) - dates).dt.days == 1  # never hold over a weekend or holiday
    weekday = pd.Series(df.index.day_of_week, index=df.index) < 4
    last = dates.shift(-1) <= pd.Timestamp(END)
    keep = next_day & weekday & last & (dates >= pd.Timestamp(START)) & out.rsi.notna()
    out["dip"] = out.rsi < RSI_LIMIT
    return out[keep]


def pool(markets: dict[str, pd.DataFrame], column: str) -> tuple[pd.Series, pd.Series]:
    """(dip trades, ordinary days). Same-date markets are averaged into one, on both sides."""
    both = pd.concat(markets.values())
    dip, rest = both[both.dip], both[~both.dip]
    return (dip[column].dropna().groupby(level=0).mean(),
            rest[column].dropna().groupby(level=0).mean())


@dataclass(frozen=True)
class Gap:
    dips: int
    dip_avg: float
    ordinary_avg: float
    gap: float
    t: float  # Welch's t for the gap


def compare(dip: pd.Series, rest: pd.Series) -> Gap:
    if len(dip) < 2 or len(rest) < 2:
        raise DataError("too few trades to compare")
    gap = dip.mean() - rest.mean()
    se = sqrt(dip.var() / len(dip) + rest.var() / len(rest))
    return Gap(len(dip), dip.mean(), rest.mean(), gap, gap / se if se else 0.0)


def evaluate(markets: dict[str, pd.DataFrame], column: str) -> dict:
    dip, rest = pool(markets, column)
    cut = pd.Timestamp(SPLIT)
    early = compare(dip[dip.index < cut], rest[rest.index < cut])
    late = compare(dip[dip.index >= cut], rest[rest.index >= cut])
    overall = compare(dip, rest)
    trimmed = dip.sort_values().iloc[: -ceil(len(dip) * TRIM)]
    checks = {
        "Beats ordinary days in 2010-17": early.gap > 0,
        "Beats ordinary days in 2018-25": late.gap > 0,
        f"t of {T_PASS:g} or more overall": overall.t >= T_PASS,
        "Still ahead without its best 1%": trimmed.mean() - rest.mean() > 0,
    }
    return {
        "2010-17": asdict(early), "2018-25": asdict(late), "All years": asdict(overall),
        "trimmed_gap": trimmed.mean() - rest.mean(),
        "checks": {k: bool(v) for k, v in checks.items()},
        "passed": bool(all(checks.values())),
    }


def run(frames: dict[str, pd.DataFrame]) -> dict:
    frames = {k: clean(v, k) for k, v in frames.items()}
    markets = {k: trades(v) for k, v in frames.items()}
    return {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "test": evaluate(markets, "close_to_close"),
        "reference": evaluate(markets, "open_to_close"),
        "by_market": {k: asdict(compare(m[m.dip].close_to_close, m[~m.dip].close_to_close))
                      for k, m in markets.items()},
        "open_equals_prior_close_pct": {
            k: round(float((f.open == f.close.shift()).mean() * 100), 1)
            for k, f in frames.items()},
    }


def table(rows: dict[str, dict]) -> list[str]:
    out = ["| | Dip trades | Dip avg | Ordinary avg | Gap | t |", "|---|---:|---:|---:|---:|---:|"]
    for name, g in rows.items():
        out.append(f"| {name} | {g['dips']} | {g['dip_avg']:+.3f}% | {g['ordinary_avg']:+.3f}% | "
                   f"{g['gap']:+.3f}% | {g['t']:.2f} |")
    return out


VOID = True  # set by the audit of December 10, 2026

PERIODS = ("2010-17", "2018-25", "All years")


def report(r: dict) -> str:
    test, ref = r["test"], r["reference"]
    lines = ["# Foreign index dip test", "", f"Scored once, on {r['run_at'][:10]}.", "",
             "## Result: VOID, treated as FAIL" if VOID else
             f"## Result: {'PASS' if test['passed'] else 'FAIL'}", ""]
    if VOID:
        lines += ["An audit found the counting rule looked ahead, so this isn't a valid pass. "
                  "The dip buy is dropped. See SPEC section 2f. Original output, for the record:",
                  ""]
    lines += [f"- {'PASS' if ok else 'FAIL'}: {k}" for k, ok in test["checks"].items()]
    if not VOID:
        lines += ["", "Passing earns a simulated MES trial. It does not prove an edge."
                  if test["passed"] else
                  "The dip buy is dropped. Do not adjust the rules to save it."]
    lines += ["", "## Close to close (decides the result)", ""]
    lines += table({k: test[k] for k in PERIODS})
    lines += ["", f"Gap without the best 1% of dip trades: {test['trimmed_gap']:+.3f}%", "",
              "## By market (close to close, for information)", ""]
    lines += table(r["by_market"])
    lines += ["", "## Next open to close (for reference only)", ""]
    lines += table({k: ref[k] for k in PERIODS})
    bad = ", ".join(f"{k} {v}%" for k, v in r["open_equals_prior_close_pct"].items())
    lines += ["", f"Days where the open just copies the prior close: {bad}. "
              "A high number makes this section unreliable.", "",
              "Before trading costs. Prices from Yahoo Finance."]
    return "\n".join(lines) + "\n"


def run_once(folder: Path, fetch=None) -> tuple[str, bool]:
    """Returns (report, was it scored just now). A second call only shows the saved result."""
    saved = folder / "foreign_result.json"
    if saved.exists():
        return report(json.loads(saved.read_text())), False
    fetch = fetch or download
    result = run({name: fetch(ticker) for name, ticker in MARKETS.items()})
    folder.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(result, indent=2))
    text = report(result)
    (folder / "foreign_report.md").write_text(text)
    return text, True


