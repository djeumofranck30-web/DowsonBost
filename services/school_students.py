"""The students of a school one by one: groups, invitations by name, and the follow-up of those who agreed to it.

A student is only followed after ticking a box of their own, apart from joining the school. The school then sees
numbers (applications, interviews), never which companies, nor the CV. The student reads all that the advisers
write about them, and stops when they want: the notes and the appointment are then deleted.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from auth import EMAIL_PATTERN, preserve_person_name
from database import adapt_sql, connect, database_backend, existing_columns
from i18n import get_locale
from services import companies, school_alerts, school_outcomes, school_visits
from services.companies import CompanyError, now_iso

MAX_GROUPS = 60
MAX_IMPORTED = 500
INVITATION_DAYS = 90
MAX_NOTE = 2000
MAX_PLACE = 300
# A figure about fewer students would tell the story of one of them.
_ENOUGH = 3
_PERSONAL = "p-"
_GROUP = "g-"


def ensure_student_tables(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    for sql in (
        f"""
        CREATE TABLE IF NOT EXISTS school_groups (
            id {pk},
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            invite_code TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_groups_school_idx ON school_groups (school_id)",
        # Students invited by name, from the list of the school. Deleted once they join.
        f"""
        CREATE TABLE IF NOT EXISTS school_invitations (
            id {pk},
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            full_name TEXT NOT NULL DEFAULT '',
            group_id INTEGER NOT NULL DEFAULT 0,
            code TEXT NOT NULL UNIQUE,
            sent_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (school_id, email)
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS school_notes (
            id {pk},
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            school_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS school_notes_user_idx ON school_notes (user_id)",
        "CREATE INDEX IF NOT EXISTS school_notes_school_idx ON school_notes (school_id)",
    ):
        conn.execute(sql)
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    for table, column, typedef in (
        ("school_students", "group_id", "INTEGER NOT NULL DEFAULT 0"),
        # When the student agreed to be followed, or empty.
        ("school_students", "follow", "INTEGER NOT NULL DEFAULT 0"),
        ("school_students", "meets_at", "TEXT NOT NULL DEFAULT ''"),
        ("school_students", "meets_place", "TEXT NOT NULL DEFAULT ''"),
        ("school_students", "meets_set_at", "TEXT NOT NULL DEFAULT ''"),
        # « ,3,5, »: groups the offer was sent to. Empty: all the students.
        ("school_shares", "group_ids", "TEXT NOT NULL DEFAULT ''"),
    ):
        if column not in existing_columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {guard}{column} {typedef}")


# --- Groups ---------------------------------------------------------------


def _group_name(name: str) -> str:
    name = " ".join(name.replace("\x00", "").split())[:80]
    if len(name) < 2:
        raise CompanyError("school.error.group_name")
    return name


def list_groups(school_id: int) -> list[dict[str, Any]]:
    """``found``: None when the group is too small to give a figure."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT g.id, g.name, g.invite_code AS code, g.ends_on, COUNT(s.user_id) AS students,
                    COALESCE(SUM(CASE WHEN s.found_at <> '' THEN 1 ELSE 0 END), 0) AS found
                FROM school_groups g LEFT JOIN school_students s ON s.group_id = g.id AND s.school_id = g.school_id
                WHERE g.school_id = ? GROUP BY g.id, g.name, g.invite_code, g.ends_on ORDER BY LOWER(g.name), g.id
                """
            ),
            (int(school_id),),
        ).fetchall()
    return [
        {
            "id": int(row["id"]), "name": row["name"], "code": row["code"], "students": int(row["students"]),
            "ends_on": row["ends_on"],
            "found": int(row["found"]) if int(row["students"]) >= _ENOUGH else None,
        }
        for row in rows
    ]


def save_group(school_id: int, name: str, group_id: int | None = None, ends_on: str | None = None) -> int:
    """``ends_on``: last day of the training, see ``services.school_outcomes``. None: left as it is."""
    name = _group_name(name)
    ends_on = None if ends_on is None else school_outcomes.clean_end(ends_on)
    with connect() as conn:
        if group_id is not None:
            if not conn.execute(
                adapt_sql("UPDATE school_groups SET name = ?, ends_on = COALESCE(?, ends_on) WHERE id = ? AND school_id = ?"),
                (name, ends_on, int(group_id), int(school_id)),
            ).rowcount:
                raise CompanyError("school.error.group", status=404)
            return int(group_id)
        known = conn.execute(
            adapt_sql("SELECT id, name FROM school_groups WHERE school_id = ?"), (int(school_id),)
        ).fetchall()
        same = next((row for row in known if row["name"].lower() == name.lower()), None)
        if same:
            return int(same["id"])
        if len(known) >= MAX_GROUPS:
            raise CompanyError("school.error.too_many_groups", count=MAX_GROUPS)
        row = conn.execute(
            adapt_sql(
                "INSERT INTO school_groups (school_id, name, invite_code, ends_on, created_at) VALUES (?, ?, ?, ?, ?) RETURNING id"
            ),
            (int(school_id), name, _GROUP + secrets.token_urlsafe(12), ends_on or "", now_iso()),
        ).fetchone()
    return int(row["id"])


def delete_group(school_id: int, group_id: int) -> None:
    """Its students stay in the school, without a group."""
    with connect() as conn:
        if not conn.execute(
            adapt_sql("DELETE FROM school_groups WHERE id = ? AND school_id = ?"), (int(group_id), int(school_id))
        ).rowcount:
            raise CompanyError("school.error.group", status=404)
        for table in ("school_students", "school_invitations", "school_requests"):
            conn.execute(
                adapt_sql(f"UPDATE {table} SET group_id = 0 WHERE group_id = ? AND school_id = ?"),
                (int(group_id), int(school_id)),
            )


def move(school_id: int, student_id: int, group_id: int) -> None:
    """Only a student whose name the school sees can be moved."""
    if group_id and group_id not in {group["id"] for group in list_groups(school_id)}:
        raise CompanyError("school.error.group", status=404)
    with connect() as conn:
        if not conn.execute(
            adapt_sql("UPDATE school_students SET group_id = ? WHERE user_id = ? AND school_id = ? AND show_name = 1"),
            (int(group_id), int(student_id), int(school_id)),
        ).rowcount:
            raise CompanyError("school.error.student", status=404)


# --- Invitations by name --------------------------------------------------

_FIELDS = {
    "nom": "last", "prenom": "first", "nom complet": "name", "eleve": "name", "etudiant": "name", "name": "name",
    "full name": "name", "nom et prenom": "name", "last name": "last", "first name": "first", "apprenti": "name",
    "e-mail": "email", "email": "email", "mail": "email", "adresse e-mail": "email", "courriel": "email",
    "adresse mail": "email", "groupe": "group", "classe": "group", "formation": "group", "group": "group", "class": "group",
}


def import_list(school_id: int, data: bytes, *, save: bool) -> dict[str, Any]:
    """Lines of the file with what is wrong, and the invitations to send (``invite_all``) once saved."""
    from services.offer_import import read_table

    lines = read_table(data, _FIELDS)
    if not lines or not any(line.get("email") for line in lines):
        raise CompanyError("school.error.list_empty")
    if len(lines) > MAX_IMPORTED:
        raise CompanyError("company.error.import_lines", count=MAX_IMPORTED)
    found, seen, waiting = [], set(), []
    now = now_iso()
    for number, line in enumerate(lines, start=2):
        email = line.get("email", "").strip().lower()
        name = line.get("name") or f"{line.get('first', '')} {line.get('last', '')}"
        name = preserve_person_name(name.replace("\x00", ""))[:160]
        group = " ".join(line.get("group", "").split())[:80]
        problem = "" if EMAIL_PATTERN.match(email) else "email" if email else "empty"
        problem = "twice" if email in seen else problem
        seen.add(email)
        found.append({"line": number, "name": name, "email": email, "group": group, "problem": problem})
        if save and not problem:
            group_id = save_group(school_id, group) if len(group) >= 2 else 0
            code = _PERSONAL + secrets.token_urlsafe(24)
            with connect() as conn:
                row = conn.execute(
                    adapt_sql(
                        """
                        INSERT INTO school_invitations (school_id, email, full_name, group_id, code, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT (school_id, email) DO UPDATE SET full_name = excluded.full_name,
                            group_id = excluded.group_id RETURNING id, sent_at
                        """
                    ),
                    (int(school_id), email, name, group_id, code, now),
                ).fetchone()
            if not row["sent_at"]:  # a list sent again does not write twice
                waiting.append(int(row["id"]))
    return {"lines": found, "waiting": waiting}


def invite_all(school_id: int, school: str, invitation_ids: list[int], locale: str = "") -> int:
    """One e-mail each. Run in background: never raises. Marked before sending, so that nobody is written to twice."""
    sent = 0
    for number in invitation_ids:
        with connect() as conn:
            row = conn.execute(
                adapt_sql(
                    """
                    UPDATE school_invitations SET sent_at = ? WHERE id = ? AND school_id = ? AND sent_at = ''
                    RETURNING email, full_name, code
                    """
                ),
                (now_iso(), int(number), int(school_id)),
            ).fetchone()
        if not row:
            continue
        done = companies.send_mail(
            row["email"], row["full_name"], locale or get_locale(), "student_invited", f"/ecole#{row['code']}",
            {"company": school, "days": INVITATION_DAYS}, invited=True,
        )
        if not done:
            with connect() as conn:
                conn.execute(adapt_sql("UPDATE school_invitations SET sent_at = '' WHERE id = ?"), (int(number),))
        sent += int(done)
    return sent


def waiting_invitations(school_id: int) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT i.id, i.email, i.full_name AS name, i.sent_at, COALESCE(g.name, '') AS "group", i.code
                FROM school_invitations i LEFT JOIN school_groups g ON g.id = i.group_id
                WHERE i.school_id = ? ORDER BY LOWER(i.full_name), i.id
                """
            ),
            (int(school_id),),
        ).fetchall()
    from email_service import email_configured

    configured = email_configured()
    # Without an e-mail service, the school hands the links out itself.
    return [{**{key: row[key] for key in ("id", "email", "name", "sent_at", "group")},
             "code": "" if configured else row["code"]} for row in rows]


