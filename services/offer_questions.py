"""Questions an offer asks when somebody applies, and its short skills test.

Both belong to the company: what it hopes to read and the right answers never leave the server. They inform the
recruiter, and refuse nobody. The time of the test is counted here, not by the browser.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from database import adapt_sql, connect, database_backend, existing_columns
from persistence import _json_dumps, _json_loads
from services.companies import CompanyError, now_iso

YES_NO, TEXT, CHOICE = "yesno", "text", "choice"
KINDS = (YES_NO, TEXT, CHOICE)
# The pages translate this sentence: the same one is in ``WorkPermit`` of frontend/src/components/OpenAbroad.tsx.
WORK_PERMIT, WORK_PERMIT_TEXT = "work_permit", "Avez-vous déjà le droit de travailler dans le pays de l'offre ?"
MAX_QUESTIONS = 5
MAX_TEST_QUESTIONS = 10
MAX_OPTIONS = 6
MAX_TEXT = 300
MAX_ANSWER = 1000
MAX_MINUTES = 60
# For the last answers to arrive.
_GRACE = timedelta(seconds=20)
# A third more, as for the exams: asked by the candidate, and never told to the company.
_EXTRA_TIME = 4 / 3


def ensure_question_tables(conn: Any) -> None:
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    if "hiring_json" not in existing_columns(conn, "company_offers"):
        conn.execute(f"ALTER TABLE company_offers ADD COLUMN {guard}hiring_json TEXT NOT NULL DEFAULT '{{}}'")
    if "answers_json" not in existing_columns(conn, "company_applications"):
        conn.execute(f"ALTER TABLE company_applications ADD COLUMN {guard}answers_json TEXT NOT NULL DEFAULT '[]'")
    # ``test_json``: the test as it was, which the company may change later.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS company_tests (
            application_id INTEGER PRIMARY KEY REFERENCES company_applications(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            test_json TEXT NOT NULL,
            answers_json TEXT NOT NULL DEFAULT '[]',
            started_at TEXT NOT NULL,
            ends_at TEXT NOT NULL DEFAULT '',
            finished_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS company_tests_company_idx ON company_tests (company_id)")


def _line(value: Any, limit: int = MAX_TEXT) -> str:
    return " ".join(str(value or "").replace("\x00", "").split())[:limit]


def _options(values: Any) -> list[str]:
    options = list(dict.fromkeys(filter(None, (_line(value, 200) for value in values or []))))[:MAX_OPTIONS]
    if len(options) < 2:
        raise CompanyError("company.error.question_options")
    return options


def clean_hiring(questions: list[dict[str, Any]], test: dict[str, Any] | None) -> dict[str, Any]:
    kept = []
    for number, question in enumerate(questions[:MAX_QUESTIONS], start=1):
        text, kind = _line(question.get("text")), question.get("kind")
        if not text:
            continue
        if kind not in KINDS:
            raise CompanyError("company.error.question_options")
        options = _options(question.get("options")) if kind == CHOICE else []
        possible = {YES_NO: ["yes", "no"], CHOICE: options, TEXT: []}[kind]
        kept.append(
            {
                "id": number, "text": text, "kind": kind, "options": options,
                "expected": [value for value in question.get("expected") or [] if value in possible],
                "required": bool(question.get("required", True)),
            }
        )
    asked = []
    for question in ((test or {}).get("questions") or [])[:MAX_TEST_QUESTIONS]:
        text = _line(question.get("text"), 600)
        if not text:
            continue
        options = _options(question.get("options"))
        answer = _line(question.get("answer"), 200)
        if answer not in options:
            raise CompanyError("company.error.test_answer")
        asked.append({"text": text, "options": options, "answer": answer})
    minutes = max(0, min(MAX_MINUTES, int((test or {}).get("minutes") or 0)))
    return {"questions": kept, "test": {"minutes": minutes, "questions": asked}}


def read_hiring(offer_id: int) -> dict[str, Any]:
    """For the company, and for this module."""
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT hiring_json FROM company_offers WHERE id = ?"), (int(offer_id),)).fetchone()
    found = _json_loads(row["hiring_json"], {}) if row else {}
    return {"questions": found.get("questions") or [], "test": found.get("test") or {"minutes": 0, "questions": []}}


def save_hiring(conn: Any, offer_id: int, hiring: dict[str, Any]) -> None:
    conn.execute(
        adapt_sql("UPDATE company_offers SET hiring_json = ? WHERE id = ?"), (_json_dumps(hiring), int(offer_id))
    )


def for_candidate(offer_id: int) -> dict[str, Any]:
    """Without what the company hopes to read, nor the right answers."""
    hiring = read_hiring(offer_id)
    return {
        "questions": [
            {key: question[key] for key in ("id", "text", "kind", "options", "required")}
            for question in hiring["questions"]
        ],
        "test": {"questions": len(hiring["test"]["questions"]), "minutes": hiring["test"]["minutes"]},
    }


def work_permit_answer(answers: dict[str, str]) -> list[dict[str, Any]]:
    """Asked for every offer, by the site and not by the company. It informs, and refuses nobody: ``ok`` stays None.
    Nothing for a page opened before the question existed."""
    answer = answers.get(WORK_PERMIT)
    return [{"text": WORK_PERMIT_TEXT, "kind": YES_NO, "answer": answer, "ok": None}] if answer in ("yes", "no") else []


def read_answers(offer_id: int, answers: dict[str, str]) -> list[dict[str, Any]]:
    """Answers of a candidate, with the question as it was asked. ``ok``: None when the company expects nothing."""
    found = []
    for question in read_hiring(offer_id)["questions"]:
        answer = str(answers.get(str(question["id"])) or "").replace("\x00", "").strip()[:MAX_ANSWER]
        possible = {YES_NO: ["yes", "no"], CHOICE: question["options"]}.get(question["kind"])
        if possible is not None and answer not in possible:
            answer = ""
        if not answer and question["required"]:
            raise CompanyError("company.error.answer_missing", question=question["text"])
        found.append(
            {
                "text": question["text"], "kind": question["kind"], "answer": answer,
                "ok": answer in question["expected"] if question["expected"] else None,
            }
        )
    return found


def answers_of(user_id: int) -> dict[int, list[dict[str, Any]]]:
    """Everything a candidate answered, by application: for the copy of their data."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT id, answers_json FROM company_applications WHERE user_id = ?"), (int(user_id),)
        ).fetchall()
    return {
        int(row["id"]): [{"question": one["text"], "answer": one["answer"]} for one in _json_loads(row["answers_json"], [])]
        for row in rows
    }


