"""Reports about what companies and candidates write, and the decisions of the administrator.

Regulation (EU) 2022/2065 (DSA), for every host whatever its size: anyone can report a content (article 16),
the reporter gets a receipt then the decision, and the author gets the reasons (article 17).

A candidate can also be blocked, with the same reasons: see ``CANDIDATE``.

To make another kind of content reportable, add it to ``TARGETS``, then its names ``report.kind.<kind>`` and
``report.measure.<measure>`` in ``locales/``.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from auth import EMAIL_PATTERN, get_user_by_id, set_account_blocked
from database import adapt_sql, connect, database_backend
from i18n import get_locale, t
from observability import get_logger
from services import company_images, recruitment_reviews, site_reviews
from services.companies import (
    STATUS_APPROVED,
    STATUS_REFUSED,
    CompanyError,
    get_company,
    now_iso,
    set_company_status,
)
from services.company_showcase import PAGE_TEXTS, PUBLISHERS, SCHOOL, set_post_removed

logger = get_logger(__name__)

CHILD_ABUSE = "child_abuse"
# With the names for the administrator; the interface translates its own (frontend/src/components/ReportButton.tsx).
REASONS = {
    "scam": "Arnaque ou fausse offre",
    "discrimination": "Discrimination",
    "hate": "Haine, menace ou harcèlement",
    "privacy": "Données personnelles publiées sans accord",
    "copyright": "Image, texte ou marque utilisés sans droit",
    CHILD_ABUSE: "Contenu sexuel impliquant un mineur",
    "illegal": "Autre contenu illégal",
    "rules": "Contraire aux règles de publication",
}
URGENT_REASONS = (CHILD_ABUSE, "hate")
# Not a content but a whole account: its author is told with the texts ``report.account.*``.
CANDIDATE = "candidate"
SUSPEND = "suspend"
SUSPEND_SCHOOL = "suspend_school"
MIN_DETAILS = 10
MAX_DETAILS = 3000
MAX_EXCERPT = 6000
MAX_REASONING = 2000

OPEN = "open"
REMOVED = "removed"  # a measure was taken
KEPT = "kept"  # the content stays
GONE = "gone"  # its author had already removed it
RESTORED = "restored"  # put back after a complaint
OUTCOMES = (REMOVED, KEPT, GONE)
# What the decision is based on: the law, or the publication rules of the site.
GROUNDS = ("law", "rules")

# What a company writes on its page: columns of ``companies``.
PAGE_CONTENT = ("video_url", "description", *PAGE_TEXTS)


@dataclass(frozen=True)
class Measure:
    """``apply`` returns what ``undo`` needs to put the content back. Without ``undo``, it is final."""

    apply: Callable[[str], str]
    undo: Callable[[str, str], None] | None = None


@dataclass(frozen=True)
class Target:
    """``read`` gives the author, title, excerpt and address of a content, or None when it is not visible.

    Its second argument is the account that asks, None for a visitor or the administrator.
    """

    read: Callable[[str, int | None], dict[str, Any] | None]
    measures: dict[str, Measure] = field(default_factory=dict)
    # Pictures are only taken down by the administrator: people report the page that shows them.
    reportable: bool = True


def _one(sql: str, *values: Any) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(adapt_sql(sql), values).fetchone()
    return dict(row) if row else None


def _write(sql: str, *values: Any) -> int:
    with connect() as conn:
        return conn.execute(adapt_sql(sql), values).rowcount


def _number(target_id: str) -> int:
    return int(target_id) if target_id.isascii() and target_id.isdigit() and len(target_id) < 10 else 0


# --- Offers ---------------------------------------------------------------


def _read_offer(target_id: str, viewer: int | None) -> dict[str, Any] | None:
    from services.company_offers import open_offers
    from services.offer_checks import waiting_offers

    offers = open_offers(_number(target_id))
    if not offers:
        waiting = [one for one in waiting_offers() if one["id"] == _number(target_id)] if viewer is None else []
        return {
            "author_id": waiting[0]["company_id"], "author_name": waiting[0]["company"],
            "title": waiting[0]["title"], "excerpt": waiting[0]["description"], "path": "/",
        } if waiting else None
    offer = offers[0]
    return {
        "author_id": offer["company_id"], "author_name": offer["company"]["name"],
        "title": offer["title"], "excerpt": offer["description"], "path": f"/emplois/{offer['id']}",
    }


def _remove_offer(target_id: str) -> str:
    row = _one("SELECT status FROM company_offers WHERE id = ?", _number(target_id))
    if not row or row["status"] == "removed":
        raise CompanyError("Cette offre n'existe plus ou est déjà retirée.", status=404)
    _write("UPDATE company_offers SET status = 'removed' WHERE id = ?", _number(target_id))
    return str(row["status"])


def _restore_offer(target_id: str, before: str) -> None:
    if not _write(
        "UPDATE company_offers SET status = ? WHERE id = ? AND status = 'removed'", before, _number(target_id)
    ):
        raise CompanyError("Cette offre n'existe plus.", status=404)


# --- Company pages --------------------------------------------------------


def _read_company(target_id: str, _viewer: int | None) -> dict[str, Any] | None:
    company = get_company(_number(target_id))
    if not company or company["status"] != STATUS_APPROVED:
        return None
    return {
        "author_id": company["user_id"], "author_name": company["name"],
        "title": company["name"], "excerpt": "\n\n".join(company[name] for name in PAGE_CONTENT if company[name]),
        "path": f"/entreprises/{company['user_id']}",
    }


def _company(target_id: str) -> dict[str, Any]:
    company = get_company(_number(target_id))
    if not company:
        raise CompanyError("company.error.not_found", status=404)
    return company


def _suspend(target_id: str) -> str:
    before = _company(target_id)["status"]
    if before != STATUS_APPROVED:
        raise CompanyError("Cette entreprise n'est pas en ligne.")
    set_company_status(_number(target_id), STATUS_REFUSED)
    return before


def _end_suspension(target_id: str, before: str) -> None:
    # Its details may have changed since: then they are checked in the companies tab.
    if _company(target_id)["status"] != STATUS_REFUSED:
        raise CompanyError("Le statut de cette entreprise a changé depuis. Validez-la dans l'onglet Entreprises.")
    set_company_status(_number(target_id), before)


def _write_page(target_id: str, texts: dict[str, str]) -> None:
    assignments = ", ".join(f"{name} = ?" for name in PAGE_CONTENT)
    _write(
        f"UPDATE companies SET {assignments} WHERE user_id = ?",
        *(texts.get(name, "") for name in PAGE_CONTENT), _number(target_id),
    )


def _remove_text(target_id: str) -> str:
    company = _company(target_id)
    before = {name: company[name] for name in PAGE_CONTENT if company[name]}
    if not before:
        raise CompanyError("Cette page n'a plus de texte ni de vidéo.")
    _write_page(target_id, {})
    return json.dumps(before, ensure_ascii=False)


def _restore_text(target_id: str, before: str) -> None:
    company = _company(target_id)
    if any(company[name] for name in PAGE_CONTENT):
        raise CompanyError("L'entreprise a déjà écrit de nouveaux textes.")
    _write_page(target_id, json.loads(before))


def _remove_pictures(target_id: str) -> str:
    company = _company(target_id)
    for token in (company["logo"], company["banner"], *company_images.list_photos(_number(target_id))):
        if token:
            company_images.remove_by_admin(token)
    return ""


# --- School pages ---------------------------------------------------------

_SCHOOL_TEXTS = ("description", "trainings", "website")


def _read_school(target_id: str, _viewer: int | None) -> dict[str, Any] | None:
    from services.school_pages import is_online
    from services.schools import get_school

    school = get_school(_number(target_id))
    if not school or not is_online(school):
        return None
    return {
        "author_id": school["user_id"], "author_name": school["name"], "title": school["name"],
        "excerpt": "\n\n".join(school[name] for name in _SCHOOL_TEXTS if school[name]),
        "path": f"/ecoles/{school['user_id']}",
    }


def _write_school(target_id: str, texts: dict[str, Any]) -> None:
    assignments = ", ".join(f"{name} = ?" for name in _SCHOOL_TEXTS)
    _write(
        f"UPDATE schools SET {assignments}, page_online = ? WHERE user_id = ?",
        *(texts.get(name, "") for name in _SCHOOL_TEXTS), int(texts.get("page_online", 0)), _number(target_id),
    )


def _school_row(target_id: str) -> dict[str, Any]:
    row = _one("SELECT * FROM schools WHERE user_id = ?", _number(target_id))
    if not row:
        raise CompanyError("school.error.not_found", status=404)
    return row


def _remove_school_page(target_id: str) -> str:
    school = _school_row(target_id)
    if not school["description"]:
        raise CompanyError("Cette page n'a plus de texte.")
    _write_school(target_id, {})
    return json.dumps({name: school[name] for name in (*_SCHOOL_TEXTS, "page_online")}, ensure_ascii=False)


def _restore_school_page(target_id: str, before: str) -> None:
    if any(_school_row(target_id)[name] for name in _SCHOOL_TEXTS):
        raise CompanyError("L'école a déjà écrit de nouveaux textes.")
    _write_school(target_id, json.loads(before))


def _read_school_account(target_id: str, _viewer: int | None) -> dict[str, Any] | None:
    """With or without a public page: its invitation link works as soon as it is approved."""
    from services.schools import get_school

    school = get_school(_number(target_id))
    if not school or school["status"] != STATUS_APPROVED:
        return None
    return {
        "author_id": school["user_id"], "author_name": school["name"], "title": school["name"], "excerpt": "", "path": "",
    }


def _suspend_school(target_id: str) -> str:
    from services.schools import set_school_status

    before = _school_row(target_id)["status"]
    if before != STATUS_APPROVED:
        raise CompanyError("Cette école n'est pas validée.")
    set_school_status(_number(target_id), STATUS_REFUSED)
    return before


def _end_school_suspension(target_id: str, before: str) -> None:
    from services.schools import set_school_status

    if _school_row(target_id)["status"] != STATUS_REFUSED:
        raise CompanyError("Le statut de cette école a changé depuis. Validez-la dans l'onglet Écoles.")
    set_school_status(_number(target_id), before)


# --- News, testimonials and job sheets -----------------------------------


def _read_post(target_id: str, _viewer: int | None) -> dict[str, Any] | None:
    row = _one(
        f"""
        SELECT p.*, c.name, c.publisher FROM company_posts p JOIN {PUBLISHERS} c ON c.user_id = p.user_id
        WHERE p.id = ? AND p.removed = 0
        """,
        _number(target_id),
    )
    if not row:
        return None
    return {
        "author_id": row["user_id"], "author_name": row["name"], "title": row["title"],
        "excerpt": "\n\n".join(text for text in (row["detail"], row["body"]) if text),
        "path": f"/{'ecoles' if row['publisher'] == SCHOOL else 'entreprises'}/{row['user_id']}",
    }


def _remove_post(target_id: str) -> str:
    if not set_post_removed(_number(target_id), True):
        raise CompanyError("Ce contenu est déjà retiré.")
    return ""


def _restore_post(target_id: str, _before: str) -> None:
    set_post_removed(_number(target_id), False)


# --- Reviews of a recruitment ---------------------------------------------


def _read_review(target_id: str, _viewer: int | None) -> dict[str, Any] | None:
    row = recruitment_reviews.shown(_number(target_id))
    return {
        "author_id": row["user_id"], "author_name": row["full_name"], "title": row["name"], "excerpt": row["comment"],
        "path": f"/entreprises/{row['company_id']}",
    } if row else None


def _remove_review(target_id: str) -> str:
    if not recruitment_reviews.set_removed(_number(target_id), True):
        raise CompanyError("Cet avis n'existe plus ou est déjà retiré.", status=404)
    return ""


def _restore_review(target_id: str, _before: str) -> None:
    if not recruitment_reviews.set_removed(_number(target_id), False):
        raise CompanyError("Cet avis n'existe plus.", status=404)


# --- Reviews of DowsonBost ------------------------------------------------


def _read_site_review(target_id: str, viewer: int | None) -> dict[str, Any] | None:
    row = site_reviews.reportable(_number(target_id), by_account=viewer is not None)
    return {
        "author_id": row["user_id"], "author_name": row["full_name"], "title": "DowsonBost", "excerpt": row["comment"],
        "path": "/avis",
    } if row else None


def _refuse_site_review(target_id: str) -> str:
    if not site_reviews.refuse(_number(target_id)):
        raise CompanyError("Cet avis n'existe plus ou est déjà refusé.", status=404)
    return ""


def _put_back_site_review(target_id: str, _before: str) -> None:
    if not site_reviews.put_back(_number(target_id)):
        raise CompanyError("Cet avis n'existe plus, ou son auteur l'a changé depuis.", status=404)


# --- Pictures -------------------------------------------------------------


def _read_image(target_id: str, _viewer: int | None) -> dict[str, Any] | None:
    row = _one(
        "SELECT i.user_id, c.name FROM company_images i JOIN companies c ON c.user_id = i.user_id WHERE i.token = ?",
        target_id,
    )
    if not row:
        return None
    return {
        "author_id": row["user_id"], "author_name": row["name"],
        "title": row["name"], "excerpt": "", "path": f"/entreprises/{row['user_id']}",
    }


def _remove_image(target_id: str) -> str:
    company_images.remove_by_admin(target_id)
    return ""


# --- Messages -------------------------------------------------------------


def _read_message(target_id: str, viewer: int | None) -> dict[str, Any] | None:
    """Private: only the person who received it can report it."""
    row = _one(
        """
        SELECT m.sender, m.body, m.created_at, m.removed, k.user_id, k.company_id, c.name, u.full_name
        FROM company_messages m
        JOIN company_conversations k ON k.id = m.conversation_id
        JOIN companies c ON c.user_id = k.company_id
        JOIN users u ON u.id = k.user_id
        WHERE m.id = ?
        """,
        _number(target_id),
    )
    if not row or row["removed"] or viewer not in (row["user_id"], row["company_id"]):
        return None
    by_company = row["sender"] == "company"
    return {
        "author_id": row["company_id"] if by_company else row["user_id"],
        "author_name": row["name"] if by_company else row["full_name"],
        "title": str(row["created_at"])[:10], "excerpt": row["body"], "path": "",
    }


def _remove_message(target_id: str) -> str:
    if not _write("UPDATE company_messages SET removed = 1 WHERE id = ?", _number(target_id)):
        raise CompanyError("Ce message n'existe plus.", status=404)
    return ""


def _restore_message(target_id: str, _before: str) -> None:
    if not _write("UPDATE company_messages SET removed = 0 WHERE id = ?", _number(target_id)):
        raise CompanyError("Ce message n'existe plus.", status=404)


# --- Accounts of candidates -----------------------------------------------


def _read_candidate(target_id: str, _viewer: int | None) -> dict[str, Any] | None:
    user = get_user_by_id(_number(target_id))
    if not user or user["account_type"] != "candidate":
        return None
    return {
        "author_id": user["id"], "author_name": user["full_name"], "title": user["email"], "excerpt": "", "path": "",
    }


def _block_candidate(target_id: str) -> str:
    if not set_account_blocked(_number(target_id), True):
        raise CompanyError("Ce compte est déjà bloqué.", status=409)
    return ""


def _unblock_candidate(target_id: str, _before: str) -> None:
    if not set_account_blocked(_number(target_id), False):
        raise CompanyError("Ce compte n'est pas bloqué.", status=409)


TARGETS: dict[str, Target] = {
    "offer": Target(_read_offer, {"offer": Measure(_remove_offer, _restore_offer)}),
    "company": Target(
        _read_company,
        {
            "text": Measure(_remove_text, _restore_text),
            "images": Measure(_remove_pictures),
            SUSPEND: Measure(_suspend, _end_suspension),
        },
    ),
    "school": Target(
        _read_school,
        {
            "school_page": Measure(_remove_school_page, _restore_school_page),
            SUSPEND_SCHOOL: Measure(_suspend_school, _end_school_suspension),
        },
    ),
    "school_account": Target(
        _read_school_account, {SUSPEND_SCHOOL: Measure(_suspend_school, _end_school_suspension)}, reportable=False
    ),
    "message": Target(_read_message, {"message": Measure(_remove_message, _restore_message)}),
    "post": Target(_read_post, {"post": Measure(_remove_post, _restore_post)}),
    "review": Target(_read_review, {"review": Measure(_remove_review, _restore_review)}),
    "site_review": Target(_read_site_review, {"site_review": Measure(_refuse_site_review, _put_back_site_review)}),
    "image": Target(_read_image, {"image": Measure(_remove_image)}, reportable=False),
    CANDIDATE: Target(_read_candidate, {"block": Measure(_block_candidate, _unblock_candidate)}, reportable=False),
}


# --- Storage --------------------------------------------------------------


def ensure_report_table(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    # No ``user_id`` on purpose: a report outlives the accounts it speaks about, see ``forget_account``.
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS content_reports (
            id {pk},
            reference TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL,
            target_id TEXT NOT NULL,
            author_id INTEGER,
            author_name TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            excerpt TEXT NOT NULL DEFAULT '',
            path TEXT NOT NULL DEFAULT '',
            origin TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            details TEXT NOT NULL DEFAULT '',
            reporter_id INTEGER,
            reporter_name TEXT NOT NULL DEFAULT '',
            reporter_email TEXT NOT NULL DEFAULT '',
            locale TEXT NOT NULL DEFAULT 'fr',
            status TEXT NOT NULL,
            measure TEXT NOT NULL DEFAULT '',
            ground TEXT NOT NULL DEFAULT '',
            basis TEXT NOT NULL DEFAULT '',
            explanation TEXT NOT NULL DEFAULT '',
            undo TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            decided_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS content_reports_status_idx ON content_reports (status, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS content_reports_target_idx ON content_reports (kind, target_id)")


def forget_account(conn: Any, user_id: int) -> None:
    """An account is deleted: its name, address and texts leave the reports."""
    conn.execute(
        adapt_sql(
            "UPDATE content_reports SET reporter_id = NULL, reporter_name = '', reporter_email = ''"
            " WHERE reporter_id = ?"
        ),
        (int(user_id),),
    )
    conn.execute(
        adapt_sql(
            "UPDATE content_reports SET author_id = NULL, author_name = '', title = '', excerpt = '', path = '',"
            " undo = '' WHERE author_id = ?"
        ),
        (int(user_id),),
    )


def _insert(values: dict[str, Any]) -> int:
    marks = ", ".join("?" for _ in values)
    with connect() as conn:
        row = conn.execute(
            adapt_sql(f"INSERT INTO content_reports ({', '.join(values)}) VALUES ({marks}) RETURNING id"),
            tuple(values.values()),
        ).fetchone()
    return int(row["id"])


def _reference() -> str:
    """Told to the reporter. Letters and digits that are not mistaken for one another."""
    return "".join(secrets.choice("ACDEFGHJKLMNPQRTUVWXY34679") for _ in range(8))


def _text(value: Any, limit: int) -> str:
    return str(value or "").replace("\x00", "").strip()[:limit]


# --- Reporting ------------------------------------------------------------


def report(data: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    """Keep a report. ``user`` is None for a visitor, who gives a name and an e-mail address."""
    kind, target_id = str(data["kind"]), str(data["target_id"])
    reason, details = str(data["reason"]), _text(data["details"], MAX_DETAILS)
    target = TARGETS.get(kind)
    viewer = int(user["id"]) if user else None
    # A recruiter sees the messages of their company, and answers for what it publishes.
    account = int(user.get("company_id") or viewer) if user else None
    content = target.read(target_id, account) if target and target.reportable else None
    if not content:
        raise CompanyError("report.error.missing", status=404)
    if account is not None and account == content["author_id"]:
        raise CompanyError("report.error.own")
    if reason not in REASONS:
        raise CompanyError("report.error.reason")
    if len(details) < MIN_DETAILS:
        raise CompanyError("report.error.details")
    if not data["good_faith"]:
        raise CompanyError("report.error.good_faith")
    if user:
        name, email = str(user["full_name"]), str(user["email"])
        locale = str(user.get("preferred_language") or get_locale())
    else:
        name, email = " ".join(_text(data["name"], 160).split()), _text(data["email"], 254).lower()
        locale = get_locale()
        # The regulation lets people report the sexual abuse of children without giving their name.
        anonymous = reason == CHILD_ABUSE and not email
        if not anonymous and (len(name) < 2 or not EMAIL_PATTERN.match(email)):
            raise CompanyError("report.error.contact")
    if email:
        # The same person sending the form twice.
        same = _one(
            """
            SELECT * FROM content_reports
            WHERE kind = ? AND target_id = ? AND reporter_email = ? AND reason = ? AND status = ?
            """,
            kind, target_id, email, reason, OPEN,
        )
        if same:
            return {**same, "again": True}
    values = {
        "reference": _reference(), "kind": kind, "target_id": target_id,
        **content, "excerpt": _text(content["excerpt"], MAX_EXCERPT),
        "origin": "report", "reason": reason, "details": details,
        "reporter_id": viewer, "reporter_name": name, "reporter_email": email, "locale": locale,
        "status": OPEN, "created_at": now_iso(),
    }
    report_id = _insert(values)

    from services.admin_events import SEVERITY_INFO, SEVERITY_WARNING, record_admin_event

    record_admin_event(
        "content.report",
        severity=SEVERITY_WARNING if reason in URGENT_REASONS else SEVERITY_INFO,
        message=f"Signalement {values['reference']} à traiter dans l'onglet Signalements.",
        source="report",
        dedupe=False,
    )
    return {**values, "id": report_id, "again": False}


def list_reports() -> list[dict[str, Any]]:
    """Administration: those to decide first, the urgent ones at the top."""
    with connect() as conn:
        rows = conn.execute("SELECT * FROM content_reports ORDER BY id DESC").fetchall()
    reports = [
        {
            **{key: value for key, value in dict(row).items() if key != "undo"},
            "reason_label": REASONS.get(row["reason"], ""),
            "urgent": row["reason"] in URGENT_REASONS,
            "can_restore": row["status"] == REMOVED and bool(row["author_id"]) and _can_undo(dict(row)),
        }
        for row in rows
    ]
    reports.sort(key=lambda r: (r["status"] != OPEN, not r["urgent"] if r["status"] == OPEN else False))
    return reports


def _can_undo(row: dict[str, Any]) -> bool:
    target = TARGETS.get(row["kind"])
    measure = target.measures.get(row["measure"]) if target else None
    return bool(measure and measure.undo)


# --- Deciding -------------------------------------------------------------


def _get(report_id: int) -> dict[str, Any]:
    row = _one("SELECT * FROM content_reports WHERE id = ?", int(report_id))
    if not row:
        raise CompanyError("Signalement introuvable.", status=404)
    return row


def _reasoning(data: dict[str, Any]) -> dict[str, str]:
    """Law or rule, and why it applies: the author must be able to understand and to complain."""
    clean = {
        "measure": str(data["measure"]), "ground": str(data["ground"]),
        "basis": _text(data["basis"], 300), "explanation": _text(data["explanation"], MAX_REASONING),
    }
    if clean["ground"] not in GROUNDS or len(clean["basis"]) < 3:
        raise CompanyError("Indiquez la loi ou la règle qui n'est pas respectée.")
    if len(clean["explanation"]) < MIN_DETAILS:
        raise CompanyError("Expliquez votre décision en une phrase au moins.")
    return clean


def _measure(kind: str, name: str) -> Measure:
    target = TARGETS.get(kind)
    if not target or name not in target.measures:
        raise CompanyError("Choisissez ce que vous retirez.")
    return target.measures[name]


def _apply(kind: str, target_id: str, reasoning: dict[str, str]) -> str:
    """What puts the content back. A suspended account also reads the explanation on its home page."""
    undo = _measure(kind, reasoning["measure"]).apply(target_id)
    table = {SUSPEND: "companies", SUSPEND_SCHOOL: "schools"}.get(reasoning["measure"])
    if table:
        _write(f"UPDATE {table} SET refusal_reason = ? WHERE user_id = ?", reasoning["explanation"], _number(target_id))
    return undo


def decide(report_id: int, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Close a report. Returns the reports closed: a measure answers all those about the same content."""
    row = _get(report_id)
    outcome = str(data["outcome"])
    if row["status"] != OPEN:
        raise CompanyError("Ce signalement est déjà traité.", status=409)
    if outcome not in OUTCOMES:
        raise CompanyError("Choisissez une décision.")
    change = {"measure": "", "ground": "", "basis": "", "explanation": "", "undo": ""}
    if outcome == REMOVED:
        reasoning = _reasoning(data)
        change.update(reasoning, undo=_apply(row["kind"], row["target_id"], reasoning))
    elif outcome == KEPT:
        change["explanation"] = _text(data["explanation"], MAX_REASONING)
        if len(change["explanation"]) < MIN_DETAILS:
            raise CompanyError("Expliquez votre décision en une phrase au moins.")
    where, values = ("id = ?", (row["id"],)) if outcome == KEPT else (
        "kind = ? AND target_id = ?", (row["kind"], row["target_id"])
    )
    with connect() as conn:
        closed = conn.execute(
            adapt_sql(f"SELECT id FROM content_reports WHERE status = '{OPEN}' AND {where}"), values
        ).fetchall()
        assignments = ", ".join(f"{name} = ?" for name in change)
        for item in closed:
            conn.execute(
                adapt_sql(f"UPDATE content_reports SET {assignments}, status = ?, decided_at = ? WHERE id = ?"),
                (*change.values(), outcome, now_iso(), item["id"]),
            )
    reports = [_get(item["id"]) for item in closed]
    if outcome == REMOVED:
        _tell_author_in_support(row["author_id"], reports[0])
    return reports


