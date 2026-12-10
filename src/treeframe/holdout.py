"""Locks away the last part of the data.

The cutoff date is saved on the first run. Otherwise adding newer data would slide the cutoff
forward and leak the holdout into research. Every time the holdout is opened is recorded.
"""

import json
from datetime import UTC, date, datetime
from pathlib import Path

from .clock import session_date
from .models import Bar


class Holdout:
    def __init__(self, data_path: Path):
        self.path = Path(f"{data_path}.holdout.json")

    def start(self, bars: list[Bar], frac: float) -> date:
        if self.path.exists():
            return date.fromisoformat(json.loads(self.path.read_text())["holdout_start"])
        sessions = sorted({session_date(b.ts) for b in bars})
        cut = sessions[min(int(len(sessions) * (1 - frac)), len(sessions) - 1)]
        self.path.write_text(json.dumps({"holdout_start": str(cut), "opened": []}, indent=2))
        return cut

    def record_open(self) -> int:
        d = json.loads(self.path.read_text())
        d["opened"].append(datetime.now(UTC).isoformat(timespec="seconds"))
        self.path.write_text(json.dumps(d, indent=2))
        return len(d["opened"])
