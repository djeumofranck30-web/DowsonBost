"""Who did what in the administration space: one line for each change, which nobody can edit or delete there.

``current_admin`` writes it for every route of ``/api/admin`` that changes something, once the route has succeeded:
a new route only needs its line in ``ACTIONS`` (checked by tests/test_admin_journal.py). Reading leaves no trace.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from auth import get_user_by_id
from constants import JOURNAL_RETENTION_MONTHS
from database import adapt_sql, connect, database_backend, like_words
from observability import get_logger
from persistence import init_persistence_tables
from services.companies import now_iso

logger = get_logger(__name__)

PER_PAGE = 50
EXPORT_ROWS = 5000
ZONE = ZoneInfo("Europe/Paris")


class Action(NamedTuple):
    label: str
    group: str
    # Part of the address that names the account concerned.
    account: str = ""


GROUPS = {
    "accounts": "Comptes",
    "organisations": "Entreprises et écoles",
    "contents": "Contenus et signalements",
    "support": "Aide",
    "settings": "Réglages",
    "team": "Équipe et connexions",
}
# Changes that deserve a second look.
SENSITIVE = {
    "user.delete", "user.birth_date", "user.two_factor", "organisation.two_factor", "team.role", "team.remove", "team.invite",
    "feature.change", "site_review.online", "ai.service", "ai.key", "ai.key_removed", "ai.pause",
    "service.key", "service.key_removed", "service.pause", "sign_in.refused", "refused",
}

_ADMIN = "/api/admin"
ACTIONS: dict[tuple[str, str], tuple[str, Action]] = {
    ("POST", "/users/{user_id}/unblock"): ("user.unblock", Action("Compte débloqué", "accounts", "user_id")),
    ("POST", "/users/{user_id}/two-factor/reset"): (
        "user.two_factor", Action("Double authentification retirée", "accounts", "user_id")),
    ("PUT", "/users/{user_id}/birth-date"): ("user.birth_date", Action("Date de naissance corrigée", "accounts", "user_id")),
    ("DELETE", "/users/{user_id}"): ("user.delete", Action("Compte supprimé", "accounts", "user_id")),
    ("POST", "/companies/{company_id}/status"): (
        "company.status", Action("Statut d’une entreprise changé", "organisations", "company_id")),
    ("POST", "/companies/{company_id}/two-factor/reset"): (
        "organisation.two_factor", Action("Double authentification retirée", "organisations", "company_id")),
    ("POST", "/schools/{school_id}/status"): (
        "school.status", Action("Statut d’une école changé", "organisations", "school_id")),
    ("POST", "/schools/{school_id}/two-factor/reset"): (
        "organisation.two_factor", Action("Double authentification retirée", "organisations", "school_id")),
    ("POST", "/reports/{report_id}/decision"): ("report.decision", Action("Signalement traité", "contents")),
    ("POST", "/reports/{report_id}/restore"): ("report.restore", Action("Contenu rétabli", "contents")),
    ("POST", "/restrictions"): ("content.restrict", Action("Contenu retiré ou compte suspendu", "contents")),
    ("POST", "/offers/{offer_id}/accept"): ("offer.accept", Action("Offre vérifiée et mise en ligne", "contents")),
    ("POST", "/testimonials/{user_id}"): ("testimonial.decision", Action("Témoignage relu", "contents", "user_id")),
    ("POST", "/site-reviews/{review_id}/accept"): ("site_review.accept", Action("Avis sur le site validé", "contents")),
    ("PUT", "/site-reviews/online"): (
        "site_review.online", Action("Avis sur le site affichés ou rendus privés", "settings")),
    ("POST", "/support/conversations/{user_id}"): ("support.reply", Action("Réponse envoyée", "support", "user_id")),
    ("POST", "/support/threads/{conversation_id}"): ("support.reply", Action("Réponse envoyée", "support")),
    ("POST", "/support/users/{user_id}/conversations"): (
        "support.open", Action("Demande ouverte pour un compte", "support", "user_id")),
    ("PATCH", "/support/threads/{conversation_id}"): ("support.follow", Action("Demande mise à jour", "support")),
    ("POST", "/support/threads/{conversation_id}/notes"): ("support.note", Action("Note interne ajoutée", "support")),
    ("POST", "/alerts/read"): ("alerts.read", Action("Pannes marquées comme lues", "settings")),
    ("PUT", "/costs"): ("costs.save", Action("Prix et budget de l’IA changés", "settings")),
    ("PUT", "/ai-services"): ("ai.service", Action("Service d’IA choisi", "settings")),
    ("PUT", "/ai-services/minors"): ("ai.minors", Action("Information des parents changée", "settings")),
    ("PUT", "/ai-services/{service}/key"): ("ai.key", Action("Clé d’IA enregistrée", "settings")),
    ("POST", "/ai-services/{service}/key/remove"): ("ai.key_removed", Action("Clé d’IA retirée", "settings")),
    ("POST", "/ai-services/{service}/pause"): ("ai.pause", Action("Service d’IA mis en pause ou repris", "settings")),
    ("PUT", "/service-keys/{service}/key"): ("service.key", Action("Clé d’un service enregistrée", "settings")),
    ("POST", "/service-keys/{service}/key/remove"): ("service.key_removed", Action("Clé d’un service retirée", "settings")),
    ("POST", "/service-keys/{service}/pause"): ("service.pause", Action("Service mis en pause ou repris", "settings")),
    ("PUT", "/features/{key}"): ("feature.change", Action("Fonction coupée ou rallumée", "settings")),
    ("PUT", "/analysis-sizes"): ("analysis.sizes", Action("Nombre d’offres par analyse changé", "settings")),
    ("POST", "/career-sites"): ("career_site.add", Action("Site carrière ajouté", "settings")),
    ("POST", "/career-sites/remove"): ("career_site.remove", Action("Site carrière retiré", "settings")),
    ("POST", "/team"): ("team.invite", Action("Administrateur invité", "team")),
    ("PUT", "/team"): ("team.role", Action("Rôle changé", "team")),
    ("POST", "/team/remove"): ("team.remove", Action("Administrateur retiré", "team")),
    ("POST", "/two-factor/enable"): ("team.two_factor_on", Action("Double authentification activée", "team")),
    ("POST", "/two-factor/disable"): ("team.two_factor_off", Action("Double authentification coupée", "team")),
}
# Changes nothing by itself.
SILENT = {("POST", "/two-factor/setup"), ("POST", "/ai-services/{service}/try"), ("POST", "/service-keys/{service}/try")}
_OTHERS = {
    "sign_in": Action("Connexion", "team"),
    "sign_in.refused": Action("Connexion refusée", "team"),
    "refused": Action("Action refusée : rôle insuffisant", "team"),
    "other": Action("Autre changement", "settings"),
}
LABELS: dict[str, Action] = {key: action for key, action in ACTIONS.values()} | _OTHERS


def ensure_journal_table(conn: Any) -> None:
    number = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS admin_journal (
            id {number},
            created_at TEXT NOT NULL,
            admin_email TEXT NOT NULL,
            admin_role TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            account_id INTEGER,
            target TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS admin_journal_created_idx ON admin_journal (created_at)")


def record(
    action: str, *, email: str, role: str = "", account_id: int | None = None, target: str = "", detail: str = ""
) -> None:
    """Never raises: the change is already made."""
    try:
        init_persistence_tables()
        with connect() as conn:
            conn.execute(
                adapt_sql(
                    "INSERT INTO admin_journal (created_at, admin_email, admin_role, action, account_id, target, detail)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)"
                ),
                (now_iso(), email[:200], role, action, account_id, _clean(target, 200), _clean(detail, 500)),
            )
    except Exception:  # noqa: BLE001
        logger.exception("Action %s of an administrator not recorded", action)


def _clean(text: str, limit: int) -> str:
    return " ".join(str(text).replace("\x00", "").split())[:limit]


def begin(admin: dict[str, Any], method: str, path: str, params: dict[str, Any]) -> dict[str, Any] | None:
    """What to write if the route succeeds. ``path``: its pattern. The name is read now: a deletion takes it away."""
    short = path.removeprefix(_ADMIN)
    if method in ("GET", "HEAD", "OPTIONS") or (method, short) in SILENT:
        return None
    key, action = ACTIONS.get((method, short), ("other", _OTHERS["other"]))
    line: dict[str, Any] = {"action": key, "email": admin["email"], "role": admin["admin_role"]}
    if key == "other":
        line["detail"] = f"{method} {short}"
    if action.account and str(params.get(action.account, "")).isdigit():
        line |= account_line(int(params[action.account]))
        if key == "user.delete":
            line["account_id"] = None
            line["target"] = f"Compte n° {params[action.account]}"
    return line


def record_refusal(email: str, role: str, method: str, path: str, params: dict[str, Any]) -> None:
    """Somebody tried what their role does not open."""
    line = begin({"email": email, "admin_role": role}, method, path, params) or {}
    tried = LABELS[line.get("action", "other")].label
    record(
        "refused", email=email, role=role, account_id=line.get("account_id"), target=line.get("target", ""),
        detail=f"essai : {tried}",
    )


def account_line(account_id: int) -> dict[str, Any]:
    from services.companies import company_names

    try:
        account = get_user_by_id(account_id)
    except (OverflowError, ValueError):
        account = None
    if not account:
        return {"target": f"Compte n° {account_id}"}
    name = company_names().get(account_id) or str(account.get("full_name") or "")
    return {"account_id": account_id, "target": f"{name} ({account['email']})"}


def forget_account(conn: Any, account_id: int) -> None:
    """The line stays, without the name of the person who left."""
    conn.execute(
        adapt_sql("UPDATE admin_journal SET target = ?, detail = '', account_id = NULL WHERE account_id = ?"),
        (f"Compte n° {account_id}, supprimé depuis", account_id),
    )


def _where(query: str, email: str, group: str, days: int, sensitive: bool) -> tuple[str, list[Any]]:
    parts, values = ["1 = 1"], []
    for word in like_words(query):
        named = [key for key, action in LABELS.items() if word.strip("%") in action.label.lower()]
        marks = f" OR action IN ({', '.join('?' for _ in named)})" if named else ""
        parts.append(f"(LOWER(target || ' ' || detail || ' ' || admin_email) LIKE ? ESCAPE '!'{marks})")
        values += [word, *named]
    if email:
        parts.append("admin_email = ?")
        values.append(email)
    keys = [key for key, action in LABELS.items() if action.group == group] if group else []
    if sensitive:
        keys = [key for key in (keys or LABELS) if key in SENSITIVE] or [""]
    if keys:
        parts.append(f"action IN ({', '.join('?' for _ in keys)})")
        values += keys
    if days:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        parts.append("created_at >= ?")
        values.append(since.replace(microsecond=0).isoformat())
    return " AND ".join(parts), values


def _line(row: Any) -> dict[str, Any]:
    action = LABELS.get(str(row["action"]), _OTHERS["other"])
    return {
        **{key: row[key] for key in ("id", "created_at", "admin_email", "admin_role", "action", "target", "detail")},
        "label": action.label,
        "group": action.group,
        "sensitive": row["action"] in SENSITIVE,
    }


def read(
    query: str = "", *, email: str = "", group: str = "", days: int = 0, sensitive: bool = False, before: int = 0,
    limit: int = PER_PAGE,
) -> dict[str, Any]:
    """The latest lines first. ``before``: number of the last line already shown."""
    init_persistence_tables()
    where, values = _where(query, email, group, days, sensitive)
    with connect() as conn:
        total = int(conn.execute(adapt_sql(f"SELECT COUNT(*) AS n FROM admin_journal WHERE {where}"), values).fetchone()["n"])
        rows = conn.execute(
            adapt_sql(
                f"SELECT * FROM admin_journal WHERE {where}{' AND id < ?' if before else ''} ORDER BY id DESC LIMIT ?"
            ),
            [*values, *([before] if before else []), limit + 1],
        ).fetchall()
        people = conn.execute("SELECT DISTINCT admin_email FROM admin_journal ORDER BY admin_email").fetchall()
    return {
        "lines": [_line(row) for row in rows[:limit]],
        "more": len(rows) > limit,
        "total": total,
        "people": [str(row["admin_email"]) for row in people],
        "groups": GROUPS,
        "months": JOURNAL_RETENTION_MONTHS,
    }


def as_csv(**filters: Any) -> str:
    def cell(value: Any) -> str:
        text = str(value)
        # A spreadsheet would run a text that starts like a formula.
        text = f"'{text}" if text[:1] in ("=", "+", "-", "@") else text
        return '"' + text.replace('"', '""') + '"'

    lines = ["Date;Administrateur;Rôle;Action;Concerne;Détail"]
    for one in read(**filters, limit=EXPORT_ROWS)["lines"]:
        date = f"{datetime.fromisoformat(one['created_at']).astimezone(ZONE):%d/%m/%Y %H:%M:%S}"
        lines.append(";".join(cell(v) for v in (date, one["admin_email"], one["admin_role"], one["label"], one["target"], one["detail"])))
    return "\ufeff" + "\r\n".join(lines) + "\r\n"


def purge(conn: Any, cutoff: str) -> int:
    return conn.execute(adapt_sql("DELETE FROM admin_journal WHERE created_at < ?"), (cutoff,)).rowcount
