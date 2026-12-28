"""CV understanding and CV/offer matching: search criteria, profile, ATS scoring.

Extracted from ``app.py``; ``app`` re-exports these names for compatibility.
"""

from __future__ import annotations

from services.blind_cv import without_identity
from services.runtime import cache_data
import json
import re
from typing import Any
from france_geo import (
    format_department_label,
    profile_all_cities,
    resolve_multi_geo_from_profile,
    resolve_selected_cities,
)
from job_filters import (
    normalize_job_search_plan,
    normalize_text,
)
from world_cities import (
    country_geo_all_cities,
)
from world_geo import (
    country_geo_schema,
    format_countries_summary,
    get_country_geo,
    profile_countries,
)
from constants import (
    ATS_MATCH_MAX_TOKENS,
    CACHE_TTL_SECONDS,
    CV_MATCH_TEXT_LIMIT_WITH_PROFILE,
    MATCH_BATCH_ATTEMPTS,
    MATCH_BATCH_MAX_CHARS,
    MATCH_BATCH_MAX_OFFERS,
    MATCH_JOB_DESCRIPTION_LIMIT,
    MATCH_SCORE_BASE_TOKENS,
    MATCH_SCORE_TOKENS_PER_OFFER,
)
from services.matching import (
    fallback_match_result,
    normalize_match_result as _normalize_match_result,
)

from services.ai_turns import QuotaReached, with_a_turn
from services.llm import (  # noqa: F401
    GroqRateLimitError,
    _parse_json_response,
    call_llm,
    call_llm_direct,
)



ATS_MATCH_SYSTEM_PROMPT = """Tu es un expert ATS (Applicant Tracking System) et recruteur senior.
Analyse en profondeur la correspondance entre le CV du candidat et l'offre d'emploi.

MÉTHODOLOGIE OBLIGATOIRE :

1) COMPÉTENCES (cœur de l'analyse)
   Du CV, identifie : compétences techniques, compétences transversales, outils, certifications, langages.
   De l'offre, extrais : compétences obligatoires, compétences souhaitées, technos/stack de l'entreprise.
   Compare et classe chaque compétence clé de l'offre en : presente / partielle / manquante.

2) EXPÉRIENCES PROFESSIONNELLES
   Du CV : intitulés de postes, missions réalisées, durées, secteurs.
   De l'offre : niveau demandé (junior, confirmé, senior), type de missions attendues.
   Détermine si le candidat a déjà réalisé ce qui est demandé.

3) SCORE ATS (0-100) — calcule chaque sous-score puis le score global pondéré :
   - score_competences (40 %) : matching compétences techniques + outils + langages + certifications
   - score_experiences (25 %) : adéquation parcours, missions passées, durée, secteur, niveau
   - score_titre (20 %) : alignement poste visé / titre CV / intitulé offre
   - score_localisation (15 %) : lieu et type de contrat

Réponds UNIQUEMENT en JSON valide, sans markdown :
{
  "score_correspondance": 78,
  "score_competences": 82,
  "score_experiences": 70,
  "score_titre": 85,
  "score_localisation": 90,
  "synthese_ats": "Phrase de synthèse en 1-2 lignes sur la pertinence globale",
  "titre_cv_recommande": "Titre de CV optimisé pour cette offre",
  "analyse_competences": {
    "cv_techniques": ["compétence1"],
    "cv_transversales": ["support"],
    "cv_outils": ["Jira"],
    "cv_certifications": ["CCNA"],
    "cv_langages": ["Python"],
    "offre_obligatoires": ["compétence exigée"],
    "offre_souhaitees": ["compétence souhaitée"],
    "offre_technos": ["techno entreprise"],
    "presentes": ["compétence matchée"],
    "partielles": ["compétence partielle"],
    "manquantes": ["compétence absente"]
  },
  "analyse_experiences": {
    "niveau_offre": "confirme",
    "niveau_cv": "confirme",
    "alignement_niveau": "bon|moyen|faible",
    "experiences_pertinentes": [
      {"poste": "...", "duree": "...", "missions_liees": "...", "secteur": "..."}
    ],
    "ecarts": ["écart concret par rapport à l'offre"]
  },
  "mots_cles_manquants": ["mot1", "mot2"],
  "modifications_cv": [
    "Modification 1 concrète et actionnable sur le CV pour cette offre",
    "Modification 2",
    "Modification 3",
    "Modification 4",
    "Modification 5"
  ],
  "conseils": ["Conseil 1", "Conseil 2", "Conseil 3"]
}

Règles :
- Sois strict et réaliste comme un ATS professionnel (ne mets pas 90% si des compétences clés manquent).
- modifications_cv : 5 à 8 actions précises (formulations CV, sections à ajouter, mots-clés ATS à intégrer).
- mots_cles_manquants : 3 à 10 termes de l'offre absents ou faibles dans le CV.
- Réponds en français."""


