#!/usr/bin/env python3
"""Collect job offers in advance (called by scripts/run_scheduler.py).

Each source is read again every four hours: run it as often as you like.
"""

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
    from services.offer_collection import run_due_offer_collection

    setup_logging()
    configure_database(
        os.environ.get("DATABASE_URL", ""),
        password=os.environ.get("DATABASE_PASSWORD", ""),
    )
    init_db()
    print(f"Offers collected: {run_due_offer_collection()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
