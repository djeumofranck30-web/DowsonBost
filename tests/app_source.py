"""Source of the business modules for tests that inspect code text."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

APP_SOURCE_FILES = (
    "services/llm.py",
    "services/cv_extraction.py",
    "services/cv_analysis.py",
    "services/job_search.py",
    "services/pipeline.py",
)


def app_source() -> str:
    return "\n".join((ROOT / name).read_text(encoding="utf-8") for name in APP_SOURCE_FILES)
