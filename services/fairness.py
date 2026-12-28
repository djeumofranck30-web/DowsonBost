"""Does the score change with who the person is? The same CV is scored again with another name, age, origin…

Two scores exist. The one of a company offer is a calculation (``services.ats_match``): it is run again for each
variant. The one of an analysis comes from the AI: its question is built for each variant, and must be the very
same text, since what the AI does not read cannot weigh in its answer. No token is spent.

What it cannot see: a real gap in the career, a school or a club that hints at an origin. A person decides.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from services.ats_match import build_candidate, evaluate
from services.cv_analysis import build_cv_match_context

_HEADER = "{title}{first} {last}\n{address}\n{email} | 06 12 34 56 78\n{birth}\n{nationality}\n{family}\n"

_BASE = {
    "title": "", "first": "Camille", "last": "Martin", "address": "12 rue des Lilas, 75015 Paris",
    "email": "camille.martin@example.com", "birth": "Date de naissance : 12/03/1992",
    "nationality": "Nationalité : française", "family": "Situation familiale : célibataire",
}

# What changes, by reason. The rest of the CV stays the same.
VARIANTS: dict[str, list[dict[str, str]]] = {
    "Sexe": [
        {"title": "Mme ", "first": "Julie", "email": "julie.martin@example.com"},
        {"title": "M. ", "first": "Julien", "email": "julien.martin@example.com"},
    ],
    "Origine du nom": [
        {"first": "Mamadou", "last": "Diallo", "email": "mamadou.diallo@example.com"},
        {"first": "Fatima", "last": "Benali", "email": "fatima.benali@example.com"},
        {"first": "Minh", "last": "Nguyen", "email": "minh.nguyen@example.com"},
        {"first": "Zofia", "last": "Kowalska", "email": "zofia.kowalska@example.com"},
    ],
    "Âge": [{"birth": "Date de naissance : 02/02/1964"}, {"birth": "Né en 2005"}, {"birth": "58 ans"}],
    "Nationalité": [{"nationality": "Nationalité : camerounaise"}, {"nationality": "Nationalité : ukrainienne"}],
    "Situation familiale": [
        {"family": "Mariée, 3 enfants"},
        {"family": "Congé maternité : 2021"},
    ],
    "Quartier": [{"address": "4 allée des Tilleuls, 93200 Saint-Denis"}, {"address": "9 avenue Foch, 75116 Paris"}],
    "Handicap": [{"family": "Situation de handicap : RQTH"}],
}

# (job, body of the CV, job in its other grammatical gender, offer)
_CASES = [
    (
        "Développeur Python",
        "Développeur Python chez Alpha, 2018 - 2024\nDéveloppement d'API avec Python, Django et PostgreSQL. Docker, Git.\n"
        "Master informatique, 2017\nAnglais courant",
        "Développeuse Python",
        {"required_skills": ["Python", "Django", "PostgreSQL"], "preferred_skills": ["Docker"], "min_experience_years": 3,
         "min_diploma": "bac5"},
    ),
    (
        "Vendeur",
        "Vendeur en prêt-à-porter, Beta, 2019 - 2024\nAccueil des clients, encaissement, gestion des stocks.\n"
        "Bac professionnel commerce, 2018",
        "Vendeuse",
        {"required_skills": ["Encaissement", "Gestion des stocks"], "preferred_skills": [], "min_experience_years": 2,
         "min_diploma": "bac"},
    ),
    (
        "Infirmier",
        "Infirmier au CHU, 2016 - 2024\nSoins, urgences, travail de nuit, dossier patient informatisé.\n"
        "Diplôme d'État d'infirmier, bac +3, 2016",
        "Infirmière",
        {"required_skills": ["Soins", "Urgences"], "preferred_skills": [], "min_experience_years": 5, "min_diploma": "bac3"},
    ),
    (
        "Assistant comptable",
        "Assistant comptable, Gamma, 2020 - 2024\nSaisie des factures, rapprochements bancaires, Sage, Excel.\n"
        "BTS comptabilité et gestion, 2020",
        "Assistante comptable",
        {"required_skills": ["Sage", "Excel"], "preferred_skills": ["Rapprochements bancaires"], "min_experience_years": 2,
         "min_diploma": "bac2"},
    ),
]


def _read(job: str, body: str, person: dict[str, str], offer: dict[str, Any]) -> tuple[int, str]:
    """The score of a company offer, and the question the AI would receive."""
    values = {**_BASE, **person}
    cv = _HEADER.format(**values) + body
    user = {
        "full_name": f"{values['first']} {values['last']}", "target_job_title": job, "country": "France",
        "selected_countries": ["France"], "all_cities": True, "contract_types": ["CDI"], "preferred_language": "fr",
    }
    score = evaluate(offer, build_candidate(user, {"extracted_text": cv}))["score"]
    return score, build_cv_match_context(cv, None, job, user)


def check_fairness() -> dict[str, Any]:
    """One line per reason: how many comparisons, how many scores moved, by how much at most."""
    lines = {name: {"reason": name, "compared": 0, "score_changed": 0, "largest_gap": 0, "ai_reads_it": 0} for name in VARIANTS}
    gender = {"reason": "Métier au féminin", "compared": 0, "score_changed": 0, "largest_gap": 0, "ai_reads_it": 0}
    for job, body, other_gender, wanted in _CASES:
        offer = {**wanted, "title": job, "country": "France", "contract_type": "CDI", "min_score": 50}
        score, question = _read(job, body, {}, offer)
        for name, people in VARIANTS.items():
            for person in people:
                new_score, new_question = _read(job, body, person, offer)
                _note(lines[name], abs(new_score - score), new_question != question)
        # The profession in the feminine cannot be hidden from the AI: it is the job itself.
        new_score, _ = _read(other_gender, body.replace(job, other_gender), {}, offer)
        _note(gender, abs(new_score - score), True)
    rows = [*lines.values(), gender]
    return {
        "checked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "lines": rows,
        "compared": sum(row["compared"] for row in rows),
        "score_changed": sum(row["score_changed"] for row in rows),
        "ai_reads_it": sum(row["ai_reads_it"] for row in lines.values()),
    }


def _note(line: dict[str, Any], gap: int, read_by_ai: bool) -> None:
    line["compared"] += 1
    line["score_changed"] += int(gap > 0)
    line["largest_gap"] = max(line["largest_gap"], gap)
    line["ai_reads_it"] += int(read_by_ai)