CRITERIA_PLACEHOLDER_HINTS = (
    "intitulé du poste",
    "ville ou région",
    "pays en français",
    "requête courte optimisée",
    "moteur d'emploi",
    "compétences clés",
    "alternance, stage, freelance ou tous",
)

CRITERIA_SYSTEM_PROMPT = """Tu es un expert RH et recruteur tech.
Analyse le CV fourni et extrais un profil candidat complet pour la recherche d'emploi.

INTERDIT : ne recopie jamais les instructions, placeholders ou descriptions de champs.
Chaque valeur doit provenir du contenu du CV (ou être déduite du profil).

Retourne UNIQUEMENT un objet JSON valide avec ces clés :
- metier : intitulé de poste concret visé
- query_recherche : requête courte pour moteur d'emploi (métier + compétence clé, sans ville)
- competences_techniques : tableau de compétences techniques (ex: Windows Server, VMware, Cisco, PHP…)
- soft_skills : tableau de compétences transversales (ex: support, gestion incidents, documentation…)
- outils : tableau d'outils maîtrisés (ex: Jira, Git, Mailcow, Active Directory…)
- langages : tableau de langages (ex: Python, Java, PHP…)
- experiences : tableau d'objets {poste, entreprise, duree, missions, secteur}
- diplomes_certifications : tableau de diplômes et certifications
- secteurs : tableau de secteurs d'activité
- niveau_experience : junior, confirme ou senior
- mots_cles : tableau de 5 à 10 mots-clés dominants
- mobilite_geographique : texte libre (si mentionné dans le CV, sinon "")
- disponibilites : texte libre (si mentionné, sinon "")

Exemple valide :
{"metier":"Technicien Systèmes et Réseau","query_recherche":"Technicien systèmes réseau Linux","competences_techniques":["Linux","Windows Server","VMware","Cisco"],"soft_skills":["Support N2","Gestion incidents","Documentation"],"outils":["Active Directory","Mailcow","Git"],"langages":["Python","Bash"],"experiences":[{"poste":"Technicien support","entreprise":"ACME","duree":"2020-2024","missions":"Administration serveurs Linux, virtualisation VMware","secteur":"Informatique"}],"diplomes_certifications":["BTS SIO","Certification Cisco CCNA"],"secteurs":["Informatique","Télécoms"],"niveau_experience":"confirme","mots_cles":["Linux","Réseau","Active Directory"],"mobilite_geographique":"Île-de-France","disponibilites":"Immédiate"}"""

CRITERIA_RETRY_PROMPT = CRITERIA_SYSTEM_PROMPT + """

RAPPEL CRITIQUE : ta réponse précédente a recopié le modèle au lieu du CV.
Relis le CV ligne par ligne. Remplis metier, ville et mots_cles avec des termes EXACTS du document.
Réponds UNIQUEMENT en JSON, sans markdown."""

JOB_SEARCH_PLAN_PROMPT = """Tu es un expert recrutement.
Le candidat vise le poste : « {title} ».

Retourne UNIQUEMENT un objet JSON valide avec :
- metier : intitulé normalisé du poste visé (même métier, formulation d'offre)
- query_recherche : recopier EXACTEMENT le poste visé (pas de compétence dedans)
- variantes : tableau de 2 à 4 intitulés d'offres SIMILAIRES (synonymes, pas les compétences)

Exemple pour « Développeur Python » :
{{"metier":"Développeur Python","query_recherche":"Développeur Python","variantes":["Ingénieur logiciel Python","Développeur backend","Software engineer Python","Ingénieur développement Python"]}}"""

