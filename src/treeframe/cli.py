"""Command line: sample, fetch, backtest, entry-a, foreign."""

import argparse
import re
import sys
from dataclasses import asdict, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from .baseline import FastMarket, exit_effect, random_baseline
from .clock import session_date
from .config import Config
from .data.base import DataError, is_fake, to_bars
from .data.csv_source import CsvSource
from .engine import backtest
from .exits import RecordedSignals, ReversalSignals
from .holdout import Holdout
from .metrics import summarize
from .models import Side
from .report import build
from .strategy import PullbackStrategy
from .strategy_dip import DipBuyStrategy, dip_config, is_dip_night
from .strategy_v2 import WeakPullbackStrategy


def variants(name: str, cfg: Config) -> dict[str, list]:
    if name == "dip":
        return {"Dip buy 20/40, 3 contracts": [DipBuyStrategy(cfg)],
                "Dip buy no stop, 1 contract": [DipBuyStrategy(cfg)]}
    v1_long = PullbackStrategy(Side.LONG, cfg)
    if name == "v2":
        return {
            "V2": [WeakPullbackStrategy(Side.LONG, cfg, use_momentum=False)],
            "V2 with RSI+MACD": [WeakPullbackStrategy(Side.LONG, cfg, use_momentum=True)],
            "V1 long": [v1_long],
        }
    if name == "early-exit":
        return {
            "Long fixed": [v1_long],
            "Long early": [PullbackStrategy(Side.LONG, cfg)],
            "Short early": [PullbackStrategy(Side.SHORT, cfg)],
            "Both early": [PullbackStrategy(s, cfg) for s in Side],
        }
    both = [PullbackStrategy(s, cfg) for s in Side]
    return {"Long": [v1_long], "Short": [PullbackStrategy(Side.SHORT, cfg)], "Both": both}



def cmd_sample(a) -> None:
    from .data.synthetic import make

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df = make(a.sessions, a.seed)
    df.to_csv(a.out, index=False)
    print(f"Wrote {len(df):,} FAKE candles to {a.out}")


def cmd_fetch(a) -> None:
    end = a.end or date.today()
    start = a.start or end - timedelta(days=728)  # just inside the free plan's 2 years
    if a.source == "massive":
        from .data.massive_source import MassiveSource

        print("Downloading from Massive (free plan, expect 5 to 10 minutes)")
        src = MassiveSource(start, end)
    else:
        from .data.databento_source import DatabentoSource

        src = DatabentoSource(str(start), str(end))
        print(f"Databento price for this download: ${src.cost_usd():.2f}")
        if not a.yes:
            print("Nothing downloaded. Run again with --yes to spend it.")
            return
    df = src.load()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    print(f"Wrote {len(df):,} candles to {a.out}")


def log_experiment(path: Path, cfg: Config, segment: str, results: dict,
                   configs: dict | None = None) -> None:
    """Every variation tried gets written down: try enough and one looks good by luck."""
    rows = []
    for name, (r, _) in results.items():
        s = summarize(r.trades)
        rows.append({"run_at": datetime.now(UTC).isoformat(timespec="seconds"), "variant": name,
                     "segment": segment, "trades": s.n, "win_rate": round(s.win_rate, 4),
                     "avg_usd": round(s.avg, 2), "profit_factor": round(s.profit_factor, 3),
                     **(configs or {}).get(name, cfg).as_dict()})
    pd.DataFrame(rows).to_csv(path, mode="a", header=not path.exists(), index=False)


def cmd_backtest(a) -> None:
    cfg = replace(Config(), entry_delay_min=a.entry_delay, stop_usd=a.stop, target_usd=a.target)
    df = CsvSource(a.csv, a.tz).load()
    bars = to_bars(df)
    lock = Holdout(Path(a.csv))
    cut = lock.start(bars, cfg.holdout_frac)
    if a.unlock_holdout:
        times = lock.record_open()
        start, segment = cut, f"HOLDOUT from {cut}, opened {times} time(s)"
        if times > 1:
            print("WARNING: holdout already used, so it is no longer truly unseen data.")
    else:
        bars = [b for b in bars if session_date(b.ts) < cut]
        start, segment = None, f"research, before {cut} (holdout untouched)"
        if not bars:
            raise DataError("no data before the holdout date")

    results = {}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dip = a.strategy == "dip"
    configs = {}  # only the dip buy's two versions differ in settings
    if dip:
        base = Config()
        cfg = dip_config(base)
        configs["Dip buy no stop, 1 contract"] = dip_config(base, stop=False)
    markets = {c: FastMarket(bars, c) for c in {cfg, *configs.values()}}
    early_market = effects = None
    if a.strategy == "early-exit":
        recorded = RecordedSignals(bars, cfg)
        early_market, effects = FastMarket(bars, cfg, recorded), {}
    for name, strategies in variants(a.strategy, cfg).items():
        print(f"Testing {name}...", flush=True)
        early, c = name.endswith(" early"), configs.get(name, cfg)
        r = backtest(bars, strategies, c, start, ReversalSignals(cfg) if early else None)
        results[name] = (r, random_baseline(
            bars, r.trades, c, a.runs, alerts_from=start,
            market=early_market if early else markets[c],
            pool_filter=is_dip_night if dip else None))
        if name == "Long fixed":
            effects["Long"] = exit_effect(bars, r.trades, early_market)
            shorts = backtest(bars, [PullbackStrategy(Side.SHORT, cfg)], cfg, start)
            effects["Short"] = exit_effect(bars, shorts.trades, early_market)
        rows = [asdict(t) | {"side": t.side.name} for t in r.trades]
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower())
        pd.DataFrame(rows).to_csv(out / f"trades_{slug}.csv", index=False)
    days = {session_date(b.ts) for b in bars}
    sessions = len([d for d in days if start is None or d >= start])
    text = build(results, cfg, fake=is_fake(df), segment=segment, sessions=sessions,
                 effects=effects)
    log_experiment(out / "experiments.csv", cfg, segment, results, configs)
    (out / ("report.md" if a.strategy == "v1" else f"report_{a.strategy}.md")).write_text(text)
    print(text)


