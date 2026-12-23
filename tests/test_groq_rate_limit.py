"""Several analyses share one Groq key: they wait for the next minute when it is over its limit."""

from __future__ import annotations

import pytest

from services import llm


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
    """Answers Groq gives in turn, and the waits between them."""
    answers: list[_Response] = []
    waits: list[float] = []
    monkeypatch.setattr(llm.requests, "post", lambda *_a, **_k: answers.pop(0))
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    monkeypatch.setattr(llm, "collect_parallel_llm_slots", lambda: [("groq", "gsk_1")])
    return answers, waits


def test_the_only_key_waits_as_long_as_groq_asks(groq):
    answers, waits = groq
    answers += [_Response(429, "21.5"), _Response(429, "40"), _Response(200)]
    assert llm.call_groq_text("s", "u", api_key="gsk_1") == "ok"
    assert waits == [21.5, 40]


def test_a_day_used_up_is_not_waited_for(groq):
    answers, waits = groq
    answers += [_Response(429, "5400")]
    with pytest.raises(RuntimeError, match="429"):
        llm.call_groq_text("s", "u", api_key="gsk_1")
    assert waits == []


def test_with_another_key_the_wait_stays_short(groq, monkeypatch):
    answers, waits = groq
    monkeypatch.setattr(llm, "collect_parallel_llm_slots", lambda: [("groq", "gsk_1"), ("gemini", "g")])
    answers += [_Response(429, "40"), _Response(429, "40")]
    with pytest.raises(RuntimeError, match="429"):
        llm.call_groq_text("s", "u", api_key="gsk_1")
    assert waits == [llm.GROQ_RATE_LIMIT_RETRY_SEC]


def test_other_errors_are_not_retried(groq):
    answers, waits = groq
    answers += [_Response(401)]
    with pytest.raises(RuntimeError, match="401"):
        llm.call_groq_text("s", "u", api_key="gsk_1")
    assert waits == []
