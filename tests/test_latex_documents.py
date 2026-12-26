"""CVs and cover letters are written in LaTeX, with every skill the candidate ticked."""

from __future__ import annotations

import unicodedata

import pymupdf
import pytest

import latex_engine
from cv_layout import (
    ExperienceEntry,
    StructuredCV,
    application_document,
    cover_letter_latex_source,
    cv_latex_source,
    labeled_cv_text,
    parse_adapted_cv,
)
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
    text = " ".join([*chars, printable, "🚀 \x07 Łukasz ﬁn"])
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


ALPHABETS = {
    "ar": ("محللة بيانات", "السيدة، السيد،", "أقدم لكم ترشيحي لهذه الوظيفة (قسم المبيعات) في فريق Python."),
    "he": ("אנליסטית נתונים", "שלום רב,", "אני מגישה מועמדות למשרה (מחלקת מכירות) בצוות Python."),
    "zh": ("数据分析师", "尊敬的先生/女士：", "我谨此申请贵公司的职位（销售部），我有八年Python经验。" * 6),
    "ja": ("データアナリスト", "採用ご担当者様", "貴社の求人に応募いたします。"),
    "el": ("Αναλύτρια δεδομένων", "Αξιότιμοι κύριοι,", "Υποβάλλω την υποψηφιότητά μου για τη θέση."),
    "ru": ("Аналитик данных", "Уважаемые господа,", "Предлагаю свою кандидатуру на эту должность."),
    "hi": ("डेटा विश्लेषक", "महोदय,", "मैं इस पद के लिए आवेदन करती हूँ।"),
    "vi": ("Chuyên viên phân tích dữ liệu", "Kính gửi Quý công ty,", "Tôi xin ứng tuyển vào vị trí này."),
}
# PDF readers give Arabic and Hebrew in the order of the page: only the fonts are checked.
FONTS = {"ar": "NotoSansArabic", "he": "NotoSansHebrew"}


@pytest.mark.parametrize("lang", ALPHABETS)
def test_letters_and_cvs_print_every_alphabet(lang):
    title, greeting, body = ALPHABETS[lang]
    letter = f"{title}\n\n{greeting}\n\n{body}\n\n{title}"
    cv = StructuredCV(
        name=title,
        profile=body,
        skills=["Python", title],
        experiences=[ExperienceEntry(title=title, company="Acme", period="2019 - 2024", bullets=[body])],
        language=lang,
    )
    for source in (cover_letter_latex_source(letter, job=JOB), cv_latex_source(cv)):
        with pymupdf.open(stream=compile_latex(source), filetype="pdf") as doc:
            assert doc.page_count == 1
            page = doc[0]
            text = unicodedata.normalize("NFC", page.get_text())
            assert "?" not in text
            if font := FONTS.get(lang):
                assert any(font in used[3] for used in page.get_fonts())
            elif lang != "hi":
                # This reader misses the space after some accents.
                assert title.replace(" ", "") in text.replace(" ", "")
            assert all(page.rect.contains(pymupdf.Rect(word[:4])) for word in page.get_text("words"))


def test_arabic_reads_from_the_right():
    title, greeting, body = ALPHABETS["ar"]
    source = cover_letter_latex_source(f"{title}\n\n{greeting}\n\n{body}", job=JOB)
    with pymupdf.open(stream=compile_latex(source), filetype="pdf") as doc:
        words = {word[4]: word for word in doc[0].get_text("words")}
        # The greeting is a short line: it starts on the right of the page.
        lines = [block for block in doc[0].get_text("blocks") if block[2] - block[0] < 200]
        assert "Python" in " ".join(words)
        assert any(block[0] > 350 for block in lines)


def test_brackets_and_latin_words_inside_arabic():
    with latex_engine.reading_direction("محللة بيانات"):
        # A bracket is turned; the Latin words keep their own order.
        assert tex_escape("(مبيعات)") == r"){\scriptarabic مبيعات}("
        assert tex_escape("Power BI (C1)") == r"\lefttoright{Power BI (C1)}"
        assert tex_escape("Tableau (12 لوحة)") == r"\lefttoright{Tableau} )\lefttoright{12} {\scriptarabic لوحة}("
    assert tex_escape("Data (مبيعات)") == r"Data (\righttoleft{{\scriptarabic مبيعات}})"


def test_french_stays_with_pdflatex():
    assert r"\TeXXeTstate" not in cv_latex_source(StructuredCV(name="Élodie Œuvrard"))
    assert r"\TeXXeTstate" in cv_latex_source(StructuredCV(name="Анна"))


SOBER = [("classic", "navy"), ("modern", "burgundy")]


@pytest.mark.parametrize(("model", "color"), SOBER)
def test_sober_models_keep_the_text_in_reading_order(model, color):
    profile = {"full_name": "Jane Doe", "cv_template": model, "cv_color": color}
    text = _pdf_text("cv", CV, [], profile)
    parts = ["Jane Doe", "COMPÉTENCES", "Python", "EXPÉRIENCE", "Développeuse", "Beta", "2020 - 2024", "Conception"]
    positions = [text.index(part, text.index("COMPÉTENCES") if index > 1 else 0) for index, part in enumerate(parts)]
    assert positions == sorted(positions)
    letter = _pdf_text("letter", LETTER, [], profile)
    assert letter.index("Jane Doe") < letter.index("Objet") < letter.index("Cordialement")


@pytest.mark.parametrize(("model", "color"), SOBER)
def test_sober_models_have_no_coloured_background(model, color):
    for kind, text in (("cv", CV), ("letter", LETTER)):
        profile = {"full_name": "Jane Doe", "cv_template": model, "cv_color": color}
        _, pdf, _ = application_document(kind, text, job=JOB, user_profile=profile, original_cv=CV)
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            # Nothing but thin lines.
            assert all(min(shape["rect"].width, shape["rect"].height) < 2 for shape in doc[0].get_drawings())


@pytest.mark.parametrize("model", ["modern", "profession"])
@pytest.mark.parametrize("lang", ALPHABETS)
def test_other_models_print_every_alphabet(model, lang):
    title, greeting, body = ALPHABETS[lang]
    job = ExperienceEntry(title=title, company="Acme", period="2019 - 2024", bullets=[body])
    cv = StructuredCV(
        name=title, profile=body, skills=["Python", title], experiences=[job], language=lang, model=model, color="green"
    )
    letter = cover_letter_latex_source(
        f"{title}\n\n{greeting}\n\n{body}", job=JOB, user_profile={"full_name": title, "cv_template": model}
    )
    for source in (cv_latex_source(cv), letter):
        with pymupdf.open(stream=compile_latex(source), filetype="pdf") as doc:
            page = doc[0]
            text = unicodedata.normalize("NFC", page.get_text())
            assert "?" not in text
            if lang not in (*FONTS, "hi"):
                assert title.replace(" ", "") in text.replace(" ", "")
            assert all(page.rect.contains(pymupdf.Rect(word[:4])) for word in page.get_text("words"))


def test_the_usual_look_is_the_classic_one_in_navy():
    def source(**look):
        return cv_latex_source(StructuredCV(name="Jane", skills=["Python"], **look))

    assert source() == source(model="classic", color="navy") == source(model="fancy", color="pink")
    # The look of the profession has its own colours.
    assert source(model="profession") == source(model="profession", color="green") != source()
