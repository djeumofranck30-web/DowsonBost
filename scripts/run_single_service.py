#!/usr/bin/env python3
"""Run DowsonBost as ONE web service: interface, API, analysis worker and scheduler.

Made for free hosting with a single small instance (Render, see render.yaml).
On a VPS, docker-compose.yml runs these parts in separate containers instead.

- The interface and the API answer on ``$PORT`` (api/single_host.py).
- The analysis worker runs in a thread; the API wakes it directly.
- The scheduled search and the e-mail alerts run every
  ``SCHEDULED_SEARCH_INTERVAL_MINUTES`` in a child process, like scripts/run_scheduler.py.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STATIC_DIR = Path(os.getenv("FRONTEND_DIST_DIR", str(ROOT / "frontend" / "dist")))

# Neon falls asleep when nobody queries it: the worker is woken by the API in the
# same process, so it only needs a rare safety poll.
DEFAULTS = {
    "ANALYSIS_WORKER_IDLE_SECONDS": "21600",
    "SCHEDULED_SEARCH_INTERVAL_MINUTES": "60",
    # The collection needs about 200 MB next to the API: too much for a free instance.
    "OFFER_STORE_ENABLED": "0",
}


def _scheduler_loop() -> None:
    from scripts.run_scheduler import SCRIPTS, interval_seconds, run_once
    from services.analysis_worker import wake_analysis_worker

    wait = interval_seconds()
    time.sleep(30)  # let the API start first
    while True:
        for script in SCRIPTS:
            code = run_once(script)
            if code != 0:
                print(f"{script.name} exited with code {code}.", file=sys.stderr, flush=True)
            # The planned searches were queued by the child process.
            wake_analysis_worker()
        time.sleep(wait)


def _worker_loop() -> None:
    from services.analysis_worker import run_analysis_worker_forever

    run_analysis_worker_forever()


def main() -> int:
    from config import load_env_file

    load_env_file(ROOT / ".env")
    for key, value in DEFAULTS.items():
        os.environ.setdefault(key, value)

    import uvicorn

    from api.main import app as api_app
    from api.single_host import SingleHostApp
    from starlette.middleware.gzip import GZipMiddleware
    from auth import init_db
    from config import get_database_password, get_database_url
    from database import configure_database

    configure_database(get_database_url(), password=get_database_password())
    init_db()

    threading.Thread(target=_worker_loop, name="analysis-worker", daemon=True).start()
    if os.getenv("SCHEDULER_ENABLED", "1").strip().lower() not in ("0", "false", "no"):
        threading.Thread(target=_scheduler_loop, name="scheduler", daemon=True).start()

    port = int(os.getenv("PORT", "8000"))
    print(f"DowsonBost (single service) on port {port}", flush=True)
    site = GZipMiddleware(SingleHostApp(api_app, STATIC_DIR), minimum_size=1000)
    uvicorn.run(site, host="0.0.0.0", port=port, proxy_headers=True, forwarded_allow_ips="*")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