def restrict(data: dict[str, Any]) -> dict[str, Any]:
    """Measure taken by the administrator without any report: the author gets the same reasons."""
    kind, target_id = str(data["kind"]), str(data["target_id"])
    _measure(kind, str(data["measure"]))
    content = TARGETS[kind].read(target_id, None)
    if not content:
        raise CompanyError("Ce contenu n'est plus en ligne.", status=404)
    reasoning = _reasoning(data)
    now = now_iso()
    values = {
        "reference": _reference(), "kind": kind, "target_id": target_id,
        **content, "excerpt": _text(content["excerpt"], MAX_EXCERPT),
        "origin": "admin", **reasoning, "undo": _apply(kind, target_id, reasoning),
        "status": REMOVED, "created_at": now, "decided_at": now,
    }
    row = _get(_insert(values))
    _tell_author_in_support(row["author_id"], row)
    return row


def restore(report_id: int) -> list[dict[str, Any]]:
    """Put a content back, after a complaint. Returns the reports that had it removed."""
    row = _get(report_id)
    if row["status"] != REMOVED or not row["author_id"] or not _can_undo(row):
        raise CompanyError("Ce contenu ne peut pas être remis en ligne.", status=409)
    undo = _measure(row["kind"], row["measure"]).undo
    assert undo
    undo(row["target_id"], row["undo"])
    same = (row["kind"], row["target_id"], row["measure"], row["decided_at"], REMOVED)
    with connect() as conn:
        closed = conn.execute(
            adapt_sql(
                "SELECT id FROM content_reports WHERE kind = ? AND target_id = ? AND measure = ?"
                " AND decided_at = ? AND status = ?"
            ),
            same,
        ).fetchall()
        for item in closed:
            conn.execute(
                adapt_sql("UPDATE content_reports SET status = ? WHERE id = ?"), (RESTORED, item["id"])
            )
    reports = [_get(item["id"]) for item in closed]
    _tell_author_in_support(row["author_id"], reports[0])
    return reports


