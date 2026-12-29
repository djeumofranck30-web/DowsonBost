"""Parts of the site that the administrators close and open again, without a new version of the site.

A closed part disappears from the menus, its page says so in plain words, and its addresses answer 503. What people
already have there is kept. To make a new part closable: its line in ``FEATURES``.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple

from constants import ANALYSIS_DEPTH_FORMER, ANALYSIS_DEPTH_OPTIONS
from database import adapt_sql, connect
from i18n import t
from persistence import init_persistence_tables
from services.companies import CompanyError, now_iso

_KEY = "features"
# The other processes of the site learn of a change within this time.
CACHE_SEC = 10
MESSAGE_LENGTH = 300
MAX_HOURS = 24 * 30


class Feature(NamedTuple):
    label: str
    group: str
    # What changes for people once it is closed.
    effect: str
    # Method (empty: all of them) and start of the address, as a regular expression.
    addresses: tuple[tuple[str, str], ...] = ()
    # Pages of the interface. "/analyse$" is this page only, not the ones below it.
    pages: tuple[str, ...] = ()


AI, CANDIDATES, COMPANIES, SCHOOLS, SIGN_UP = (
    "Intelligence artificielle", "Candidats", "Entreprises", "Écoles", "Inscriptions",
)
_DEPTH_EFFECT = (
    "Les candidats ne peuvent plus la choisir. Les recherches automatiques prennent l’analyse ouverte la plus proche."
)
FEATURES: dict[str, Feature] = {
    "analysis": Feature(
        "Analyse de CV", AI, "Plus de nouvelle analyse, ni de recherche automatique. Les anciennes restent lisibles.",
        (("POST", r"/analysis-jobs"),), ("/analyse$",),
    ),
    # Kinds of analysis: no address of their own, see ``open_depths``. One of them always stays open.
    "analysis_rapide": Feature("Analyse rapide", AI, _DEPTH_EFFECT),
    "analysis_standard": Feature("Analyse normale (« Standard »)", AI, _DEPTH_EFFECT),
    "analysis_etendu": Feature("Analyse étendue", AI, _DEPTH_EFFECT),
    "documents": Feature(
        "Lettres et CV écrits par l’IA", AI, "L’IA n’écrit plus de lettre ni de CV. Ceux déjà écrits restent disponibles.",
        (("POST", r"/results/\d+/documents/generate"),),
    ),
    "interview_help": Feature(
        "Préparation d’entretien", AI, "L’IA ne propose plus de questions d’entretien.",
        (("POST", r"/results/\d+/interview$"),),
    ),
    "cv_reading": Feature(
        "Profil rempli depuis le CV", AI, "Le candidat remplit son profil à la main.", (("POST", r"/me/background/from-cv"),),
    ),
    "apprenticeships": Feature(
        "Page Alternance", CANDIDATES, "La page sort du menu des candidats.", (("", r"/apprenticeships"),), ("/alternance",),
    ),
    "salaries": Feature(
        "Salaires et compétences", CANDIDATES, "La page sort du menu des candidats.",
        (("", r"/me/salaries"), ("", r"/me/skills-to-learn")), ("/salaires",),
    ),
    "recruiter_address": Feature(
        "Recherche de l’e-mail du recruteur", CANDIDATES, "Plus de recherche d’adresse : le candidat postule sur le site de l’offre.",
        (("", r"/hunter/"), ("POST", r"/results/\d+/recipient")),
    ),
    "voice": Feature("Assistant vocal", CANDIDATES, "Le bouton de l’assistant disparaît, aussi pour les entreprises."),
    "events": Feature(
        "Forums et rencontres", SCHOOLS, "Plus de page ni d’inscription, pour tous les comptes. Les rencontres créées sont gardées.",
        (("", r"/events"), ("", r"/school/events")), ("/rencontres",),
    ),
    "contracts": Feature(
        "Contrats et stages", SCHOOLS, "Plus de contrat ni de convention à remplir, pour les écoles et les entreprises.",
        (("", r"/contracts/"), ("", r"/school/agreement")), ("/contrats",),
    ),
    "candidate_search": Feature(
        "Recherche de candidats", COMPANIES, "Les entreprises ne voient que les personnes qui ont postulé.",
        (("POST", r"/company/candidates/"),), ("/candidats",),
    ),
    "pool": Feature(
        "Vivier de candidats", COMPANIES, "Le vivier n’est plus consultable. Son contenu est gardé.",
        (("", r"/company/pool"),), ("/vivier",),
    ),
    "offer_import": Feature(
        "Import de plusieurs offres", COMPANIES, "Les entreprises publient leurs offres une par une.",
        (("", r"/company/import-offers"),), ("/offres/importer",),
    ),
    "video": Feature(
        "Entretiens vidéo", COMPANIES, "Les salles ne s’ouvrent plus. Prévenez les personnes qui ont un entretien prévu.",
        (("", r"/interview-rooms/"),), ("/entretien/",),
    ),
    "software": Feature(
        "Lien avec les logiciels de recrutement", COMPANIES, "Les logiciels des entreprises reçoivent une réponse d’attente.",
        (("", r"/v1/"),),
    ),
    "sign_up": Feature(
        "Inscription des candidats", SIGN_UP, "Plus de nouveau compte. Les candidats inscrits se connectent comme avant.",
        (("POST", r"/auth/register$"), ("POST", r"/auth/google/register")), ("/inscription$",),
    ),
    "company_sign_up": Feature(
        "Inscription des entreprises", SIGN_UP, "Plus de nouvelle entreprise. Celles déjà inscrites se connectent comme avant.",
        (("POST", r"/auth/register-company"),), ("/inscription-entreprise",),
    ),
    "school_sign_up": Feature(
        "Inscription des écoles", SIGN_UP, "Plus de nouvelle école. Celles déjà inscrites se connectent comme avant.",
        (("POST", r"/auth/register-school"),), ("/inscription-ecole",),
    ),
}
_ADDRESSES = [
    (key, method, re.compile(pattern)) for key, feature in FEATURES.items() for method, pattern in feature.addresses
]

_cache: tuple[float, dict[str, dict[str, Any]]] | None = None
_lock = threading.Lock()


def forget() -> None:
    global _cache
    _cache = None


def _read(conn: Any) -> dict[str, dict[str, Any]]:
    row = conn.execute(adapt_sql("SELECT value FROM admin_settings WHERE name = ?"), (_KEY,)).fetchone()
    return json.loads(row["value"]) if row else {}


def cached() -> dict[str, dict[str, Any]] | None:
    """What was read a moment ago, or None: then ``saved`` asks the database."""
    known = _cache
    return known[1] if known and time.monotonic() - known[0] < CACHE_SEC else None


def saved() -> dict[str, dict[str, Any]]:
    global _cache
    known = cached()
    if known is None:
        init_persistence_tables()
        with connect() as conn:
            known = _read(conn)
        _cache = (time.monotonic(), known)
    return known


def _closed(known: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    now = now_iso()
    return {key: one for key, one in known.items() if key in FEATURES and (not one["until"] or one["until"] > now)}


def closed() -> dict[str, dict[str, Any]]:
    return _closed(saved())


def is_open(key: str) -> bool:
    return key not in closed()


def open_depths() -> list[str]:
    """Kinds of analysis that the candidates may ask for, from the smallest to the largest."""
    shut = closed()
    return [depth for depth in ANALYSIS_DEPTH_OPTIONS if f"analysis_{depth}" not in shut] or list(ANALYSIS_DEPTH_OPTIONS)


def open_depth(wanted: str) -> str:
    """This kind of analysis or, once closed, the closest open one: a cheaper one if there is any."""
    wanted = ANALYSIS_DEPTH_FORMER.get(wanted, wanted)
    if wanted not in ANALYSIS_DEPTH_OPTIONS:
        wanted = "standard"
    available = open_depths()
    up_to = ANALYSIS_DEPTH_OPTIONS.index(wanted) + 1
    smaller = [depth for depth in available if depth in ANALYSIS_DEPTH_OPTIONS[:up_to]]
    return smaller[-1] if smaller else available[0]


def closed_message(method: str, path: str, known: dict[str, dict[str, Any]]) -> str:
    """Why this address does not answer, or an empty text."""
    shut = _closed(known)
    if not shut or path.startswith("/api/admin"):
        return ""
    for key, wanted, pattern in _ADDRESSES:
        if key in shut and wanted in ("", method) and pattern.match(path):
            return shut[key]["message"] or t("feature.closed")
    return ""


def concerned(method: str, path: str, page: str) -> str:
    """The part that this address or this page of the interface belongs to, or an empty text."""
    for key, wanted, pattern in _ADDRESSES:
        if path and wanted in ("", method) and pattern.match(path):
            return key
    return next((key for key, one in FEATURES.items() if any(re.match(start, page) for start in one.pages)), "")


def for_interface() -> list[dict[str, Any]]:
    return [
        {"key": key, "pages": list(FEATURES[key].pages), "message": one["message"], "until": one["until"]}
        for key, one in closed().items()
    ]


def for_admin() -> list[dict[str, Any]]:
    shut = closed()
    nothing = {"message": "", "until": "", "since": "", "by": ""}
    return [
        {"key": key, "label": one.label, "group": one.group, "effect": one.effect, "open": key not in shut}
        | nothing | shut.get(key, {})
        for key, one in FEATURES.items()
    ]


def change(key: str, is_opened: bool, by: str, message: str = "", hours: int = 0) -> str:
    """``hours``: it opens again by itself after that time; 0 for never. Returns the line of the journal."""
    if key not in FEATURES:
        raise CompanyError("Fonction inconnue.", status=404)
    if not 0 <= hours <= MAX_HOURS:
        raise CompanyError("Choisissez une durée de 30 jours au plus.")
    init_persistence_tables()
    # One change at a time: all of them live in the same row.
    with _lock, connect() as conn:
        known = _closed(_read(conn))
        known.pop(key, None)
        if not is_opened:
            depths = {f"analysis_{depth}" for depth in ANALYSIS_DEPTH_OPTIONS}
            if key in depths and depths <= {*known, key}:
                raise CompanyError(
                    "Gardez au moins un type d’analyse ouvert. Pour tout arrêter, coupez « Analyse de CV »."
                )
            until = (datetime.now(timezone.utc) + timedelta(hours=hours)).replace(microsecond=0).isoformat() if hours else ""
            known[key] = {
                "message": " ".join(message.replace("\x00", "").split())[:MESSAGE_LENGTH], "until": until,
                "since": now_iso(), "by": by,
            }
        conn.execute(
            adapt_sql(
                "INSERT INTO admin_settings (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value"
            ),
            (_KEY, json.dumps(known)),
        )
    forget()
    return "Rallumée" if is_opened else f"Coupée pour {hours} h" if hours else "Coupée jusqu’à nouvel ordre"
