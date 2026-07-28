"""Normalisation of raw Artskart observation records.

The upstream payload is awkward: Norwegian decimal commas inside strings,
``dd.MM.yyyy`` dates, HTML in name fields and duplicated records when a site
falls inside overlapping administrative areas. Everything here exists to hide
that.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, fields
from datetime import date

_TAG_RE = re.compile(r"<[^>]+>")


def _clean(value) -> str | None:
    if value is None:
        return None
    text = _TAG_RE.sub("", str(value)).strip()
    return text or None


def parse_number(value) -> float | None:
    """Artskart returns coordinates as strings using Norwegian decimal commas."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    if "," in text and "." in text:  # e.g. "1.234,56" -> thousands + decimal
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def parse_int(value) -> int | None:
    number = parse_number(value)
    return int(number) if number is not None else None


def parse_date(value) -> date | None:
    """Convert ``dd.MM.yyyy`` (and ISO, defensively) to a ``date``."""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    parts = text.split(".")
    if len(parts) == 3 and len(parts[2]) == 4:
        try:
            return date(int(parts[2]), int(parts[1]), int(parts[0]))
        except ValueError:
            return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


@dataclass
class Observation:
    """A single species observation, in sane types and field names."""

    id: str | None = None
    catalog_number: str | None = None
    scientific_name: str | None = None
    vernacular_name: str | None = None
    taxon_id: int | None = None
    taxon_group: str | None = None
    date: date | None = None
    latitude: float | None = None
    longitude: float | None = None
    precision_m: int | None = None
    county: str | None = None
    municipality: str | None = None
    locality: str | None = None
    collector: str | None = None
    identified_by: str | None = None
    count: int | None = None
    redlist_status: str | None = None
    basis_of_record: str | None = None
    dataset: str | None = None
    institution: str | None = None
    notes: str | None = None
    image_urls: list[str] = field(default_factory=list)
    url: str | None = None

    @classmethod
    def from_api(cls, raw: dict) -> "Observation":
        return cls(
            id=_clean(raw.get("Id")),
            catalog_number=_clean(raw.get("CatalogNumber")),
            scientific_name=_clean(raw.get("ScientificName")),
            vernacular_name=_clean(raw.get("Name")),
            taxon_id=parse_int(raw.get("TaxonId")),
            taxon_group=_clean(raw.get("TaxonGroup")),
            date=parse_date(raw.get("CollectedDate")),
            latitude=parse_number(raw.get("Latitude")),
            longitude=parse_number(raw.get("Longitude")),
            precision_m=parse_int(raw.get("Precision")),
            county=_clean(raw.get("County")),
            municipality=_clean(raw.get("Municipality")),
            locality=_clean(raw.get("Locality")),
            collector=_clean(raw.get("Collector")),
            identified_by=_clean(raw.get("IdentifiedBy")),
            count=parse_int(raw.get("Count")),
            redlist_status=_clean(raw.get("Status")),
            basis_of_record=_clean(raw.get("BasisOfRecord")),
            dataset=_clean(raw.get("DatasetName")) or _clean(raw.get("Collection")),
            institution=_clean(raw.get("Institution")),
            notes=_clean(raw.get("Notes")),
            image_urls=[
                url for url in (
                    _clean(img.get("ImageUrl")) for img in (raw.get("ThumbImgUrls") or [])
                ) if url
            ],
            url=_clean(raw.get("ObsUrl")),
        )

    @property
    def dedupe_key(self) -> tuple:
        """Identity used to drop the duplicates caused by overlapping areas."""
        return (
            self.id,
            self.catalog_number,
            self.date,
            self.latitude,
            self.longitude,
            self.scientific_name,
        )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["date"] = self.date.isoformat() if self.date else None
        return data

    def to_flat_dict(self) -> dict:
        """Same as :meth:`to_dict` but with lists collapsed, for CSV output."""
        data = self.to_dict()
        data["image_urls"] = " ".join(self.image_urls)
        return data


CSV_FIELDS = [f.name for f in fields(Observation)]


def to_geojson(observations) -> dict:
    features = []
    for obs in observations:
        if obs.latitude is None or obs.longitude is None:
            continue
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [obs.longitude, obs.latitude]},
            "properties": obs.to_dict(),
        })
    return {"type": "FeatureCollection", "features": features}
