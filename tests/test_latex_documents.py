"""CVs and cover letters are written in LaTeX, with every skill the candidate ticked."""

from __future__ import annotations

import pymupdf
import pytest

import latex_engine
from cv_layout import application_document, cv_latex_source, labeled_cv_text, parse_adapted_cv
from document_generation import (
    LETTER_LANGUAGES,
    fallback_adapted_cv,
    fallback_cover_letter,
    generate_adapted_cv,
    generate_cover_letter,
    generate_freelance_proposal,
    honest_match,
)
from latex_engine import LatexError, compile_latex, fitted_page, tex_escape

JOB = {"title": "Développeur React", "company": "Acme", "description": "React"}
MISSING = ["Kubernetes", "CI/CD", "Java EE", "C#", "React"]
MATCH = {
    "titre_cv_recommande": "Développeur React",
    "analyse_competences": {"offre_technos": [*MISSING, "Terraform"]},
}
SKILLS = "Python | Django | PostgreSQL | Docker | AWS | Redis | Celery | Java | Vue | Linux | Git | SQL | Bash"
CV = f"""NOM: Jane Doe
TITRE: Développeuse

## COMPETENCES
{SKILLS}

## EXPERIENCE
POSTE: Développeuse
ENTREPRISE: Beta
PERIODE: 2020 - 2024
- Conception de services web pour la logistique

## CERTIFICATIONS
- AWS Solutions Architect
"""
LETTER = (
    "Objet : Candidature au poste de Développeur React — Acme\n\nMadame, Monsieur,\n\n"
    "Je vous écris pour ce poste de Développeur React, car votre équipe et vos projets me plaisent.\n\n"
    "Je conçois des services web avec Python et Django pour la logistique depuis quatre ans.\n\n"
    "Je suis à votre disposition pour un entretien dans les prochains jours.\n\n"
    "Cordialement,\n\nJane Doe"
)


def _pdf_text(kind: str, text: str, confirmed: list[str], profile: dict | None = None) -> str:
    match = honest_match(CV, JOB, MATCH, {}, confirmed)
    _, pdf, _ = application_document(
        kind, text, job=JOB, match=match, user_profile=profile or {"full_name": "Jane Doe"}, original_cv=CV
    )
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert doc.page_count == 1
        return " ".join(doc[0].get_text().split())


def test_ticked_skills_the_ai_forgets_are_printed_in_the_cv_and_the_letter():
    cv = generate_adapted_cv(CV, JOB, MATCH, {}, llm_call=lambda *a, **k: CV, confirmed_skills=MISSING)
    letter = generate_cover_letter(
        CV, JOB, MATCH, {}, llm_call=lambda *a, **k: LETTER, confirmed_skills=MISSING
    )
    printed_cv, printed_letter = _pdf_text("cv", cv, MISSING), _pdf_text("letter", letter, MISSING)
    for skill in MISSING:
        assert skill in printed_cv.split("COMPÉTENCES")[1].split("EXPÉRIENCE")[0]
        assert skill in printed_letter.split("Madame, Monsieur,")[1]
    # "React" was only in the title of the job: the letter now claims it.
    assert "Je possède également" in printed_letter
    assert "Terraform" not in printed_cv + printed_letter
    assert "AWS Solutions Architect" in printed_cv


def test_nothing_is_added_when_nothing_is_ticked_or_missing():
    assert generate_cover_letter(CV, JOB, MATCH, {}, llm_call=lambda *a, **k: LETTER) == LETTER
    named = LETTER.replace("Python et Django", "Python et Kubernetes")
    assert named == generate_cover_letter(
        CV, JOB, MATCH, {}, llm_call=lambda *a, **k: named, confirmed_skills=["Kubernetes"]
    )