def unblock(user_id: int) -> list[dict[str, Any]]:
    """Open the account of a candidate again. Returns the decision that had it blocked."""
    row = _one(
        "SELECT id FROM content_reports WHERE kind = ? AND target_id = ? AND status = ? ORDER BY id DESC LIMIT 1",
        CANDIDATE, str(int(user_id)), REMOVED,
    )
    if row:
        return restore(row["id"])
    # Old decisions are deleted after a while (``services.data_retention``), the account stays blocked.
    _unblock_candidate(str(int(user_id)), "")
    return []


# --- Texts and e-mails ----------------------------------------------------


def _what(row: dict[str, Any], locale: str) -> str:
    return t(f"report.kind.{row['kind']}", locale=locale, title=row["title"])


def _account_statement(row: dict[str, Any], locale: str) -> list[str]:
    """Same as ``_statement`` for a blocked candidate, who cannot open the support chat any more."""
    from config import get_secret

    if row["status"] == RESTORED:
        return [t("report.account.unblocked", locale=locale)]
    contact = get_secret("PRIVACY_CONTACT_EMAIL")
    return [
        t("report.account.blocked", locale=locale),
        t(f"report.account.ground_{row['ground']}", locale=locale, basis=row["basis"]),
        t("report.statement.explanation", locale=locale, explanation=row["explanation"]),
        t("report.account.human", locale=locale),
        *([t("report.account.appeal", locale=locale, contact=contact)] if contact else []),
        t("report.account.court", locale=locale),
    ]


