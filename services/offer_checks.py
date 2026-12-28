"""Reads an offer before it goes online, and keeps aside the ones that look like a fraud.

Rules, not an AI: the company and the administrator read the exact reasons. Nothing is refused by the calculation:
an offer kept aside waits for a person (status ``checking``), who puts it online or takes it down.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

from database import adapt_sql, connect, database_backend, existing_columns
from persistence import _json_dumps, _json_loads
from services.companies import CompanyError, now_iso

CHECKING = "checking"

# Without accents, in lower case. The offers are mostly in French and in English.
_PATTERNS = {
    # Money or documents asked for before the job.
    "money": (
        r"frais (de|d) (dossier|inscription|formation|reservation|visa|agence)",
        r"(verser|envoyer|payer|virer|regler|deposer)[^.\n]{0,40}(euros?|€|frais|caution|acompte|somme|argent)",
        r"western union|moneygram|transcash|pcs mastercard|carte prepayee|neosurf|bitcoin|crypto ?monnaie|usdt",
        r"(registration|application|training|processing|visa) fee|pay[^.\n]{0,30}(upfront|deposit|in advance)|gift cards?",
        r"(encaisser|deposer) (un|des|le|les) cheques?|(transferer|reexpedier) (des |les )?(fonds|colis)|agent de transfert",
    ),
    "documents": (
        r"(copie|photo|scan|envoyer|envoyez|joindre|send)[^.\n]{0,40}"
        r"(piece d.?identite|carte d.?identite|passeport|passport|id card|rib|releve d.?identite bancaire|carte vitale"
        r"|carte bancaire|numero de carte|bank details)",
    ),
    # The conversation is taken out of the site, where nobody can report it.
    "outside_chat": (
        r"whats ?app|telegram|wechat|signal app|viber|messenger|snapchat|contact[^.\n]{0,20}instagram",
        r"[\w.+-]+@(gmail|yahoo|hotmail|outlook|live|gmx|protonmail|proton|icloud|aol|laposte|orange|free|sfr|wanadoo)\.\w+",
    ),
    "short_link": (r"\b(bit\.ly|tinyurl\.com|t\.ly|cutt\.ly|rebrand\.ly|shorturl\.at|is\.gd|goo\.gl|ow\.ly|t\.me|wa\.me)\b",),
    "easy_money": (
        r"(gagne[rz]?|gains?|revenus?|earn)[^.\n]{0,40}(par jour|par semaine|rapidement|facilement|illimites?|per day|a day)",
        r"argent facile|devene[rz] riche|libert[e] financiere|sans aucune? (experience|competence)[^.\n]{0,40}\d{4,}",
        r"marketing de reseau|multi ?niveaux|\bmlm\b|parrainez|network marketing|100 ?% commission",
    ),
    # Criteria the law forbids (in France, article 225-1 of the penal code and L1132-1 of the labour code).
    "discrimination": (
        r"\b(homme|femme|garcon|fille) (uniquement|exclusivement|seulement)|(uniquement|exclusivement) (des |aux? )?(hommes?|femmes?)",
        r"(age|agee?)s? (maximum|max|limite|de moins de)|moins de \d\d ans|entre \d\d et \d\d ans|maximum \d\d ans",
        r"nationalite (francaise|europeenne) (exigee|obligatoire|uniquement)|francais de souche|sans enfants?|celibataire",
        r"bonne presentation physique|joindre (une )?photo|photo (obligatoire|exigee)|non[- ]voilee?|sans (voile|accent)",
        r"(enceinte|grossesse|maladie|handicap)[^.\n]{0,30}(exclu|refus|s.abstenir)",
        r"\b(males?|females?|men|women) only\b|under \d\d years old|no pregnant",
    ),
}
_FOUND = {name: re.compile("|".join(patterns)) for name, patterns in _PATTERNS.items()}
# A year of work, above which an offer is worth a look.
_HIGH_SALARY = 400_000
_HIGH_SALARY_BEGINNER = 150_000


def ensure_check_columns(conn: Any) -> None:
    guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
    columns = existing_columns(conn, "company_offers")
    for column, default in (
        ("check_reasons", "[]"),  # why the offer waits
        ("cleared_text", ""),  # fingerprint of the text a person accepted
        ("checked_at", ""),
    ):
        if column not in columns:
            conn.execute(f"ALTER TABLE company_offers ADD COLUMN {guard}{column} TEXT NOT NULL DEFAULT '{default}'")


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().replace("\u2019", "'")


def _everything(offer: dict[str, Any], hiring: dict[str, Any]) -> str:
    questions = [*hiring["questions"], *hiring["test"]["questions"]]
    parts = [offer["title"], offer["description"]]
    for question in questions:
        parts += [question["text"], *question["options"]]
    return "\n".join(parts).replace("\u2019", "'").replace("€", " euros ")


def fingerprint(text: str) -> str:
    return hashlib.sha256(" ".join(re.findall(r"\w+", _plain(text))).encode()).hexdigest()


def _copied(conn: Any, company_id: int, description: str) -> bool:
    """The same text as an offer of another company: a stolen offer keeps the words of the real one."""
    words = " ".join(re.findall(r"\w+", _plain(description)))
    if len(words) < 200:
        return False
    rows = conn.execute(
        adapt_sql("SELECT offer_json FROM company_offers WHERE user_id <> ? AND status IN ('published', 'closed')"),
        (int(company_id),),
    ).fetchall()
    return any(
        " ".join(re.findall(r"\w+", _plain(str(_json_loads(row["offer_json"], {}).get("description") or "")))) == words
        for row in rows
    )


def reasons(conn: Any, company_id: int, offer: dict[str, Any], hiring: dict[str, Any]) -> list[str]:
    text = _plain(_everything(offer, hiring))
    found = [name for name, pattern in _FOUND.items() if pattern.search(text)]
    highest = max(offer["salary_min"], offer["salary_max"])
    if highest > _HIGH_SALARY or (highest > _HIGH_SALARY_BEGINNER and not offer["min_experience_years"]):
        found.append("salary")
    if _copied(conn, company_id, offer["description"]):
        found.append("copied")
    return found


def look(conn: Any, company_id: int, offer: dict[str, Any], hiring: dict[str, Any], cleared: str) -> list[str]:
    """Reasons to wait for a person; none when somebody has already accepted this very text."""
    if cleared and cleared == fingerprint(_everything(offer, hiring)):
        return []
    return reasons(conn, company_id, offer, hiring)


# --- The administrator ----------------------------------------------------


def waiting_offers() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT o.id, o.title, o.offer_json, o.check_reasons, o.updated_at, o.user_id AS company_id,
                    c.name AS company, c.created_at AS company_since,
                    (SELECT COUNT(*) FROM company_offers p WHERE p.user_id = o.user_id AND p.published_at <> '') AS published
                FROM company_offers o JOIN companies c ON c.user_id = o.user_id
                WHERE o.status = ? ORDER BY o.updated_at
                """
            ),
            (CHECKING,),
        ).fetchall()
    found = []
    for row in rows:
        offer = _json_loads(row["offer_json"], {})
        text = _plain(_everything(offer, {"questions": [], "test": {"questions": []}}))
        found.append(
            {
                **{key: row[key] for key in ("id", "title", "company_id", "company", "company_since", "published")},
                "since": row["updated_at"],
                "reasons": _json_loads(row["check_reasons"], []),
                # The very words that raised the question.
                "words": list(dict.fromkeys(m.group(0)[:80] for p in _FOUND.values() if (m := p.search(text)))),
                "description": offer.get("description") or "",
                "salary_min": offer.get("salary_min") or 0,
                "salary_max": offer.get("salary_max") or 0,
                "city": offer.get("city") or "",
            }
        )
    return found


def accept(offer_id: int) -> dict[str, Any]:
    """Puts the offer online. To take it down, the administrator gives the reasons, as after a report."""
    from services.offer_questions import read_hiring

    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT user_id, title, offer_json FROM company_offers WHERE id = ? AND status = ?"),
            (int(offer_id), CHECKING),
        ).fetchone()
        if not row:
            raise CompanyError("api.offer_not_found", status=404)
        text = fingerprint(_everything(_json_loads(row["offer_json"], {}), read_hiring(offer_id)))
        now = now_iso()
        conn.execute(
            adapt_sql(
                """
                UPDATE company_offers
                SET status = 'published', cleared_text = ?, checked_at = ?, published_at = ?, updated_at = ?
                WHERE id = ?
                """
            ),
            (text, now, now, now, int(offer_id)),
        )
    return {"company_id": int(row["user_id"]), "title": row["title"]}


def keep_reasons(conn: Any, offer_id: int, found: list[str]) -> None:
    conn.execute(
        adapt_sql("UPDATE company_offers SET check_reasons = ? WHERE id = ?"), (_json_dumps(found), int(offer_id))
    )
