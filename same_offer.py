"""The same offer found on several sites: recognised, and shown once.

Two offers are the same when the title, the company and a city agree once the
differences of writing are left out (« Vendeur (H/F) », « DECATHLON FRANCE »,
« 33000 Bordeaux »). A wrong grouping would hide an offer, so a doubt keeps both:
no company, another contract, texts that have little in common, or two offers of
one site that are not word for word the same.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from job_filters import infer_job_contract, normalize_text
from job_providers import CAREER_SITE_SOURCE_LABEL

_GENDER = re.compile(
    r"\(?\b[hfmw]\s?[/|-]\s?[hfmwd](?:\s?[/|-]\s?[a-z])?\b\)?"  # (H/F), F/H/X, m/w/d
    r"|\((?:e|ne|le|se|re|ere|euse|rice|trice)s?\)"  # chargé(e)
    r"|(?<=\w)[·•./-](?:e|ne|se|euse|rice|trice|ere)s?\b"  # vendeur·se, assistant.e
)
_REFERENCE = re.compile(r"\bref(?:erence)?\b\s*[.:n°-]*\s*\w*\d[\w/-]*")
_SMALL_WORDS = frozenset(
    "a au aux d de des du en et l la le les of the and for pour un une cdi".split()
)
_FEMININE = (("euse", "eur"), ("trice", "teur"), ("ere", "er"), ("enne", "en"), ("e", ""))
_COMPANY_WORDS = frozenset(
    "ag bv co company corp corporation eurl france gmbh group groupe holding inc kg limited llc ltd nv plc"
    " sa sarl sas sasu scop se snc spa srl".split()
)
_NO_COMPANY = frozenset({"", "n a", "na", "confidentiel", "entreprise confidentielle", "anonyme"})
_ARRONDISSEMENT = re.compile(r"\b(?:\d+(?:er|e|eme|nd|nde)?|arrondissement|arr)\b")
# Shorter texts say too little to be compared.
_TEXT_TO_COMPARE = 300
# Part of the words of the shorter text also in the other one.
_SAME_TEXT = 0.7
_FILLED_FROM_COPIES = ("published_at", "contract_type", "company_url", "salary", "recruiter_email")


def _words(text: str) -> list[str]:
    """C++ and C# stay different."""
    return re.findall(r"[a-z0-9]+[+#]*", text)


@lru_cache(maxsize=8192)
def _title_key(title: str) -> str:
    text = _REFERENCE.sub(" ", _GENDER.sub(" ", normalize_text(title)))
    words = {word for word in _words(text) if word not in _SMALL_WORDS}
    for word in sorted(words):  # « Vendeur / Vendeuse »
        for feminine, masculine in _FEMININE:
            if word.endswith(feminine) and word[: -len(feminine)] + masculine in words - {word}:
                words.discard(word)
                break
    return " ".join(sorted(words))


@lru_cache(maxsize=4096)
def _company_key(company: str) -> str:
    words = _words(normalize_text(company))
    name = " ".join(words)
    if name in _NO_COMPANY:
        return ""
    return " ".join(word for word in words if word not in _COMPANY_WORDS) or name


@lru_cache(maxsize=8192)
def _cities(location: str) -> frozenset[str]:
    """City of each place, or the whole text when it names none."""
    from offer_places import _SAME_CITY, _french_departments, _french_regions, plain_place, split_places
    from job_providers import _country_codes_by_name

    wider = (_french_regions(), _country_codes_by_name())
    found = set()
    for place in split_places(location):
        parts = [" ".join(_ARRONDISSEMENT.sub(" ", plain_place(part)).split()) for part in place]
        parts = [part for part in parts if part and not any(part in names for names in wider)]
        # A department may have the name of its city: Paris.
        cities = [part for part in parts if part == "paris" or part not in _french_departments()]
        if cities:
            # « California - Los Angeles »: the state alone would join two cities.
            found.add(" ".join(min(_SAME_CITY.get(city, {city})) for city in dict.fromkeys(cities)))
    return frozenset(found) or frozenset({f"={plain_place(location)}"})


