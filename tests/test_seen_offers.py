"""Offers already seen, dealt with or dismissed; home page; documents to download."""

from __future__ import annotations

import io
import zipfile

import pytest

import services.pipeline as pipeline
from persistence import (
    list_dashboard_results,
    offers_set_aside,
    record_application,
    save_analysis,
    update_application_status,
)
from services.cv_import import extract_docx_text
from test_applying_api import _setup


def _save(user, *jobs):
    """New analysis; returns its rows by title."""
    results = [
        {"job": {"company": "Acme", "location": "Paris", **job}, "match": {"score_correspondance": score}}
        for job, score in jobs
    ]
    analysis_id = save_analysis(
        int(user["id"]),
        {"cv_text": "CV", "criteria": {}, "user_profile": {}, "target_job_title": "Dev", "results": results},
        cv_fingerprint="fp",
    )
    return {row["job"]["title"]: row for row in list_dashboard_results(int(user["id"]), analysis_id=analysis_id)}


def _job(title, link="1"):
    return {"title": title, "url": f"https://jobs.example.com/{title}?track={link}"}


def test_an_offer_seen_before_is_marked_even_with_another_link(sqlite_db):
    _, user, _ = _setup("seen@example.com")
    first = _save(user, (_job("Python"), 80))
    assert first["Python"]["job"]["already_seen"] is False
    second = _save(user, (_job("Python", "2"), 80), (_job("Java"), 70))
    assert second["Python"]["job"]["already_seen"] is True
    assert second["Java"]["job"]["already_seen"] is False


def test_an_offer_kept_to_apply_stays_so_in_the_next_analysis(sqlite_db):
    _, user, _ = _setup("saved@example.com")
    first = _save(user, (_job("Python"), 80))
    update_application_status(int(user["id"]), first["Python"]["result_id"], "saved")
    assert _save(user, (_job("Python", "2"), 80))["Python"]["application_status"] == "saved"


def test_home_shows_the_best_open_offers_once(sqlite_db):
    client, user, _ = _setup("home@example.com")
    uid = int(user["id"])
    rows = _save(user, *((_job(f"Dev {n}"), 60 + n) for n in range(9)))
    update_application_status(uid, rows["Dev 8"]["result_id"], "archived")
    record_application(uid, rows["Dev 7"]["result_id"], "manual")
    _save(user, *((_job(f"Dev {n}", "2"), 60 + n) for n in range(9)))  # same offers, again

    today = client.get("/me/today").json()
    # "Dev" (80) comes from the account set-up.
    assert [o["job"]["title"] for o in today["offers"]] == ["Dev", "Dev 6", "Dev 5", "Dev 4", "Dev 3"]
    assert today["followups"] == []


def test_home_forgets_old_offers_and_lists_followups(sqlite_db):
    from database import connect

    client, user, result_id = _setup("old@example.com")
    record_application(int(user["id"]), result_id, "manual")
    _save(user, (_job("Vieux"), 90))
    with connect() as conn:
        conn.execute("UPDATE analyses SET created_at = '2020-01-01T00:00:00+00:00'")
        conn.execute("UPDATE analysis_results SET status_updated_at = '2020-01-01T00:00:00+00:00'")
    today = client.get("/me/today").json()
    assert today["offers"] == []
    assert [f["result_id"] for f in today["followups"]] == [result_id]


@pytest.fixture()
def search(monkeypatch):
    """The real pipeline up to the scoring, with a fake job board."""
    found: list[dict] = []
    scored: list[str] = []
    monkeypatch.setattr(pipeline, "_criteria_for", lambda *_: {"mots_cles": ["Python"]})
    monkeypatch.setattr(pipeline, "_search_plan_for", lambda *_: {})
    monkeypatch.setattr(pipeline, "cached_search_jobs", lambda *_a, **_k: {"jobs": list(found)})
    monkeypatch.setattr(pipeline, "apply_strict_job_filters", lambda jobs, *_a, **_k: (list(jobs), {}))

    monkeypatch.setattr(pipeline, "prefetch_recruiter_emails_for_results", lambda results, *_a, **_k: results)

    def fake_scoring(jobs, *_args, **_kwargs):
        scored.extend(job["title"] for job in jobs)
        return [{"job": job, "match": {"score_correspondance": 70}} for job in jobs], False

    monkeypatch.setattr(pipeline, "build_matching_results", fake_scoring)
    return found, scored


