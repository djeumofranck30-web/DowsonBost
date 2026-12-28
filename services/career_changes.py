"""Jobs near the one a candidate does: what they already know that helps, what is left to learn, and the offers.

France Travail publishes no free list of these moves. ``data/career_changes.csv`` is our own: each job with what it
uses, compared with what the trades of the ROME use (``_USED``) and with what the CV shows. The page says so.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from job_filters import normalize_text
from services.ats_match import build_candidate
from services.companies import CompanyError
from services.company_offers import open_offers
from services.directory import listed_schools
from services.job_market import salaries
from services.job_titles import _words, job_of
from services.offer_browse import title_matches, titled_offers
from services.skills import mentions

_PATH = Path(__file__).resolve().parents[1] / "data" / "career_changes.csv"
SHOWN = 12
_LEAST = 0.36
_LEADS = re.compile(r"\b(?:ingenieur|responsable|direct(?:eur|rice)|manager|chef(?:fe)? d|cadre)")

# What each trade uses, by the start of its ROME code: the longest one counts.
_USED = {
    "A11": "machine outdoor drive", "A12": "manual outdoor machine lift", "A13": "analyse outdoor organise",
    "A14": "manual outdoor lift machine organise", "A15": "care hygiene client manual",
    "B": "manual precision create", "C11": "client sell numbers law office write", "C12": "client sell numbers law office",
    "C13": "numbers analyse office precision law", "C14": "client numbers law office write",
    "C15": "client sell law office organise write", "D11": "manual hygiene client sell cook precision",
    "D12": "client sell cash manual create", "D13": "client sell lead stock numbers organise cash team",
    "D14": "client sell office organise write drive", "D15": "client cash stock team lift sell",
    "E11": "write create office organise client", "E12": "create precision client", "E13": "machine precision create team",
    "E14": "create sell write analyse office", "F11": "plans precision analyse office", "F12": "lead plans organise safety team manual",
    "F13": "machine safety outdoor precision", "F14": "machine safety outdoor lift", "F15": "manual lift plans outdoor precision",
    "F16": "manual precision plans lift client", "F1602": "electric manual plans safety precision", "F17": "manual lift outdoor plans team",
    "G11": "client languages office organise", "G12": "teach team organise client care", "G13": "client sell languages office organise",
    "G14": "lead organise team client numbers hygiene", "G15": "hygiene manual team lift", "G16": "cook manual hygiene team lift",
    "G17": "client languages office organise cash", "G18": "client cash team hygiene lift sell", "H11": "client sell analyse office",
    "H12": "analyse plans precision office", "H13": "safety analyse write organise", "H14": "organise analyse numbers office machine",
    "H15": "precision analyse hygiene machine", "H21": "machine hygiene manual team lift", "H22": "machine manual precision plans",
    "H23": "machine safety precision", "H24": "manual precision machine", "H25": "lead team machine organise safety",
    "H26": "electric manual precision plans", "H27": "machine safety electric analyse", "H28": "machine safety precision",
    "H29": "machine precision manual plans safety", "H31": "machine team safety", "H32": "machine precision team",
    "H33": "machine manual team lift stock", "H34": "machine precision manual", "I11": "lead organise machine safety analyse",
    "I12": "manual hygiene organise outdoor", "I13": "machine electric analyse safety precision", "I14": "client electric analyse code",
    "I15": "manual safety lift", "I16": "machine manual electric analyse", "J11": "care analyse write precision client",
    "J12": "analyse precision hygiene care", "J13": "care hygiene team precision", "J14": "care client analyse precision",
    "J15": "care hygiene team lift organise", "K11": "care write law teach client", "K12": "care teach write team law",
    "K13": "care hygiene organise manual", "K14": "law write lead office", "K15": "law numbers write analyse",
    "K16": "organise office client write", "K17": "safety team law outdoor drive write", "K18": "law write client teach",
    "K19": "law write office analyse", "K21": "teach write organise team care", "K22": "hygiene manual team lift",
    "K23": "manual machine drive safety outdoor", "K24": "analyse write teach", "K25": "safety client law write",
    "K26": "client care organise", "L1": "create team organise", "L15": "create precision team machine", "M11": "numbers organise analyse client write",
    "M12": "numbers precision office law analyse", "M13": "lead numbers organise write analyse", "M14": "analyse write organise client numbers",
    "M15": "law write organise client office", "M16": "office write organise client", "M17": "sell client analyse organise write",
    "M18": "code analyse office precision", "N11": "stock lift machine team safety", "N12": "organise office stock languages",
    "N13": "stock lead organise numbers team", "N21": "safety client languages team", "N22": "safety client organise team",
    "N3": "safety machine outdoor team", "N41": "drive safety client organise", "N4101": "drive safety lift organise",
    "N4105": "drive lift client organise", "N42": "organise office lead stock client", "N43": "safety client drive", "N44": "safety machine team",
}  # fmt: skip
# What the CV adds to the job: words written without accents.
_SHOWN = {
    name: re.compile(rf"\b(?:{words})")
    for name, words in {
        "client": "relation client|accueil|clientele|customer", "sell": "vente|commercial|prospection|negociation|sales",
        "numbers": "comptab|budget|facturation|statisti|tableaux? de bord|accounting", "lead": "manag|encadrement|chef d.equipe|responsable d.equipe|team lead",
        "office": r"excel|word\b|pack office|bureautique|google sheets", "code": r"python|java\b|javascript|sql\b|html|php\b|programmation|developpement web",
        "drive": r"permis (?:b|c|ce|d)\b|conduite|fimo\b", "electric": "electri|habilitation|cablage", "machine": "caces|maintenance|usinage|machine",
        "teach": "formation de|formateur|formatrice|tutorat|enseign|animation|bafa", "care": "soins|accompagnement de personnes|aide a la personne|puericult",
        "safety": r"securite|sst\b|secouris|ssiap|incendie|qhse|hse\b", "stock": "stock|inventaire|logisti", "cook": "cuisine|haccp|patisser",
        "write": "redaction|redactionnel|copywriting|secretariat", "create": "photoshop|illustrator|figma|graphi|montage video|canva", "plans": "autocad|lecture de plan|revit|dessin technique|solidworks",
        "languages": "anglais|espagnol|allemand|bilingue|english", "law": "droit|juridi|reglementation", "organise": "planning|gestion de projet|organisation|coordination",
        "analyse": "analyse|diagnostic|audit",
    }.items()
}  # fmt: skip


@lru_cache(maxsize=1)
def _jobs() -> dict[str, dict[str, Any]]:
    jobs = {}
    for line in _PATH.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        code, name, english, uses, training, flags, course = line.split("|")
        jobs[code] = {
            "code": code, "name": name, "english": english, "uses": uses.split(), "training": int(training),
            "physical": "P" in flags, "public": "C" in flags, "outside": "O" in flags, "office_hours": "H" in flags,
            "course": course,
        }
    return jobs


def _used_by(codes: frozenset[str]) -> set[str]:
    """What most of these trades use: one name may belong to several, « vendeur » above all."""
    found = []
    for code in codes:
        start = max((start for start in _USED if code.startswith(start)), key=len, default="")
        if code in _jobs():
            found.append(_jobs()[code]["uses"])
        elif start:
            found.append(_USED[start].split())
    return {name for used in found for name in used if sum(name in other for other in found) * 2 >= len(found)}


def _codes_of(title: str) -> frozenset[str]:
    """ROME codes of a title. The job of our list that starts alike says which one, when there are several."""
    codes = job_of(title)[1]
    first = _words(title)[:1]
    same = {
        code for code, job in _jobs().items()
        if _words(job["name"])[:1] == first and (not codes or code in codes) and title_matches(job["name"], title)
    }
    return frozenset(same) if len(same) == 1 else codes


def job_now(user: dict[str, Any]) -> str:
    """Last job of the profile, or the one looked for."""
    for job in (user.get("background") or {}).get("experiences") or []:
        if str(job.get("title") or "").strip():
            return str(job["title"]).strip()
    return str(user.get("target_job_title") or "").strip()


def suggest(user: dict[str, Any], cv: dict[str, Any] | None, title: str = "") -> dict[str, Any]:
    """The nearest jobs first. ``known``: false when the job is not in the ROME and the CV says nothing either."""
    title = title.strip() or job_now(user)
    codes = _codes_of(title) if title else frozenset()
    by_job = _used_by(codes)
    leads = bool(_LEADS.search(normalize_text(title)))
    if leads and by_job:
        by_job |= {"lead", "organise", "analyse"}
    text = normalize_text(str(build_candidate(user, cv)["text"]))
    by_cv = {name for name, words in _SHOWN.items() if words.search(text)}
    lines = []
    for code, job in _jobs().items():
        # The very job of today is not a change.
        if code in codes or _words(job["name"]) == _words(title):
            continue
        # An engineer or a manager is not sent back to a job without training.
        if leads and not job["training"] and job["physical"]:
            continue
        held = [name for name in job["uses"] if name in by_job or name in by_cv]
        # The first thing a job uses is its heart. The CV alone proves less than the job done every day.
        weight = sum(1 if name in by_job else 0.7 for name in held) + (1 if job["uses"][0] in held else 0)
        near = weight / (len(job["uses"]) + 1)
        kept = sum(name in job["uses"] for name in by_job) / max(len(by_job), 1)
        field = 1 if any(code[:3] == other[:3] for other in codes) else 0.6 if any(code[0] == other[0] for other in codes) else 0
        near = min(0.98, 0.55 * near + 0.25 * kept + 0.25 * field)
        if near >= _LEAST and len(held) >= 2 and job["uses"][0] in held:
            lines.append({
                **{key: job[key] for key in job if key != "uses"},
                "near": round(near * 100), "held": held, "to_learn": [name for name in job["uses"] if name not in held],
            })
    lines.sort(key=lambda line: (-line["near"], line["training"], line["name"]))
    return {"title": title, "known": bool(by_job or by_cv), "jobs": lines[:SHOWN]}


def _job(code: str) -> dict[str, Any]:
    if code not in _jobs():
        raise CompanyError("career.error.job", status=404)
    return _jobs()[code]


def open_now(codes: list[str], country: str) -> dict[str, int]:
    """Offers of the site and of the career sites for each of these jobs."""
    ours = [offer["title"] for offer in open_offers() if offer["country"] == country]
    counts = {}
    for code in codes[:SHOWN]:
        name = _job(code)["name"]
        elsewhere = {(job["title"], job["company"]) for job in titled_offers(name, [country]) if title_matches(str(job["title"]), name)}
        counts[code] = len(elsewhere) + sum(title_matches(title, name) for title in ours)
    return counts


def details(code: str, place: str, country: str) -> dict[str, Any]:
    """Pay in the offers, and the schools of the site that teach the job."""
    job = _job(code)
    wanted = normalize_text(job["name"])
    paid = salaries(job["name"], place, country)
    return {
        "figures": paid["figures"], "scope": paid["scope"], "region": paid.get("region", ""),
        "schools": [
            {"id": school["id"], "name": school["name"], "city": school["city"]}
            for school in listed_schools(country) if mentions(normalize_text(school["trainings"]), wanted)
        ][:3],
    }
