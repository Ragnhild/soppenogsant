"""Regenerate the bundled reference data.

Fylke and kommune numbers come from Kartverket's Kommuneinfo API; taxon groups
come from Artskart itself. Both are written twice: once for the Python package
and once for the static site under docs/.

    python scripts/update_reference_data.py
"""

from __future__ import annotations

import json
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PACKAGE_DATA = ROOT / "src" / "soppenogsant" / "data"
SITE_DATA = ROOT / "docs" / "data"

KOMMUNER_URL = "https://ws.geonorge.no/kommuneinfo/v1/kommuner"
FYLKER_URL = "https://ws.geonorge.no/kommuneinfo/v1/fylker"
TAXON_GROUPS_URL = "https://artskart.artsdatabanken.no/publicapi/api/lookup/taxongroup"


def get(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "soppenogsant/0.1"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def write(name: str, payload) -> None:
    for directory in (PACKAGE_DATA, SITE_DATA):
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        print(f"wrote {path.relative_to(ROOT)}")


def main() -> None:
    fylker = [
        {"id": int(f["fylkesnummer"]), "name": f["fylkesnavn"]} for f in get(FYLKER_URL)
    ]
    # Artskart also files records under Svalbard, which is not an SSB county.
    fylker.append({"id": 21, "name": "Svalbard"})
    fylker.sort(key=lambda f: f["name"])

    kommuner = [
        {
            "id": int(k["kommunenummer"]),
            "name": k.get("kommunenavnNorsk") or k["kommunenavn"],
            "fylke": int(k["kommunenummer"][:2]),
        }
        for k in get(KOMMUNER_URL)
    ]
    kommuner.sort(key=lambda k: (k["fylke"], k["name"]))
    write("regions.json", {"fylker": fylker, "kommuner": kommuner})

    groups = sorted(
        (
            {"id": int(row["Key"]), "name": row["Value"]}
            for row in get(TAXON_GROUPS_URL) if row.get("Key")
        ),
        key=lambda g: g["name"].lower(),
    )
    write("taxongroups.json", groups)


if __name__ == "__main__":
    main()