LOCAL_TITLES_PROMPT = """

Ajoute aussi la clé locaux : un objet dont chaque clé est un des pays ci-dessous et chaque valeur
l'intitulé le plus courant de ce métier dans les offres d'emploi de ce pays, dans la langue indiquée.
{countries}

Exemple pour « Comptable » en Suède : "locaux":{{"Suède":"Redovisningsekonom"}}"""



def build_job_search_plan(
    target_job_title: str, languages: tuple[tuple[str, str], ...] = ()
) -> dict[str, Any]:
    """Use IA to derive search queries and similar titles from the user's target role.

    ``languages``: (country, its language), to also get the title used in these countries.
    """
    title = " ".join(target_job_title.strip().split())
    if not title:
        return normalize_job_search_plan({}, "")

    system_prompt = "Tu réponds uniquement en JSON valide, sans markdown."
    user_prompt = JOB_SEARCH_PLAN_PROMPT.format(title=title)
    if languages:
        countries = "\n".join(f"- {country} : {language}" for country, language in languages)
        user_prompt += LOCAL_TITLES_PROMPT.format(countries=countries)
    try:
        raw = call_llm(system_prompt, user_prompt)
        parsed = _parse_json_response(raw)
        if isinstance(parsed, dict):
            plan = normalize_job_search_plan(parsed, title)
            found = parsed.get("locaux")
            if languages and isinstance(found, dict):
                # The AI may write « Suède » for « Suede ».
                titles = {
                    normalize_text(name): " ".join(local.split())[:100]
                    for name, local in found.items()
                    if isinstance(local, str) and local.strip()
                }
                plan["locaux"] = {
                    country: titles[normalize_text(country)]
                    for country, _language in languages
                    if normalize_text(country) in titles
                }
            return plan
    except Exception:  # noqa: BLE001
        pass
    return normalize_job_search_plan({"metier": title, "query_recherche": title}, title)


@cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def cached_build_job_search_plan(
    target_job_title: str, languages: tuple[tuple[str, str], ...] = ()
) -> dict[str, Any]:
    return build_job_search_plan(target_job_title, languages)


def criteria_looks_like_placeholder(criteria: dict[str, Any]) -> bool:
    """Detect when the LLM echoed prompt placeholders instead of CV data."""
    if not criteria:
        return True

    blob = json.dumps(criteria, ensure_ascii=False).lower()
    if sum(1 for hint in CRITERIA_PLACEHOLDER_HINTS if hint in blob) >= 2:
        return True

    metier = str(criteria.get("metier", "")).strip().lower()
    if len(metier) < 4 or "intitulé" in metier or "poste visé" in metier:
        return True

    query = str(criteria.get("query_recherche", "")).strip().lower()
    if "requête courte" in query or "optimisée pour" in query or len(query) < 4:
        return True

    mots = criteria.get("mots_cles") or criteria.get("competences_techniques") or []
    if not isinstance(mots, list) or len(mots) < 2:
        return True
    generic = {"liste", "de", "à", "a", "compétences", "clés", "cles", "5", "10"}
    if sum(1 for m in mots if str(m).lower().strip() in generic) >= 3:
        return True

    return False


def clean_job_title_from_line(line: str) -> str:
    """Remove address / postal-code prefix from a CV header line."""
    title = line.strip()
    title = re.sub(r"^.*?\(\d{5}\)\s*", "", title)
    title = re.sub(r"^\d{5}\s+", "", title)
    title = re.sub(r"^[0-9\s,.-]+\s+", "", title)
    return title.strip()[:100] or line.strip()[:100]


