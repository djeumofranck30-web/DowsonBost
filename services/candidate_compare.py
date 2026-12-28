"""Applications of one offer side by side: the same questions asked of each CV, one line for each criterion.

Nothing new is worked out: these are the filters read when the candidate applied. No order of preference, and
nothing on the person (age, address, photo): somebody of the company chooses.
"""

from __future__ import annotations

import json
from typing import Any

from database import adapt_sql, connect
from services.companies import CompanyError
from services.company_offers import _APPLICATIONS_SQL, _application_from_row, get_offer
from services.interviews import attach_interviews
from services.offer_questions import attach_tests

LEAST, MOST = 2, 4
YES, NO, UNKNOWN = "yes", "no", "unknown"
# Shown only when one of the candidates does not meet them.
_WISHES = ("location", "contract", "work_mode", "salary", "availability")


def _asked(offer: dict[str, Any]) -> list[str]:
    """Filters set on the offer, whatever the CVs say."""
    return [
        code for code, wanted in (
            ("experience", offer["min_experience_years"]),
            ("diploma", offer["min_diploma"] not in ("", "none")),
            ("language_level", offer["languages"] and offer["language_level"]),
        ) if wanted
    ]


def _state(match: dict[str, Any], code: str) -> str:
    return NO if code in match.get("failed", ()) else UNKNOWN if code in match.get("unknown", ()) else YES


def _names(matches: list[dict[str, Any]], *keys: str) -> list[str]:
    return list(dict.fromkeys(name for match in matches for key in keys for name in match.get(key, ())))


def _criteria(offer: dict[str, Any], matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``states``: in the order of the candidates."""
    lines = [
        {
            "kind": kind, "name": name,
            # The offer may have changed between two applications: a skill nobody looked for is not missing.
            "states": [YES if name in match.get(found, ()) else NO if name in match.get(missing, ()) else UNKNOWN
                       for match in matches],
        }
        for kind, found, missing in (("skill", "found", "missing"), ("plus", "preferred_found", "preferred_missing"))
        for name in _names(matches, found, missing)
    ]
    for code in (*_asked(offer), *_WISHES):
        states = [_state(match, code) for match in matches]
        if code not in _WISHES or any(state != YES for state in states):
            lines.append({"kind": "criterion", "name": code, "states": states})
    for kind, names, missing in (
        ("language", offer["languages"], "missing_languages"),
        ("certification", offer["certifications"], "missing_certifications"),
    ):
        # A CV that does not name it does not prove the contrary.
        lines += [
            {"kind": kind, "name": name, "states": [UNKNOWN if name in match.get(missing, ()) else YES for match in matches]}
            for name in names
        ]
    return lines


def _answers(rows: list[Any]) -> list[dict[str, Any]]:
    """One line for each question; None for the candidate who was not asked."""
    given = [{one["text"]: one for one in json.loads(row["answers_json"] or "[]")} for row in rows]
    questions = dict.fromkeys(text for answers in given for text in answers)
    return [
        {
            "text": text,
            "kind": next(answers[text]["kind"] for answers in given if text in answers),
            "answers": [
                {"answer": answers[text]["answer"], "ok": answers[text]["ok"]} if text in answers else None
                for answers in given
            ],
        }
        for text in questions
    ]


def compare(company_id: int, offer_id: int, application_ids: list[int]) -> dict[str, Any]:
    chosen = list(dict.fromkeys(map(int, application_ids)))
    if not LEAST <= len(chosen) <= MOST:
        raise CompanyError("company.error.compare", least=LEAST, most=MOST)
    offer = get_offer(company_id, offer_id)
    marks = ", ".join("?" for _ in chosen)
    with connect() as conn:
        found = conn.execute(
            adapt_sql(f"{_APPLICATIONS_SQL} AND a.offer_id = ? AND a.id IN ({marks})"),
            (int(company_id), int(offer_id), *chosen),
        ).fetchall()
    if len(found) != len(chosen):  # one was withdrawn in the meantime
        raise CompanyError("company.error.application", status=404)
    rows = sorted(found, key=lambda row: chosen.index(int(row["id"])))
    applications = attach_tests(
        "company_id", company_id,
        attach_interviews("company_id", company_id, [_application_from_row(row) for row in rows]),
    )
    matches = [json.loads(row["match_json"] or "{}") for row in rows]
    return {
        "candidates": [
            {**application, "parts": match.get("parts") or {}} for application, match in zip(applications, matches)
        ],
        "criteria": _criteria(offer, matches),
        "answers": _answers(rows),
    }