def cancel_invitation(school_id: int, invitation_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM school_invitations WHERE id = ? AND school_id = ?"),
            (int(invitation_id), int(school_id)),
        )


def behind_code(conn: Any, code: str) -> dict[str, Any] | None:
    if code.startswith(_GROUP):
        row = conn.execute(
            adapt_sql("SELECT school_id, id AS group_id, name FROM school_groups WHERE invite_code = ?"), (code,)
        ).fetchone()
        return {"school_id": row["school_id"], "group_id": row["group_id"], "group": row["name"], "invited": 0} if row else None
    if code.startswith(_PERSONAL):
        oldest = (datetime.now(timezone.utc) - timedelta(days=INVITATION_DAYS)).isoformat()
        row = conn.execute(
            adapt_sql(
                """
                SELECT i.id, i.school_id, i.group_id, COALESCE(g.name, '') AS name FROM school_invitations i
                LEFT JOIN school_groups g ON g.id = i.group_id WHERE i.code = ? AND i.created_at > ?
                """
            ),
            (code, oldest),
        ).fetchone()
        return {
            "school_id": row["school_id"], "group_id": row["group_id"], "group": row["name"], "invited": row["id"],
        } if row else None
    return None


def arrived(conn: Any, user_id: int, school: dict[str, Any]) -> None:
    """The student goes to the group of the link; an invitation by name serves once."""
    if school["group_id"]:
        conn.execute(
            adapt_sql("UPDATE school_students SET group_id = ? WHERE user_id = ?"), (school["group_id"], int(user_id))
        )
    if school["invited"] and not conn.execute(
        adapt_sql("DELETE FROM school_invitations WHERE id = ?"), (school["invited"],)
    ).rowcount:
        raise CompanyError("school.error.invitation", status=404)


