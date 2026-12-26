"""Collect in advance the offers the analyses will need (see services/offer_store.py)."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

from config import get_secret
from constants import OFFER_COLLECT_EVERY_HOURS, OFFER_STORE_MAX_OFFERS
from database import connect
from france_travail import collect_offers, search_key, search_words
from job_filters import enrich_search_query, parse_contracts, search_contracts
from job_providers import has_official_france_travail, provider_secrets_from_getter, whole_boards
from observability import get_logger
from persistence import init_persistence_tables
from services.offer_store import (
    BOARD,
    SEARCH,
    collected_since,
    count_offers,
    purge_offers,
    register_search,
    replace_offers,
    searches_to_collect,
    store_enabled,
)

logger = get_logger(__name__)

# Few at a time: the server also runs the analyses, and the boards are public services.
BOARD_WORKERS = 2


def _max_offers() -> int:
    try:
        return int(os.getenv("OFFER_STORE_MAX_OFFERS", "") or OFFER_STORE_MAX_OFFERS)
    except ValueError:
        return OFFER_STORE_MAX_OFFERS


def _collect_boards(recent: set[str]) -> int:
    due = [board for board in whole_boards() if board[0] not in recent]

    def _collect(board) -> int:
        source, company, fetch = board
        try:
            jobs = fetch()
            # No offer at all usually means that the board did not answer: what it
            # showed before is kept until it is too old.
            if jobs:
                replace_offers(source, BOARD, company, jobs)
                return 1
        except Exception:  # noqa: BLE001 — one board must not stop the others
            logger.warning("Board of %s not collected", company, exc_info=True)
        return 0

    with ThreadPoolExecutor(max_workers=BOARD_WORKERS) as executor:
        return sum(executor.map(_collect, due))


def _register_candidate_titles() -> None:
    """The title of every candidate, so that even a first analysis finds its offers ready."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT target_job_title, contract_type, other_contracts FROM users
            WHERE target_job_title <> '' AND country = 'France'
            """
        ).fetchall()
    for row in rows:
        profile = {
            "contract_type": row["contract_type"], "contract_types": parse_contracts(row["other_contracts"]),
        }
        for contract in search_contracts(profile):
            words = search_words(enrich_search_query(str(row["target_job_title"]), profile, contract), contract)
            if words:
                register_search(search_key(words), " ".join(words))


def _collect_searches(recent: set[str], client_id: str, client_secret: str) -> int:
    _register_candidate_titles()
    collected = 0
    for source, query in searches_to_collect():
        if source in recent:
            continue
        if count_offers() >= _max_offers():
            logger.warning("Offer store full: the searches used least are asked live")
            break
        try:
            jobs, complete = collect_offers(query.split(), client_id, client_secret)
        except Exception:  # noqa: BLE001 — keys refused or service down: the next run tries again
            logger.warning("France Travail collection stopped", exc_info=True)
            break
        replace_offers(source, SEARCH, query, jobs, complete=complete)
        collected += 1
    return collected


def run_due_offer_collection() -> dict[str, int]:
    """Collect every source older than ``OFFER_COLLECT_EVERY_HOURS``."""
    if not store_enabled():
        return {}
    init_persistence_tables()
    recent = collected_since(OFFER_COLLECT_EVERY_HOURS)
    counts = {"boards": _collect_boards(recent), "searches": 0}
    secrets = provider_secrets_from_getter(get_secret)
    if has_official_france_travail(secrets):
        counts["searches"] = _collect_searches(
            recent, secrets["france_travail_client_id"], secrets["france_travail_client_secret"]
        )
    counts["closed"] = purge_offers()
    counts["offers"] = count_offers()
    return counts