@pytest.mark.parametrize("status", ["applied", "interview", "offer", "rejected", "archived"])
def test_a_handled_offer_is_not_scored_again(sqlite_db, search, status):
    found, scored = search
    _, user, _ = _setup("again@example.com")
    first = _save(user, (_job("Python"), 80), (_job("Java"), 70))
    update_application_status(int(user["id"]), first["Python"]["result_id"], status)

    found[:] = [{**_job(t, "2"), "company": "Acme", "location": "Paris"} for t in ("Python", "Java")]
    analysis, _ = pipeline.run_cv_analysis_pipeline(None, "wttj", user, cv_text_override="CV " * 40)
    assert analysis
    assert scored == ["Java"]

    found[:] = found[:1]
    analysis, notices = pipeline.run_cv_analysis_pipeline(None, "wttj", user, cv_text_override="CV " * 40)
    assert analysis is None
    assert "Aucune nouvelle offre" in notices[0]["text"]


def test_documents_download_as_pdf(sqlite_db):
    import pymupdf

    client, _, result_id = _setup("pdf@example.com")

    def text_of(kind, text):
        response = client.post(f"/results/{result_id}/documents/pdf", json={"kind": kind, "text": text})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert ".pdf" in response.headers["content-disposition"]
        with pymupdf.open(stream=response.content, filetype="pdf") as doc:
            return " ".join(" ".join(page.get_text() for page in doc).split())

    letter = text_of("letter", "Objet : Dev\n\nMadame, Monsieur,\n\nMa phrase modifiée à l'écran.\n\nCordialement,\nJane Doe")
    assert "Ma phrase modifiée" in letter and "Jane Doe" in letter
    assert "Jane Doe" in text_of("cv", "NOM: Jane Doe\nTITRE: Développeuse\n## COMPÉTENCES\n- Python\n- Django")

    url = f"/results/{result_id}/documents/pdf"
    assert client.post(url, json={"kind": "autre", "text": "x"}).status_code == 422
    other, _, _ = _setup("intrus@example.com")
    assert other.post(url, json={"kind": "letter", "text": "x"}).status_code == 404


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'


def _docx(body: str, header: str = "") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        if header:
            archive.writestr("word/header1.xml", f"<w:hdr {W}>{header}</w:hdr>")
    return buffer.getvalue()


