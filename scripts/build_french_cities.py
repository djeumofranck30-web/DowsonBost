"""Build data/french_cities.txt: the French communes a candidate can type, with their department.

Source: @etalab/decoupage-administratif (official INSEE and La Poste data, MIT).
Usage: python scripts/build_french_cities.py path/to/package/data/communes.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "data" / "french_cities.txt"
sys.path.insert(0, str(ROOT))

from france_geo import find_region_for_department_code  # noqa: E402


def main(source: str) -> None:
    found = []
    for item in json.loads(Path(source).read_text(encoding="utf-8")):
        code = item.get("departement")
        if item["type"] != "commune-actuelle" or not code or not find_region_for_department_code(code):
            continue
        found.append((-int(item.get("population") or 0), item["nom"], code, " ".join(item.get("codesPostaux") or [])))
    # The largest first: the order of the suggestions.
    DEST.write_text("".join(f"{name}|{code}|{postal}\n" for _size, name, code, postal in sorted(found)), encoding="utf-8")
    print(f"{len(found)} communes")


if __name__ == "__main__":
    main(sys.argv[1])