def _statement(row: dict[str, Any], locale: str) -> list[str]:
    """What article 17 asks to tell the author, in short sentences."""
    if row["kind"] == CANDIDATE:
        return _account_statement(row, locale)
    what = _what(row, locale)
    if row["status"] == RESTORED:
        return [t("report.statement.restored", locale=locale, what=what)]
    return [
        t("report.statement.measure", locale=locale, what=what,
          measure=t(f"report.measure.{row['measure']}", locale=locale)),
        t(f"report.statement.ground_{row['ground']}", locale=locale, basis=row["basis"]),
        t("report.statement.explanation", locale=locale, explanation=row["explanation"]),
        t(f"report.statement.origin_{row['origin']}", locale=locale),
        t("report.statement.appeal", locale=locale),
    ]


def _tell_author_in_support(author_id: int | None, row: dict[str, Any]) -> None:
    """In the support chat, where the author can read it again and answer, even without e-mail."""
    from services.support import send_admin_support_reply

    user = get_user_by_id(int(author_id)) if author_id else None
    if user:
        locale = str(user.get("preferred_language") or "fr")
        send_admin_support_reply(int(user["id"]), "\n\n".join(_statement(row, locale)))


def _mail(email: str, name: str, locale: str, subject: str, lines: list[str], path: str = "") -> None:
    """Never raises: run in background."""
    from config import get_app_base_url
    from email_layout import Link, render_email
    from email_service import email_configured, send_alert_email

    try:
        if not email_configured():
            return
        button = Link(t("company.mail.open", locale=locale), f"{get_app_base_url()}{path}") if path else None
        html_body, text_body = render_email(locale=locale, heading=subject, name=name, intro=lines, button=button)
        sent, detail = send_alert_email(email, subject, html_body, text_body=text_body, locale=locale)
        if not sent:
            logger.warning("Report e-mail not sent: %s", detail)
    except Exception:  # noqa: BLE001
        logger.exception("Report e-mail failed")


