"""Search on the career sites, and the offers a candidate follows by hand."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from database import adapt_sql, connect
from persistence import best_open_offers
from services.admin import analysis_insights, platform_statistics
from services.data_retention import purge_old_data
from services.gdpr_export import export_user_data
from services.job_titles import compare_jobs
from services.offer_browse import title_matches
from services.offer_store import BOARD, replace_offers
from tests.test_company_api import OFFER, admin, approved, candidate, client, company  # noqa: F401 - fixtures
from tests.test_offer_store import board_offer

TODAY = datetime.now(timezone.utc)


def _published(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


@pytest.fixture()
def offers(approved, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OFFER_STORE_ENABLED", "1")
    replace_offers(
        "lever:colisee",
        BOARD,
        "Colisée",
        [
            {**board_offer("1", "Vendeur en magasin H/F", location="Lyon, France", published_at=_published(2)), "company": "Colisée", "contract_type": "CDI"},
            {**board_offer("2", "Vendeuse", location="Paris, France", published_at=_published(20)), "company": "Colisée", "contract_type": "CDD"},
            board_offer("3", "Vendeur", location="Bruxelles, Belgique", _country="be", published_at=_published(1)),
            board_offer("4", "Plombier", location="Lyon, France", published_at=_published(1)),
        ],
    )
    return approved("POST", "/company/offers", {**OFFER, "title": "Vendeur", "work_mode": "remote"})["id"]


def _found(answer) -> list:
    return [offer.get("url", "").rpartition("/")[2] or offer["id"] for offer in answer["offers"]]


@pytest.mark.parametrize(
    "query,found",
    [
        ("", ["ours"]),  # nothing asked: only the companies of DowsonBost
        ("place=lyon", []),
        ("title=vendeuse", ["ours", "1", "2"]),  # Belgium is not in the profile
        ("title=vendeur&place=bruxelles", ["3"]),  # but it can be asked for
        ("title=vendeur&place=rhone", ["1"]),
        ("title=vendeur&contract=CDD", ["2"]),
        ("title=vendeur&days=7", ["ours", "1"]),
        ("title=vendeur&work_mode=remote", ["ours"]),
        ("company=colisee", ["1", "2"]),
        ("title=vendeur&sort=score", ["ours", "1", "2"]),
        ("title=vendeur&page=2", []),
    ],
)
def test_search_on_the_career_sites(candidate, offers, query, found):  # noqa: F811
    answer = candidate("GET", f"/company-offers/all?{query}")
    assert _found(answer) == [offers if name == "ours" else name for name in found]


def test_best_scores_first(approved, candidate, offers):  # noqa: F811
    python = approved("POST", "/company/offers", OFFER)["id"]
    seller = approved("POST", "/company/offers", {**OFFER, "title": "Vendeur", "required_skills": ["Caisse"]})["id"]
    assert _found(candidate("GET", "/company-offers/all")) == [seller, python, offers]
    assert _found(candidate("GET", "/company-offers/all?sort=score"))[0] == python
    candidate("GET", "/company-offers/all?sort=x", code=422)


def _offer(candidate, number: str) -> dict:  # noqa: F811
    answer = candidate("GET", "/company-offers/all?title=vendeur")
    return next(offer for offer in answer["offers"] if offer.get("url", "").endswith(f"/{number}"))


def test_an_offer_from_elsewhere_is_kept_then_applied_to(candidate, offers):  # noqa: F811
    offer = _offer(candidate, "1")
    assert (offer["result_id"], offer["application_status"]) == (None, "")
    fields = {key: offer[key] for key in ("title", "company", "location", "url", "source", "contract_type", "published_at")}
    kept = candidate("POST", "/applications/tracked", {**fields, "status": "saved"})
    assert candidate("POST", "/applications/tracked", {**fields, "status": "saved"}) == kept
    assert _offer(candidate, "1")["application_status"] == "saved"
    (entry,) = candidate("GET", "/applications")["applications"]
    assert (entry["application_status"], entry["application_method"], entry["tracked"]) == ("saved", None, True)
    assert candidate("GET", "/applications/control-center")["applied"] == 0

    candidate("POST", "/applications/tracked", {**fields, "status": "applied"})
    candidate("POST", "/applications/tracked", {**fields, "status": "saved"})  # asked twice: still sent
    (entry,) = candidate("GET", "/applications")["applications"]
    assert (entry["result_id"], entry["application_status"], entry["application_method"]) == (kept["result_id"], "applied", "manual")
    assert candidate("GET", "/me/week")["sent"] == 1


def test_an_application_sent_elsewhere_is_followed_like_the_others(candidate):  # noqa: F811
    sent = {"title": "Caissier", "company": "Mairie", "applied_on": (date.today() - timedelta(days=10)).isoformat(), "notes": "Vue au forum"}
    number = candidate("POST", "/applications/tracked", sent)["result_id"]
    assert candidate("POST", "/applications/tracked", sent)["result_id"] == number
    (due,) = candidate("GET", "/applications/followups")["applications"]
    assert (due["job"]["title"], due["notes"]) == ("Caissier", "Vue au forum")
    assert candidate("GET", f"/results/{number}/followup")["message"]
    assert "Caissier" in candidate("GET", "/applications/csv")["csv"]
    assert [item["title"] for item in export_user_data(candidate.user)["applications"]] == ["Caissier"]
    candidate("PATCH", f"/applications/{number}", {"status": "interview", "notes": ""})
    assert candidate("GET", "/applications/control-center")["response_rate"] == 100
    candidate("DELETE", f"/applications/tracked/{number}")
    candidate("DELETE", f"/applications/tracked/{number}", code=404)
    assert candidate("GET", "/applications")["applications"] == []


@pytest.mark.parametrize("change", [{"title": " "}, {"url": "javascript:alert(1)"}, {"url": "ftp://a.b"}, {"status": "new"}])
def test_refused_entries(candidate, change):  # noqa: F811
    candidate("POST", "/applications/tracked", {"title": "Caissier", **change}, code=422)


def test_followed_offers_are_not_an_analysis(candidate, client):  # noqa: F811
    number = candidate("POST", "/applications/tracked", {"title": "Caissier", "status": "saved"})["result_id"]
    workspace = candidate("GET", "/me/workspace")
    assert workspace["analyses"] == []
    assert (workspace["control_center"]["found"], workspace["control_center"]["avg_score"]) == (0, 0)
    assert best_open_offers(int(candidate.user["id"])) == []
    assert analysis_insights()["recent_runs"] == []
    assert sum(day["value"] for day in platform_statistics()["series"]["analyses"]) == 0
    # Kept for as long as the candidate follows it.
    with connect() as conn:
        conn.execute(adapt_sql("UPDATE analyses SET created_at = ?"), ("2020-01-01T00:00:00+00:00",))
    purge_old_data()
    assert [entry["result_id"] for entry in candidate("GET", "/applications")["applications"]] == [number]


def test_nobody_touches_the_list_of_another(client, approved, candidate):  # noqa: F811
    number = candidate("POST", "/applications/tracked", {"title": "Caissier"})["result_id"]
    assert client.post("/applications/tracked", json={"title": "x"}).status_code == 401
    approved("POST", "/applications/tracked", {"title": "x"}, code=403)
    approved("DELETE", f"/applications/tracked/{number}", code=403)


@pytest.mark.parametrize(
    "left,right,relation",
    [
        # One word that starts jobs of every field names none of them.
        ("Assistante", "Vendeuse", "unknown"),
        ("Assistante 5554", "Chef de projet", "unknown"),
        ("Technicien", "Comptable", "unknown"),
        ("Chauffeur", "Conducteur livreur", "same"),
        ("Peintre", "Peintre en bâtiment", "same"),
        ("Vendeuse", "Conseiller de vente", "same"),
        ("Assistante administrative", "Vendeuse", "different"),
    ],
)
def test_words_too_general_are_not_a_job(left, right, relation):
    assert compare_jobs(left, right) == compare_jobs(right, left) == relation


@pytest.mark.parametrize(
    "title,wanted,fits",
    [
        ("Ingénieur industrialisation", "IA", False),
        ("Développeur IA (H/F)", "ia", True),
        ("Assistant administratif H/F", "assistante administrative", True),
        ("Aide-soignant", "soignant", True),
        ("Développeur C++ (H/F)", "c++", True),
        ("Assistante", "vendeuse", False),
    ],
)
def test_titles_found(title, wanted, fits):
    assert title_matches(title, wanted) is fits


def test_a_followed_offer_is_applied_to_by_email(candidate, offers, monkeypatch):  # noqa: F811
    """Its text is read when the letter is asked for, and the missing skills are asked as elsewhere."""
    import api.applying as applying
    import job_providers
    import services.match_details as match_details
    from persistence import get_analysis_result, save_result_recruiter_email, upsert_active_cv_document

    user_id = int(candidate.user["id"])
    upsert_active_cv_document(user_id, "f", "Vendeur, caisse")
    read: list[str] = []

    def add_details(found):
        for job, url in found:
            read.append(url)
            job["description"] = "Vente en magasin. Permis B."

    monkeypatch.setattr(job_providers, "_add_board_details", add_details)
    report = {"score_correspondance": 71, "analyse_competences": {"presentes": ["Caisse"], "offre_technos": ["Caisse", "Permis B"]}}
    seen: list[dict] = []
    monkeypatch.setattr(match_details, "match_cv_to_job", lambda _cv, job, **_k: seen.append(job) or report)
    offer = _offer(candidate, "1")
    number = candidate("POST", "/applications/tracked", {key: offer[key] for key in ("title", "company", "url")} | {"status": "saved"})["result_id"]

    assert candidate("POST", f"/results/{number}/skills")["to_confirm"] == ["Permis B"]
    candidate("POST", f"/results/{number}/skills")
    assert len(read) == len(seen) == 1 and seen[0]["description"].startswith("Vente")
    (entry,) = candidate("GET", "/applications")["applications"]
    assert (entry["score"], entry["match"]["score_pending"]) == (71, False)

    monkeypatch.setattr(applying, "ensure_application_documents", lambda *a, **k: ("Lettre", "CV"))
    candidate("POST", f"/results/{number}/documents/generate", {"confirmed_skills": []})
    save_result_recruiter_email(user_id, number, "rh@colisee.fr", "listing")
    sent: list[str] = []
    monkeypatch.setattr(
        applying, "submit_application_automatically",
        lambda *a, **k: sent.append(k["recipient"]) or {"success": True, "method": "email", "apply_email": k["recipient"]},
    )
    screen = {"cover_letter_text": "Lettre", "adapted_cv_text": "CV", "to_email": "rh@colisee.fr"}
    assert candidate("POST", f"/results/{number}/apply", screen)["success"]
    candidate("POST", f"/results/{number}/apply", screen, code=409)
    assert sent == ["rh@colisee.fr"]
    stored = get_analysis_result(user_id, number)
    assert (stored["application_status"], stored["application_method"]) == ("applied", "auto_email")


def test_the_text_read_on_the_page_goes_with_the_offer(candidate):  # noqa: F811
    from api.applying import _load

    offer = {"title": "Serveuse", "url": "https://site.example/3", "description": " Servir en salle. ", "status": "saved"}
    kept = candidate("POST", "/applications/tracked", offer)
    result, *_ = _load(candidate.user, kept["result_id"])
    assert result["job"]["description"] == "Servir en salle."
    assert result["match"]["details_pending"]
    candidate("POST", "/applications/tracked", {**offer, "description": "x" * 20001}, code=422)
