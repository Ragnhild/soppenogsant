"""Coordinate helpers.

The Artskart API accepts spatial filters only in UTM zone 33N (EPSG:32633),
even when ``filter.crs`` says otherwise, so every WGS84 input has to be
projected before it is sent.

Uses the Krüger series in the third flattening (Karney's formulation), which
stays accurate to well under a millimetre across the whole of Norway - the
simpler Snyder series drifts by tens of metres out in Finnmark, far from the
zone 33 central meridian.
"""

from __future__ import annotations

import math

A = 6378137.0  # WGS84 semi-major axis
F = 1 / 298.257223563
N = F / (2 - F)  # third flattening
K0 = 0.9996
FALSE_EASTING = 500000.0
FALSE_NORTHING = 0.0
LON0 = math.radians(15.0)  # central meridian of UTM zone 33

# Rectifying radius.
_A_RECT = (A / (1 + N)) * (1 + N**2 / 4 + N**4 / 64 + N**6 / 256)

_n = N
_ALPHA = (
    _n / 2 - 2 * _n**2 / 3 + 5 * _n**3 / 16 + 41 * _n**4 / 180 - 127 * _n**5 / 288
    + 7891 * _n**6 / 37800,
    13 * _n**2 / 48 - 3 * _n**3 / 5 + 557 * _n**4 / 1440 + 281 * _n**5 / 630
    - 1983433 * _n**6 / 1935360,
    61 * _n**3 / 240 - 103 * _n**4 / 140 + 15061 * _n**5 / 26880 + 167603 * _n**6 / 181440,
    49561 * _n**4 / 161280 - 179 * _n**5 / 168 + 6601661 * _n**6 / 7257600,
    34729 * _n**5 / 80640 - 3418889 * _n**6 / 1995840,
    212378941 * _n**6 / 319334400,
)
_BETA = (
    _n / 2 - 2 * _n**2 / 3 + 37 * _n**3 / 96 - _n**4 / 360 - 81 * _n**5 / 512
    + 96199 * _n**6 / 604800,
    _n**2 / 48 + _n**3 / 15 - 437 * _n**4 / 1440 + 46 * _n**5 / 105
    - 1118711 * _n**6 / 3870720,
    17 * _n**3 / 480 - 37 * _n**4 / 840 - 209 * _n**5 / 4480 + 5569 * _n**6 / 90720,
    4397 * _n**4 / 161280 - 11 * _n**5 / 504 - 830251 * _n**6 / 7257600,
    4583 * _n**5 / 161280 - 108847 * _n**6 / 3991680,
    20648693 * _n**6 / 638668800,
)
_DELTA = (
    2 * _n - 2 * _n**2 / 3 - 2 * _n**3 + 116 * _n**4 / 45 + 26 * _n**5 / 45
    - 2854 * _n**6 / 675,
    7 * _n**2 / 3 - 8 * _n**3 / 5 - 227 * _n**4 / 45 + 2704 * _n**5 / 315
    + 2323 * _n**6 / 945,
    56 * _n**3 / 15 - 136 * _n**4 / 35 - 1262 * _n**5 / 105 + 73814 * _n**6 / 2835,
    4279 * _n**4 / 630 - 332 * _n**5 / 35 - 399572 * _n**6 / 14175,
    4174 * _n**5 / 315 - 144838 * _n**6 / 6237,
    601676 * _n**6 / 22275,
)
del _n

_E = math.sqrt(F * (2 - F))


def wgs84_to_utm33(lon: float, lat: float) -> tuple[float, float]:
    """Project lon/lat degrees to UTM33N easting/northing metres."""
    phi = math.radians(lat)
    delta_lambda = math.radians(lon) - LON0

    sin_phi = math.sin(phi)
    cos_lambda = math.cos(delta_lambda)
    t = math.sinh(math.atanh(sin_phi) - _E * math.atanh(_E * sin_phi))
    xi_prime = math.atan2(t, cos_lambda)
    eta_prime = math.asinh(math.sin(delta_lambda) / math.hypot(t, cos_lambda))

    xi = xi_prime
    eta = eta_prime
    for j, alpha in enumerate(_ALPHA, start=1):
        xi += alpha * math.sin(2 * j * xi_prime) * math.cosh(2 * j * eta_prime)
        eta += alpha * math.cos(2 * j * xi_prime) * math.sinh(2 * j * eta_prime)

    easting = FALSE_EASTING + K0 * _A_RECT * eta
    northing = FALSE_NORTHING + K0 * _A_RECT * xi
    return easting, northing


def utm33_to_wgs84(easting: float, northing: float) -> tuple[float, float]:
    """Inverse of :func:`wgs84_to_utm33`; returns lon/lat degrees."""
    xi = (northing - FALSE_NORTHING) / (K0 * _A_RECT)
    eta = (easting - FALSE_EASTING) / (K0 * _A_RECT)

    xi_prime = xi
    eta_prime = eta
    for j, beta in enumerate(_BETA, start=1):
        xi_prime -= beta * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
        eta_prime -= beta * math.cos(2 * j * xi) * math.sinh(2 * j * eta)

    chi = math.asin(max(-1.0, min(1.0, math.sin(xi_prime) / math.cosh(eta_prime))))
    phi = chi
    for j, delta in enumerate(_DELTA, start=1):
        phi += delta * math.sin(2 * j * chi)

    lam = LON0 + math.atan2(math.sinh(eta_prime), math.cos(xi_prime))
    return math.degrees(lam), math.degrees(phi)


def bbox_to_utm33_wkt(lon_min: float, lat_min: float, lon_max: float, lat_max: float) -> str:
    """Build a UTM33 WKT polygon covering a WGS84 bounding box.

    The box edges are densified because a lon/lat rectangle is not a rectangle
    in UTM; sampling the edges keeps the projected polygon from cutting corners.
    """
    if lon_min > lon_max:
        lon_min, lon_max = lon_max, lon_min
    if lat_min > lat_max:
        lat_min, lat_max = lat_max, lat_min

    steps = 8
    ring: list[tuple[float, float]] = []

    def lerp(a: float, b: float, i: int) -> float:
        return a + (b - a) * i / steps

    for i in range(steps):  # bottom edge, west -> east
        ring.append((lerp(lon_min, lon_max, i), lat_min))
    for i in range(steps):  # east edge, south -> north
        ring.append((lon_max, lerp(lat_min, lat_max, i)))
    for i in range(steps):  # top edge, east -> west
        ring.append((lerp(lon_max, lon_min, i), lat_max))
    for i in range(steps):  # west edge, north -> south
        ring.append((lon_min, lerp(lat_max, lat_min, i)))
    ring.append((lon_min, lat_min))

    points = ", ".join(
        "{:.1f} {:.1f}".format(*wgs84_to_utm33(lon, lat)) for lon, lat in ring
    )
    return f"POLYGON(({points}))"


def parse_bbox(text: str) -> tuple[float, float, float, float]:
    """Parse ``lonMin,latMin,lonMax,latMax``."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must be 'lonMin,latMin,lonMax,latMax'")
    return tuple(float(p) for p in parts)  # type: ignore[return-value]
