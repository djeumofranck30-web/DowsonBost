import subprocess
import sys
import textwrap
from pathlib import Path

from services import runtime

ROOT = Path(__file__).resolve().parents[1]


def test_session_state_is_per_thread_dict():
    state = runtime.session_state()
    state.llm_backend_active = "groq"
    assert runtime.session_state().get("llm_backend_active") == "groq"
    state.pop("llm_backend_active", None)


def test_memory_cache_respects_ttl_and_copies():
    calls = {"n": 0}

    @runtime._memory_cache(60, copy_result=True)
    def compute(value):
        calls["n"] += 1
        return {"value": value}

    first = compute(1)
    first["value"] = 99
    assert compute(1) == {"value": 1}
    assert calls["n"] == 1
    compute.clear()
    compute(1)
    assert calls["n"] == 2


def test_business_services_import_without_streamlit():
    code = textwrap.dedent(
        """
        import builtins, sys
        real = builtins.__import__
        def guard(name, *args, **kwargs):
            if name == "streamlit" or name.startswith("streamlit."):
                raise ImportError("streamlit blocked")
            return real(name, *args, **kwargs)
        builtins.__import__ = guard
        import services.pipeline, services.llm, services.job_search
        import services.cv_analysis, services.cv_extraction
        assert not any(m.startswith("streamlit") for m in sys.modules)
        print("ok")
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


def test_streamlit_is_gone():
    """The interface is the React app in frontend/: no Python module may need Streamlit."""
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "streamlit" not in requirements
    offenders = []
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if rel.parts[0] in {"tests", "frontend", ".venv", "venv"}:
            continue
        text = path.read_text(encoding="utf-8")
        if "import streamlit" in text or "from streamlit" in text:
            offenders.append(str(rel))
    assert offenders == []
    assert not (ROOT / "app.py").exists()


def test_worker_runs_jobs_in_the_candidate_language():
    import i18n
    from services.analysis_worker import _bind_job_locale

    _bind_job_locale({"user_id": 1}, {"preferred_language": "en"})
    assert i18n.get_locale() == "en"
    _bind_job_locale({"user_id": 1}, {"preferred_language": "de"})
    assert i18n.get_locale() == "de"
    _bind_job_locale({"user_id": 1}, {"preferred_language": "de", "interface_language": "en"})
    assert i18n.get_locale() == "en"
    i18n.set_locale("fr")