def _mail_reporter(row: dict[str, Any], kind: str, lines: list[str]) -> None:
    if not row["reporter_email"]:
        return
    locale = row["locale"]
    subject = t(f"report.mail.{kind}_subject", locale=locale, reference=row["reference"])
    _mail(row["reporter_email"], row["reporter_name"], locale, subject, lines)


def tell_received(row: dict[str, Any]) -> None:
    """Receipt for the reporter, and a word to the administrators."""
    from config import get_admin_emails

    locale = row["locale"]
    _mail_reporter(row, "received", [t("report.mail.received_text", locale=locale, what=_what(row, locale))])
    subject = f"Contenu signalé : {REASONS[row['reason']]}"
    text = f"Le signalement {row['reference']} attend votre décision dans l'onglet Signalements."
    for email in sorted(get_admin_emails()):
        _mail(email, "", "fr", subject, [text], "/dashboard")


def tell_decision(reports: list[dict[str, Any]]) -> None:
    """The decision, to each reporter and once to the author."""
    from config import get_secret

    first = reports[0]
    author = get_user_by_id(int(first["author_id"])) if first["author_id"] else None
    if author and first["status"] in (REMOVED, RESTORED):
        locale = str(author.get("preferred_language") or "fr")
        subject, path = t("report.statement.subject", locale=locale), "/support"
        if first["kind"] == CANDIDATE:
            subject, path = t("report.account.subject", locale=locale), "/" if first["status"] == RESTORED else ""
        _mail(str(author["email"]), str(author["full_name"]), locale, subject, _statement(first, locale), path)
    for row in reports:
        if not row["reporter_email"]:
            continue
        locale, status = row["locale"], row["status"]
        values = {"what": _what(row, locale), "explanation": row["explanation"]}
        if status == REMOVED:
            values["measure"] = t(f"report.measure.{row['measure']}", locale=locale)
        contact = get_secret("PRIVACY_CONTACT_EMAIL") or t("report.mail.contact_support", locale=locale)
        lines = [t(f"report.mail.{status}_text", locale=locale, **values)]
        if status != GONE:
            lines.append(t("report.mail.appeal", locale=locale, contact=contact))
        _mail_reporter(row, "decision", lines)


def reports_of(user_id: int) -> list[dict[str, Any]]:
    """Data export: the reports sent by this account."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                "SELECT reference, kind, title, reason, details, status, explanation, created_at, decided_at"
                " FROM content_reports WHERE reporter_id = ? ORDER BY id"
            ),
            (int(user_id),),
        ).fetchall()
    return [dict(row) for row in rows]