# --- The test -------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _application(conn: Any, user_id: int, offer_id: int) -> Any:
    row = conn.execute(
        adapt_sql("SELECT id, company_id FROM company_applications WHERE user_id = ? AND offer_id = ?"),
        (int(user_id), int(offer_id)),
    ).fetchone()
    if not row:
        raise CompanyError("company.error.application", status=404)
    return row


def _attempt(conn: Any, application_id: int) -> Any:
    return conn.execute(
        adapt_sql("SELECT * FROM company_tests WHERE application_id = ?"), (int(application_id),)
    ).fetchone()


def _finished(row: Any) -> bool:
    return bool(row["finished_at"]) or bool(row["ends_at"] and _now() > datetime.fromisoformat(row["ends_at"]) + _GRACE)


def _result(row: Any, *, details: bool = False) -> dict[str, Any]:
    questions, answers = _json_loads(row["test_json"], {})["questions"], _json_loads(row["answers_json"], [])
    answers += [""] * (len(questions) - len(answers))
    done = _finished(row)
    found: dict[str, Any] = {"status": "done" if done else "started", "total": len(questions)}
    if done:
        found["score"] = sum(1 for question, answer in zip(questions, answers) if question["answer"] == answer)
        if details:
            found["answers"] = [
                {"text": question["text"], "answer": answer, "expected": question["answer"]}
                for question, answer in zip(questions, answers)
            ]
    return found


def start_test(user_id: int, offer_id: int, extra_time: bool) -> dict[str, Any]:
    """The questions, and the seconds left. One attempt: a page opened again finds the same clock."""
    test = read_hiring(offer_id)["test"]
    with connect() as conn:
        application = _application(conn, user_id, offer_id)
        if not test["questions"] and not _attempt(conn, application["id"]):
            raise CompanyError("company.error.no_test", status=404)
        minutes = test["minutes"] * (_EXTRA_TIME if extra_time else 1)
        ends_at = (_now() + timedelta(minutes=minutes)).isoformat() if minutes else ""
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_tests (application_id, user_id, company_id, test_json, started_at, ends_at)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (application_id) DO NOTHING
                """
            ),
            (application["id"], int(user_id), application["company_id"], _json_dumps(test), now_iso(), ends_at),
        )
        row = _attempt(conn, application["id"])
    if _finished(row):
        raise CompanyError("company.error.test_done", status=409)
    questions = _json_loads(row["test_json"], {})["questions"]
    left = int((datetime.fromisoformat(row["ends_at"]) - _now()).total_seconds()) if row["ends_at"] else None
    return {
        "questions": [{"text": question["text"], "options": question["options"]} for question in questions],
        "answers": _json_loads(row["answers_json"], []),
        "seconds_left": None if left is None else max(0, left),
    }


def answer_test(user_id: int, offer_id: int, answers: list[str], done: bool) -> dict[str, Any]:
    """Kept at each answer: nothing is lost when the page closes. ``done``: the candidate has finished."""
    with connect() as conn:
        application = _application(conn, user_id, offer_id)
        row = _attempt(conn, application["id"])
        if not row or _finished(row):
            raise CompanyError("company.error.test_done", status=409)
        questions = _json_loads(row["test_json"], {})["questions"]
        kept = [
            answer if answer in question["options"] else ""
            for question, answer in zip(questions, [*answers, *[""] * len(questions)])
        ]
        conn.execute(
            adapt_sql("UPDATE company_tests SET answers_json = ?, finished_at = ? WHERE application_id = ?"),
            (_json_dumps(kept), now_iso() if done else "", application["id"]),
        )
        return _result(_attempt(conn, application["id"]))


def attach_tests(owner: str, owner_id: int, applications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds ``test``: ``todo``, ``started`` or ``done`` with its score. None when the offer has no test."""
    if owner not in ("user_id", "company_id"):
        raise ValueError(owner)
    with connect() as conn:
        rows = conn.execute(adapt_sql(f"SELECT * FROM company_tests WHERE {owner} = ?"), (int(owner_id),)).fetchall()
    taken = {int(row["application_id"]): _result(row) for row in rows}
    waiting: dict[int, dict[str, Any] | None] = {}
    for application in applications:
        offer_id = int(application["offer_id"])
        if int(application["id"]) not in taken and offer_id not in waiting:
            test = read_hiring(offer_id)["test"]
            total = len(test["questions"])
            waiting[offer_id] = {"status": "todo", "total": total, "minutes": test["minutes"]} if total else None
    return [
        {**application, "test": taken.get(int(application["id"])) or waiting.get(int(application["offer_id"]))}
        for application in applications
    ]


def test_details(application_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = _attempt(conn, application_id)
    return _result(row, details=True) if row else None
