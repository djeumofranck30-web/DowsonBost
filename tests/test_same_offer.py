"""The same offer on several sites is shown once, and two different offers never become one."""

from __future__ import annotations

import pytest

from job_filters import apply_strict_job_filters
from persistence import SeenOffers, already_applied_to_offer, list_dashboard_results, record_application, save_analysis
from same_offer import group_same_offers

CAREER = "Site carrière entreprise"
TEXT = "Accueil des clients du magasin, conseil technique, mise en rayon, gestion des stocks et encaissement. " * 5
OTHER_TEXT = "Pilotage budgétaire annuel, négociation fournisseurs, reporting mensuel auprès de la direction régionale. " * 5


def offer(source: str, **fields) -> dict:
    return {
        "title": "Vendeur (H/F)",
        "company": "Decathlon",
        "location": "Bordeaux, France",
        "url": f"https://{source.split()[0].lower()}.test/{fields.get('n', 1)}",
        "description": TEXT,
        "contract_type": "CDI",
        "source": source,
        "published_at": "",
        **fields,
    }


def test_the_link_of_the_employer_is_kept_with_the_other_sites() -> None:
    (job,) = group_same_offers(
        [
            offer("Adzuna", title="Vendeur/Vendeuse", description=TEXT[:350], published_at="2026-12-20"),
            offer("France Travail", company="DECATHLON FRANCE", title="VENDEUR H/F", location="Bordeaux, 33000, France"),
            offer(CAREER, location="Bordeaux, Nouvelle-Aquitaine, France"),
        ]
    )
    assert job["url"] == "https://site.test/1"
    assert [copy["source"] for copy in job["other_sources"]] == ["France Travail", "Adzuna"]
    assert job["published_at"] == "2026-12-20"  # the site of the employer did not tell


@pytest.mark.parametrize(
    "fields",
    [
        {"title": "Vendeur cycles"},
        {"company": "Go Sport"},
        {"company": "N/A"},
        {"location": "Lyon, France"},
        {"contract_type": "CDD"},
        {"description": OTHER_TEXT},
    ],
)
def test_a_doubt_keeps_both(fields) -> None:
    known = offer(CAREER, **({"company": "N/A"} if fields.get("company") == "N/A" else {}))
    assert len(group_same_offers([known, offer("France Travail", **fields)])) == 2


def test_languages_and_states_stay_apart() -> None:
    names = [offer(CAREER, title="Développeur C++"), offer("Adzuna", title="Développeur C#")]
    places = [offer(CAREER, location="California - Los Angeles"), offer("Adzuna", location="California - San Francisco")]
    assert len(group_same_offers(names)) == len(group_same_offers(places)) == 2


def test_two_posts_of_one_site_are_only_joined_word_for_word() -> None:
    two = [offer("France Travail", n=1), offer("France Travail", n=2, description=TEXT + "Rayon cycles.")]
    assert len(group_same_offers(two)) == 2
    assert len(group_same_offers([offer(CAREER, n=1), offer(CAREER, n=2)])) == 1
    # Each copy joins the post it looks like, so no post is hidden.
    careers = [offer(CAREER, n=1), offer(CAREER, n=2, description=TEXT + "Rayon cycles.")]
    assert len(group_same_offers([*careers, *two])) == 2


def test_the_filters_count_the_duplicates() -> None:
    profile = {"contract_type": "CDI", "selected_countries": ["France"], "experience_level": "confirme"}
    kept, stats = apply_strict_job_filters([offer(CAREER), offer("France Travail")], profile)
    assert (len(kept), stats["kept"], stats["duplicates"]) == (1, 1, 1)


def test_an_offer_handled_on_one_site_is_known_on_the_others(sqlite_db) -> None:
    from tests.test_applying_api import _setup

    _client, user, _ = _setup("twice@example.com")
    user_id = int(user["id"])
    (job,) = group_same_offers([offer(CAREER), offer("France Travail", company="Decathlon France")])
    analysis_id = save_analysis(
        user_id, {"cv_text": "CV", "results": [{"job": job, "match": {"score_correspondance": 80}}]}, cv_fingerprint="x"
    )
    (row,) = list_dashboard_results(user_id, analysis_id=analysis_id)
    assert row["job"]["other_sources"] == [{"source": "France Travail", "url": "https://france.test/1"}]
    record_application(user_id, row["result_id"], "manual")

    copy = offer("Adzuna", title="Vendeur F/H", company="DECATHLON", location="33000 Bordeaux")
    assert copy in SeenOffers(user_id, ("applied",))
    assert offer("Adzuna", location="Lyon") not in SeenOffers(user_id, ("applied",))
    assert already_applied_to_offer(user_id, offer("France Travail"))
    assert not already_applied_to_offer(user_id, offer("France Travail", n=9))
