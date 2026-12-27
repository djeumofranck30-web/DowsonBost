#!/usr/bin/env python3
"""Analysis worker: the ``worker`` container of docker-compose.yml.

Outside Docker, run it next to the API with the same ``.env``:
  python scripts/run_analysis_worker.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load_env() -> None:
    from config import load_env_file

    load_env_file(ROOT / ".env")


def main() -> int:
    _load_env()
    from auth import init_db
    from database import configure_database
    from observability import get_logger, setup_logging
    from services.analysis_worker import (
        analysis_processes_from_env,
        concurrency_from_env,
        preview_processes_from_env,
        run_analysis_worker_forever,
        start_wake_server,
    )

    setup_logging()
    logger = get_logger(__name__)
    configure_database(
        os.environ.get("DATABASE_URL", ""),
        password=os.environ.get("DATABASE_PASSWORD", ""),
    )
    init_db()
    wake_port = os.environ.get("ANALYSIS_WORKER_WAKE_PORT", "").strip()
    if wake_port:
        start_wake_server(int(wake_port))
        logger.info("Listening for wake-ups on port %s", wake_port)
    logger.info("Analysis worker started — waiting for tickets")
    print("Analysis worker started. Ctrl+C to stop.", flush=True)
    concurrency = concurrency_from_env()
    run_analysis_worker_forever(
        concurrency=concurrency,
        preview_processes=preview_processes_from_env(),
        analysis_processes=analysis_processes_from_env(concurrency),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
