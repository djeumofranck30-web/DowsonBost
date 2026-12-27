"""Generate cover letters and adapted CV content via LLM."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Sequence

from i18n import normalize_locale, t
from services.candidate_profile import certification_lines, clean_background, language_lines, project_lines
from cv_layout import (
    build_cv_system_addon,
    cover_letter_blocks,
    cv_text_for_candidate,
    detect_job_family,
    is_french_letter,
    is_translation,
    labeled_cv_text,
    normalize_cover_letter,
    parse_adapted_cv,
    restore_experience_dates_locations,
    serialize_locked_experiences,
)

MAX_ALIGNMENT_REWRITES = 2

_STOPWORDS = {
    "alors",
    "avec",
    "dans",
    "dont",
    "etre",
    "fait",
    "leur",
    "leurs",
    "mais",
    "pour",
    "plus",
    "sans",
    "sous",
    "tout",
    "tous",
    "toutes",
    "une",
    "des",
    "les",
    "sur",
    "par",
    "pas",
    "que",
    "qui",
    "aux",
    "du",
    "de",
    "la",
    "le",
    "un",
    "et",
    "ou",
    "en",
    "au",
    "ce",
    "cet",
    "cette",
    "ces",
    "il",
    "the",
    "and",
    "for",
    "with",
    "from",
    "this",
    "that",
    "your",
    "you",
    "ajouter",
    "mettre",
    "integrer",
    "reformuler",
    "indiquer",
    "mentionner",
    "utiliser",
    "appliquer",
    "avant",
    "apres",
    "aussi",
    "comme",
    "entre",
    "notre",
    "votre",
    "faire",
    "avoir",
    "tres",
    "bien",
    "moins",
    "chaque",
    "lors",
    "afin",
    "section",
    "competences",
    "competence",
    "experience",
    "experiences",
    "profil",
    "titre",
    "mot",
    "mots",
    "cle",
    "cles",
    "ats",
    "cv",
    "offre",
    "poste",
}

COVER_LETTER_SYSTEM_PROMPT = """
Tu es un expert RH francophone. Avant d'écrire, mets-toi dans la peau du recruteur
ou de la RH qui ouvrira ce PDF en 8 secondes : le titre, les compétences et la
première phrase doivent prouver que cette lettre est FAITE pour CETTE offre.

Rédige une lettre de motivation MODERNE, sur UNE page A4, ALIGNÉE À 100 % SUR L'OFFRE,
en français.

INTERDIT : un seul paragraphe / un seul bloc. Si tu colles tout ensemble, la lettre est refusée.

STRUCTURE OBLIGATOIRE — une ligne blanche réelle entre CHAQUE bloc :

1) Objet : Candidature au poste de [intitulé EXACT de l'offre] — [entreprise]
   (« d' » devant une voyelle : « au poste d'Assistante »)
2) Madame, Monsieur,
3) INTRODUCTION (1 paragraphe, 4 à 6 lignes) :
   accroche claire — pourquoi CE poste, CETTE entreprise, CE type de contrat ;
   relie le titre CV recommandé à l'intitulé de l'offre.
4) CORPS 1 — compétences (1 paragraphe, 6 à 8 lignes) :
   cite nommément les compétences présentes et partielles de l'analyse ATS
   et les mots-clés de l'offre que le candidat possède déjà. Jamais une compétence
   ou une techno absente du CV, de ses informations et de ses compétences confirmées.
5) CORPS 2 — expériences (1 paragraphe, 6 à 8 lignes) :
   reformule les missions du CV ANALYSÉ avec le vocabulaire de l'annonce.
   N'oublie aucune mission importante et n'en ajoute aucune.
   Recopie EXACTEMENT les titres de poste, les dates et le lieu du CV original.
6) CONCLUSION (1 paragraphe, 3 à 5 lignes) :
   disponibilité, demande d'entretien, remerciement — appel à l'action concret.
7) Cordialement,
8) Prénom Nom du candidat

Règles de forme :
- 280 à 380 mots au total. Une page, pas plus.
- Ton professionnel, vivant, concret : faits du CV, pas de phrases vides.
- Pas de puces, pas de markdown, pas de titres « Introduction » / « Corps » visibles.
- Pas de « Je me permets de » en boucle. Varie les ouvertures de paragraphe.

Règles de fond :
- Applique l'intention de CHAQUE « Modification ATS » (mots-clés, angle, priorités).
- Reformule les missions du CV d'origine ; ne les néglige pas.
- N'invente pas de diplômes, employeurs, dates ou certifications.
- Ne change JAMAIS les dates ni le lieu d'une expérience (ville, période).
- Si un mot-clé de l'offre correspond à une mission déjà décrite, utilise le mot-clé de l'offre.
- Retourne UNIQUEMENT le texte de la lettre (pas de JSON, pas de markdown).
"""

ADAPTED_CV_SYSTEM_PROMPT = """
Tu es un expert ATS et rédacteur de CV francophone.
Avant d'écrire, mets-toi dans la peau du recruteur / de la RH qui scanne le CV
en 8 secondes : le TITRE, la première ligne de PROFIL et les compétences doivent
coller à l'intitulé EXACT de l'offre. Sinon le CV est jeté.

Ta mission : produire un NOUVEAU CV complet, réécrit de zéro, qui correspond à 100 %
à l'offre ciblée, SANS RIEN INVENTER : un ATS et un humain doivent y retrouver le titre
de l'offre, les compétences de l'annonce que le candidat possède, et l'effet de CHAQUE
modification ATS listée.

Règles strictes :
1. Chaque modification ATS listée doit être visible dans le CV final (reformulation, section, mot-clé, ordre).
2. Le champ TITRE doit être EXACTEMENT l'intitulé de l'offre (ou le « Titre CV recommandé » s'il est plus précis).
3. Réécris ENTIÈREMENT la section ## COMPETENCES : en tête, les compétences et technos
   de l'offre que le candidat POSSÈDE (CV original, informations ajoutées, compétences
   confirmées), avec les LIBELLÉS EXACTS de l'annonce, séparées par « | ». Ensuite, les
   autres compétences réelles du CV original. N'ajoute JAMAIS une compétence de l'offre
   que le candidat n'a pas, dans aucune section.