# --- Follow-up ------------------------------------------------------------


def set_follow(user_id: int, wanted: bool) -> None:
    with connect() as conn:
        if wanted:
            conn.execute(adapt_sql("UPDATE school_students SET follow = 1 WHERE user_id = ?"), (int(user_id),))
            return
        conn.execute(
            adapt_sql(
                "UPDATE school_students SET follow = 0, meets_at = '', meets_place = '', meets_set_at = '', help_after = '',"
                " placement_asked_at = '' WHERE user_id = ?"
            ),
            (int(user_id),),
        )
        conn.execute(adapt_sql("DELETE FROM school_notes WHERE user_id = ?"), (int(user_id),))
        school_visits.forget(conn, user_id)


_PROGRESS = f"""
    SELECT u.id, u.full_name, u.target_job_title, u.search_status, u.last_login_at, s.found_at, s.group_id,
        s.meets_at, s.meets_place, s.help_after, s.placement_asked_at,
        COALESCE((SELECT g.ends_on FROM school_groups g WHERE g.id = s.group_id), '') AS ends_on, {school_alerts.SINCE} AS since,
        (SELECT MAX(a.created_at) FROM company_applications a WHERE a.user_id = u.id) AS applied_here,
        (SELECT MAX(r.status_updated_at) FROM analysis_results r WHERE r.user_id = u.id
            AND r.application_status IN ('applied', 'interview', 'offer', 'rejected')) AS applied_elsewhere,
        (SELECT COUNT(*) FROM analyses a WHERE a.user_id = u.id) AS analyses,
        (SELECT COUNT(*) FROM cv_documents d WHERE d.user_id = u.id) AS has_cv,
        (SELECT COUNT(*) FROM company_applications a WHERE a.user_id = u.id)
            + (SELECT COUNT(*) FROM analysis_results r WHERE r.user_id = u.id
               AND r.application_status IN ('applied', 'interview', 'offer', 'rejected')) AS applications,
        (SELECT COUNT(*) FROM company_applications a WHERE a.user_id = u.id AND a.status IN ('interview', 'hired'))
            + (SELECT COUNT(*) FROM analysis_results r WHERE r.user_id = u.id
               AND r.application_status IN ('interview', 'offer')) AS interviews
    FROM school_students s JOIN users u ON u.id = s.user_id
"""


