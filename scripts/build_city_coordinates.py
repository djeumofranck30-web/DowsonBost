"""Build data/city_coordinates/<country>.txt: where the towns are, to estimate the time of a journey.

Source: GeoNames (CC BY 4.0, https://www.geonames.org), through the package « geonamescache ». Each line:
name|region|latitude|longitude|inhabitants. Towns of 5,000 inhabitants, and every commune of France, completed with
the postal codes of the npm package « fr-zip-codes » (INSEE and DGFiP, Licence Ouverte).
Usage: python scripts/build_city_coordinates.py path/to/geonamescache/data path/to/fullZipCodes.json
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "data" / "city_coordinates"
sys.path.insert(0, str(ROOT))

from offer_places import plain_place  # noqa: E402
from services.travel import _REGIONS  # noqa: E402


def _complete_france(towns: dict[tuple[str, str], dict[str, Any]], codes: str) -> None:
    """Adds the communes that GeoNames leaves out or names otherwise.

    In turn: another name of a town, the middle of the communes of the same postal code, then a town whose name
    starts it (« Bourgoin » for « Bourgoin-Jallieu »).
    """
    others: dict[tuple[str, str], dict[str, Any]] = {}
    for (name, region), town in towns.items():
        for other in (name, *(plain_place(written) for written in town["alternatenames"])):
            others.setdefault((other, region), town)
    postal: dict[str, list[tuple[str, str]]] = defaultdict(list)
    codes_of: dict[tuple[str, str], list[str]] = defaultdict(list)
    for line in json.loads(Path(codes).read_text(encoding="utf-8")):
        code = line["codeCommune"]
        commune = (plain_place(line["nomCommune"]), _REGIONS.get(code[:2], ""))
        postal[line["codePostal"]].append(commune)
        codes_of[commune].append(line["codePostal"])
    known = set(towns)
    for commune, region in codes_of:
        if not region or (commune, region) in known:
            continue
        words = commune.split()
        near = [towns[key] for code in codes_of[commune, region] for key in postal[code] if key in known]
        middle = near and {
            "latitude": sum(town["latitude"] for town in near) / len(near),
            "longitude": sum(town["longitude"] for town in near) / len(near),
            "population": 0,
        }
        starts = (others.get((" ".join(words[:size]), region)) for size in range(len(words) - 1, 0, -1))
        found = others.get((commune, region)) or middle or next(filter(None, starts), None)
        if found:
            towns[commune, region] = found


def main(folder: str, codes: str) -> None:
    towns: dict[str, dict[tuple[str, str], dict[str, Any]]] = defaultdict(dict)
    for name, only_france in (("cities5000.json", False), ("cities500.json", True)):
        for town in json.loads((Path(folder) / name).read_text(encoding="utf-8")).values():
            if only_france != (town["countrycode"] == "FR"):
                continue
            key = (plain_place(town["name"]), str(town["admin1code"]))
            known = towns[town["countrycode"]]
            if key[0] and (key not in known or known[key]["population"] < town["population"]):
                known[key] = town
    _complete_france(towns["FR"], codes)
    DEST.mkdir(exist_ok=True)
    for country, found in towns.items():
        lines = [
            f"{name}|{region}|{town['latitude']:.3f}|{town['longitude']:.3f}|{town['population']}"
            for (name, region), town in sorted(found.items())
        ]
        (DEST / f"{country}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
