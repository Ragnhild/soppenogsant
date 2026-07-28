from datetime import date

import pytest

from soppenogsant.models import Observation, parse_date, parse_number, to_geojson

RAW = {
    "Id": "urn:uuid:abc",
    "CatalogNumber": "12345",
    "ScientificName": "Cantharellus cibarius",
    "Name": "kantarell",
    "TaxonId": 12345,
    "TaxonGroup": "Sopper",
    "CollectedDate": "28.08.2024",
    "Latitude": "59,926185",
    "Longitude": "10,780179",
    "County": "Oslo",
    "Municipality": "Oslo",
    "Collector": "Ola Nordmann",
    "Count": "2",
    "Status": "LC",
    "ThumbImgUrls": [{"ImageUrl": "https://example.org/a.jpg"}, {"ImageUrl": None}],
    "ObsUrl": "https://artskart.artsdatabanken.no/#featureInfo/abc",
}


def test_parse_number_handles_norwegian_decimal_comma():
    assert parse_number("59,926185") == pytest.approx(59.926185)
    assert parse_number("1.234,5") == pytest.approx(1234.5)
    assert parse_number(12.5) == 12.5
    assert parse_number("") is None
    assert parse_number("not a number") is None
    assert parse_number(None) is None


def test_parse_date_handles_both_formats():
    assert parse_date("28.08.2024") == date(2024, 8, 28)
    assert parse_date("2024-08-28") == date(2024, 8, 28)
    assert parse_date("31.02.2024") is None
    assert parse_date("") is None


def test_from_api_normalises_fields():
    obs = Observation.from_api(RAW)
    assert obs.scientific_name == "Cantharellus cibarius"
    assert obs.vernacular_name == "kantarell"
    assert obs.date == date(2024, 8, 28)
    assert obs.latitude == pytest.approx(59.926185)
    assert obs.longitude == pytest.approx(10.780179)
    assert obs.count == 2
    assert obs.image_urls == ["https://example.org/a.jpg"]


def test_from_api_strips_html():
    obs = Observation.from_api({"ScientificName": "<i>Vulpes lagopus</i>"})
    assert obs.scientific_name == "Vulpes lagopus"


def test_from_api_tolerates_empty_payload():
    obs = Observation.from_api({})
    assert obs.scientific_name is None and obs.image_urls == []


def test_dedupe_key_matches_for_area_duplicates():
    # Same record returned twice under overlapping counties.
    a = Observation.from_api(dict(RAW, County="Svalbard", CountyId=21))
    b = Observation.from_api(dict(RAW, County="Svalbard med sjøområder", CountyId=99))
    assert a.dedupe_key == b.dedupe_key


def test_to_flat_dict_is_csv_safe():
    flat = Observation.from_api(RAW).to_flat_dict()
    assert flat["date"] == "2024-08-28"
    assert flat["image_urls"] == "https://example.org/a.jpg"
    assert all(not isinstance(value, (list, dict)) for value in flat.values())


def test_to_geojson_skips_records_without_coordinates():
    with_coords = Observation.from_api(RAW)
    without = Observation.from_api({"Id": "x"})
    result = to_geojson([with_coords, without])
    assert len(result["features"]) == 1
    assert result["features"][0]["geometry"]["coordinates"] == [
        pytest.approx(10.780179),
        pytest.approx(59.926185),
    ]
