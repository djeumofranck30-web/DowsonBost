"""Who asks the AI next, when many analyses share the same keys.

Every call takes a turn first. The candidate with the fewest calls running goes first,
then the one served the longest ago: a hundred analyses move forward together, and a new
one gets its first scores without waiting for the end of the others. The searches planned
by the candidates come after the calls that someone is waiting for.

Each key finds its own pace. It starts wide open; when the provider refuses a call for
its limit per minute, everyone leaves that key alone for the time asked, then half as
many calls run at once, and the number grows again with the answers. A free key and a
paid one therefore need no setting.

The turns are counted inside each process.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TypeVar

from constants import (
    AI_CALLS_AT_ONCE_PER_KEY,
    AI_KEY_MAX_PAUSE_SEC,
    AI_KEY_REFUSALS_BEFORE_REST,
    AI_KEY_REST_SEC,
    AI_TURN_MAX_WAIT_SEC,
)
from services.llm_usage import current_usage_user_id

Slot = tuple[str, str]
Answer = TypeVar("Answer")

# How long a call may wait for its turn; None: as long as a key still answers.
_max_wait: ContextVar[float | None] = ContextVar("ai_turn_max_wait", default=AI_TURN_MAX_WAIT_SEC)
_planned: ContextVar[bool] = ContextVar("ai_turn_planned", default=False)


class QuotaReached(RuntimeError):
    """The provider refuses more calls with this key for now."""

    def __init__(self, message: str, *, retry_after: float | None = None, spent: bool = False) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        # The limit of the day, or no credit left: the next minute changes nothing.
        self.spent = spent or bool(retry_after and retry_after > AI_KEY_MAX_PAUSE_SEC)


class _Key:
    def __init__(self) -> None:
        self.running = 0
        self.at_once = float(AI_CALLS_AT_ONCE_PER_KEY)
        self.paused_until = 0.0
        self.resting_until = 0.0
        self.refusals = 0

    def is_free(self, now: float) -> bool:
        return now >= self.paused_until and self.running < max(1, int(self.at_once))


class _Ticket:
    def __init__(self, owner: object, slots: list[Slot], number: int) -> None:
        self.owner = owner
        self.slots = slots
        self.number = number
        self.planned = _planned.get()
        self.slot: Slot | None = None
        self.called = threading.Event()


_lock = threading.Lock()
_keys: dict[Slot, _Key] = {}
_waiting: list[_Ticket] = []
_numbers = itertools.count(1)
_running: Counter[object] = Counter()
_last_served: dict[object, int] = {}


def forget_turns() -> None:
    """Start again from nothing (tests)."""
    with _lock:
        for state in (_keys, _waiting, _running, _last_served):
            state.clear()


@contextmanager
def patient_calls(*, planned: bool = False) -> Iterator[None]:
    """For work done in the background: wait for a turn rather than go on without the AI."""
    token = _max_wait.set(None)
    planned_token = _planned.set(planned)
    try:
        yield
    finally:
        _max_wait.reset(token)
        _planned.reset(planned_token)


def _key(slot: Slot) -> _Key:
    return _keys.setdefault(slot, _Key())


def _give_turns() -> None:
    """Call the next tickets while a key is free. The lock is held."""
    now = time.monotonic()
    for ticket in [t for t in _waiting if all(_key(slot).resting_until > now for slot in t.slots)]:
        _waiting.remove(ticket)
        ticket.called.set()  # without a key: no use waiting
    while _waiting:
        free = {
            slot
            for slot in {slot for ticket in _waiting for slot in ticket.slots}
            if _key(slot).resting_until <= now and _key(slot).is_free(now)
        }
        ready = [ticket for ticket in _waiting if free.intersection(ticket.slots)]
        if not ready:
            return
        ticket = min(
            ready, key=lambda t: (t.planned, _running[t.owner], _last_served.get(t.owner, 0), t.number)
        )
        ticket.slot = next(slot for slot in ticket.slots if slot in free)
        _waiting.remove(ticket)
        _key(ticket.slot).running += 1
        _running[ticket.owner] += 1
        _last_served[ticket.owner] = next(_numbers)
        ticket.called.set()


def _give_turns_later(delay: float) -> None:
    def _resume() -> None:
        with _lock:
            _give_turns()

    timer = threading.Timer(delay + 0.05, _resume)
    timer.daemon = True
    timer.start()


def _take(slots: list[Slot], max_wait: float | None) -> _Ticket:
    owner = current_usage_user_id()
    with _lock:
        ticket = _Ticket(owner, slots, next(_numbers))
        if owner is None:
            ticket.owner = ticket  # nobody in particular: a turn like anyone else
        _waiting.append(ticket)
        _give_turns()
    if not ticket.called.wait(max_wait):
        with _lock:
            if not ticket.called.is_set():
                _waiting.remove(ticket)
    if ticket.slot is None:
        raise QuotaReached("429 : limite de l'IA atteinte (quota)")
    return ticket


def _give_back(ticket: _Ticket, *, answered: bool = False, refusal: QuotaReached | None = None) -> None:
    with _lock:
        now = time.monotonic()
        key = _key(ticket.slot)
        if refusal and refusal.spent:
            key.resting_until = now + min(max(refusal.retry_after or 0.0, AI_KEY_REST_SEC), 3600.0)
        elif refusal and now >= key.paused_until:
            # The other calls refused at the same moment say nothing more.
            key.refusals += 1
            key.at_once = max(1.0, key.running // 2)
            pause = refusal.retry_after or min(AI_KEY_MAX_PAUSE_SEC, 5.0 * 2 ** (key.refusals - 1))
            key.paused_until = now + pause
            if key.refusals >= AI_KEY_REFUSALS_BEFORE_REST:
                key.refusals = 0
                key.resting_until = now + AI_KEY_REST_SEC
            _give_turns_later(pause)
        elif answered:
            key.refusals = 0
            key.at_once = min(float(AI_CALLS_AT_ONCE_PER_KEY), key.at_once + 0.25)
        key.running = max(0, key.running - 1)
        _running[ticket.owner] -= 1
        if _running[ticket.owner] <= 0:
            del _running[ticket.owner]
            if all(other.owner != ticket.owner for other in _waiting):
                _last_served.pop(ticket.owner, None)
        _give_turns()


def with_a_turn(
    slots: list[Slot], call: Callable[[Slot], Answer], *, max_wait: float | None | str = "usual"
) -> Answer:
    """``call`` with the first of these keys that is free. A key over its limit is not a failure:
    the call waits for its turn again, with any of the keys. ``max_wait`` 0: now or never.
    """
    limit = _max_wait.get() if max_wait == "usual" else max_wait
    deadline = None if limit is None else time.monotonic() + float(limit)
    while True:
        ticket = _take(slots, None if deadline is None else max(0.0, deadline - time.monotonic()))
        try:
            answer = call(ticket.slot)
        except QuotaReached as refusal:
            _give_back(ticket, refusal=refusal)
            continue
        except BaseException:
            _give_back(ticket)
            raise
        _give_back(ticket, answered=True)
        return answer
