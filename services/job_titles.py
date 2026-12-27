"""Names of the same job, from the ROME, the official French list of jobs.

``data/rome_jobs.csv`` holds one ``code|name`` per line (France Travail, Licence Ouverte):
"Vendeur en magasin" and "Conseiller de vente" are found under the same job, while
"Serveur de restaurant" and "Développeur serveur" are not.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from job_filters import normalize_text

ROME_PATH = Path(__file__).resolve().parents[1] / "data" / "rome_jobs.csv"

# The ROME is in French and writes acronyms in full.
_FRENCH = {
    "accountant": "comptable", "administrator": "administrateur", "analyst": "analyste",
    "baker": "boulanger", "buyer": "acheteur", "cashier": "caissier", "cleaner": "agent entretien",
    "cook": "cuisinier", "developer": "developpeur", "dev": "developpeur", "driver": "conducteur",
    "chauffeur": "conducteur", "electrician": "electricien", "engineer": "ingenieur",
    "nurse": "infirmier", "plumber": "plombier", "receptionist": "receptionniste",
    "recruiter": "charge recrutement", "salesperson": "vendeur", "seller": "vendeur",
    "secretary": "secretaire", "software": "logiciel", "teacher": "enseignant", "waiter": "serveur",
    "waitress": "serveur", "warehouse": "entrepot", "rh": "ressources humaines",
    "hr": "ressources humaines",
}
# Common names missing from the ROME.
_EXTRA_NAMES = (
    ("D1106", "Conseiller de vente"),
    ("D1211", "Conseiller de vente"),
    ("D1212", "Conseiller de vente"),
    ("D1213", "Conseiller de vente"),
    ("D1214", "Conseiller de vente"),
    ("D1106", "Employé de magasin"),
    ("D1507", "Employé de magasin"),
    ("D1505", "Hôtesse de caisse"),
    ("D1505", "Employé de caisse"),
    ("K1304", "Femme de ménage"),
    ("K2204", "Femme de ménage"),
    ("K2204", "Agent d'entretien"),
    ("K2204", "Agent de nettoyage"),
    ("M1502", "Recruteur"),
    ("M1503", "DRH"),
    ("M1805", "Développeur logiciel"),
    ("M1805", "Ingénieur logiciel"),
    ("M1805", "Développeur full stack"),
    ("M1805", "Développeur back end"),
    ("M1805", "Développeur serveur"),
    ("N4101", "Chauffeur"),
    ("N4102", "Chauffeur"),
    ("N4105", "Chauffeur"),
    ("F1606", "Peintre"),
)
_NOISE = frozenset(
    "h f hf fh m w x d l de du des et en la le les a au aux un une pour avec sur the of and for in ou or"
    " junior senior confirme debutant experimente stagiaire alternant apprenti".split()
)
_FEMININE = (("euse", "eur"), ("trice", "teur"), ("iere", "ier"), ("ienne", "ien"), ("ive", "if"), ("elle", "el"))

_FIELDS_OF_ONE_JOB = 3

# Language of most offers in the European Union, where it is not French.
_OFFER_LANGUAGES = {
    "AT": "allemand", "BE": "néerlandais", "BG": "bulgare", "CY": "grec", "CZ": "tchèque",
    "DE": "allemand", "DK": "danois", "EE": "estonien", "ES": "espagnol", "FI": "finnois",
    "GR": "grec", "HR": "croate", "HU": "hongrois", "IE": "anglais", "IT": "italien",
    "LT": "lituanien", "LV": "letton", "MT": "anglais", "NL": "néerlandais", "PL": "polonais",
    "PT": "portugais", "RO": "roumain", "SE": "suédois", "SI": "slovène", "SK": "slovaque",
}


def offer_languages(countries: Iterable[str]) -> tuple[tuple[str, str], ...]:
    """(country, language of its offers): « Comptable » finds nothing in Sweden."""
    from world_geo import COUNTRY_NAME_TO_CODE

    codes = ((country, COUNTRY_NAME_TO_CODE.get(country, "")) for country in countries)
    return tuple((country, _OFFER_LANGUAGES[code]) for country, code in codes if code in _OFFER_LANGUAGES)


def _stem(word: str) -> str:
    """One form for masculine, feminine and plural."""
    if len(word) > 4:
        word = word.rstrip("sx")
        for feminine, masculine in _FEMININE:
            if word.endswith(feminine):
                return word[: -len(feminine)] + masculine
        return word.removesuffix("e")
    return word


def _words(title: str) -> list[str]:
    found = []
    for word in re.findall(r"[a-z0-9+#]+", normalize_text(title)):
        found += [_stem(part) for part in _FRENCH.get(word, word).split() if part not in _NOISE]
    return list(dict.fromkeys(found))


@lru_cache(maxsize=1)
def _index() -> tuple[dict[str, dict[frozenset[str], set[str]]], frozenset[str]]:
    """First word -> {words of the name: codes}, and every word used."""
    names: dict[str, dict[frozenset[str], set[str]]] = defaultdict(lambda: defaultdict(set))
    known: set[str] = set()
    rows = [line.split("|", 1) for line in ROME_PATH.read_text(encoding="utf-8").splitlines()]
    for code, name in [*rows, *_EXTRA_NAMES]:
        words = _words(re.sub(r"\s-[^-]+-\s*$", "", name))  # "... d'État -IADE-"
        if words:
            names[words[0]][frozenset(words)].add(code)
            known.update(words)
    return names, frozenset(known)


@lru_cache(maxsize=4096)
def job_of(title: str) -> tuple[str, frozenset[str]]:
    """Main word of a job title and its ROME codes; empty when unknown."""
    names, known = _index()
    words = [word for word in _words(title) if word in known]
    head = next((word for word in words if word in names), "")
    if not head:
        return "", frozenset()
    wanted = frozenset(words)
    scores = {name: len(name & wanted) / len(name | wanted) for name in names[head]}
    best = max(scores.values())
    if best < 0.5:
        return head, frozenset()
    codes = frozenset().union(*(names[head][name] for name, score in scores.items() if score == best))
    # « Assistante » or « Technicien » alone is the start of jobs of every field: it names none of them.
    if len({code[0] for code in codes}) > _FIELDS_OF_ONE_JOB:
        return "", frozenset()
    return head, codes


def compare_jobs(left: str, right: str) -> str:
    """"same" job, "close" (same field), "different", or "unknown"."""
    left_head, left_codes = job_of(left)
    right_head, right_codes = job_of(right)
    if left_codes & right_codes:
        return "same"
    if not left_head or not right_head or left_head == right_head:
        return "unknown"
    if {code[:3] for code in left_codes} & {code[:3] for code in right_codes}:
        return "close"
    return "different"
