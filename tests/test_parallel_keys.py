"""Multiple Gemini/Groq keys for parallel ATS matching."""

from __future__ import annotations

import json
import types

from config import collect_raw_provider_api_keys
from constants import PARALLEL_MATCH_KEYS_PER_PROVIDER, PARALLEL_MATCH_MAX_WORKERS


def _aq_key(suffix: str) -> str:
    return f"AQ.Ab8testkey{suffix}xxxxxx"


def _gsk(suffix: str) -> str:
    return ("gsk_" + f"{suffix}x" * 30)[:56]


def _sk(suffix: str) -> str:
    return f"sk-testopenai{suffix}xxxxxxxxxxxx"


def test_constants_allow_five_gemini_keys() -> None:
    assert PARALLEL_MATCH_KEYS_PER_PROVIDER >= 5
    assert PARALLEL_MATCH_MAX_WORKERS >= 5


def test_collects_five_numbered_gemini_keys(sqlite_db, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", _aq_key("1"))
    for index in range(2, 9):
        monkeypatch.delenv(f"GEMINI_API_KEY_{index}", raising=False)
    for index in range(2, 6):
        monkeypatch.setenv(f"GEMINI_API_KEY_{index}", _aq_key(str(index)))
    keys = collect_raw_provider_api_keys("gemini")
    assert keys[:5] == [_aq_key(str(i)) for i in range(1, 6)]
    assert len(keys) == 5


def test_collects_five_gemini_keys_from_json_list(sqlite_db, monkeypatch) -> None:
    extras = [_aq_key(str(i)) for i in range(2, 6)]
    monkeypatch.setenv("GEMINI_API_KEY", _aq_key("1"))
    monkeypatch.setenv("GEMINI_API_KEYS", json.dumps(extras))
    for index in range(2, 9):
        monkeypatch.delenv(f"GEMINI_API_KEY_{index}", raising=False)
    keys = collect_raw_provider_api_keys("gemini")
    assert keys == [_aq_key("1"), *extras]


def test_five_gemini_keys_fit_parallel_matching_cap(sqlite_db, monkeypatch) -> None:
    keys = [_aq_key(str(i)) for i in range(1, 6)]
    monkeypatch.setenv("GEMINI_API_KEY", keys[0])
    monkeypatch.setenv("GEMINI_API_KEYS", json.dumps(keys[1:]))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEYS", raising=False)
    for index in range(2, 9):
        monkeypatch.delenv(f"GROQ_API_KEY_{index}", raising=False)
        monkeypatch.delenv(f"GEMINI_API_KEY_{index}", raising=False)
    collected = collect_raw_provider_api_keys("gemini")
    assert collected[:PARALLEL_MATCH_KEYS_PER_PROVIDER] == keys
    assert len(collected) == 5


def test_rejects_gemini_example_placeholders() -> None:
    from services.llm import _is_valid_provider_key

    assert not _is_valid_provider_key("gemini", "AQ.premiere_cle_...")
    assert not _is_valid_provider_key("gemini", "AQ.deuxieme_cle_...")
    assert not _is_valid_provider_key("gemini", "votre_cle_gemini")
    assert _is_valid_provider_key("gemini", _aq_key("1"))


def test_slots_use_all_gemini_groq_and_openai_together(sqlite_db, monkeypatch) -> None:
    from services.llm import collect_parallel_llm_slots

    monkeypatch.setenv("GEMINI_API_KEY", _aq_key("1"))
    monkeypatch.setenv("GEMINI_API_KEYS", json.dumps([_aq_key(str(i)) for i in range(2, 6)]))
    monkeypatch.setenv("GROQ_API_KEY", _gsk("1"))
    monkeypatch.setenv("GROQ_API_KEY_2", _gsk("2"))
    monkeypatch.setenv("OPENAI_API_KEY", _sk("1"))
    monkeypatch.delenv("GROQ_API_KEYS", raising=False)
    monkeypatch.delenv("OPENAI_API_KEYS", raising=False)
    for index in range(2, 9):
        monkeypatch.delenv(f"GEMINI_API_KEY_{index}", raising=False)
        if index != 2:
            monkeypatch.delenv(f"GROQ_API_KEY_{index}", raising=False)
        monkeypatch.delenv(f"OPENAI_API_KEY_{index}", raising=False)

    slots = collect_parallel_llm_slots()
    providers = [provider for provider, _key in slots]
    assert providers[:5] == ["gemini"] * 5
    assert providers.count("gemini") == 5
    assert providers.count("groq") == 2
    assert providers.count("openai") == 1
    assert len(slots) == 8


def test_call_llm_asks_a_single_key_when_it_answers(monkeypatch) -> None:
    """Each key asked is billed for the full prompt: no race between keys."""
    import services.llm as app_mod

    slots = [("gemini", "g1"), ("gemini", "g2"), ("groq", "q1"), ("openai", "o1")]
    monkeypatch.setattr(app_mod, "collect_parallel_llm_slots", lambda: slots)
    seen: list[str] = []

    def fake_direct(_provider, *_args, api_key, **_kwargs):
        seen.append(api_key)
        return "ok"

    monkeypatch.setattr(app_mod, "call_llm_direct", fake_direct)
    assert app_mod.call_llm("sys", "user") == "ok"
    assert seen == ["g1"]


def test_call_llm_moves_to_another_provider_after_a_failure(monkeypatch) -> None:
    import services.llm as app_mod

    slots = [("gemini", "g1"), ("gemini", "g2"), ("groq", "q1"), ("openai", "o1")]
    monkeypatch.setattr(app_mod, "collect_parallel_llm_slots", lambda: slots)
    seen: list[str] = []

    def fake_direct(_provider, *_args, api_key, **_kwargs):
        seen.append(api_key)
        if api_key != "o1":
            raise RuntimeError("HTTP 500")
        return "ok"

    monkeypatch.setattr(app_mod, "call_llm_direct", fake_direct)
    assert app_mod.call_llm("sys", "user") == "ok"
    assert seen == ["g1", "q1", "o1"]


def test_call_llm_does_not_wait_for_a_stuck_key(monkeypatch) -> None:
    import threading
    import time

    import services.llm as app_mod

    release = threading.Event()
    monkeypatch.setattr(app_mod, "collect_parallel_llm_slots", lambda: [("gemini", "slow"), ("groq", "fast")])
    monkeypatch.setattr(app_mod, "LLM_HEDGE_DELAY_SEC", 0.05)

    def fake_direct(_provider, *_args, api_key, **_kwargs):
        if api_key == "slow":
            release.wait(10)
            return "slow"
        return "fast"

    monkeypatch.setattr(app_mod, "call_llm_direct", fake_direct)
    started = time.monotonic()
    try:
        assert app_mod.call_llm("sys", "user") == "fast"
        assert time.monotonic() - started < 5
    finally:
        release.set()


def test_gemini_reuses_cached_working_model(monkeypatch) -> None:
    import services.llm as app_mod

    app_mod._GEMINI_WORKING_MODEL.clear()
    sdk_models: list[str] = []

    def fake_sdk(_parts, _system, model, api_key=None):
        sdk_models.append(model)
        return "ok", None

    fetch = types.SimpleNamespace(calls=0)

    def fake_fetch(_key=None):
        fetch.calls += 1
        return [], False

    monkeypatch.setattr(app_mod, "_gemini_via_sdk", fake_sdk)
    monkeypatch.setattr(app_mod, "_gemini_via_rest", lambda *_a, **_k: (None, "skip"))
    monkeypatch.setattr(app_mod, "_fetch_gemini_models_from_api", fake_fetch)
    app_mod._gemini_generate_content([{"text": "hi"}], api_key="AIza" + "x" * 32)
    app_mod._gemini_generate_content([{"text": "hi"}], api_key="AIza" + "x" * 32)
    assert fetch.calls == 0
    assert len(sdk_models) == 2
    assert sdk_models[0] == sdk_models[1]


def test_locale_keys_for_parallel_matching_exist() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for locale in ("fr", "en"):
        data = json.loads((root / f"locales/{locale}.json").read_text(encoding="utf-8"))
        assert "analysis.progress.match_keys" in data
        assert "analysis.parallel_keys" in data
        assert "analysis.parallel_keys_hint" in data
        assert "job.document_fallback" in data


def test_call_llm_backend_uses_numbered_groq_key(monkeypatch) -> None:
    import services.llm as app_mod

    monkeypatch.setattr(
        app_mod,
        "get_provider_api_keys",
        lambda provider: ["gsk_secondary"] if provider == "groq" else [],
    )
    seen: dict[str, str] = {}

    def fake_groq(*_args, api_key=None, **_kwargs):
        seen["key"] = api_key
        return "ok-groq"

    monkeypatch.setattr(app_mod, "call_groq_text", fake_groq)
    text = app_mod._call_llm_backend("groq", "sys", "user")
    assert text == "ok-groq"
    assert seen["key"] == "gsk_secondary"


def test_call_llm_retries_gemini_after_quota(monkeypatch) -> None:
    import services.llm as app_mod

    monkeypatch.setattr(
        app_mod,
        "collect_parallel_llm_slots",
        lambda: [("gemini", "k1"), ("groq", "k2")],
    )
    seen = {"gemini": 0}

    def fake_direct(provider, *_args, **_kwargs):
        if provider == "groq":
            raise RuntimeError("Réponse Groq vide.")
        seen["gemini"] += 1
        if seen["gemini"] == 1:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return "ok-gemini"

    monkeypatch.setattr(app_mod, "call_llm_direct", fake_direct)
    monkeypatch.setattr(app_mod.time, "sleep", lambda *_a, **_k: None)
    assert app_mod.call_llm("sys", "user") == "ok-gemini"
    assert seen["gemini"] == 2


def test_the_quota_of_call_llm_is_told_simply(monkeypatch) -> None:
    import pytest

    import services.llm as app_mod
    from services.llm_errors import public_llm_error

    monkeypatch.setattr(
        app_mod,
        "collect_parallel_llm_slots",
        lambda: [("gemini", "k1")],
    )

    def fake_direct(*_args, **_kwargs):
        raise RuntimeError(
            "gemini-3-flash-preview/SDK: 429 RESOURCE_EXHAUSTED "
            "{'error': {'code': 429, 'message': 'You exceeded your current quota'}}"
        )

    monkeypatch.setattr(app_mod, "call_llm_direct", fake_direct)
    monkeypatch.setattr(app_mod.time, "sleep", lambda *_a, **_k: None)
    with pytest.raises(RuntimeError) as exc:
        app_mod.call_llm("sys", "user")
    message = public_llm_error(exc.value)
    assert "Limite IA" in message
    assert "{" not in message
    assert "RESOURCE_EXHAUSTED" not in message


def test_gemini_skips_rest_after_sdk_quota(monkeypatch) -> None:
    import hashlib

    import services.llm as app_mod

    app_mod._GEMINI_WORKING_MODEL.clear()
    key = "AIza" + "x" * 32
    key_fp = hashlib.sha256(key.encode()).hexdigest()[:20]
    app_mod._GEMINI_WORKING_MODEL[key_fp] = "gemini-3-flash-preview"
    rest_models: list[str] = []

    def fake_sdk(_parts, _system, model, api_key=None):
        return None, f"{model}/SDK: 429 RESOURCE_EXHAUSTED"

    def fake_rest(_parts, _system, model, api_key=None):
        rest_models.append(model)
        if model == "gemini-2.5-flash-lite":
            return "ok-lite", None
        return None, f"{model}/REST: 429"

    monkeypatch.setattr(app_mod, "_gemini_via_sdk", fake_sdk)
    monkeypatch.setattr(app_mod, "_gemini_via_rest", fake_rest)
    monkeypatch.setattr(app_mod, "_fetch_gemini_models_from_api", lambda *_a, **_k: ([], False))
    text = app_mod._gemini_generate_content([{"text": "hi"}], api_key=key)
    assert text == "ok-lite"
    assert "gemini-3-flash-preview" not in rest_models