def heuristic_criteria_from_cv(cv_text: str) -> dict[str, Any]:
    """Fallback extraction when the LLM returns placeholder text."""
    lines = [line.strip() for line in cv_text.splitlines() if line.strip()]

    city_match = re.search(
        r"\b("
        r"Paris|Lyon|Marseille|Toulouse|Nice|Nantes|Montpellier|Strasbourg|"
        r"Bordeaux|Lille|Rennes|Reims|Grenoble|Dijon|Angers|Nîmes|Clermont-Ferrand|"
        r"Tours|Metz|Besançon|Orléans|Rouen|Caen|Mulhouse|Nancy|Avignon|Poitiers|"
        r"Limeil-Brévannes|Douala|Yaoundé|Libreville|Abidjan|Dakar|Bruxelles|Genève|Montréal"
        r")\b",
        cv_text,
        re.IGNORECASE,
    )
    ville = city_match.group(1).title() if city_match else ""

    skill_catalog = [
        "linux", "windows", "réseau", "reseau", "système", "systeme", "serveur",
        "active directory", "vmware", "docker", "kubernetes", "python", "java",
        "sql", "azure", "aws", "cybersécurité", "cybersecurite", "devops",
        "administrateur", "technicien", "support", "infrastructure", "cisco",
        "firewall", "backup", "virtualisation", "powershell", "bash",
    ]
    cv_lower = cv_text.lower()
    mots_cles = []
    for skill in skill_catalog:
        if skill in cv_lower and skill not in mots_cles:
            mots_cles.append(skill.title() if skill.isascii() else skill.capitalize())
        if len(mots_cles) >= 8:
            break

    job_keywords = (
        "administrateur", "technicien", "ingénieur", "ingenieur",
        "développeur", "developpeur", "consultant", "réseau", "systeme", "système",
    )
    metier = "Profil informatique"
    for line in lines[:12]:
        lower = line.lower()
        if any(k in lower for k in job_keywords):
            metier = clean_job_title_from_line(line)
            break

    query_parts = [metier]
    if mots_cles:
        query_parts.append(mots_cles[0])
    query_recherche = " ".join(query_parts)[:80]

    pays = "France"
    if ville.lower() in ("douala", "yaoundé", "libreville"):
        pays = "Cameroun"

    return {
        "metier": metier,
        "ville": ville,
        "pays": pays,
        "type_contrat": "CDI",
        "mots_cles": mots_cles or ["Informatique"],
        "competences_techniques": mots_cles or ["Informatique"],
        "soft_skills": [],
        "outils": [],
        "langages": [],
        "experiences": [],
        "diplomes_certifications": [],
        "secteurs": ["Informatique"],
        "niveau_experience": "confirme",
        "mobilite_geographique": "",
        "disponibilites": "",
        "query_recherche": query_recherche,
        "_heuristic": True,
    }


