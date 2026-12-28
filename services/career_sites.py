"""Career sites added by the administrators, on top of the list of ``company_boards.py``.

They write the name of a company, or paste the address of its offers. The three recruiting services that publish
their offers without a key are asked, and only a site that answers with offers can be added.
"""

from __future__ import annotations

import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests

from company_boards import GREENHOUSE_BOARDS, LEVER_BOARDS, SMARTRECRUITERS_BOARDS
from database import adapt_sql, connect
from observability import get_logger
from persistence import init_persistence_tables
from services.companies import CompanyError, now_iso

logger = get_logger(__name__)

GREENHOUSE, LEVER, SMARTRECRUITERS = "greenhouse", "lever", "smartrecruiters"
LIST_CACHE_SEC = 60
ANSWER_SEC = 10
# Each one is read every 4 hours, two at a time.
MAX_ADDED = 200
_IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
_ADDRESSES = (
    (GREENHOUSE, re.compile(r"^(?:https?://)?(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)", re.I)),
    (LEVER, re.compile(r"^(?:https?://)?jobs\.lever\.co/([\w-]+)", re.I)),
    (SMARTRECRUITERS, re.compile(r"^(?:https?://)?(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)", re.I)),
)

_added: tuple[float, dict[str, tuple[tuple[str, str], ...]]] | None = None


