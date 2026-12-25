"""Build data/french_communes.json: which department each French commune is in.

Source: @etalab/decoupage-administratif (official INSEE and La Poste data, MIT).
Usage: python scripts/build_french_communes.py path/to/package/data/communes.json
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "data" / "french_communes.json"
sys.path.insert(0, str(ROOT))

from offer_places import plain_place  # noqa: E402


def main(source: str) -> None:
    communes: dict[str, dict[str, int]] = defaultdict(dict)
    postal_codes: dict[str, set[str]] = defaultdict(set)
    for item in json.loads(Path(source).read_text(encoding="utf-8")):
        department = item.get("departement")
        if not department or item["type"] == "arrondissement-municipal":
            continue
        found = communes[plain_place(item["nom"])]
        found[department] = max(found.get(department, 0), int(item.get("population") or 0))
        for code in item.get("codesPostaux") or []:
            postal_codes[code].add(department)
    payload = {
        "source": "@etalab/decoupage-administratif",
        # name -> {department: inhabitants}
        "communes": {name: communes[name] for name in sorted(communes)},
        # Only the codes that do not start with the number of their department.
        "postal_codes": {
            code: sorted(found)
            for code, found in sorted(postal_codes.items())
            if found != {code[: 3 if code.startswith(("97", "98")) else 2]}
        },
    }
    DEST.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"{len(communes)} names, {len(payload['postal_codes'])} postal codes")


if __name__ == "__main__":
    main(sys.argv[1])