def _p(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def test_word_cv_reads_header_tables_and_text_boxes_once():
    box = f"<w:txbxContent>{_p('Compétences Python')}</w:txbxContent>"
    body = (
        f"<w:p><w:r><w:t>Expérience</w:t><w:tab/><w:t>2024</w:t></w:r>"
        f"<w:r><mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r></w:p>"
        f"<w:tbl><w:tr><w:tc>{_p('Master informatique')}</w:tc></w:tr></w:tbl>"
    )
    text = extract_docx_text(_docx(body, _p("Jane Doe jane@example.com")))
    for expected in ("Jane Doe", "Expérience 2024", "Compétences Python", "Master informatique"):
        assert text.count(expected) == 1, text


def test_upload_accepts_word_and_refuses_unknown_files(sqlite_db):
    client, _, _ = _setup("word@example.com")

    def upload(name, data):
        return client.post("/analysis-jobs/upload", files={"pdf": (name, data)})

    old_word = upload("cv.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\xff" * 100)
    assert (old_word.status_code, old_word.json()["detail"]) == (400, "unsupported_cv")
    assert upload("cv.docx", _docx(_p("Jane Doe"))).status_code == 200


def _found(*titles):
    return [{**_job(title, "2"), "company": "Acme", "location": "Paris"} for title in titles]


def test_new_offers_come_before_those_already_seen(sqlite_db):
    """The places are limited: seen offers only take the ones left, those to apply to keep theirs."""
    _, user, _ = _setup("places@example.com")
    uid = int(user["id"])
    first = _save(user, (_job("Développeur Python Django"), 90), (_job("Développeur Python Flask"), 80))
    update_application_status(uid, first["Développeur Python Flask"]["result_id"], "saved")
    jobs = _found("Développeur Python Django", "Développeur Python Flask", "Développeur Python", "Comptable")

    def ranked(top_n):
        kept = pipeline.rank_jobs_for_cv(
            jobs, "", ["django"], top_n=top_n, target_job_title="Développeur Python", set_aside=offers_set_aside(uid)
        )
        return [job["title"] for job in kept]

    assert set(ranked(2)) == {"Développeur Python Flask", "Développeur Python"}
    # Then the seen one, before a new offer for another job.
    assert ranked(4)[2:] == ["Développeur Python Django", "Comptable"]


def test_the_analysis_and_its_search_know_the_offers_already_seen(sqlite_db, search, monkeypatch):
    from services import job_search

    found, _scored = search
    _, user, _ = _setup("relaunch@example.com")
    _save(user, (_job("Python"), 80))
    found[:] = _found("Python", "Java")
    monkeypatch.setattr(job_search, "apply_strict_job_filters", lambda jobs, *_a, **_k: (list(jobs), {}))
    counted: list[int] = []
    asked: list[list[bool]] = []

    def fake_search(*_args, **_kwargs):
        counted.append(job_search._profile_match_count(found, {}))
        return {"jobs": list(found)}

    def fake_scoring(jobs, *_args, set_aside, **_kwargs):
        asked.append([set_aside(job) for job in jobs])
        return [{"job": job, "match": {"score_correspondance": 70}} for job in jobs], False

    monkeypatch.setattr(pipeline, "cached_search_jobs", fake_search)
    monkeypatch.setattr(pipeline, "build_matching_results", fake_scoring)
    assert pipeline.run_cv_analysis_pipeline(None, "wttj", user, cv_text_override="CV " * 40)[0]
    assert counted == [1] and asked == [[True, False]]
    assert job_search._profile_match_count(found, {}) == 2  # only during the analysis


def test_the_first_ranking_of_an_analysis_is_not_an_earlier_one(sqlite_db):
    from persistence import init_persistence_tables
    from services.analysis_queue import claim_next_analysis_job, enqueue_analysis_job
    from services.live_results import LiveResults

    _, user, _ = _setup("live@example.com")
    init_persistence_tables()
    enqueue_analysis_job(
        int(user["id"]), {}, job_provider="all", analysis_depth="standard", cv_fingerprint="f", cv_text="CV"
    )
    live = LiveResults(claim_next_analysis_job())
    offer = _found("Python")[0]
    assert live.open({"cv_text": "CV", "criteria": {}, "user_profile": {}, "target_job_title": "Dev"}, [offer])
    assert not live.set_aside()(offer)
    assert offers_set_aside(int(user["id"]))(offer)


def test_a_company_shows_its_new_offers_first():
    from job_providers import DIRECT_ATS_PER_BOARD, _select_board_jobs

    jobs = [{"title": "Python", "url": f"https://e.com/{n}", "location": "Paris"} for n in range(12)]
    seen = {job["url"] for job in jobs[:10]}
    kept = _select_board_jobs(jobs, "Python", "", None, None, lambda job: job["url"] in seen)
    assert [job["url"][-2:].strip("/") for job in kept[:3]] == ["10", "11", "0"]
    assert len(kept) == DIRECT_ATS_PER_BOARD
