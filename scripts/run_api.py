#!/usr/bin/env python3
"""Run the DowsonBost REST API, in several processes when the server has several processors.

``API_WORKERS`` sets how many (one per processor by default, 4 at most).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# About 200 MB each.
MAX_DEFAULT_WORKERS = 4
# Longer than Caddy keeps an unused connection (2 minutes): it never sends a request on one that
# is being closed here.
KEEP_ALIVE_SECONDS = 150


def worker_count() -> int:
    asked = os.getenv("API_WORKERS", "").strip()
    if asked.isdigit() and int(asked) > 0:
        return int(asked)
    return min(MAX_DEFAULT_WORKERS, len(os.sched_getaffinity(0)))


def prepare_shared_state() -> None:
    """What the processes must have in common, given through the environment they inherit."""
    from api.throttle import LIMITS_FILE_VARIABLE
    from config import share_temporary_jwt_secret

    share_temporary_jwt_secret()
    memory = Path("/dev/shm")
    folder = tempfile.mkdtemp(
        prefix="dowsonbost-api-", dir=memory if os.access(memory, os.W_OK) else None
    )
    os.environ[LIMITS_FILE_VARIABLE] = str(Path(folder) / "limits.db")


if __name__ == "__main__":
    from config import load_env_file

    load_env_file(ROOT / ".env")
    workers = worker_count()
    if workers > 1:
        prepare_shared_state()
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        workers=workers,
        timeout_keep_alive=KEEP_ALIVE_SECONDS,
    )
