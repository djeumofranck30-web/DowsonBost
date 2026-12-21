#!/usr/bin/env python3
"""Run the DowsonBost REST API."""

from __future__ import annotations

import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __name__ == "__main__":
    from config import load_env_file

    load_env_file(ROOT / ".env")
    uvicorn.run("api.main:app", host="0.0.0.0", port=8000, reload=False)
