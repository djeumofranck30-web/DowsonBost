"""CV read during sign-up: fills in the form, stores nothing, limited."""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient

import api.cv_prefill as prefill
from api.main import app
from auth import get_user_by_id

TEXT = "Jane Doe - Technicienne support junior. Linux, Active Directory, gestion des incidents."
FOUND = {
    "metier": "Technicienne support",
    "niveau_experience": "junior",
    "competences_techniques": ["Linux", "Active Directory"],
    "outils": ["Jira", "Linux"],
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
def read_cv(monkeypatch):
    monkeypatch.setattr(prefill, "extract_cv_profile", lambda _text: dict(FOUND))
    client = TestClient(app)
    return lambda data=None: client.post("/auth/read-cv", files={"pdf": ("cv", data or _docx())})


def test_fields_come_from_the_cv(read_cv) -> None:
    assert read_cv().json() == {
        "target_job_title": "Technicienne support",
        "experience_level": "junior",
        "skills_text": "Linux, Active Directory, Jira",
    }


def test_pdf_is_read_up_to_the_page_limit(read_cv, monkeypatch) -> None:
    import fitz

    document = fitz.open()
    for number in range(1, 5):
        document.new_page().insert_text((72, 72), f"Page {number} {TEXT}")
    seen: list[str] = []
    monkeypatch.setattr(prefill, "CV_PREFILL_MAX_PAGES", 2)
    monkeypatch.setattr(prefill, "extract_cv_profile", lambda text: seen.append(text) or dict(FOUND))
    assert read_cv(document.tobytes()).json()["experience_level"] == "junior"
    assert "Page 2" in seen[0] and "Page 3" not in seen[0]


@pytest.mark.parametrize(
    "answer", [{**FOUND, "_heuristic": True}, RuntimeError("no AI key")], ids=["guessed", "no-ai"]
)
def test_form_stays_empty_without_ai(read_cv, monkeypatch, answer) -> None:
    def extract(_text):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(prefill, "extract_cv_profile", extract)
    response = read_cv()
    assert response.status_code == 200
    assert set(response.json().values()) == {""}


def test_other_files_are_refused(read_cv, monkeypatch) -> None:
    assert read_cv(b"\x89PNG\xff\xfe").json()["detail"] == "unsupported_cv"
    monkeypatch.setattr(prefill, "ANALYSIS_JOB_MAX_PDF_BYTES", 10)
    assert read_cv().json()["detail"] == "pdf_too_large"


def test_readings_are_limited_per_visitor_and_in_total(read_cv, monkeypatch) -> None:
    monkeypatch.setattr("api.throttle.CV_PREFILL_MAX_PER_IP", 2)
    assert [read_cv().status_code for _ in range(3)] == [200, 200, 429]
    monkeypatch.setattr("api.throttle.CV_PREFILL_MAX_PER_IP", 100)
    monkeypatch.setattr("api.throttle.CV_PREFILL_MAX_TOTAL", 3)
    assert [read_cv().status_code for _ in range(2)] == [200, 429]


def test_skills_are_saved_with_the_account(sqlite_db) -> None:
    client = TestClient(app)
    account = {"email": "jane.cv@example.com", "password": "Secret123!"}
    created = client.post(
        "/auth/register",
        json={
            **account,
            "full_name": "Jane Doe",
            "target_job_title": "Technicienne support",
            "experience_level": "junior",
            "skills_text": "Linux,  Jira",
            "selected_countries": ["France"],
            "admin_regions": ["Île-de-France"],
            "selected_departments": [{"code": "75", "name": "Paris", "region": "Île-de-France"}],
            "selected_cities": ["Paris"],
        },
    )
    assert created.status_code == 200, created.text
    user = get_user_by_id(client.post("/auth/login", json=account).json()["user"]["id"])
    assert (user["skills_text"], user["experience_level"], user["email"]) == (
        "Linux, Jira", "junior", account["email"],
    )