def _progress(row: Any) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": row["full_name"],
        "title": row["target_job_title"] or "",
        "search_status": row["search_status"],
        "last_seen_at": row["last_login_at"] or "",
        "found": bool(row["found_at"]),
        "group_id": int(row["group_id"]),
        "meets_at": row["meets_at"],
        "meets_place": row["meets_place"],
        "cv": bool(row["has_cv"]),
        "analyses": int(row["analyses"]),
        "applications": int(row["applications"]),
        "interviews": int(row["interviews"]),
        "searching_days": 0 if row["found_at"] else school_alerts.days_since(row["since"]),
        "last_applied_at": max(row["applied_here"] or "", row["applied_elsewhere"] or ""),
    }


def _help(row: Any, weeks: int) -> list[str]:
    """Why the school is told that this student needs help, see ``services.school_alerts``."""
    if row["ends_on"] and row["ends_on"] < now_iso()[:10]:  # the training is over
        return []
    return school_alerts.reasons(_progress(row), weeks)


def _notes(conn: Any, column: str, number: int) -> dict[int, list[dict[str, Any]]]:
    rows = conn.execute(
        adapt_sql(
            f"""
            SELECT n.id, n.user_id, n.body, n.created_at, n.author_id, COALESCE(u.full_name, '') AS author
            FROM school_notes n LEFT JOIN users u ON u.id = n.author_id WHERE n.{column} = ? ORDER BY n.id DESC
            """
        ),
        (int(number),),
    ).fetchall()
    found: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        found.setdefault(int(row["user_id"]), []).append(
            {key: row[key] for key in ("id", "body", "created_at", "author", "author_id")}
        )
    return found


def followed(school_id: int, reader_id: int) -> list[dict[str, Any]]:
    """Those who agreed, the ones who still search first and, among them, those silent for the longest."""
    now = now_iso()
    with connect() as conn:
        weeks = school_alerts.weeks_of(conn, school_id)
        works = school_visits.read(conn, "school_id", school_id)
        rows = conn.execute(
            adapt_sql(
                f"""
                {_PROGRESS} WHERE s.school_id = ? AND s.follow = 1 AND u.blocked_at = ''
                ORDER BY CASE WHEN s.found_at = '' THEN 0 ELSE 1 END, COALESCE(u.last_login_at, ''), u.id
                """
            ),
            (int(school_id),),
        ).fetchall()
        notes = _notes(conn, "school_id", school_id)
    return [
        {
            **_progress(row),
            "help": _help(row, weeks) if row["help_after"] <= now else [],
            **_work(works.get(int(row["id"])), row["placement_asked_at"]),
            "notes": [
                {**{key: note[key] for key in ("id", "body", "created_at", "author")}, "mine": note["author_id"] == reader_id}
                for note in notes.get(int(row["id"]), [])
            ],
        }
        for row in rows
    ]


def _work(work: dict[str, Any] | None, asked_at: str) -> dict[str, Any]:
    if not work:
        return {"placement": None, "visits": [], "visit_step": "", "placement_asked_at": asked_at}
    return {
        **work, "visit_step": school_visits.next_step(work["placement"], work["visits"]), "placement_asked_at": asked_at,
    }


def count_to_help(school_id: int) -> dict[str, int]:
    """For the home page of the school and its e-mail of Monday: numbers, no name."""
    students = followed(school_id, 0)
    return {
        "help": sum(1 for student in students if student["help"]),
        "visits": sum(1 for student in students if student["visit_step"] in ("late", "report")),
    }


