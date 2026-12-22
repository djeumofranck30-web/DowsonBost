#!/usr/bin/env python3
"""Send the analysis summaries, new-offer alerts and follow-up reminders (called by scripts/run_scheduler.py)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from config import load_env_file

    load_env_file(ROOT / ".env")
    from auth import init_db
    from database import configure_database
    from observability import setup_logging
    from services.analysis_digest import run_due_analysis_digests
    from services.followup_reminders import run_due_followup_reminders
    from services.offer_watch import run_due_offer_watches

    setup_logging()
    configure_database(
        os.environ.get("DATABASE_URL", ""),
        password=os.environ.get("DATABASE_PASSWORD", ""),
    )
    init_db()
    print(f"Analysis summaries: {run_due_analysis_digests()}", flush=True)
    print(f"Follow-up reminders: {run_due_followup_reminders()}", flush=True)
    print(f"New-offer alerts: {run_due_offer_watches()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
