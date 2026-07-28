"""County identifiers accepted by the Artskart ``filter.countys`` parameter.

The API's own ``/api/lookup/county`` endpoint returns null, so these were
enumerated against the live service. Artskart carries two generations of codes
side by side: the current SSB county numbers, and legacy composite codes from
the 2018-2024 merger period that still resolve to the merged super-counties.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"

COUNTIES: dict[str, int] = {
    "oslo": 3,
    "rogaland": 11,
    "møre og romsdal": 15,
    "nordland": 18,
    "svalbard": 21,
    "østfold": 31,
    "akershus": 32,
    "buskerud": 33,
    "innlandet": 34,
    "vestfold": 39,
    "telemark": 40,
    "agder": 42,
    "vestland": 46,
    "trøndelag": 50,
    "troms": 55,
    "finnmark": 56,
}

# Kept for querying data still filed under the merged counties.
LEGACY_COUNTIES: dict[str, int] = {
    "viken": 30,
    "vestfold og telemark": 38,
    "troms og finnmark": 54,
}

_ALIASES = {
    "more og romsdal": "møre og romsdal",
    "moere og romsdal": "møre og romsdal",
    "ostfold": "østfold",
    "oestfold": "østfold",
    "trondelag": "trøndelag",
    "troendelag": "trøndelag",
    "svalbard med sjøområder": "svalbard",
}


def resolve_county(value: str | int) -> int:
    """Accept a county id or a (case/diacritic tolerant) county name."""
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    key = text.lower()
    key = _ALIASES.get(key, key)
    if key in COUNTIES:
        return COUNTIES[key]
    if key in LEGACY_COUNTIES:
        return LEGACY_COUNTIES[key]
    known = ", ".join(sorted(COUNTIES))
    raise ValueError(f"Unknown county {value!r}. Known counties: {known}")


@lru_cache(maxsize=1)
def municipalities() -> list[dict]:
    """Every Norwegian kommune with its SSB number, as bundled with the package."""
    with open(DATA_DIR / "regions.json", encoding="utf-8") as handle:
        return json.load(handle)["kommuner"]


@lru_cache(maxsize=1)
def taxon_group_names() -> dict[int, str]:
    with open(DATA_DIR / "taxongroups.json", encoding="utf-8") as handle:
        return {group["id"]: group["name"] for group in json.load(handle)}


def resolve_municipality(value: str | int) -> int:
    """Accept a kommune number or name; returns the number used by filter.areas."""
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.isdigit():
        return int(text)

    key = _normalise(text)
    matches = [k for k in municipalities() if _normalise(k["name"]) == key]
    if len(matches) == 1:
        return matches[0]["id"]
    if len(matches) > 1:
        # Several kommuner share a name (Herøy, Våler, Sande, Bø, Nes ...).
        options = ", ".join(f"{k['name']} ({k['id']})" for k in matches)
        raise ValueError(f"Several kommuner are called {value!r}: {options}. Use the number.")
    raise ValueError(f"Unknown kommune {value!r}")


def _normalise(text: str) -> str:
    lowered = text.strip().lower()
    for source, target in (("æ", "ae"), ("ø", "o"), ("å", "a")):
        lowered = lowered.replace(source, target)
    return lowered
