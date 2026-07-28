import json
from datetime import date

import pytest

from soppenogsant.client import ArtskartClient, ObservationFilter, summarise
from soppenogsant.models import Observation
from soppenogsant.regions import resolve_county, resolve_municipality


def test_filter_builds_expected_parameters():
    params = ObservationFilter(
        taxon_ids=[31175],
        counties=["Oslo", 46, "trøndelag"],
        from_date=date(2024, 1, 1),
        to_date="2024-12-31",
        only_with_images=True,
    ).to_params()

    assert params["filter.taxons"] == ["31175"]
    assert params["filter.countys"] == ["3", "46", "50"]
    assert params["filter.fromDate"] == "2024-01-01"
    assert params["filter.toDate"] == "2024-12-31"
    assert params["filter.onlyImageObs"] is True
    assert params["filter.includeChildTaxons"] is True


def test_bbox_filter_is_converted_to_utm33_wkt():
    params = ObservationFilter(bbox=(10.6, 59.8, 10.9, 60.0)).to_params()
    wkt = params["filter.wktPolygon"]
    assert wkt.startswith("POLYGON((")
    # Values must be projected metres, not degrees - the API ignores filter.crs.
    first_easting = float(wkt[len("POLYGON(("):].split()[0])
    assert first_easting > 1000


def test_wgs84_wkt_input_is_reprojected():
    params = ObservationFilter(
        wkt="POLYGON((10.6 59.8, 10.9 59.8, 10.9 60.0, 10.6 60.0, 10.6 59.8))"
    ).to_params()
    assert float(params["filter.wktPolygon"][len("POLYGON(("):].split()[0]) > 1000


def test_utm33_wkt_is_passed_through_untouched():
    raw = "POLYGON((255000 6632000, 272000 6632000, 255000 6655000, 255000 6632000))"
    assert ObservationFilter(utm33_wkt=raw).to_params()["filter.wktPolygon"] == raw


def test_empty_filter_is_detected():
    assert ObservationFilter().is_empty()
    assert not ObservationFilter(taxon_ids=[1]).is_empty()


def test_resolve_county_accepts_names_ids_and_aliases():
    assert resolve_county("Oslo") == 3
    assert resolve_county("møre og romsdal") == 15
    assert resolve_county("more og romsdal") == 15
    assert resolve_county("46") == 46
    assert resolve_county(46) == 46
    with pytest.raises(ValueError):
        resolve_county("Mordor")


def test_resolve_municipality_by_name_number_and_diacritics():
    assert resolve_municipality("Bodø") == 1804
    assert resolve_municipality("bodo") == 1804
    assert resolve_municipality("1804") == 1804
    assert resolve_municipality(1804) == 1804


def test_resolve_municipality_rejects_ambiguous_names():
    # Several kommuner are called Herøy / Våler / Sande.
    with pytest.raises(ValueError, match="Several kommuner"):
        resolve_municipality("Herøy")
    with pytest.raises(ValueError, match="Unknown kommune"):
        resolve_municipality("Hobbiton")


def test_municipality_filter_uses_areas_parameter():
    params = ObservationFilter(areas=["Bodø"]).to_params()
    assert params["filter.areas"] == ["1804"]


class FakeClient(ArtskartClient):
    def __init__(self, pages):
        super().__init__()
        self.pages = pages
        self.requests = []

    def _get(self, path, params=None):
        self.requests.append((path, params))
        return self.pages[params["pageIndex"]]


def _raw(identifier, name="Cantharellus cibarius"):
    return {"Id": identifier, "CatalogNumber": identifier, "ScientificName": name,
            "CollectedDate": "01.09.2024", "Latitude": "60,0", "Longitude": "10,0",
            "Municipality": "Oslo"}


def test_iter_observations_dedupes_and_stops_at_total():
    page = {"TotalCount": 3, "Observations": [_raw("a"), _raw("a"), _raw("b")]}
    client = FakeClient([page])
    results = client.observations(ObservationFilter(taxon_ids=[1]))
    assert [o.id for o in results] == ["a", "b"]
    assert len(client.requests) == 1


def test_iter_observations_respects_limit():
    page = {"TotalCount": 500, "Observations": [_raw(str(i)) for i in range(100)]}
    client = FakeClient([page])
    assert len(client.observations(ObservationFilter(taxon_ids=[1]), limit=5)) == 5


def test_summarise_orders_by_frequency():
    observations = [
        Observation(municipality="Oslo"),
        Observation(municipality="Bergen"),
        Observation(municipality="Oslo"),
        Observation(municipality=None),
    ]
    assert summarise(observations, "municipality") == [
        ("Oslo", 2), ("(ukjent)", 1), ("Bergen", 1),
    ]
