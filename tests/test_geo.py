import pytest

from soppenogsant.geo import (
    bbox_to_utm33_wkt,
    parse_bbox,
    utm33_to_wgs84,
    wgs84_to_utm33,
)


def test_central_meridian_maps_to_false_easting():
    easting, _ = wgs84_to_utm33(15.0, 60.0)
    assert easting == pytest.approx(500000.0, abs=1e-6)


def test_known_points_match_epsg_32633():
    # Reference values from pyproj (EPSG:4326 -> EPSG:32633).
    cases = [
        (10.7522, 59.9139, 262560.482184, 6649443.584096),   # Oslo
        (5.3221, 60.3913, -32117.390642, 6734201.591660),    # Bergen
        (18.9553, 69.6492, 653421.187633, 7731721.083012),   # Tromsø
    ]
    for lon, lat, easting, northing in cases:
        east, north = wgs84_to_utm33(lon, lat)
        assert east == pytest.approx(easting, abs=1e-3)
        assert north == pytest.approx(northing, abs=1e-3)


@pytest.mark.parametrize(
    "lon,lat",
    [(10.7522, 59.9139), (5.3221, 60.3913), (18.9553, 69.6492), (15.83, 78.35), (31.0, 70.0)],
)
def test_roundtrip(lon, lat):
    easting, northing = wgs84_to_utm33(lon, lat)
    back_lon, back_lat = utm33_to_wgs84(easting, northing)
    assert back_lon == pytest.approx(lon, abs=1e-9)
    assert back_lat == pytest.approx(lat, abs=1e-9)


def test_northing_increases_with_latitude():
    _, south = wgs84_to_utm33(10.0, 58.0)
    _, north = wgs84_to_utm33(10.0, 62.0)
    assert north > south


def test_bbox_wkt_is_closed_polygon_in_metres():
    wkt = bbox_to_utm33_wkt(10.6, 59.8, 10.9, 60.0)
    assert wkt.startswith("POLYGON((") and wkt.endswith("))")
    points = [p.strip().split() for p in wkt[len("POLYGON(("):-2].split(",")]
    assert points[0] == points[-1], "ring must be closed"
    for easting, northing in points:
        assert 100000 < float(easting) < 900000
        assert 6_000_000 < float(northing) < 8_000_000


def test_bbox_wkt_normalises_reversed_corners():
    assert bbox_to_utm33_wkt(10.9, 60.0, 10.6, 59.8) == bbox_to_utm33_wkt(10.6, 59.8, 10.9, 60.0)


def test_parse_bbox():
    assert parse_bbox(" 10.6, 59.8 ,10.9,60.0 ") == (10.6, 59.8, 10.9, 60.0)


def test_parse_bbox_rejects_wrong_length():
    with pytest.raises(ValueError):
        parse_bbox("10.6,59.8,10.9")