def ensure_career_sites_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS career_sites (
            source TEXT PRIMARY KEY,
            company TEXT NOT NULL,
            added_by TEXT NOT NULL,
            added_at TEXT NOT NULL
        )
        """
    )


def forget() -> None:
    global _added
    _added = None


def added(service: str) -> tuple[tuple[str, str], ...]:
    """(identifier, company), as in ``company_boards.py``. An unreadable database only hides them."""
    global _added
    if _added is None or time.monotonic() - _added[0] >= LIST_CACHE_SEC:
        found: dict[str, list[tuple[str, str]]] = {}
        try:
            init_persistence_tables()
            with connect() as conn:
                rows = conn.execute("SELECT source, company FROM career_sites ORDER BY added_at, source").fetchall()
            for row in rows:
                name, ident = str(row["source"]).split(":", 1)
                found.setdefault(name, []).append((ident, str(row["company"])))
        except Exception:  # noqa: BLE001 — a search goes on without them
            logger.warning("Added career sites not read", exc_info=True)
        _added = (time.monotonic(), {name: tuple(rows) for name, rows in found.items()})
    return _added[1].get(service, ())


def added_sources() -> set[str]:
    return {f"{service}:{ident}" for service in (GREENHOUSE, LEVER, SMARTRECRUITERS) for ident, _name in added(service)}


def _known() -> dict[str, str]:
    """Sources already read, without capitals: these services do not tell them apart."""
    lists = ((GREENHOUSE, GREENHOUSE_BOARDS), (LEVER, LEVER_BOARDS), (SMARTRECRUITERS, SMARTRECRUITERS_BOARDS))
    return {
        f"{service}:{ident}".lower(): company
        for service, rows in lists for ident, company in (*rows, *added(service))
    }


def _guesses(text: str) -> list[tuple[str, str]]:
    """(service, identifier) to try for what was typed."""
    text = text.strip()
    for service, pattern in _ADDRESSES:
        found = pattern.match(text)
        if found:
            return [(service, found.group(1))]
    if "/" in text or "." in text:
        raise CompanyError("Écrivez le nom de l’entreprise, ou collez l’adresse de ses offres sur Greenhouse, Lever ou SmartRecruiters.")
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", plain)
    if not words:
        raise CompanyError("Écrivez le nom de l’entreprise, ou collez l’adresse de ses offres sur Greenhouse, Lever ou SmartRecruiters.")
    joined, dashed = "".join(words)[:78], "-".join(words)[:80]
    names = list(dict.fromkeys((joined.lower(), dashed.lower())))
    return [
        *((service, name) for service in (GREENHOUSE, LEVER) for name in names),
        # A company whose name was taken gets a number.
        *((SMARTRECRUITERS, f"{joined}{end}") for end in ("", "1", "2")),
    ]


def _ask(service: str, ident: str) -> dict[str, Any] | None:
    """The company, its number of offers and a few of them, or None."""
    address, params = {
        GREENHOUSE: (f"https://boards-api.greenhouse.io/v1/boards/{ident}/jobs", {}),
        LEVER: (f"https://api.lever.co/v0/postings/{ident}", {"mode": "json"}),
        SMARTRECRUITERS: (f"https://api.smartrecruiters.com/v1/companies/{ident}/postings", {"limit": "10"}),
    }[service]
    try:
        response = requests.get(address, params=params, timeout=ANSWER_SEC)
        payload = response.json() if response.ok else None
        if service == GREENHOUSE:
            jobs = (payload or {}).get("jobs") or []
            name = jobs[0].get("company_name") if jobs else ""
            offers = [(job.get("title"), (job.get("location") or {}).get("name")) for job in jobs]
        elif service == LEVER:
            jobs, name = payload or [], ""
            offers = [(job.get("text"), (job.get("categories") or {}).get("location")) for job in jobs]
        else:
            jobs = (payload or {}).get("content") or []
            name = (jobs[0].get("company") or {}).get("name") if jobs else ""
            offers = [(job.get("name"), (job.get("location") or {}).get("city")) for job in jobs]
        total = int(payload["totalFound"]) if service == SMARTRECRUITERS and payload else len(jobs)
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
        return None
    if not offers:
        return None
    return {
        "source": f"{service}:{ident}",
        "service": service,
        "company": str(name or "").strip(),
        "offers": total,
        "examples": [" · ".join(str(part) for part in offer if part) for offer in offers[:3]],
    }


def find(text: str) -> list[dict[str, Any]]:
    """The career sites that answer for this name or this address, the largest first."""
    guesses = _guesses(text)
    known = _known()
    with ThreadPoolExecutor(max_workers=len(guesses)) as executor:
        answers = [one for one in executor.map(lambda guess: _ask(*guess), guesses) if one]
    for one in answers:
        # Lever does not give the name of the company.
        one["company"] = one["company"] or (text.strip() if "/" not in text else one["source"].split(":")[1].replace("-", " ").title())
        one["known"] = known.get(one["source"].lower(), "")
    return sorted(answers, key=lambda one: -one["offers"])


def add(source: str, company: str, by: str) -> str:
    """Asked once more: the list only holds sites that answer. Returns the line of the journal."""
    service, _, ident = source.partition(":")
    company = " ".join(company.replace("\x00", "").split())[:120]
    if service not in (GREENHOUSE, LEVER, SMARTRECRUITERS) or not _IDENT.fullmatch(ident) or not company:
        raise CompanyError("Écrivez le nom de l’entreprise, ou collez l’adresse de ses offres sur Greenhouse, Lever ou SmartRecruiters.")
    known = _known()
    if source.lower() in known:
        raise CompanyError("Ce site carrière est déjà lu.")
    if company.lower() in {name.lower() for name in known.values()}:
        raise CompanyError("Une entreprise de ce nom est déjà dans la liste.")
    if len(added_sources()) >= MAX_ADDED:
        raise CompanyError(f"La liste est pleine : {MAX_ADDED} sites ajoutés au plus.")
    found = _ask(service, ident)
    if not found:
        raise CompanyError("Ce site ne montre aucune offre pour le moment.")
    with connect() as conn:
        conn.execute(
            adapt_sql(
                "INSERT INTO career_sites (source, company, added_by, added_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (source) DO NOTHING"
            ),
            (source, company, by, now_iso()),
        )
    forget()
    return f"{company}, {found['offers']} offres"


def remove(source: str) -> str:
    """Its offers go with it, except those another source also shows. Returns the company."""
    from services.offer_store import forget_source

    with connect() as conn:
        row = conn.execute(adapt_sql("DELETE FROM career_sites WHERE source = ? RETURNING company"), (source,)).fetchone()
    forget()
    if not row:
        raise CompanyError("Ce site n’est pas dans la liste.", status=404)
    forget_source(source)
    return str(row["company"])