def offer_identities(job: dict[str, Any]) -> frozenset[str]:
    """One name per city: two offers that share one are the same, whatever their site."""
    title = _title_key(str(job.get("title") or ""))
    company = _company_key(str(job.get("company") or ""))
    return frozenset(f"{title}|{company}|{city}" for city in _cities(str(job.get("location") or "")))


def offer_links(job: dict[str, Any]) -> set[str]:
    """Every address where this offer was found."""
    links = [job.get("url"), *(copy.get("url") for copy in job.get("other_sources") or [])]
    return {str(link).strip() for link in links if link}


def _text(job: dict[str, Any]) -> str:
    return normalize_text(str(job.get("description") or ""))


def _likeness(first: str, second: str) -> float | None:
    """0 to 1, or None when a text is too short to tell."""
    if min(len(first), len(second)) < _TEXT_TO_COMPARE:
        return None
    a, b = ({word for word in _words(text) if len(word) > 4} for text in (first, second))
    return len(a & b) / max(1, min(len(a), len(b)))


class _Group:
    def __init__(self, job: dict[str, Any], identities: frozenset[str]) -> None:
        self.jobs = [job]
        self.identities = identities

    def likeness(self, job: dict[str, Any]) -> float | None:
        """How sure it is that ``job`` is this offer, or None when it is another one."""
        source = job.get("source") or ""
        contract = infer_job_contract(job)
        text = _text(job)
        best = 0.0
        for known in self.jobs:
            other = infer_job_contract(known)
            if contract and other and contract != other:
                return None
            if (known.get("source") or "") == source:
                if len(text) < _TEXT_TO_COMPARE or text != _text(known):
                    return None
                best = 1.0
                continue
            alike = _likeness(text, _text(known))
            if alike is not None and alike < _SAME_TEXT:
                return None
            best = max(best, alike or 0.0)
        return best

    def add(self, job: dict[str, Any], identities: frozenset[str]) -> None:
        self.jobs.append(job)
        self.identities |= identities

    def shown(self) -> dict[str, Any]:
        if len(self.jobs) == 1:
            return self.jobs[0]
        kept, *copies = sorted(self.jobs, key=_rank)
        merged = dict(kept)
        for name in _FILLED_FROM_COPIES:
            merged[name] = next((job[name] for job in (kept, *copies) if job.get(name)), merged.get(name, ""))
        if len(_text(kept)) < _TEXT_TO_COMPARE:
            merged["description"] = max((str(job.get("description") or "") for job in self.jobs), key=len)
        others = {}
        for job in (kept, *copies):
            for copy in (job, *(job.get("other_sources") or [])):
                source, url = str(copy.get("source") or ""), str(copy.get("url") or "")
                if source and source != kept.get("source") and url:
                    others.setdefault(source, {"source": source, "url": url})
        merged["other_sources"] = list(others.values())
        return merged


def _rank(job: dict[str, Any]) -> int:
    """The site of the employer first, then the public employment service."""
    source = str(job.get("source") or "")
    return 0 if source == CAREER_SITE_SOURCE_LABEL else 1 if source == "France Travail" else 2


def group_same_offers(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each offer once, in the same order, with the other sites in ``other_sources``."""
    groups: list[_Group] = []
    by_identity: dict[str, list[_Group]] = {}
    for job in jobs:
        identities = offer_identities(job)
        found = None
        if _title_key(str(job.get("title") or "")) and _company_key(str(job.get("company") or "")):
            near = {id(group): group for name in identities for group in by_identity.get(name, [])}
            alike = [(score, group) for group in near.values() if (score := group.likeness(job)) is not None]
            found = max(alike, key=lambda item: item[0])[1] if alike else None
        if found is None:
            found = _Group(job, identities)
            groups.append(found)
        else:
            found.add(job, identities)
        for name in identities:
            known = by_identity.setdefault(name, [])
            if found not in known:
                known.append(found)
    return [group.shown() for group in groups]
