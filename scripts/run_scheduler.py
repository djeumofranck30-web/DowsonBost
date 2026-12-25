#!/usr/bin/env python3
"""Run the scheduled job search and the e-mail alerts on the server, in a loop.

Replaces the old GitHub Actions cron: the database is no longer reachable from
the internet, so the search must run next to it (the ``scheduler`` container).

Each user chooses a weekday and an hour; ``run_scheduled_search`` only picks the
users whose ``next_auto_search_at`` has passed. Waking up every few minutes is
therefore enough and never runs a user twice.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = (
    ROOT / "scripts" / "run_scheduled_search.py",
    ROOT / "scripts" / "run_alerts.py",
    ROOT / "scripts" / "collect_offers.py",
)


def interval_seconds() -> int:
    raw = os.getenv("SCHEDULED_SEARCH_INTERVAL_MINUTES", "15")
    try:
        minutes = int(raw)
    except ValueError:
        minutes = 15
    return max(1, minutes) * 60


def run_once(script: Path) -> int:
    # A child process keeps one failing run (or a memory leak) from killing the loop.
    return subprocess.call([sys.executable, str(script)], cwd=str(ROOT))


def main() -> int:
    wait = interval_seconds()
    print(f"Scheduler started — checking every {wait // 60} min.", flush=True)
    while True:
        for script in SCRIPTS:
            code = run_once(script)
            if code != 0:
                print(f"{script.name} exited with code {code}.", file=sys.stderr, flush=True)
        time.sleep(wait)


if __name__ == "__main__":
    raise SystemExit(main())
