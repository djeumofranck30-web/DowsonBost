"""Tells the administrators when the site breaks for somebody: which account, on which page, when, and why.

Two sources: the answers 5xx of the API (``FailureWatch`` in api/main.py) and the pages that stop in the browser
(``frontend/src/lib/failures.ts``). Neither what was typed nor the text of a server error is kept: it may name people.
"""

from __future__ import annotations

import json
import re
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from auth import get_user_by_id
from database import adapt_sql, connect
from observability import get_logger
from persistence import utc_now_iso
from services import features
from services.admin_events import SEVERITY_ERROR, ensure_admin_events_table, record_admin_event
from services.companies import company_names

logger = get_logger(__name__)

KIND = "account.failed"
ROOT = Path(__file__).resolve().parents[1]
# The same failure for the same account during this time: one alert that counts, not one for each click.
SAME_ALERT_HOURS = 24
ACCOUNTS = {"candidate": "Candidat", "company": "Entreprise", "school": "École"}
OTHER_PAGE = "Autre page"

# Start of the address of a page, and its name for the administrators. The first that matches.
_PAGES = tuple(
    (re.compile(pattern), name)
    for pattern, name in (
        (r"/$", "Accueil"),
        (r"/offres/nouvelle|/offres/\d+/modifier", "Publier une offre"),
        (r"/offres/importer", "Importer des offres"),
        (r"/offres/\d+/comparer", "Comparer des candidats"),
        (r"/offres|/emplois", "Offres"),
        (r"/profil", "Profil"),
        (r"/alertes", "Alertes d’offres"),
        (r"/analyse", "Analyse de CV"),
        (r"/candidatures", "Candidatures"),
        (r"/contrats", "Contrats et conventions"),
        (r"/eleves|/ecole$", "Élèves"),
        (r"/rencontres", "Forums et rencontres"),
        (r"/bilan", "Bilan de l’école"),
        (r"/candidats", "Recherche de candidats"),
        (r"/vivier", "Vivier de candidats"),
        (r"/statistiques", "Statistiques"),
        (r"/messages", "Messages"),
        (r"/entretien/", "Entretien vidéo"),
        (r"/simulation", "Simulation d’entretien"),
        (r"/alternance", "Alternance"),
        (r"/salaires", "Salaires"),
        (r"/recommand", "Recommandations"),
        (r"/entreprises|/ecoles", "Pages des entreprises et des écoles"),
        (r"/support", "Aide"),
        (r"/inscription|/rejoindre|/invitation|/accord-parental", "Inscription"),
        (r"/connexion|/mot-de-passe-oublie", "Connexion"),
        (r"/dashboard", "Administration"),
    )
)


def page_name(page: str) -> str:
    return next((name for pattern, name in _PAGES if pattern.match(page)), OTHER_PAGE)


def _page_of(address: str) -> str:
    """Without what follows « ? » or « # »: a link received by e-mail has its secret there."""
    try:
        return urlsplit(address).path[:200]
    except ValueError:
        return ""


def _place(exc: BaseException) -> str:
    """The last line of our own code."""
    frames = traceback.extract_tb(exc.__traceback__)
    ours = [frame for frame in frames if frame.filename.startswith(f"{ROOT}/") and "site-packages" not in frame.filename]
    if not ours:
        return ""
    return f"{Path(ours[-1].filename).relative_to(ROOT)}:{ours[-1].lineno} ({ours[-1].name})"


def _counted(user_id: int | None, title: str, payload: dict[str, Any]) -> bool:
    """Adds one to the alert already there, if it is still to be read."""
    since = (datetime.now(timezone.utc) - timedelta(hours=SAME_ALERT_HOURS)).replace(microsecond=0).isoformat()
    ensure_admin_events_table()
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                "SELECT id, payload_json FROM admin_events WHERE kind = ? AND title = ? AND COALESCE(user_id, 0) = ?"
                " AND read_at IS NULL AND created_at >= ? ORDER BY id DESC LIMIT 20"
            ),
            (KIND, title, user_id or 0, since),
        ).fetchall()
        for row in rows:
            known = json.loads(row["payload_json"] or "{}")
            if all(known.get(key) == payload[key] for key in ("action", "error", "place")):
                known |= {"times": int(known.get("times") or 1) + 1, "last_at": utc_now_iso()}
                conn.execute(
                    adapt_sql("UPDATE admin_events SET payload_json = ? WHERE id = ?"),
                    (json.dumps(known, ensure_ascii=False), int(row["id"])),
                )
                return True
    return False


def _record(user: dict[str, Any] | None, message: str, page: str, **technical: str) -> None:
    name = page_name(page)
    title = f"Panne · {name}"
    user_id = int(user["id"]) if user else None
    payload = {"page": page, "page_name": name, **technical, "times": 1}
    if _counted(user_id, title, payload):
        return
    if user:
        payload["account"] = ACCOUNTS.get(str(user.get("account_type")), "Compte")
        payload["organisation"] = company_names().get(int(user["id"]), "")
    record_admin_event(
        KIND, title=title, message=message, severity=SEVERITY_ERROR, actor=user, payload=payload, source="site", dedupe=False
    )


def record_server_failure(
    *, user_id: int, method: str, route: str, path: str, page: str, status: int, exc: Exception | None = None, shown: str = ""
) -> None:
    """``route``: the address without its numbers. ``shown``: what the person read. Never raises."""
    try:
        page = _page_of(page)
        doing = "n’a pas pu afficher cette page en entier" if method == "GET" else "n’a pas pu faire ce qui était demandé"
        _record(
            get_user_by_id(user_id) if user_id else None,
            f"Le serveur {doing} (erreur {status}).",
            page,
            action=f"{method} {route}",
            error=type(exc).__name__ if exc else f"Erreur {status}",
            place=_place(exc) if exc else "",
            shown=shown[:300],
            feature=features.concerned(method, path, page),
        )
    except Exception:  # noqa: BLE001 — the person already has an answer
        logger.warning("Failure of %s %s not recorded", method, route, exc_info=True)


def record_page_failure(user: dict[str, Any], *, page: str, error: str, place: str) -> None:
    page = _page_of(page)
    _record(
        user,
        "La page s’est arrêtée dans le navigateur de la personne.",
        page,
        action="Navigateur",
        error=error.replace("\x00", ""),
        place=place.replace("\x00", ""),
        shown="",
        feature=features.concerned("", "", page),
    )
