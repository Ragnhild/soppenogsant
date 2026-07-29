"""HTTP client for the Artskart public API.

Only the standard library is used, so the package installs anywhere.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Iterator

from . import geo
from .models import Observation
from .regions import resolve_county, resolve_municipality

BASE_URL = "https://artskart.artsdatabanken.no/publicapi"
USER_AGENT = "soppenogsant/0.1 (+https://github.com/Ragnhild/soppenogsant)"
PAGE_SIZE = 100


class ArtskartError(RuntimeError):
    """Raised when the API returns an error or unparseable response."""


def _as_date_string(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


# filter.precision is bucketed, not a number of metres: 0 = exact, 1 = 0-10 m,
# 2 = 10-100 m, 3 = 100-1000 m, 4 = over 1000 m. Asking for "within 100 m"
# therefore means asking for buckets 0, 1 and 2.
_PRECISION_BUCKETS = {10: ["0", "1"], 100: ["0", "1", "2"], 1000: ["0", "1", "2", "3"]}


def _precision_buckets(max_precision_m: int | None) -> list[str] | None:
    if max_precision_m is None:
        return None
    try:
        return _PRECISION_BUCKETS[int(max_precision_m)]
    except (KeyError, TypeError, ValueError):
        raise ValueError(
            "precision must be one of 10, 100 or 1000 metres"
        ) from None


@dataclass
class ObservationFilter:
    """Query filters, expressed in units a human would actually type.

    ``bbox`` and ``wkt`` are given in WGS84 lon/lat and converted to UTM33
    before being sent, because the API silently ignores ``filter.crs`` for
    spatial input and always interprets geometry as EPSG:32633.
    """

    taxon_ids: list[int] = field(default_factory=list)
    scientific_name_ids: list[int] = field(default_factory=list)
    include_child_taxa: bool = True
    taxon_groups: list[int] = field(default_factory=list)
    counties: list[str | int] = field(default_factory=list)
    areas: list[str | int] = field(default_factory=list)
    from_date: str | date | None = None
    to_date: str | date | None = None
    bbox: tuple[float, float, float, float] | None = None
    wkt: str | None = None
    utm33_wkt: str | None = None
    only_with_images: bool = False
    redlist_status: list[str] = field(default_factory=list)
    max_precision_m: int | None = None
    datasets: list[int] = field(default_factory=list)

    def to_params(self) -> dict:
        params: dict = {
            "filter.includeChildTaxons": self.include_child_taxa,
            "filter.taxons": [str(t) for t in self.taxon_ids] or None,
            "filter.scientificNameIds": [str(s) for s in self.scientific_name_ids] or None,
            "filter.taxongroups": [str(g) for g in self.taxon_groups] or None,
            "filter.countys": [str(resolve_county(c)) for c in self.counties] or None,
            "filter.areas": [str(resolve_municipality(a)) for a in self.areas] or None,
            "filter.fromDate": _as_date_string(self.from_date),
            "filter.toDate": _as_date_string(self.to_date),
            "filter.status": self.redlist_status or None,
            "filter.precision": _precision_buckets(self.max_precision_m),
            "filter.datasets": [str(d) for d in self.datasets] or None,
            "crs": "EPSG:4326",
        }
        if self.only_with_images:
            params["filter.onlyImageObs"] = True

        polygon = self.utm33_wkt
        if polygon is None and self.bbox is not None:
            polygon = geo.bbox_to_utm33_wkt(*self.bbox)
        if polygon is None and self.wkt is not None:
            polygon = _reproject_wkt_polygon(self.wkt)
        if polygon:
            params["filter.wktPolygon"] = polygon
        return params

    def is_empty(self) -> bool:
        return not any([
            self.taxon_ids, self.scientific_name_ids, self.taxon_groups, self.counties,
            self.areas, self.from_date, self.to_date, self.bbox, self.wkt, self.utm33_wkt,
            self.redlist_status, self.max_precision_m, self.datasets,
        ])


def _reproject_wkt_polygon(wkt: str) -> str:
    """Reproject a simple WGS84 ``POLYGON((...))`` string into UTM33."""
    prefix, _, rest = wkt.partition("((")
    if not rest or "POLYGON" not in prefix.upper():
        raise ValueError("Only simple POLYGON((...)) WKT is supported")
    body = rest.rsplit("))", 1)[0]
    rings = []
    for ring in body.split("),("):
        points = []
        for pair in ring.split(","):
            lon_text, lat_text = pair.split()
            easting, northing = geo.wgs84_to_utm33(float(lon_text), float(lat_text))
            points.append(f"{easting:.1f} {northing:.1f}")
        rings.append(", ".join(points))
    return "POLYGON((" + "),(".join(rings) + "))"


class ArtskartClient:
    def __init__(self, base_url: str = BASE_URL, timeout: int = 120, retries: int = 3):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries

    def _get(self, path: str, params: dict | None = None):
        url = f"{self.base_url}{path}"
        if params:
            pairs: list[tuple[str, str]] = []
            for key, value in params.items():
                if value is None:
                    continue
                values = value if isinstance(value, (list, tuple)) else [value]
                for item in values:
                    if item is None:
                        continue
                    if isinstance(item, bool):
                        item = "true" if item else "false"
                    pairs.append((key, str(item)))
            url += "?" + urllib.parse.urlencode(pairs)

        last_error: Exception | None = None
        for attempt in range(self.retries):
            request = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code < 500 or attempt == self.retries - 1:
                    raise ArtskartError(f"{exc.code} {exc.reason} for {url}") from exc
                last_error = exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt == self.retries - 1:
                    raise ArtskartError(f"Request failed for {url}: {exc}") from exc
                last_error = exc
            time.sleep(2**attempt)
        raise ArtskartError(str(last_error))

    def search_taxa(self, term: str) -> list[dict]:
        """Look up taxa by scientific or Norwegian name."""
        return self._get("/api/taxon", {"term": term}) or []

    def resolve_taxon_id(self, term: str) -> int:
        """Return the best-matching taxon id for a name.

        Prefers the shortest valid scientific name, so that searching for a
        species does not land on one of its subspecies.
        """
        hits = self.search_taxa(term)
        if not hits:
            raise ArtskartError(f"No taxon matched {term!r}")
        exact = [
            h for h in hits
            if (h.get("MatchedName") or "").strip().lower() == term.strip().lower()
        ]
        pool = exact or hits
        best = min(pool, key=lambda h: len(h.get("ValidScientificName") or "z" * 99))
        return best["TaxonId"]

    def taxon_groups(self) -> list[dict]:
        return self._get("/api/lookup/taxongroup") or []

    def count(self, filters: ObservationFilter) -> int:
        data = self._get(
            "/api/observations/list", dict(filters.to_params(), pageIndex=0, pageSize=1)
        )
        return int(data.get("TotalCount") or 0)

    def iter_observations(
        self, filters: ObservationFilter, limit: int | None = None
    ) -> Iterator[Observation]:
        """Yield deduplicated observations, paging until exhausted or ``limit``."""
        base = filters.to_params()
        seen: set[tuple] = set()
        yielded = 0
        page = 0
        total: int | None = None

        while True:
            data = self._get(
                "/api/observations/list", dict(base, pageIndex=page, pageSize=PAGE_SIZE)
            )
            if total is None:
                total = int(data.get("TotalCount") or 0)
            raw_rows = data.get("Observations") or []
            if not raw_rows:
                return

            for raw in raw_rows:
                observation = Observation.from_api(raw)
                key = observation.dedupe_key
                if key in seen:
                    continue
                seen.add(key)
                yield observation
                yielded += 1
                if limit is not None and yielded >= limit:
                    return

            page += 1
            if page * PAGE_SIZE >= total:
                return

    def observations(
        self, filters: ObservationFilter, limit: int | None = None
    ) -> list[Observation]:
        return list(self.iter_observations(filters, limit=limit))


def summarise(observations: Iterable[Observation], key: str) -> list[tuple[str, int]]:
    """Count observations grouped by an attribute, most frequent first."""
    counts: dict[str, int] = {}
    for obs in observations:
        value = getattr(obs, key, None) or "(ukjent)"
        counts[str(value)] = counts.get(str(value), 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))