4. Intègre les synonymes de l'offre pour ce que le candidat possède (JS → JavaScript).
5. Missions du CV analysé — adapte-les pour captiver le recruteur de CETTE offre :
   - Reformule TOUTES les missions d'origine avec le vocabulaire EXACT de l'annonce
     (outils, normes, livrables, verbes de l'offre). Ne les supprime pas.
   - UNE seule puce par mission : ne recopie pas l'originale à côté de la version reformulée.
   - N'ajoute AUCUNE mission qui n'est pas dans le CV original.
   - Tu NE DOIS PAS modifier POSTE (titre), PERIODE (dates), LIEU, ni l'entreprise :
     recopie-les tels quels.
6. Ne invente JAMAIS de diplôme, entreprise, date, lieu ou certification.
7. Réécriture complète (nouvelle structure, nouvelles formulations), pas un copier-coller.
8. Document FINAL prêt à envoyer (norme France 2026 : UNE page A4, une colonne, titres ATS classiques).
   Profil court (3-4 lignes) qui paraphrase l'offre, sans recopie de la liste COMPETENCES.
   Missions : 3 à 5 puces max par poste, une idée par puce, phrase complète, sans doublon.
   N'ajoute JAMAIS de section « Modifications appliquées », « Modifications à apporter au CV »,
   « MODIFICATIONS APPLIQUÉES » ni aucun journal de changements.

Retourne UNIQUEMENT le CV (champs NOM/TITRE/EMAIL puis sections ## du template métier).
"""


_SKILL_ALIASES = {
    "javascript": ("js", "nodejs", "node.js", "node"),
    "typescript": ("ts",),
    "postgresql": ("postgres", "psql", "postgre"),
    "kubernetes": ("k8s", "kube"),
    "continuous integration": ("ci/cd", "cicd"),
    "ci/cd": ("cicd", "continuous integration"),
    "rest": ("api rest", "apis rest", "restful"),
    "react": ("reactjs", "react.js"),
    "vue": ("vuejs", "vue.js"),
    "power bi": ("powerbi",),
    "excel": ("microsoft excel",),
}


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in normalized if not unicodedata.combining(char)).lower()


def _distinctive_tokens(text: str, *, min_len: int = 4) -> list[str]:
    folded = _fold(text)
    tokens = re.findall(r"[a-z0-9][a-z0-9+.#/-]{1,}", folded)
    out: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        cleaned = token.strip(".-/")
        if len(cleaned) < min_len or cleaned in _STOPWORDS or cleaned in seen:
            continue
        seen.add(cleaned)
        out.append(cleaned)
    return out


def _as_terms(items: Any) -> list[str]:
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, list):
        return []
    terms: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item or "").strip()
        if not text:
            continue
        key = _fold(text)
        if key in seen:
            continue
        seen.add(key)
        terms.append(text)
    return terms


def _token_in_document(token: str, folded_document: str) -> bool:
    if token in folded_document:
        return True
    if len(token) >= 6:
        return token[:6] in folded_document
    return False


def _term_present(term: str, folded_document: str) -> bool:
    tokens = _distinctive_tokens(term, min_len=3)
    if not tokens:
        folded = _fold(term).strip()
        return bool(folded) and folded in folded_document
    if len(tokens) == 1 and len(tokens[0]) <= 3:
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(tokens[0])}(?![a-z0-9])", folded_document))
    return all(_token_in_document(token, folded_document) for token in tokens)


def _candidate_has_term(term: str, original_fold: str) -> bool:
    """True if the original CV already contains this skill or a known alias."""
    if _term_present(term, original_fold):
        return True
    folded = _fold(term).strip()
    aliases = _SKILL_ALIASES.get(folded, ())
    if any(alias in original_fold for alias in aliases):
        return True
    for canonical, alias_list in _SKILL_ALIASES.items():
        if folded == canonical or folded in alias_list:
            if canonical in original_fold or any(alias in original_fold for alias in alias_list):
                return True
    return False


# Same skill under two names. Unlike ``_SKILL_ALIASES``, knowing one proves the other.
_SAME_SKILL = (
    ("javascript", "js"),
    ("nodejs", "node.js", "node"),
    ("typescript", "ts"),
    ("postgresql", "postgres", "psql", "postgre"),
    ("kubernetes", "k8s"),
    ("ci/cd", "cicd", "continuous integration", "integration continue"),
    ("rest", "restful"),
    ("react", "reactjs", "react.js"),
    ("vue", "vuejs", "vue.js"),
    ("power bi", "powerbi"),
    ("excel", "microsoft excel"),
)
_LINK_WORDS = {"de", "du", "des", "d", "l", "la", "le", "les", "et", "en", "un", "une", "a", "of", "the", "and"}


def _skill_words(text: str) -> list[str]:
    """Words of a text, without link words nor plural: "les APIs REST" gives api, rest.

    The end of a sentence counts as two words, so that a skill is never read across it.
    """
    text = re.sub(r"[.;!?](?=\s|$)|\n", " | | ", _fold(text).strip(" .;!?\n"))
    words = re.findall(r"\||(?:(?<![a-z0-9])\.)?[a-z0-9][a-z0-9+#.]*", text)
    words = [word.rstrip(".") for word in words]
    return [word.rstrip("sx") if len(word) > 3 else word for word in words if word not in _LINK_WORDS]


def _mentions_skill(term: str, words: list[str]) -> bool:
    """Whole words side by side: "Java" is not in "JavaScript", nor "gestion de projet" in two sentences."""
    names = {_fold(term).strip()}
    for group in _SAME_SKILL:
        if names & set(group):
            names.update(group)
    for name in names:
        wanted = set(_skill_words(name))
        if wanted and any(
            word in wanted and wanted <= set(words[index : index + len(wanted) + 1])
            for index, word in enumerate(words)
        ):
            return True
    return False


def skills_to_confirm(
    cv_text: str,
    match: dict[str, Any],
    user_profile: dict[str, Any] | None = None,
) -> list[str]:
    """Skills the offer asks for that neither the CV nor the profile shows.

    Only the candidate can say which ones are real: the others never go into a document.
    """
    skills = match.get("analyse_competences") or {}
    if not isinstance(skills, dict):
        skills = {}
    known = _skill_words(
        "\n".join(
            [
                cv_text or "",
                *(
                    str((user_profile or {}).get(field) or "")
                    for field in ("skills_text", "diplomas_text", "experiences_text")
                ),
                *certification_lines((user_profile or {}).get("background") or clean_background({})),
                *_as_terms(skills.get("presentes")),
            ]
        )
    )
    return [
        term
        for term in _as_terms(
            _as_terms(skills.get("offre_obligatoires"))
            + _as_terms(skills.get("offre_technos"))
            + _as_terms(skills.get("manquantes"))
            + _as_terms(match.get("mots_cles_manquants"))
            + _as_terms(skills.get("partielles"))
        )
        if _is_skill_label(term) and not _mentions_skill(term, known)
    ]


def honest_match(
    cv_text: str,
    job: dict[str, Any],
    match: dict[str, Any],
    user_profile: dict[str, Any],
    confirmed_skills: Sequence[str],
) -> dict[str, Any]:
    """The ATS report without the skills the candidate did not confirm.

    Everything written afterwards (prompt, checklist, fallback) starts from this report,
    so a skill removed here cannot be asked for further on.
    """
    unknown = skills_to_confirm(cv_text, match, user_profile)
    accepted = {_fold(skill) for skill in confirmed_skills}
    confirmed = [skill for skill in unknown if _fold(skill) in accepted]
    known = _skill_words("\n".join(confirmed))
    refused = [skill for skill in unknown if not _mentions_skill(skill, known)]

    def _allowed(items: Any) -> list[str]:
        return [
            item for item in _as_terms(items)
            if not any(_mentions_skill(skill, _skill_words(item)) for skill in refused)
        ]

    skills = match.get("analyse_competences")
    skills = dict(skills) if isinstance(skills, dict) else {}
    for key in ("presentes", "partielles", "manquantes", "offre_obligatoires", "offre_technos"):
        if key in skills:
            skills[key] = _allowed(skills[key])
    honest = {
        **match,
        "analyse_competences": skills,
        "competences_confirmees": confirmed,
        "competences_interdites": refused,
    }
    for key in ("mots_cles_manquants", "modifications_cv", "conseils"):
        if key in match:
            honest[key] = _allowed(match[key])
    if not _allowed(match.get("titre_cv_recommande")):
        honest["titre_cv_recommande"] = str(job.get("title") or "")
    return honest


def _claimed_words(document: str, job: dict[str, Any], match: dict[str, Any]) -> list[str]:
    """Words of a document, for ``_mentions_skill``.

    The title of the job and the name of the company may contain a skill: naming them claims nothing.
    """
    text = _fold(document)
    for label in (job.get("title"), match.get("titre_cv_recommande"), job.get("company")):
        if folded := _fold(str(label or "")).strip():
            text = re.sub(rf"(?<![a-z0-9]){re.escape(folded)}(?![a-z0-9])", " | ", text)
    return _skill_words(text)


def _refused_mentions(document: str, job: dict[str, Any], match: dict[str, Any]) -> list[str]:
    """Skills the candidate did not confirm that are still in the text."""
    words = _claimed_words(document, job, match)
    return [skill for skill in match.get("competences_interdites") or [] if _mentions_skill(skill, words)]


def _cv_with_confirmed_skills(document: str, match: dict[str, Any]) -> str:
    """Every skill the candidate ticked opens the skills list, whatever the AI wrote."""
    confirmed = match.get("competences_confirmees") or []
    if not confirmed:
        return document
    cv = parse_adapted_cv(document)
    ticked = {_fold(skill) for skill in confirmed}
    cv.skills = [*confirmed, *(skill for skill in cv.skills if _fold(skill) not in ticked)]
    return labeled_cv_text(cv, fallback=document)


def _letter_with_confirmed_skills(
    letter: str, job: dict[str, Any], match: dict[str, Any], user_profile: dict[str, Any]
) -> str:
    """Add a sentence with the skills the candidate ticked and the letter does not name."""
    words = _claimed_words(letter, job, match)
    missing = [
        skill for skill in match.get("competences_confirmees") or [] if not _mentions_skill(skill, words)
    ]
    if not missing:
        return letter
    sentence = t(
        "letter.confirmed_skills",
        # The AI may have answered in French to someone who writes in another language.
        locale="fr" if is_french_letter(letter) else letter_language(user_profile),
        skills=", ".join(missing),
    )
    blocks = cover_letter_blocks(letter)
    # The paragraphs are the long blocks; the second one is about the skills.
    paragraphs = [index for index, block in enumerate(blocks) if index and len(block) > 60]
    if not paragraphs:
        return f"{letter.rstrip()}\n\n{sentence}"
    target = paragraphs[1] if len(paragraphs) > 2 else paragraphs[0]
    blocks[target] = f"{blocks[target]} {sentence}"
    return "\n\n".join(blocks)


def _without_refused_skills(document: str, match: dict[str, Any]) -> str:
    """Take the refused skills out of the skills list of a CV."""
    refused = match.get("competences_interdites") or []
    section = _competences_section(document)
    if not refused or not section.strip():
        return document
    lines = []
    for line in section.split("\n"):
        parts = re.split(r"(\s*[|,;]\s*)", line)
        kept = [
            part for part in parts[::2]
            if not any(_mentions_skill(skill, _skill_words(part)) for skill in refused)
        ]
        if len(kept) == len(parts[::2]):
            lines.append(line)
        elif any(part.strip() for part in kept):
            lines.append((parts[1] if len(parts) > 1 else "").join(kept))
    return document.replace(section, "\n".join(lines).rstrip("\n") + "\n\n", 1)


def _is_skill_label(term: str) -> bool:
    text = str(term or "").strip()
    if len(text) < 2 or len(text) > 48:
        return False
    if text.count(" ") > 5:
        return False
    lowered = _fold(text)
    if lowered.startswith(("ajouter ", "mettre ", "reformuler ", "indiquer ")):
        return False
    return True


def adapted_competences(
    cv_text: str,
    match: dict[str, Any],
) -> list[str]:
    """Offer-worded skills, including offer technologies missing from the original CV."""
    skills = match.get("analyse_competences") or {}
    original_fold = _fold(cv_text)
    ordered: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        text = str(term or "").strip()
        if not _is_skill_label(text):
            return
        key = _fold(text)
        if key in seen:
            return
        seen.add(key)
        ordered.append(text)

    for term in (
        _as_terms(skills.get("offre_obligatoires"))
        + _as_terms(skills.get("offre_technos"))
        + _as_terms(match.get("mots_cles_manquants"))
        + _as_terms(skills.get("manquantes"))
    ):
        _add(term)
    for term in _as_terms(skills.get("presentes")) + _as_terms(skills.get("partielles")):
        _add(term)
    for term in _as_terms(skills.get("cv_outils")) + _as_terms(skills.get("cv_techniques")):
        if _candidate_has_term(term, original_fold):
            _add(term)
    return ordered[:24]


def _competences_section(document: str) -> str:
    found = re.search(
        r"^##\s*competences?\b(.*?)(?=^##\s|\Z)",
        document or "",
        flags=re.I | re.M | re.S,
    )
    return found.group(1) if found else ""


def collect_alignment_terms(
    cv_text: str,
    job: dict[str, Any],
    match: dict[str, Any],
) -> dict[str, Any]:
    """Terms the generated CV/letter must contain to match the offer."""
    skills = match.get("analyse_competences") or {}
    adapted_skills = adapted_competences(cv_text, match)
    required: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        key = _fold(term)
        if not key or key in seen:
            return
        seen.add(key)
        required.append(term)

    for term in adapted_skills:
        _add(term)
    for term in _as_terms(skills.get("presentes")) + _as_terms(skills.get("partielles")):
        _add(term)
    for term in (
        _as_terms(skills.get("offre_technos"))
        + _as_terms(skills.get("offre_obligatoires"))
        + _as_terms(match.get("mots_cles_manquants"))
        + _as_terms(skills.get("manquantes"))
    ):
        if _is_skill_label(term):
            _add(term)

    title = str(match.get("titre_cv_recommande") or job.get("title") or "").strip()
    company = str(job.get("company") or "").strip()
    job_title = str(job.get("title") or "").strip()
    modifications = _as_terms(match.get("modifications_cv") or match.get("conseils") or [])
    return {
        "title": title,
        "company": company,
        "job_title": job_title,
        "adapted_skills": adapted_skills,
        "required_terms": required[:24],
        "modifications": modifications[:10],
    }


def missing_alignment_gaps(
    document: str,
    alignment: dict[str, Any],
    *,
    kind: str = "cv",
) -> list[str]:
    """Human-readable gaps still missing from a generated document."""
    folded = _fold(document)
    gaps: list[str] = []
    title = str(alignment.get("title") or "").strip()
    if title and not _term_present(title, folded):
        gaps.append(f"Titre recommandé absent : {title}")
    if kind == "letter":
        company = str(alignment.get("company") or "").strip()
        if company and len(company) >= 3 and not _term_present(company, folded):
            gaps.append(f"Entreprise absente : {company}")
        job_title = str(alignment.get("job_title") or "").strip()
        if job_title and job_title != title and not _term_present(job_title, folded):
            gaps.append(f"Intitulé d'offre absent : {job_title}")
    if kind == "cv":
        skill_block = _competences_section(document)
        skill_haystack = _fold(skill_block) if skill_block.strip() else folded
        adapted_skills = alignment.get("adapted_skills") or []
        if adapted_skills and not skill_block.strip():
            gaps.append(
                "Section ## COMPETENCES absente — réécris-la avec les compétences adaptées à l'offre."
            )
        for term in adapted_skills:
            if not _term_present(str(term), skill_haystack):
                gaps.append(f"Compétence absente de ## COMPETENCES (libellé offre) : {term}")
    else:
        for term in alignment.get("adapted_skills") or alignment.get("required_terms") or []:
            if not _term_present(str(term), folded):
                gaps.append(f"Compétence ATS absente de la lettre : {term}")
    for term in alignment.get("required_terms") or []:
        if kind == "cv" and term in (alignment.get("adapted_skills") or []):
            continue
        if not _term_present(str(term), folded):
            gaps.append(f"Mot-clé / compétence ATS manquant : {term}")
    for index, modification in enumerate(alignment.get("modifications") or [], start=1):
        distinctive = [token for token in _distinctive_tokens(str(modification), min_len=5)]
        if not distinctive:
            continue
        hits = sum(1 for token in distinctive if _token_in_document(token, folded))
        needed = max(1, (len(distinctive) + 1) // 2)
        if hits < needed:
            gaps.append(f"Modification ATS {index} non visible : {modification}")
    return gaps[:12]


def _job_block(job: dict[str, Any]) -> str:
    return (
        f"Titre offre : {job.get('title', '')}\n"
        f"Entreprise : {job.get('company', '')}\n"
        f"Lieu : {job.get('location', '')}\n"
        f"Contrat : {job.get('contract_type', '')}\n"
        f"Description :\n{str(job.get('description', ''))[:4500]}"
    )


def _skills_list(items: Any) -> str:
    if not isinstance(items, list):
        return "—"
    cleaned = [str(item).strip() for item in items if str(item).strip()]
    return ", ".join(cleaned) if cleaned else "—"


def _match_analysis_block(match: dict[str, Any]) -> str:
    """Format ATS analysis for adapted CV generation."""
    skills = match.get("analyse_competences") or {}
    exp = match.get("analyse_experiences") or {}
    modifications = match.get("modifications_cv") or match.get("conseils") or []

    lines = [
        f"Titre CV recommandé : {match.get('titre_cv_recommande', '—')}",
        f"Score ATS global : {match.get('score_correspondance', '—')}%",
        f"Synthèse : {match.get('synthese_ats', '—')}",
        "",
        "Compétences présentes dans le CV : " + _skills_list(skills.get("presentes")),
        "Compétences partielles : " + _skills_list(skills.get("partielles")),
        "Confirmées par le candidat (absentes du CV, mais réelles) : "
        + _skills_list(match.get("competences_confirmees")),
        "Technos / outils de l'offre que le candidat possède : " + _skills_list(skills.get("offre_technos")),
        "Mots-clés ATS à faire apparaître : " + _skills_list(match.get("mots_cles_manquants")),
        "INTERDIT — le candidat n'a PAS ces compétences, n'en cite aucune, même « en cours "
        "d'apprentissage » : " + _skills_list(match.get("competences_interdites")),
        "",
        f"Niveau offre : {exp.get('niveau_offre', '—')} · Niveau CV : {exp.get('niveau_cv', '—')} · "
        f"Alignement : {exp.get('alignement_niveau', '—')}",
    ]

    exp_lines: list[str] = []
    for item in exp.get("experiences_pertinentes") or []:
        if not isinstance(item, dict):
            continue
        header = " — ".join(
            part for part in (item.get("poste"), item.get("duree"), item.get("secteur")) if part
        )
        if header:
            exp_lines.append(f"  • {header}")
            if item.get("missions_liees"):
                exp_lines.append(f"    Missions liées : {item['missions_liees']}")
    if exp_lines:
        lines.append("")
        lines.append("Expériences pertinentes pour cette offre :")
        lines.extend(exp_lines)

    ecarts = exp.get("ecarts") or []
    if ecarts:
        lines.append("")
        lines.append("Écarts identifiés : " + "; ".join(str(e) for e in ecarts[:5]))

    lines.append("")
    lines.append("Modifications ATS à appliquer (OBLIGATOIRE — une par une, toutes visibles dans le document) :")
    for idx, mod in enumerate(modifications[:10], start=1):
        lines.append(f"  {idx}. {mod}")

    if not modifications:
        lines.append("  (Aucune liste — aligne quand même titre, profil et 100 % des mots-clés de l'offre déjà présents chez le candidat.)")

    return "\n".join(lines)


def _locked_experience_block(cv_text: str) -> str:
    source = parse_adapted_cv(cv_text)
    return serialize_locked_experiences(source.experiences)


# Languages of the letters and CVs, named as in the instructions given to the AI.
LETTER_LANGUAGES = {
    "fr": "français", "en": "anglais", "es": "espagnol", "de": "allemand", "it": "italien",
    "pt": "portugais", "nl": "néerlandais", "sv": "suédois", "da": "danois", "no": "norvégien",
    "fi": "finnois", "ca": "catalan", "id": "indonésien", "ms": "malais", "pl": "polonais",
    "cs": "tchèque", "sk": "slovaque", "sl": "slovène", "hr": "croate", "hu": "hongrois",
    "ro": "roumain", "et": "estonien", "lv": "letton", "lt": "lituanien", "tr": "turc",
    "vi": "vietnamien", "el": "grec", "ru": "russe", "uk": "ukrainien", "bg": "bulgare",
    "ar": "arabe", "fa": "persan", "ur": "ourdou", "he": "hébreu", "hi": "hindi",
    "bn": "bengali", "ta": "tamoul", "th": "thaï", "zh": "chinois simplifié", "ja": "japonais",
    "ko": "coréen",
}


def letter_language(user_profile: dict[str, Any] | None) -> str:
    """Language of the candidate's letters and adapted CVs."""
    return normalize_locale(str((user_profile or {}).get("preferred_language") or "fr"))


def _profile_facts_block(user_profile: dict[str, Any]) -> str:
    """What the candidate wrote in "Parcours" on the profile page."""
    facts = [
        f"{label} : {text[:1500]}"
        for label, field in (
            ("Compétences", "skills_text"),
            ("Diplômes", "diplomas_text"),
            ("Expériences", "experiences_text"),
            ("Portfolio / LinkedIn", "portfolio_url"),
        )
        if (text := str(user_profile.get(field) or "").strip())
    ]
    background = user_profile.get("background") or {}
    if background:
        for label, lines in (
            ("Langues", language_lines(background)),
            ("Certifications et permis", certification_lines(background)),
            ("Projets et bénévolat", project_lines(background)),
        ):
            if lines:
                facts.append(f"{label} : {' ; '.join(lines)[:1500]}")
    if not facts:
        return ""
    return (
        "=== INFORMATIONS AJOUTÉES PAR LE CANDIDAT (réelles : utilise celles qui servent "
        "l'offre, sans répéter le CV ni changer un diplôme, une date ou un lien) ===\n"
        + "\n".join(facts)
        + "\n\n"
    )


def _candidate_block(
    cv_text: str,
    match: dict[str, Any],
    user_profile: dict[str, Any],
) -> str:
    name = user_profile.get("full_name", "")
    target = user_profile.get("target_job_title", "")
    return (
        f"Nom candidat : {name}\n"
        f"Poste visé (profil) : {target}\n\n"
        f"{_locked_experience_block(cv_text)}\n\n"
        f"{_profile_facts_block(user_profile)}"
        f"=== ANALYSE ATS POUR CETTE OFFRE ===\n"
        f"{_match_analysis_block(match)}\n\n"
        f"=== CV ORIGINAL (source de vérité — ne pas inventer au-delà) ===\n"
        f"{cv_text[:12000]}"
    )


def _invoke_llm(
    llm_call: Callable[..., str],
    system_prompt: str,
    user_prompt: str,
    *,
    max_tokens: int | None = None,
) -> str:
    if max_tokens is None:
        return str(llm_call(system_prompt, user_prompt) or "").strip()
    try:
        return str(llm_call(system_prompt, user_prompt, max_tokens=max_tokens) or "").strip()
    except TypeError:
        return str(llm_call(system_prompt, user_prompt) or "").strip()


def _alignment_checklist(alignment: dict[str, Any], *, kind: str) -> str:
    lines = [
        "CHECKLIST D'ALIGNEMENT À 100 % (tout doit apparaître nommément dans le document) :",
        f"- Titre / intitulé : {alignment.get('title') or '—'}",
    ]
    if kind == "letter":
        lines.append(f"- Entreprise : {alignment.get('company') or '—'}")
        lines.append(f"- Offre : {alignment.get('job_title') or '—'}")
    adapted = alignment.get("adapted_skills") or alignment.get("required_terms") or []
    if adapted and kind == "cv":
        lines.append(
            "- Section ## COMPETENCES (libellés EXACTS de l'offre, dans cet ordre, séparés par | ) : "
            + " | ".join(adapted)
        )
    elif adapted:
        lines.append(
            "- Compétences à citer nommément (libellés de l'offre) : " + " | ".join(adapted)
        )
    else:
        lines.append(
            "- Compétences / mots-clés ATS : "
            + (", ".join(alignment.get("required_terms") or []) or "—")
        )
    modifications = alignment.get("modifications") or []
    if modifications:
        lines.append("- Modifications ATS (toutes, visibles dans le texte) :")
        for index, modification in enumerate(modifications, start=1):
            lines.append(f"  {index}. {modification}")
    return "\n".join(lines)


def _rewrite_instruction(kind: str, gaps: list[str]) -> str:
    label = "CV" if kind == "cv" else "lettre de motivation"
    gap_lines = "\n".join(f"- {gap}" for gap in gaps)
    structure = ""
    if kind == "letter":
        structure = (
            " Conserve la structure moderne : Objet, Madame, Monsieur, "
            "INTRODUCTION, CORPS compétences, CORPS expériences, CONCLUSION, "
            "Cordialement — chaque bloc séparé par une ligne vide. Jamais un seul paragraphe."
        )
    return (
        f"Le {label} précédent n'est PAS encore aligné à 100 % sur l'offre. "
        f"Éléments à corriger :\n{gap_lines}\n\n"
        f"Réécris le {label} COMPLET (pas un diff) en corrigeant TOUS ces éléments. "
        "Garde les missions du CV original (reformulées, une seule fois chacune), sans en ajouter. "
        "Ne change pas les titres de poste, les dates ni le lieu des expériences."
        f"{structure}"
    )


def _generate_aligned_document(
    *,
    kind: str,
    system_prompt: str,
    base_user_prompt: str,
    llm_call: Callable[..., str],
    alignment: dict[str, Any],
    max_tokens: int,
    postprocess: Callable[[str], str] | None = None,
    required: dict[str, Any] | None = None,
    refused: Callable[[str], list[str]] = lambda _text: [],
    honest_text: Callable[[], str],
) -> str:
    """``required``: what the text is checked against, ``alignment`` by default.

    ``refused`` lists the skills the candidate does not have found in a text. When the AI
    keeps one, ``honest_text`` (the original CV, not rewritten) replaces its answer.
    """
    from services.llm_errors import is_llm_unavailable_error

    user_prompt = f"{base_user_prompt}\n\n{_alignment_checklist(alignment, kind=kind)}"
    text = _invoke_llm(llm_call, system_prompt, user_prompt, max_tokens=max_tokens)
    if postprocess:
        text = postprocess(text)
    first_draft = text
    for _attempt in range(MAX_ALIGNMENT_REWRITES):
        gaps = [
            f"À RETIRER, le candidat n'a pas cette compétence : {skill}" for skill in refused(text)
        ] + missing_alignment_gaps(text, required or alignment, kind=kind)
        if not gaps:
            break
        rewrite_prompt = (
            f"{base_user_prompt}\n\n{_alignment_checklist(alignment, kind=kind)}\n\n"
            f"=== DOCUMENT PRÉCÉDENT (incomplet) ===\n{text[:8000]}\n\n"
            f"{_rewrite_instruction(kind, gaps)}"
        )
        try:
            text = _invoke_llm(llm_call, system_prompt, rewrite_prompt, max_tokens=max_tokens)
        except Exception as exc:  # noqa: BLE001
            if first_draft and is_llm_unavailable_error(exc):
                text = first_draft
                break
            raise
        if postprocess:
            text = postprocess(text)
    return honest_text() if refused(text) else text


def _restore_experience_anchors(generated_text: str, original_cv: str, *, language: str = "fr") -> str:
    """Force original experience dates, locations and dropped missions back onto the CV."""
    cleaned = cv_text_for_candidate(generated_text)
    generated = parse_adapted_cv(cleaned)
    original = parse_adapted_cv(original_cv)
    restored = restore_experience_dates_locations(
        generated, original, translated=language != "fr" and is_translation(generated, original)
    )
    return labeled_cv_text(restored, fallback=cleaned) or cleaned


def _force_offer_title(
    generated_text: str,
    job: dict[str, Any],
    match: dict[str, Any],
) -> str:
    """Keep the CV headline identical to the offer the recruiter posted."""
    title = str(
        (match or {}).get("titre_cv_recommande") or (job or {}).get("title") or ""
    ).strip()
    if not title:
        return generated_text
    if re.search(r"(?im)^TITRE\s*:", generated_text or ""):
        return re.sub(r"(?im)^TITRE\s*:.*$", f"TITRE: {title}", generated_text, count=1)
    return f"TITRE: {title}\n{generated_text}"


_DOCUMENT_FALLBACK_NOTICE = ""


def consume_document_fallback_notice() -> str:
    """Return and clear the last template-fallback warning, if any."""
    global _DOCUMENT_FALLBACK_NOTICE
    notice = _DOCUMENT_FALLBACK_NOTICE
    _DOCUMENT_FALLBACK_NOTICE = ""
    return notice


def _mark_document_fallback(reason: str = "") -> None:
    global _DOCUMENT_FALLBACK_NOTICE
    _DOCUMENT_FALLBACK_NOTICE = (
        "Les moteurs IA étaient saturés : documents préparés à partir du CV "
        "et de l'offre, sans inventer de missions."
    )
    try:
        from services.admin_events import record_llm_quota

        record_llm_quota(provider="document", reason=(reason or "fallback")[:160])
    except Exception:  # noqa: BLE001
        pass


def _original_mission_lines(cv_text: str, *, limit: int = 4) -> list[str]:
    """Missions already written on the CV — never invent new ones."""
    parsed = parse_adapted_cv(cv_text)
    lines: list[str] = []
    for experience in parsed.experiences:
        for bullet in experience.bullets:
            cleaned = str(bullet).strip(" -•\t")
            if len(cleaned) < 8 or cleaned in lines:
                continue
            lines.append(cleaned[:180])
            if len(lines) >= limit:
                return lines
    return lines[:limit]


def fallback_cover_letter(
    cv_text: str,
    job: dict[str, Any],
    match: dict[str, Any],
    user_profile: dict[str, Any],
    confirmed_skills: Sequence[str] = (),
) -> str:
    """Structured letter from the CV + offer when every LLM key is down."""
    match = honest_match(cv_text, job, match, user_profile, confirmed_skills)
    alignment = collect_alignment_terms(cv_text, job, match)
    name = str(user_profile.get("full_name") or "").strip() or "Candidat"
    title = str(
        alignment.get("job_title") or alignment.get("title") or job.get("title") or "cette offre"
    ).strip()
    company = str(alignment.get("company") or job.get("company") or "votre entreprise").strip()
    skills = [
        str(item).strip()
        for item in (alignment.get("adapted_skills") or alignment.get("required_terms") or [])
        if str(item).strip()
    ]
    lang = letter_language(user_profile)
    skill_bit = ", ".join(skills[:8])
    missions = _original_mission_lines(cv_text) or _freelance_project_lines(user_profile, cv_text)
    education = " ; ".join(
        line.strip() for line in str(user_profile.get("diplomas_text") or "").splitlines() if line.strip()
    ).rstrip(".")
    portfolio = str(user_profile.get("portfolio_url") or "").strip()
    skill_sentence = (
        t("letter.skills", locale=lang, skills=skill_bit)
        if skill_bit
        else t("letter.skills_none", locale=lang)
    )
    mission_sentence = (
        t("letter.missions", locale=lang, missions=" ; ".join(missions[:3]))
        if missions
        else t("letter.missions_none", locale=lang)
    )
    details = [skill_sentence, mission_sentence]
    if education:
        details.append(t("letter.education", locale=lang, education=education[:300]))
    if portfolio:
        details.append(t("letter.portfolio", locale=lang, url=portfolio))
    letter = "\n\n".join(
        (
            t("letter.object", locale=lang, title=title, company=company),
            t("letter.greeting", locale=lang),
            t("letter.intro", locale=lang, title=title, company=company),
            " ".join(details),
            t("letter.closing", locale=lang),
            t("letter.signoff", locale=lang) + "\n" + name,
        )
    )
    letter = normalize_cover_letter(letter, job=job, user_profile=user_profile)
    return _letter_with_confirmed_skills(letter, job, match, user_profile)


def fallback_adapted_cv(
    cv_text: str,
    job: dict[str, Any],
    match: dict[str, Any],
    user_profile: dict[str, Any],
    confirmed_skills: Sequence[str] = (),
) -> str:
    """Keep original missions and dates; only retitle and merge offer skills."""
    match = honest_match(cv_text, job, match, user_profile, confirmed_skills)
    alignment = collect_alignment_terms(cv_text, job, match)
    parsed = parse_adapted_cv(cv_text)
    title = str(
        alignment.get("title") or job.get("title") or parsed.title or ""
    ).strip()
    if title:
        parsed.title = title
    if not parsed.name:
        parsed.name = str(user_profile.get("full_name") or "").strip()
    if not parsed.email:
        parsed.email = str(user_profile.get("email") or "").strip()
    if not parsed.phone:
        parsed.phone = str(user_profile.get("phone") or "").strip()
    if not parsed.location:
        parsed.location = str(
            user_profile.get("city") or job.get("location") or ""
        ).strip()
    merged: list[str] = []
    seen: set[str] = set()
    for term in list(alignment.get("adapted_skills") or []) + list(parsed.skills or []):
        key = _fold(str(term))
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(str(term).strip())
    parsed.skills = merged
    if not parsed.profile:
        company = str(alignment.get("company") or "").strip()
        parsed.profile = (
            f"Candidature pour {title}"
            + (f" chez {company}" if company else "")
            + "."
        ).strip(" .") + "."
    generated = labeled_cv_text(parsed, fallback=cv_text)
    generated = _force_offer_title(generated, job, match)
    return _cv_with_confirmed_skills(_restore_experience_anchors(generated, cv_text), match)


def generate_cover_letter(
    cv_text: str,
    job: dict[str, Any],
    match: dict[str, Any],
    user_profile: dict[str, Any],
    *,
    llm_call: Callable[..., str],
    confirmed_skills: Sequence[str] = (),
) -> str:
    """Generate a tailored cover letter aligned with the ATS analysis."""
    report = match
    match = honest_match(cv_text, job, match, user_profile, confirmed_skills)
    alignment = collect_alignment_terms(cv_text, job, match)
    user_prompt = (
        f"{_candidate_block(cv_text, match, user_profile)}\n\n"
        f"=== OFFRE CIBLÉE ===\n{_job_block(job)}\n\n"
        "Rédige la lettre de motivation moderne (introduction / corps / conclusion), "
        "UNE page, paragraphes séparés par une ligne vide — jamais un seul bloc. "
        "Elle doit coller à 100 % à cette offre : "
        "reprends le titre, l'entreprise, et cite nommément les compétences de l'offre "
        "que le candidat possède, ainsi que l'intention de chaque modification ATS. "
        "Reformule les missions du CV analysé (ne les oublie pas), sans en ajouter. "
        "Recopie exactement le titre, les dates et le lieu de chaque expérience. "
        "Pas de fausse compétence, faux employeur, diplôme, date ou ville."
    )

    lang = letter_language(user_profile)
    system_prompt = COVER_LETTER_SYSTEM_PROMPT
    required = None
    if lang != "fr":
        language = LETTER_LANGUAGES[lang]
        system_prompt = system_prompt.replace("en français.", f"en {language}.") + (
            f"\nLANGUE OBLIGATOIRE : toute la lettre est en {language}, y compris la ligne "
            "d'objet, la formule d'appel et la formule de politesse, avec les usages de cette "
            "langue. Garde les mêmes blocs, séparés par une ligne vide. Les consignes, l'analyse "
            f"et le CV sont en français : traduis leur contenu en {language}, sauf les noms propres "
            "et les compétences confirmées par le candidat, à citer telles quelles."
        )
        # The report is in French: its wording cannot be looked for in this letter.
        required = {key: alignment.get(key) for key in ("job_title", "company")}

    def _shape_letter(text: str) -> str:
        return normalize_cover_letter(text, job=job, user_profile=user_profile)

    def _plain_letter() -> str:
        return fallback_cover_letter(cv_text, job, report, user_profile, confirmed_skills)

    try:
        letter = _generate_aligned_document(
            kind="letter",
            system_prompt=system_prompt,
            base_user_prompt=user_prompt,
            llm_call=llm_call,
            alignment=alignment,
            max_tokens=2000,
            postprocess=_shape_letter,
            required=required,
            refused=lambda text: _refused_mentions(text, job, match),
            honest_text=_plain_letter,
        )
        return _letter_with_confirmed_skills(letter, job, match, user_profile)
    except Exception as exc:  # noqa: BLE001
        from services.llm_errors import is_llm_unavailable_error

        if is_llm_unavailable_error(exc):
            _mark_document_fallback(str(exc))
            return _plain_letter()
        raise


def generate_adapted_cv(
    cv_text: str,
    job: dict[str, Any],
    match: dict[str, Any],
    user_profile: dict[str, Any],
    *,
    llm_call: Callable[..., str],
    confirmed_skills: Sequence[str] = (),
) -> str:
    """Rewrite the CV for one offer using the matching profession template."""
    report = match
    match = honest_match(cv_text, job, match, user_profile, confirmed_skills)
    lang = letter_language(user_profile)
    if lang != "fr":
        # The report is in French, its title too.
        match = {**match, "titre_cv_recommande": str(job.get("title") or "")}
    family = detect_job_family(job, match)
    alignment = collect_alignment_terms(cv_text, job, match)
    user_prompt = (
        f"{_candidate_block(cv_text, match, user_profile)}\n\n"
        f"=== OFFRE CIBLÉE ===\n{_job_block(job)}\n\n"
        "Réécris un CV complet et nouveau, aligné à 100 % sur cette offre. "
        "Mets-toi dans la peau du recruteur : le champ TITRE = l'intitulé EXACT de l'offre "
        "(ou le titre CV recommandé s'il est plus précis). "
        "Réécris ## COMPETENCES en entier : d'abord les technos et compétences de l'offre "
        "que le candidat possède, libellés exacts séparés par | , puis le reste du CV. "
        "N'ajoute aucune compétence qu'il n'a pas. "
        "Applique TOUTES les modifications ATS DANS le corps du CV "
        "(reformulations, mots-clés, ordre des sections). "
        "Tu NE CHANGES PAS le POSTE (titre d'expérience), PERIODE, LIEU ni l'entreprise. "
        "Reformule TOUTES les missions du CV analysé : une puce par mission, "
        "sans recopier l'originale à côté, sans doublon et sans en ajouter. "
        "Le CV tient sur UNE page A4 : profil 3-4 lignes, 3 à 5 puces max par poste, "
        "phrases complètes, pas de paragraphes redondants. "
        "N'ajoute aucune section listant les modifications : le CV s'arrête après les rubriques métier."
    )

    system_prompt = ADAPTED_CV_SYSTEM_PROMPT + build_cv_system_addon(family)
    required = None
    if lang != "fr":
        language = LETTER_LANGUAGES[lang]
        system_prompt += (
            f"\nLANGUE OBLIGATOIRE : tout le contenu du CV est rédigé en {language} : profil, "
            "missions, titres de poste (traduction fidèle, sans les embellir), diplômes (nom "
            "d'origine, puis sa traduction entre parenthèses), mois et mots des périodes (mêmes "
            "dates), langues parlées. Le champ TITRE reste l'intitulé exact de l'offre. Les noms "
            "d'entreprises et d'écoles et les compétences techniques ne se traduisent pas.\n"
            "Les ÉTIQUETTES restent celles du modèle, en français, car un programme les lit : "
            "NOM:, TITRE:, EMAIL:, TELEPHONE:, VILLE:, POSTE:, ENTREPRISE:, PERIODE:, LIEU:, "
            "DIPLOME:, ETABLISSEMENT: et les titres ## (## PROFIL, ## COMPETENCES, ## EXPERIENCE, "
            "## FORMATION, ## LANGUES…). Elles sont traduites ensuite dans le PDF."
        )
        # The wording of the report, in French, cannot be looked for in this CV.
        required = {"title": alignment.get("title")}

    def _original_cv() -> str:
        return fallback_adapted_cv(cv_text, job, report, user_profile, confirmed_skills)

    try:
        generated = _generate_aligned_document(
            kind="cv",
            system_prompt=system_prompt,
            base_user_prompt=user_prompt,
            llm_call=llm_call,
            alignment=alignment,
            max_tokens=4800,
            postprocess=lambda text: _force_offer_title(
                _without_refused_skills(cv_text_for_candidate(text), match), job, match
            ),
            required=required,
            refused=lambda text: _refused_mentions(text, job, match),
            honest_text=_original_cv,
        )
    except Exception as exc:  # noqa: BLE001
        from services.llm_errors import is_llm_unavailable_error

        if is_llm_unavailable_error(exc):
            _mark_document_fallback(str(exc))
            return _original_cv()
        raise
    return _cv_with_confirmed_skills(_restore_experience_anchors(generated, cv_text, language=lang), match)


def generate_followup_message(
    job: dict[str, Any],
    user_profile: dict[str, Any],
    *,
    locale: str = "fr",
) -> str:
    """Plain-text follow-up the candidate rereads before it goes to the recruiter."""
    company = str(job.get("company") or "").strip()
    title = str(job.get("title") or "").strip() or t("job.followup_default_title", locale=locale)
    signature = [str(user_profile.get("full_name") or "").strip()]
    signature.append(
        " · ".join(
            value
            for field in ("phone", "email")
            if (value := str(user_profile.get(field) or "").strip())
        )
    )
    return "\n\n".join(
        (
            t("job.followup_greeting", locale=locale),
            t(
                "job.followup_body",
                locale=locale,
                title=title,
                company=t("job.apply_email_company", locale=locale, company=company) if company else "",
            ),
            t("job.followup_close", locale=locale),
            "\n".join([t("job.apply_email_signoff", locale=locale), *filter(None, signature)]),
        )
    )


def _freelance_skill_lines(user_profile: dict[str, Any], cv_text: str, *, limit: int = 3) -> list[str]:
    raw = str(user_profile.get("skills_text") or "")
    skills = [item.strip(" -•\t") for item in re.split(r"[,;\n]", raw) if item.strip()]
    if len(skills) < limit:
        for token in re.split(r"[,;\n]", cv_text or ""):
            word = token.strip(" -•\t")
            if 2 < len(word) <= 40 and word not in skills:
                skills.append(word)
            if len(skills) >= limit:
                break
    return skills[:limit]


def _freelance_project_lines(user_profile: dict[str, Any], cv_text: str, *, limit: int = 2) -> list[str]:
    """Use only experiences the student actually wrote — never invent missions."""
    _ = cv_text
    chunks: list[str] = []
    for line in str(user_profile.get("experiences_text") or "").splitlines():
        cleaned = line.strip(" -•\t")
        if len(cleaned) < 12:
            continue
        if cleaned not in chunks:
            chunks.append(cleaned[:180])
        if len(chunks) >= limit:
            break
    return chunks[:limit]


def generate_freelance_proposal(
    cv_text: str,
    job: dict[str, Any],
    user_profile: dict[str, Any],
    confirmed_skills: Sequence[str] = (),
) -> str:
    """Outreach message for a freelance mission (no invented experience)."""
    name = str(user_profile.get("full_name") or "Indépendant").strip()
    title = str(job.get("title") or "Mission").strip()
    company = str(job.get("company") or job.get("client") or "Client").strip()
    # The skills ticked by the candidate come first and are all named.
    skills = list(dict.fromkeys([*confirmed_skills, *_freelance_skill_lines(user_profile, cv_text)]))
    projects = _freelance_project_lines(user_profile, cv_text)
    rate = int(user_profile.get("daily_rate") or 0)
    portfolio = str(user_profile.get("portfolio_url") or "").strip()
    education = str(user_profile.get("diplomas_text") or "").strip().rstrip(".")
    lang = letter_language(user_profile)

    def say(key: str, **values: Any) -> str:
        return t(key, locale=lang, **values)

    skill_block = "\n".join(f"- {item}" for item in skills or [say("proposal.skills_none")])
    if projects:
        project_section = say("proposal.projects") + "\n" + "\n".join(f"- {item}" for item in projects)
    else:
        project_section = say("proposal.projects_none")
    closing = [say("proposal.available")]
    if education:
        closing.append(say("letter.education", education=" ; ".join(education.splitlines())))
    if rate:
        closing.append(say("proposal.rate", rate=rate))
    if portfolio:
        closing.append(say("letter.portfolio", url=portfolio))
    return (
        f"{say('proposal.greeting')}\n\n"
        f"{say('proposal.intro', title=title, company=company)}\n"
        f"{skill_block}\n\n"
        f"{project_section}\n\n"
        + "\n".join(closing)
        + f"\n\n{say('letter.signoff')}\n{name}\n"
    )


def generate_freelance_quote(
    job: dict[str, Any],
    user_profile: dict[str, Any],
    *,
    days: int = 10,
) -> str:
    """Simple quote (devis) the candidate can send for a freelance mission."""
    name = str(user_profile.get("full_name") or "Indépendant").strip()
    title = str(job.get("title") or "Mission").strip()
    company = str(job.get("company") or "Client").strip()
    rate = int(user_profile.get("daily_rate") or 0)
    duration = max(1, min(90, int(days or 10)))
    total = rate * duration if rate else None
    total_line = f"{total} € HT" if total else "sur devis après cadrage"
    rate_line = f"{rate} € HT" if rate else "à convenir"
    return (
        f"DEVIS — {title}\n"
        f"Prestataire : {name}\n"
        f"Client : {company}\n\n"
        f"Prestation : {title}\n"
        f"Durée estimée : {duration} jour(s)\n"
        f"TJM : {rate_line}\n"
        f"Total estimé : {total_line}\n\n"
        f"Valable 30 jours. Hors frais de déplacement.\n"
    )
