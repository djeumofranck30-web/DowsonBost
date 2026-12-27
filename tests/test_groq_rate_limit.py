"""What the AI providers answer when a key is over its limit, and what the call does then."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from services import ai_turns, llm


class _Response:
    def __init__(self, status: int, retry_after: str | None = None) -> None:
        self.status_code = status
        self.ok = status == 200
        self.text = "Rate limit reached" if status == 429 else "Invalid API Key"
        self.headers = {"retry-after": retry_after} if retry_after else {}

    def json(self) -> dict:
        return {"choices": [{"message": {"content": "ok"}}]}


@pytest.fixture
def groq(monkeypatch):
    """Answers Groq gives in turn."""
    answers: list[_Response] = []
    monkeypatch.setattr(llm.requests, "post", lambda *_a, **_k: answers.pop(0))
    monkeypatch.setattr(llm, "collect_parallel_llm_slots", lambda: [("groq", "gsk_1")])
    return answers


def test_the_only_key_waits_as_long_as_groq_asks(groq):
    groq += [_Response(429, "0.2"), _Response(429, "0.3"), _Response(200)]
    start = ai_turns.time.monotonic()
    assert llm.call_llm("s", "u") == "ok"
    assert ai_turns.time.monotonic() - start >= 0.5
    assert groq == []


def test_a_day_used_up_is_not_waited_for(groq):
    groq += [_Response(429, "5400")]
    with pytest.raises(RuntimeError):
        llm.call_llm("s", "u")
    # Nobody asks this key again for a while.
    with pytest.raises(ai_turns.QuotaReached):
        ai_turns.with_a_turn([("groq", "gsk_1")], lambda _slot: "never")


def test_another_key_answers_at_once(groq, monkeypatch):
    monkeypatch.setattr(llm, "collect_parallel_llm_slots", lambda: [("groq", "gsk_1"), ("groq", "gsk_2")])
    groq += [_Response(429, "40"), _Response(200)]
    start = ai_turns.time.monotonic()
    assert llm.call_llm("s", "u") == "ok"
    assert ai_turns.time.monotonic() - start < 5


def test_other_errors_are_not_retried(groq):
    groq += [_Response(401)]
    with pytest.raises(RuntimeError, match="401"):
        llm.call_groq_text("s", "u", api_key="gsk_1")
    assert groq == []


_GOOGLE = (
    "429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota. %s'"
    ", 'details': [{'quotaId': 'GenerateRequestsPer%sPerProjectPerModel'}, {'retryDelay': '%s'}]}}"
)


@pytest.mark.parametrize(
    ("period", "wait", "spent"), [("Minute", 34.0, False), ("Day", None, True)]
)
def test_google_says_how_long_to_wait(monkeypatch, period, wait, spent):
    def refuse(**_kwargs):
        raise RuntimeError(_GOOGLE % ("x" * 300, period, "34s"))

    client = SimpleNamespace(models=SimpleNamespace(generate_content=refuse))
    monkeypatch.setattr(llm, "_gemini_client_for_key", lambda _key: client)
    monkeypatch.setattr(llm, "_gemini_via_rest", lambda _p, _s, model, **_k: (None, f"{model}/REST: HTTP 429"))
    monkeypatch.setattr(llm, "_fetch_gemini_models_from_api", lambda _key: ([], False))
    with pytest.raises(ai_turns.QuotaReached) as refused:
        llm.call_llm_direct("gemini", "s", "u", api_key="AIza" + "k" * 36)
    assert (refused.value.retry_after, refused.value.spent) == (wait, spent)


def test_no_credit_left_at_openai(monkeypatch):
    import openai

    def refuse(**_kwargs):
        raise RuntimeError("Error code: 429 - insufficient_quota")

    completions = SimpleNamespace(create=refuse)
    monkeypatch.setattr(
        openai, "OpenAI", lambda **_k: SimpleNamespace(chat=SimpleNamespace(completions=completions))
    )
    with pytest.raises(ai_turns.QuotaReached) as refused:
        llm.call_llm_direct("openai", "s", "u", api_key="sk-" + "k" * 30)
    assert refused.value.spent