def seen_by_student(user_id: int, membership: dict[str, Any]) -> dict[str, Any]:
    """What the school sees of this student, and all that its advisers wrote."""
    with connect() as conn:
        outcomes = school_outcomes.answers_of(conn, user_id)
        group = conn.execute(
            adapt_sql("SELECT name FROM school_groups WHERE id = ?"), (int(membership["group_id"]),)
        ).fetchone()
        answer: dict[str, Any] = {"group": group["name"] if group else "", "follow": bool(membership["follow"]), "outcomes": outcomes}
        if membership["follow"]:
            row = conn.execute(adapt_sql(f"{_PROGRESS} WHERE s.user_id = ?"), (int(user_id),)).fetchone()
            answer["progress"] = _progress(row)
            weeks = school_alerts.weeks_of(conn, int(membership["school_id"]))
            # The alert itself, even while the adviser has put it off.
            answer["help"] = _help(row, weeks)
            answer.update(_work(school_visits.read(conn, "user_id", user_id).get(int(user_id)), row["placement_asked_at"]))
            answer["notes"] = [
                {key: note[key] for key in ("id", "body", "created_at", "author")}
                for note in _notes(conn, "user_id", user_id).get(int(user_id), [])
            ]
    return answer


def _followed_student(conn: Any, school_id: int, student_id: int) -> None:
    if not conn.execute(
        adapt_sql("SELECT 1 FROM school_students WHERE user_id = ? AND school_id = ? AND follow = 1"),
        (int(student_id), int(school_id)),
    ).fetchone():
        raise CompanyError("school.error.student", status=404)


def add_note(school_id: int, author_id: int, student_id: int, body: str) -> None:
    body = body.replace("\x00", "").strip()[:MAX_NOTE]
    if not body:
        raise CompanyError("company.error.empty_message")
    with connect() as conn:
        _followed_student(conn, school_id, student_id)
        conn.execute(
            adapt_sql("INSERT INTO school_notes (user_id, school_id, author_id, body, created_at) VALUES (?, ?, ?, ?, ?)"),
            (int(student_id), int(school_id), int(author_id), body, now_iso()),
        )


def delete_note(school_id: int, author_id: int, note_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM school_notes WHERE id = ? AND school_id = ? AND author_id = ?"),
            (int(note_id), int(school_id), int(author_id)),
        )


def set_meeting(school_id: int, student_id: int, meets_at: str, place: str) -> str:
    """Next appointment; empty: none any more. Returns the moment in UTC."""
    if meets_at:
        try:
            moment = datetime.fromisoformat(meets_at.replace("Z", "+00:00"))
            if moment.tzinfo is None or moment <= datetime.now(timezone.utc):
                raise ValueError("past or without a time zone")
            meets_at = moment.astimezone(timezone.utc).replace(second=0, microsecond=0).isoformat()
        except (ValueError, OverflowError) as exc:
            raise CompanyError("company.error.interview_date") from exc
    place = " ".join(place.replace("\x00", "").split())[:MAX_PLACE] if meets_at else ""
    with connect() as conn:
        _followed_student(conn, school_id, student_id)
        conn.execute(
            adapt_sql("UPDATE school_students SET meets_at = ?, meets_place = ?, meets_set_at = ? WHERE user_id = ?"),
            (meets_at, place, now_iso(), int(student_id)),
        )
    return meets_at


def appointments_of(user: dict[str, Any]) -> list[dict[str, Any]]:
    """For the calendar of a school, of its advisers or of a student."""
    if user["account_type"] not in ("school", "candidate"):
        return []
    school = user["account_type"] == "school"
    column, number = ("s.school_id", user["school_id"]) if school else ("s.user_id", user["id"])
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT s.user_id, s.meets_at, s.meets_place, s.meets_set_at, u.full_name, c.name
                FROM school_students s JOIN users u ON u.id = s.user_id JOIN schools c ON c.user_id = s.school_id
                WHERE {column} = ? AND s.follow = 1 AND s.meets_at <> '' ORDER BY s.meets_at
                """
            ),
            (int(number),),
        ).fetchall()
    return [
        {
            "uid": f"suivi-{row['user_id']}", "starts_at": row["meets_at"], "place": row["meets_place"],
            "updated_at": row["meets_set_at"], "name": row["full_name"] if school else row["name"],
        }
        for row in rows
    ] + school_visits.in_calendar(user)
