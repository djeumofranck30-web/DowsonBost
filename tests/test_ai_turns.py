"""Many analyses share the AI keys: nobody waits for the end of somebody else's."""

from __future__ import annotations

import contextvars
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from services import ai_turns
from services.ai_turns import QuotaReached, with_a_turn
from services.llm_usage import bind_usage_user_id

KEY = ("gemini", "k1")
OTHER = ("groq", "k2")


def _as_candidate(user_id: int, call, slots=(KEY,)):
    def run():
        bind_usage_user_id(user_id)
        return with_a_turn(list(slots), call)

    return lambda: contextvars.Context().run(run)


def _wait_until(condition) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.005)


def test_the_candidates_take_turns(monkeypatch):
    """The second candidate arrives after ten calls of the first, and does not wait for them."""
    monkeypatch.setattr(ai_turns, "AI_CALLS_AT_ONCE_PER_KEY", 1)
    served: list[int] = []
    door = threading.Event()

    def call(owner):
        def ask(_slot):
            door.wait(5)
            served.append(owner)

        return ask

    with ThreadPoolExecutor(20) as pool:
        for owner, calls in ((1, 10), (2, 3)):
            for _ in range(calls):
                waiting = len(ai_turns._waiting)
                running = sum(ai_turns._running.values())
                pool.submit(_as_candidate(owner, call(owner)))
                _wait_until(lambda: len(ai_turns._waiting) + sum(ai_turns._running.values()) > waiting + running)
        door.set()
    assert served == [1, 2, 1, 2, 1, 2] + [1] * 7
    assert not ai_turns._running and not ai_turns._last_served


def test_a_refused_key_is_left_alone_then_starts_slower():
    asked: list[float] = []
    refusals = [QuotaReached("429", retry_after=0.3)]

    def ask(_slot):
        asked.append(time.monotonic())
        if refusals:
            raise refusals.pop()
        return "ok"

    assert with_a_turn([KEY], ask) == "ok"
    assert asked[1] - asked[0] >= 0.3
    assert ai_turns._keys[KEY].at_once < 2


def test_a_busy_or_refused_key_leaves_its_place_to_the_other():
    def ask(slot):
        if slot == KEY:
            raise QuotaReached("429", retry_after=30)
        return slot

    assert with_a_turn([KEY, OTHER], ask) == OTHER
    assert with_a_turn([KEY, OTHER], ask, max_wait=0) == OTHER
    with pytest.raises(QuotaReached):
        with_a_turn([KEY], ask, max_wait=0)


def test_nobody_waits_for_a_key_without_any_call_left():
    def spent(_slot):
        time.sleep(0.1)
        raise QuotaReached("429", spent=True)

    with ThreadPoolExecutor(4) as pool:
        results = [pool.submit(_as_candidate(user, spent)) for user in range(4)]
    assert all(isinstance(result.exception(), QuotaReached) for result in results)


def test_the_wait_is_bounded_in_front_of_a_screen_only():
    with pytest.raises(QuotaReached):
        with_a_turn([KEY], _refuse_for(0.2), max_wait=0.05)
    time.sleep(0.3)
    with ai_turns.patient_calls():
        assert ai_turns._max_wait.get() is None
    assert ai_turns._max_wait.get() == ai_turns.AI_TURN_MAX_WAIT_SEC


def _refuse_for(seconds: float):
    def ask(_slot):
        raise QuotaReached("429", retry_after=seconds)

    return ask


def test_another_error_gives_the_turn_back():
    def broken(_slot):
        raise ValueError("answer without JSON")

    with pytest.raises(ValueError):
        with_a_turn([KEY], broken)
    assert ai_turns._keys[KEY].running == 0


def test_planned_searches_come_after(monkeypatch):
    monkeypatch.setattr(ai_turns, "AI_CALLS_AT_ONCE_PER_KEY", 1)
    door = threading.Event()
    served: list[str] = []

    def ask(name, planned):
        with ai_turns.patient_calls(planned=planned):
            with_a_turn([KEY], lambda _slot: (door.wait(5), served.append(name)))

    with ThreadPoolExecutor(3) as pool:
        for number, (name, planned) in enumerate((("first", True), ("planned", True), ("awaited", False))):
            pool.submit(ask, name, planned)
            _wait_until(lambda: len(ai_turns._waiting) == number and ai_turns._running)  # noqa: B023
        door.set()
    assert served == ["first", "awaited", "planned"]