def test_ticked_skills_are_written_without_ai_too():
    many = [f"Outil{index}" for index in range(15)]
    match = {"analyse_competences": {"offre_technos": many}}
    cv = fallback_adapted_cv(CV, JOB, match, {}, many)
    letter = fallback_cover_letter(CV, JOB, match, {}, many)
    proposal = generate_freelance_proposal(CV, JOB, {}, many)
    printed_match = honest_match(CV, JOB, match, {}, many)
    source = cv_latex_source_of(cv, printed_match)
    for skill in many:
        assert skill in letter and skill in proposal
        # Even the shortest version of the CV, the last one tried, keeps them all.
        assert skill in source.rsplit("\\iffits\\else", 2)[1]


def cv_latex_source_of(text: str, match: dict) -> str:
    from cv_layout import prepare_structured_cv

    return cv_latex_source(prepare_structured_cv(text, job=JOB, match=match))


@pytest.mark.parametrize("lang", sorted(LETTER_LANGUAGES))
def test_the_sentence_with_ticked_skills_exists_in_every_language(lang):
    from i18n import t

    assert "Kubernetes" in t("letter.confirmed_skills", locale=lang, skills="Kubernetes")
    if lang != "fr":
        assert t("letter.confirmed_skills", locale=lang) != t("letter.confirmed_skills", locale="fr")


def test_projects_and_certifications_survive_the_text_format():
    cv = parse_adapted_cv(CV + "\n## PROJETS\n- Application de covoiturage\n")
    again = parse_adapted_cv(labeled_cv_text(cv))
    assert again.extras == cv.extras and again.extras["projects"] == ["Application de covoiturage"]


def test_text_cannot_become_a_latex_command():
    nasty = r"\input{/etc/passwd} \write18{id} 100% & $x^2$ #1 {a_b} ~ -- <<ok>> `` '' ,, |"
    text = _pdf_text("letter", f"Madame, Monsieur,\n\n{nasty}\n\nCordialement,", [])
    for part in (r"\input{/etc/passwd}", r"\write18{id}", "100% & $x^2$ #1 {a_b} ~ -- <<ok>>", "|"):
        assert part in text


def test_every_accepted_character_compiles():
    chars = "".join(sorted({*latex_engine._T1_CHARS, *latex_engine._ESCAPES, *latex_engine._REPLACEMENTS}))
    printable = "".join(map(chr, range(32, 127)))
    text = " ".join([*chars, printable, "日本 🚀 \x07 Ελλ Łukasz ﬁn"])
    pdf = compile_latex(fitted_page([rf"\noindent {tex_escape(text)}\par"], height_mm=290))
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert "Łukasz" in doc[0].get_text() and "🚀" not in doc[0].get_text()


def test_a_very_long_document_and_word_stay_inside_the_page():
    bullets = "\n".join(f"- Mission {i} " + "très détaillée " * 60 for i in range(6))
    jobs = "\n".join(f"POSTE: Poste {n}\nENTREPRISE: E{n}\nPERIODE: 20{n}\n{bullets}\n" for n in range(10, 22))
    match = honest_match(CV, JOB, MATCH, {}, [])
    _, pdf, _ = application_document(
        "cv", f"NOM: Jane\n\n## PROFIL\nhttps://{'x' * 300}\n\n## EXPERIENCE\n{jobs}", job=JOB, match=match
    )
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert doc.page_count == 1
        page = doc[0]
        assert all(page.rect.contains(pymupdf.Rect(word[:4])) for word in page.get_text("words"))


def test_a_missing_engine_is_a_readable_error(monkeypatch):
    monkeypatch.setattr(latex_engine.shutil, "which", lambda _name: None)
    with pytest.raises(LatexError, match="pdflatex is not installed"):
        compile_latex("")


def test_the_error_of_latex_never_quotes_the_document():
    with pytest.raises(LatexError) as error:
        compile_latex("\\documentclass{article}\\begin{document}secret \\nope\\end{document}")
    assert "Undefined control sequence" in str(error.value) and "secret" not in str(error.value)
