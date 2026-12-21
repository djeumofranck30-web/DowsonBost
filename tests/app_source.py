"""Source of the Streamlit app for tests that inspect code text.

``app.py`` was split into ``services/`` modules; tests that look for a snippet
read the app and the extracted modules together.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

APP_SOURCE_FILES = (
    "app.py",
    "services/llm.py",
    "services/cv_extraction.py",
    "services/cv_analysis.py",
    "services/job_search.py",
    "services/pipeline.py",
)


def app_source() -> str:
    return "\n".join((ROOT / name).read_text(encoding="utf-8") for name in APP_SOURCE_FILES)
