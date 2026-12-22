"""List the companies of ``company_boards.py`` whose offers can no longer be read.

    python scripts/check_company_boards.py
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from company_boards import GREENHOUSE_BOARDS, LEVER_BOARDS, SMARTRECRUITERS_BOARDS  # noqa: E402

ADDRESSES = (
    ("https://boards-api.greenhouse.io/v1/boards/{}/jobs", GREENHOUSE_BOARDS),
    ("https://api.lever.co/v0/postings/{}?mode=json", LEVER_BOARDS),
    ("https://api.smartrecruiters.com/v1/companies/{}/postings?limit=1", SMARTRECRUITERS_BOARDS),
)


def count_offers(address: str) -> int | str:
    """Number of offers, or what went wrong."""
    try:
        response = requests.get(address, timeout=20)
        if not response.ok:
            return f"erreur {response.status_code}"
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        return type(exc).__name__
    if isinstance(payload, list):
        return len(payload)
    return int(payload.get("totalFound", len(payload.get("jobs") or [])))


def main() -> int:
    boards = [(name, url.format(ident)) for url, rows in ADDRESSES for ident, name in rows]
    with ThreadPoolExecutor(max_workers=8) as executor:
        counts = list(executor.map(count_offers, (address for _name, address in boards)))
    broken = 0
    for (name, address), count in zip(boards, counts, strict=True):
        if not isinstance(count, int) or count == 0:
            broken += 1
            print(f"À CORRIGER  {name} : {'aucune offre' if count == 0 else count} ({address})")
    print(f"{len(boards) - broken} entreprises sur {len(boards)} ont des offres.")
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