def cmd_foreign(a) -> None:
    from .foreign import run_once

    text, fresh = run_once(Path(a.out))
    if not fresh:
        print("This test has already been scored. Showing the saved result.\n")
    print(text)


def cmd_entry_a(a) -> int:
    from .entry_a import IDEAS, count, run

    if a.idea in (21, 22):
        from . import idea21

        c21 = idea21.idea_21() if a.idea == 21 else idea21.idea_22()
        if a.count_only:
            verdict, text = idea21.count(Path(a.csv), Path(a.results), a.tz, a.audited, c21)
        else:
            verdict, text = idea21.run(Path(a.csv), Path(a.out), Path(a.results), a.tz,
                                       a.audited, c21)
        print(text)
        return 0
    c = IDEAS[a.idea]()
    if a.count_only and a.idea == 18:  # audit 07: idea 18 has no count gate
        raise DataError("--count-only is only for ideas 20 to 22")
    if a.count_only:
        verdict, text = count(Path(a.csv), Path(a.results), a.tz, a.audited, c)
    else:
        verdict, text = run(Path(a.csv), Path(a.out), Path(a.results), a.tz, a.audited, c)
    print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="treeframe", description=__doc__)
    sub = p.add_subparsers(required=True)

    s = sub.add_parser("sample", help="generate FAKE data")
    s.add_argument("--sessions", type=int, default=120)
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--out", default="sample_data/FAKE_mes_1m.csv.gz")
    s.set_defaults(fn=cmd_sample)

    f = sub.add_parser("fetch", help="download real MES data (free from Massive)")
    f.add_argument("--source", choices=["massive", "databento"], default="massive")
    f.add_argument("--start", type=date.fromisoformat, help="default: 2 years ago")
    f.add_argument("--end", type=date.fromisoformat, help="default: today")
    f.add_argument("--out", default="data/mes_1m.csv.gz")
    f.add_argument("--yes", action="store_true", help="agree to Databento's price")
    f.set_defaults(fn=cmd_fetch)

    b = sub.add_parser("backtest", help="test the strategy")
    b.add_argument("--csv", default="sample_data/FAKE_mes_1m.csv.gz")
    b.add_argument("--strategy", choices=["v1", "v2", "early-exit", "dip"], default="v1")
    b.add_argument("--tz", default="UTC", help="timezone of timestamps that have no offset")
    b.add_argument("--entry-delay", type=int, default=Config.entry_delay_min,
                   choices=range(Config.alert_expiry_min + 1), metavar="MIN")
    b.add_argument("--stop", type=float, default=Config.stop_usd, help="dollars")
    b.add_argument("--target", type=float, default=Config.target_usd, help="dollars")
    b.add_argument("--runs", type=int, default=500, help="random-entry comparisons")
    b.add_argument("--out", default="reports")
    b.add_argument("--unlock-holdout", action="store_true", help="final exam, use ONCE")
    b.set_defaults(fn=cmd_backtest)

    g = sub.add_parser("foreign", help="one-time dip test on Japan, Germany and the UK")
    g.add_argument("--out", default="results")
    g.set_defaults(fn=cmd_foreign)

    e = sub.add_parser("entry-a", help="Entry A, ideas 18 and 20, one run each on real data")
    e.add_argument("--csv", default="sample_data/FAKE_mes_1m.csv.gz")
    e.add_argument("--tz", default="UTC", help="timezone of timestamps that have no offset")
    e.add_argument("--out", default="reports/entry_a")
    e.add_argument("--results", default="results")
    e.add_argument("--audited", action="store_true",
                   help="only after an auditor's APPROVE is recorded")
    e.add_argument("--idea", type=int, choices=[18, 20, 21, 22], default=18,
                   help="18: ENTRY_A.md, 20: IDEA_20.md, 21: IDEA_21.md, 22: IDEA_22.md")
    e.add_argument("--count-only", action="store_true",
                   help="count alerts and fills only (the gate for ideas 20 to 22)")
    e.set_defaults(fn=cmd_entry_a)

    a = p.parse_args(argv)
    try:
        return a.fn(a) or 0
    except (DataError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
