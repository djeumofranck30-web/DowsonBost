"""Sign-up with a name, an e-mail and a password, then the optional detailed profile."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from auth import get_user_by_id
from services.ats_match import build_candidate, evaluate
from services.candidate_profile import clean_background, company_view, load_background, text_fields

ACCOUNT = {"email": "jane@example.com", "password": "Secret123!"}
PLACE = {
    "selected_countries": ["France"],
    "admin_regions": ["Île-de-France"],
    "selected_departments": [{"code": "75", "name": "Paris", "region": "Île-de-France"}],
    "selected_cities": ["Paris"],
}
BACKGROUND = {
    "headline": "Technicienne support",
    "summary": "Écrivez-moi : jane@example.com ou 06 11 22 33 44, de 2019 - 2024.",
    "experiences": [
        {"title": "Technicienne", "company": "Acme", "start": "2018-01", "end": "2023-12", "description": "Support\nN2"},
        {"title": "Stage", "company": "Beta", "start": "2010", "end": "2015"},
    ],
    "education": [{"degree": "Diplôme d'établissement", "school": "Lycée X", "level": "bac2", "end": "2017"}],
    "skills": [{"name": "Linux", "level": "expert"}, {"name": "linux"}, {"name": "Jira", "level": "guru"}],
    "languages": [{"name": "English", "level": "c1"}, {"name": "Créole"}],
    "certifications": [{"name": "CACES R489", "year": "2022"}],
    "driving_licences": ["B", "Z"],
    "projects": [{"name": "Site", "url": "example.org"}],
    "links": {"linkedin": "linkedin.com/in/jane", "github": "javascript:alert(1)"},
    "available_from": "now",
    "hidden": ["education", "skills"],
}


@pytest.fixture()
def jane(sqlite_db):
    from api.main import app

    client = TestClient(app)
    created = client.post("/auth/register", json={**ACCOUNT, "full_name": "Jane Doe"})
    assert created.status_code == 200, created.text
    session = client.post("/auth/login", json=ACCOUNT).json()
    client.headers["Authorization"] = f"Bearer {session['access_token']}"
    client.user = session["user"]
    return client


def _save(client, code=200, **fields):
    answer = client.patch("/users/me", json={"full_name": "Jane Doe", **fields})
    assert answer.status_code == code, answer.text
    return answer.json()


def test_an_account_needs_no_search_but_an_analysis_does(jane) -> None:
    assert (jane.user["target_job_title"], jane.user["experience_level"], jane.user["admin_regions"]) == ("", "", [])
    refused = jane.post("/analysis-jobs", json={"cv_text": "Python " * 30})
    assert refused.status_code == 400 and "poste visé" in refused.json()["detail"]
    assert jane.post("/analysis-jobs/upload").status_code == 400
    for path in ("/me/workspace", "/me/today", "/company-offers", "/users/me/export"):
        assert jane.get(path).status_code == 200, path

    _save(jane, target_job_title="Technicienne support")
    assert jane.post("/analysis-jobs", json={"cv_text": "Python " * 30}).status_code == 400
    _save(jane, code=400, admin_regions=["Île-de-France"])  # a place that is started must be complete
    _save(jane, target_job_title="Technicienne support", experience_level="junior", **PLACE)
    assert jane.post("/analysis-jobs", json={"cv_text": "Python " * 30}).status_code == 200


def test_the_profile_is_saved_apart_from_the_search(jane) -> None:
    saved = _save(jane, background=BACKGROUND)["user"]
    assert [item["level"] for item in saved["background"]["skills"]] == ["expert", ""]
    assert saved["skills_text"] == "Linux, Jira"
    assert saved["experiences_text"].splitlines()[0] == "Technicienne, Acme (01/2018 - 12/2023) : Support N2"
    assert saved["portfolio_url"] == "https://linkedin.com/in/jane"
    assert _save(jane, target_job_title="Comptable")["user"]["background"] == saved["background"]
    assert jane.get("/users/me/export").json()["profile"]["background"]["headline"] == "Technicienne support"
    assert _save(jane, background={})["user"]["skills_text"] == ""


def test_older_text_fields_open_as_a_profile_and_lose_nothing() -> None:
    old = {
        "skills_text": "Python, SQL",
        "diplomas_text": "Master informatique\nLicence",
        "experiences_text": "2012 - 2024 : dev\nAvant : vente",
        "portfolio_url": "https://www.linkedin.com/in/jane",
    }
    assert text_fields(load_background("", old)) == old
    assert load_background("", old)["links"]["linkedin"]
    assert company_view(load_background("", old))["experiences"] == []
    assert load_background("not json", {}) == clean_background({})


def test_wrong_values_are_dropped() -> None:
    clean = clean_background(BACKGROUND)
    assert [item["name"] for item in clean["languages"]] == ["Anglais", "Créole"]
    assert clean["languages"][0]["level"] == "C1"
    assert clean["driving_licences"] == ["B"]
    assert clean["links"]["github"] == ""
    assert clean["hidden"] == ["education"]
    assert clean_background({"skills": "x", "experiences": [None, {}], "available_from": "soon"}) == clean_background(None)
    assert len(clean_background({"skills": [{"name": f"s{n}"} for n in range(500)]})["skills"]) == 60


def test_companies_see_no_contact_nor_what_is_hidden() -> None:
    view = company_view(clean_background(BACKGROUND))
    text = json.dumps(view, ensure_ascii=False)
    for secret in ("jane@example.com", "06 11", "linkedin", "example.org", "Acme", "Lycée X", "hidden"):
        assert secret not in text
    assert "2019 - 2024" in view["summary"]
    assert view["education"] == []
    shown = company_view(clean_background({**BACKGROUND, "show_employers": True, "available_from": "2027-01-15"}))
    assert shown["experiences"][0]["company"] == "Acme"
    assert shown["available_from"] == "2027-01-15"


def test_the_match_reads_the_profile() -> None:
    background = clean_background(BACKGROUND)
    candidate = build_candidate({"background": background, **text_fields(background)})
    assert candidate["years"][0] == 6  # the internship does not count
    assert candidate["diploma"] == "bac2"
    assert "Anglais" in candidate["languages"]
    match = evaluate({"required_skills": ["CACES R489", "Permis B", "Linux"], "contract_type": "CDD"}, candidate)
    assert match["missing"] == [] and "contract" not in match["failed"]


def test_letters_use_languages_and_certifications() -> None:
    from document_generation import _profile_facts_block, skills_to_confirm

    background = clean_background(BACKGROUND)
    facts = _profile_facts_block({"background": background, **text_fields(background)})
    assert "Anglais C1" in facts and "CACES R489 (2022) ; Permis B" in facts
    match = {"analyse_competences": {"offre_obligatoires": ["CACES R489", "Kubernetes"]}}
    assert skills_to_confirm("", match, {"background": background}) == ["Kubernetes"]


TEXT = "Jane Doe - Technicienne support junior. Linux, Active Directory, gestion des incidents."
ANSWER = {
    "metier": "Technicienne support",
    "niveau_experience": "junior",
    "skills": [{"name": "Linux"}],
    "age": 31,
    "hidden": ["summary"],
}


def _docx(text: str = TEXT) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )
    return buffer.getvalue()


@pytest.fixture()
def read_cv(jane, monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(
        "services.cv_background.call_llm", lambda _system, text, **_: asked.append(text) or json.dumps(ANSWER)
    )

    def send(data: bytes | None = None):
        return jane.post("/me/background/from-cv", files={"file": ("cv", data or _docx())})

    send.asked = asked
    return send


def test_the_cv_gives_a_draft_and_saves_nothing(jane, read_cv) -> None:
    found = read_cv().json()
    assert (found["target_job_title"], found["experience_level"]) == ("Technicienne support", "junior")
    assert found["background"] == clean_background({"skills": [{"name": "Linux"}]})
    assert get_user_by_id(jane.user["id"])["background"] == clean_background({})


def test_the_cv_of_the_last_analysis_can_be_read(jane, read_cv) -> None:
    from persistence import upsert_active_cv_document

    assert jane.post("/me/background/from-cv").status_code == 400
    upsert_active_cv_document(jane.user["id"], "f1", TEXT, {})
    assert jane.post("/me/background/from-cv").status_code == 200
    assert TEXT in read_cv.asked[0]


def test_pdf_is_read_up_to_the_page_limit(read_cv, monkeypatch) -> None:
    import fitz

    document = fitz.open()
    for number in range(1, 5):
        document.new_page().insert_text((72, 72), f"Page {number} {TEXT}")
    monkeypatch.setattr("api.background.CV_PREFILL_MAX_PAGES", 2)
    assert read_cv(document.tobytes()).status_code == 200
    assert "Page 2" in read_cv.asked[0] and "Page 3" not in read_cv.asked[0]


def test_unusable_files_and_answers_are_explained(read_cv, monkeypatch) -> None:
    assert "PDF" in read_cv(b"\x89PNG\xff\xfe").json()["detail"]
    assert read_cv(_docx("court")).status_code == 400
    monkeypatch.setattr("services.cv_background.call_llm", lambda *_a, **_k: "désolé")
    assert read_cv().status_code == 502
    monkeypatch.setattr("api.background.ANALYSIS_JOB_MAX_PDF_BYTES", 10)
    assert "10 Mo" in read_cv().json()["detail"]


def test_readings_are_limited_per_candidate_and_in_total(read_cv, monkeypatch) -> None:
    monkeypatch.setattr("api.throttle.CV_PREFILL_MAX_PER_USER", 2)
    assert [read_cv().status_code for _ in range(3)] == [200, 200, 429]
    monkeypatch.setattr("api.throttle.CV_PREFILL_MAX_PER_USER", 100)
    monkeypatch.setattr("api.throttle.CV_PREFILL_MAX_TOTAL", 3)
    assert [read_cv().status_code for _ in range(2)] == [200, 429]