def normalize_cv_profile(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize AI/heuristic CV profile payload."""
    metier = str(raw.get("metier", "")).strip()
    mots_raw = raw.get("mots_cles") or raw.get("competences_techniques") or []
    if isinstance(mots_raw, str):
        mots_cles = [m.strip() for m in mots_raw.split(",") if m.strip()]
    elif isinstance(mots_raw, list):
        mots_cles = [str(m).strip() for m in mots_raw if str(m).strip()]
    else:
        mots_cles = []

    query = str(raw.get("query_recherche", "")).strip()
    if not query:
        query = metier

    def as_str_list(key: str) -> list[str]:
        value = raw.get(key, [])
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return []

    experiences = raw.get("experiences", [])
    if not isinstance(experiences, list):
        experiences = []

    return {
        "metier": metier,
        "query_recherche": query,
        "competences_techniques": as_str_list("competences_techniques") or mots_cles[:8],
        "soft_skills": as_str_list("soft_skills"),
        "outils": as_str_list("outils"),
        "langages": as_str_list("langages"),
        "experiences": experiences[:8],
        "diplomes_certifications": as_str_list("diplomes_certifications"),
        "secteurs": as_str_list("secteurs"),
        "niveau_experience": str(raw.get("niveau_experience", "")).strip() or "confirme",
        "mots_cles": mots_cles[:10],
        "mobilite_geographique": str(raw.get("mobilite_geographique", "")).strip(),
        "disponibilites": str(raw.get("disponibilites", "")).strip(),
        "pays": str(raw.get("pays", "France")).strip() or "France",
    }


def normalize_criteria(criteria: dict[str, Any]) -> dict[str, Any]:
    """Backward-compatible alias used by legacy code paths."""
    profile = normalize_cv_profile(criteria)
    profile["ville"] = str(criteria.get("ville", "")).strip()
    profile["type_contrat"] = str(criteria.get("type_contrat", "")).strip()
    if criteria.get("_heuristic"):
        profile["_heuristic"] = True
    return profile


def extract_cv_profile(cv_text: str) -> dict[str, Any]:
    """Use AI to build a rich candidate profile from CV text."""
    user_prompt = f"CV du candidat — extrais les VRAIES valeurs :\n\n{cv_text[:12000]}"
    last_valid: dict[str, Any] | None = None

    for system_prompt in (CRITERIA_SYSTEM_PROMPT, CRITERIA_RETRY_PROMPT):
        try:
            raw = call_llm(system_prompt, user_prompt)
            parsed = normalize_cv_profile(_parse_json_response(raw))
            if not criteria_looks_like_placeholder(parsed):
                return parsed
            last_valid = parsed
        except (json.JSONDecodeError, TypeError, ValueError):
            continue

    if last_valid and not criteria_looks_like_placeholder(last_valid):
        return last_valid

    fallback = normalize_cv_profile(heuristic_criteria_from_cv(cv_text))
    fallback["_heuristic"] = True
    return fallback


def extract_search_criteria(cv_text: str) -> dict[str, Any]:
    """Backward-compatible wrapper."""
    return extract_cv_profile(cv_text)


def match_cv_to_job(
    cv_text: str,
    job: dict[str, Any],
    *,
    cv_profile: dict[str, Any] | None = None,
    target_job_title: str = "",
    user_profile: dict[str, Any] | None = None,
    llm_provider: str | None = None,
    llm_api_key: str | None = None,
) -> dict[str, Any]:
    """Compare CV against a single job offer and return ATS optimization advice."""
    system_prompt = ATS_MATCH_SYSTEM_PROMPT

    desc_limit = 5000
    job_summary = _job_summary_for_match(job, desc_limit)
    candidate_block = build_cv_match_context(
        cv_text,
        cv_profile,
        target_job_title,
        user_profile=user_profile,
    )
    user_prompt = f"{candidate_block}\n\nOffre à évaluer :\n{job_summary}"

    for attempt in range(2):
        try:
            prompt = system_prompt
            if attempt == 1:
                prompt += (
                    "\n\nRAPPEL CRITIQUE : retourne UNIQUEMENT l'objet JSON, "
                    "rien avant ni après. Pas de commentaire."
                )
            if llm_provider and llm_api_key:
                raw = with_a_turn(
                    [(llm_provider, llm_api_key)],
                    lambda slot, prompt=prompt: call_llm_direct(slot[0], prompt, user_prompt, api_key=slot[1]),
                )
            else:
                raw = call_llm(prompt, user_prompt, max_tokens=ATS_MATCH_MAX_TOKENS)
            return _normalize_match_result(_parse_json_response(raw), job)
        except (json.JSONDecodeError, TypeError, ValueError):
            if attempt == 0:
                continue
        except GroqRateLimitError:
            raise
        except RuntimeError as exc:
            if llm_provider and llm_api_key and attempt == 0:
                continue
            if llm_provider and llm_api_key:
                return fallback_match_result(job)
            raise exc

    return fallback_match_result(job)


def build_cv_match_context(
    cv_text: str,
    cv_profile: dict[str, Any] | None = None,
    target_job_title: str = "",
    user_profile: dict[str, Any] | None = None,
) -> str:
    """Structured candidate summary for matching prompts."""
    sections: list[str] = []

    if target_job_title.strip():
        sections.append(f"Poste visé (profil utilisateur) : {target_job_title.strip()}")

    if user_profile:
        from world_geo import format_profile_geo_summary

        geo_summary = format_profile_geo_summary(user_profile)
        if geo_summary:
            sections.append(f"Périmètre géographique cible (profil) : {geo_summary}")

    if cv_profile:
        metier = str(cv_profile.get("metier", "")).strip()
        if metier:
            sections.append(f"Métier extrait du CV : {metier}")
        niveau = str(cv_profile.get("niveau_experience", "")).strip()
        if niveau:
            sections.append(f"Niveau d'expérience : {niveau}")
        competences = (
            cv_profile.get("competences_techniques")
            or cv_profile.get("mots_cles")
            or []
        )
        if competences:
            sections.append(
                f"Compétences techniques : {', '.join(str(c) for c in competences[:20])}"
            )
        soft = cv_profile.get("soft_skills") or []
        if soft:
            sections.append(f"Compétences transversales : {', '.join(str(s) for s in soft[:12])}")
        outils = cv_profile.get("outils") or []
        if outils:
            sections.append(f"Outils : {', '.join(str(o) for o in outils[:15])}")
        langages = cv_profile.get("langages") or []
        if langages:
            sections.append(f"Langages : {', '.join(str(l) for l in langages[:10])}")
        certs = cv_profile.get("diplomes_certifications") or []
        if certs:
            sections.append(f"Certifications / diplômes : {', '.join(str(c) for c in certs[:10])}")
        secteurs = cv_profile.get("secteurs") or []
        if secteurs:
            sections.append(f"Secteurs : {', '.join(str(s) for s in secteurs[:6])}")
        experiences = cv_profile.get("experiences") or []
        exp_lines: list[str] = []
        for exp in experiences[:6]:
            if isinstance(exp, dict):
                poste = exp.get("poste") or exp.get("title") or exp.get("role") or ""
                entreprise = exp.get("entreprise") or exp.get("company") or ""
                duree = exp.get("duree") or exp.get("period") or ""
                missions = exp.get("missions") or exp.get("description") or ""
                secteur = exp.get("secteur") or exp.get("sector") or ""
                header = " — ".join(p for p in (poste, entreprise, duree) if p)
                if header:
                    detail = f"- {header}"
                    if secteur:
                        detail += f" [{secteur}]"
                    if missions:
                        detail += f" : {str(missions)[:200]}"
                    exp_lines.append(detail)
            elif isinstance(exp, str) and exp.strip():
                exp_lines.append(f"- {exp.strip()}")
        if exp_lines:
            sections.append("Expériences professionnelles :\n" + "\n".join(exp_lines))

    # Name, age, sex, address… stay out of the comparison, see ``services.blind_cv``.
    cv_text = without_identity(cv_text, user_profile)
    sections.append(f"Texte du CV :\n{cv_text[:CV_MATCH_TEXT_LIMIT_WITH_PROFILE if cv_profile else 9000]}")
    return "\n\n".join(sections)


def _job_summary_for_match(job: dict[str, Any], desc_limit: int = 5000) -> str:
    listing = (
        "mission freelance"
        if str(job.get("listing_kind") or "") == "mission"
        else "offre d emploi"
    )
    return (
        f"Titre : {job.get('title', '')}\n"
        f"Entreprise / client : {job.get('company', '') or job.get('client', '')}\n"
        f"Lieu : {job.get('location', '')}\n"
        f"Contrat : {job.get('contract_type', '') or job.get('inferred_contract', '')}\n"
        f"Type : {listing}\n"
        f"Budget / TJM : {job.get('mission_budget') or job.get('daily_rate') or ''}\n"
        f"Durée : {job.get('mission_duration') or ''}\n"
        f"Mode : {job.get('inferred_work_mode') or job.get('work_mode') or ''}\n"
        f"Description :\n{job.get('description', '')[:desc_limit]}"
    )


ATS_SCORE_SYSTEM_PROMPT = """Tu es un expert ATS (Applicant Tracking System) et recruteur senior.
Évalue la correspondance entre le CV du candidat et CHAQUE offre d'emploi, indépendamment des autres offres.

Pour chaque offre, compare les compétences exigées et souhaitées, les technos et le niveau demandé
avec les compétences, missions, durées et secteurs du CV, puis donne quatre sous-scores (0-100) :
- score_competences : compétences techniques + outils + langages + certifications
- score_experiences : adéquation parcours, missions passées, durée, secteur, niveau
- score_titre : alignement poste visé / titre CV / intitulé offre
- score_localisation : lieu et type de contrat

Réponds UNIQUEMENT en JSON valide, sans markdown, avec un objet par offre :
{"resultats": [{
  "offre": 1,
  "score_competences": 82,
  "score_experiences": 70,
  "score_titre": 85,
  "score_localisation": 90,
  "synthese_ats": "Synthèse en 1 phrase sur la pertinence globale",
  "titre_cv_recommande": "Titre de CV optimisé pour cette offre",
  "mots_cles_manquants": ["terme de l'offre absent du CV"]
}]}

Règles :
- "offre" reprend le numéro de l'offre évaluée.
- Sois strict et réaliste comme un ATS professionnel (pas 90 si des compétences clés manquent).
- mots_cles_manquants : 6 termes au maximum.
- Réponds en français."""

_SUB_SCORES = ("score_competences", "score_experiences", "score_titre", "score_localisation")


def match_cache_key(
    cv_text: str,
    job: dict[str, Any],
    target_job_title: str = "",
    user_profile: dict[str, Any] | None = None,
) -> str:
    """Everything that can change an offer's score; same key = same question to the AI."""
    from services.ai_cache import ai_cache_key
    from world_geo import format_profile_geo_summary

    profile = user_profile or {}
    return ai_cache_key(
        "match_v2",
        without_identity(cv_text, profile),
        target_job_title.strip(),
        str(profile.get("skills_text") or "").strip(),
        format_profile_geo_summary(profile) if profile else "",
        _job_summary_for_match(job, MATCH_JOB_DESCRIPTION_LIMIT),
    )


def group_jobs_for_scoring(jobs: list[dict[str, Any]]) -> list[list[int]]:
    """Indexes of the offers sent together, bounded in count and in text size."""
    groups: list[list[int]] = []
    size = 0
    for index, job in enumerate(jobs):
        length = len(_job_summary_for_match(job, MATCH_JOB_DESCRIPTION_LIMIT))
        if (
            not groups
            or len(groups[-1]) >= MATCH_BATCH_MAX_OFFERS
            or size + length > MATCH_BATCH_MAX_CHARS
        ):
            groups.append([])
            size = 0
        groups[-1].append(index)
        size += length
    return groups


def score_cv_against_jobs(
    cv_text: str,
    jobs: list[dict[str, Any]],
    *,
    slots: list[tuple[str, str]],
    cv_profile: dict[str, Any] | None = None,
    target_job_title: str = "",
    user_profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Score several offers in one AI call; the detailed report comes later.

    ``slots`` are the (provider, key) pairs, the preferred one first: a busy key leaves
    its place to the next one. Offers missing from an answer are asked again, starting
    with another key. Offers that never get a score keep the neutral fallback report.
    """
    candidate = build_cv_match_context(
        cv_text, cv_profile, target_job_title, user_profile=user_profile
    )
    scored: dict[int, dict[str, Any]] = {}
    for attempt in range(MATCH_BATCH_ATTEMPTS):
        missing = [index for index in range(len(jobs)) if index not in scored]
        if not missing or not slots:
            break
        first = attempt % len(slots)
        offers = "\n\n".join(
            f"--- OFFRE {number} ---\n"
            + _job_summary_for_match(jobs[index], MATCH_JOB_DESCRIPTION_LIMIT)
            for number, index in enumerate(missing, start=1)
        )
        question = f"{candidate}\n\nOffres à évaluer :\n{offers}"
        max_tokens = MATCH_SCORE_BASE_TOKENS + MATCH_SCORE_TOKENS_PER_OFFER * len(missing)

        def _ask(slot: tuple[str, str], question: str = question, max_tokens: int = max_tokens) -> str:
            return call_llm_direct(
                slot[0], ATS_SCORE_SYSTEM_PROMPT, question, api_key=slot[1], max_tokens=max_tokens
            )

        try:
            raw = with_a_turn(slots[first:] + slots[:first], _ask)
            items = _parse_json_response(raw).get("resultats")
        except QuotaReached:
            break  # no key has any call left
        except Exception:  # noqa: BLE001 — quota or unusable answer: next key
            continue
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            try:
                number = int(item.get("offre") or 0)
                for field in _SUB_SCORES:
                    int(item[field])
            except (KeyError, TypeError, ValueError):
                continue
            if not 1 <= number <= len(missing):
                continue
            index = missing[number - 1]
            match = _normalize_match_result(item, jobs[index])
            # Placeholders of the full report, not advice about this offer.
            match["conseils"] = []
            match["modifications_cv"] = []
            match["details_pending"] = True
            scored.setdefault(index, match)
    return [scored.get(index) or fallback_match_result(job) for index, job in enumerate(jobs)]


# ---------------------------------------------------------------------------
# Cached wrappers (24 h TTL — avoids re-billing APIs on repeated analyses)
# ---------------------------------------------------------------------------


@cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def cached_extract_criteria(cv_text: str) -> dict[str, Any]:
    return extract_search_criteria(cv_text)


def format_profile_geo_summary(profile: dict[str, Any]) -> tuple[str, str, str]:
    """Return human-readable (regions/countries, subdivisions, cities) labels."""
    countries = profile_countries(profile)
    if len(countries) == 1 and countries[0] == "France":
        regions, departments = resolve_multi_geo_from_profile(profile)
        cities = resolve_selected_cities(profile)
        region_text = ", ".join(regions) if regions else "—"
        if departments:
            dept_text = ", ".join(
                format_department_label(d.get("code", ""), d.get("name", ""))
                if d.get("name")
                else str(d.get("code", ""))
                for d in departments
            )
        else:
            dept_text = "—"
        city_text = (
            "Toutes les villes (départements sélectionnés)"
            if profile_all_cities(profile)
            else (", ".join(cities) if cities else "—")
        )
        return region_text, dept_text, city_text

    region_text = format_countries_summary(profile)
    subdivision_parts: list[str] = []
    city_parts: list[str] = []
    for country in countries:
        geo = get_country_geo(profile, country)
        if country == "France":
            fr_regions, fr_departments = resolve_multi_geo_from_profile(profile)
            if fr_regions:
                subdivision_parts.append(
                    f"France: {', '.join(fr_regions[:3])}"
                    + ("…" if len(fr_regions) > 3 else "")
                )
            if fr_departments:
                dept_labels = [
                    format_department_label(d.get("code", ""), d.get("name", ""))
                    for d in fr_departments[:3]
                ]
                subdivision_parts.append(f"France (dép.): {', '.join(dept_labels)}")
            if profile_all_cities(profile):
                city_parts.append("France: toutes les villes")
            else:
                fr_cities = resolve_selected_cities(profile)
                if fr_cities:
                    city_parts.append(f"France: {', '.join(fr_cities[:4])}")
            continue

        if country_geo_all_cities(geo):
            zones = (geo.get("level1") or []) + (geo.get("level2") or [])
            if zones:
                city_parts.append(f"{country}: toutes les villes ({', '.join(zones[:3])})")
            else:
                city_parts.append(f"{country}: toutes les villes")
            continue

        level1 = geo.get("level1") or []
        level2 = geo.get("level2") or []
        cities = geo.get("cities") or []
        schema = country_geo_schema(country)
        if level1:
            label = (schema or {}).get("level1_label", "Zone")
            subdivision_parts.append(
                f"{country} ({label.lower()}): {', '.join(level1[:3])}"
                + ("…" if len(level1) > 3 else "")
            )
        if level2:
            subdivision_parts.append(f"{country} (niv. 2): {', '.join(level2[:3])}")
        if cities:
            city_parts.append(f"{country}: {', '.join(cities[:4])}")

    dept_text = " · ".join(subdivision_parts) if subdivision_parts else "—"
    city_text = " · ".join(city_parts) if city_parts else "—"
    return region_text, dept_text, city_text

