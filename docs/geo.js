/* WGS84 -> UTM33N (EPSG:32633).
 *
 * Artskart accepts spatial filters only in UTM zone 33N, even when filter.crs
 * says otherwise, so a map bounding box has to be projected before it is sent.
 *
 * Krüger series in the third flattening (Karney's formulation), order 6 — the
 * same implementation as src/soppenogsant/geo.py, which is verified against
 * pyproj to well under a nanometre across Norway.
 */

const UTM33 = (() => {
  const A = 6378137.0;
  const F = 1 / 298.257223563;
  const N = F / (2 - F);
  const K0 = 0.9996;
  const FALSE_EASTING = 500000.0;
  const LON0 = (15.0 * Math.PI) / 180;
  const E = Math.sqrt(F * (2 - F));

  const n = N, n2 = n * n, n3 = n2 * n, n4 = n3 * n, n5 = n4 * n, n6 = n5 * n;

  const A_RECT = (A / (1 + n)) * (1 + n2 / 4 + n4 / 64 + n6 / 256);

  const ALPHA = [
    n / 2 - (2 * n2) / 3 + (5 * n3) / 16 + (41 * n4) / 180 - (127 * n5) / 288 + (7891 * n6) / 37800,
    (13 * n2) / 48 - (3 * n3) / 5 + (557 * n4) / 1440 + (281 * n5) / 630 - (1983433 * n6) / 1935360,
    (61 * n3) / 240 - (103 * n4) / 140 + (15061 * n5) / 26880 + (167603 * n6) / 181440,
    (49561 * n4) / 161280 - (179 * n5) / 168 + (6601661 * n6) / 7257600,
    (34729 * n5) / 80640 - (3418889 * n6) / 1995840,
    (212378941 * n6) / 319334400,
  ];

  const asinh = Math.asinh || ((x) => Math.log(x + Math.sqrt(x * x + 1)));
  const atanh = Math.atanh || ((x) => 0.5 * Math.log((1 + x) / (1 - x)));

  function forward(lon, lat) {
    const phi = (lat * Math.PI) / 180;
    const dLambda = (lon * Math.PI) / 180 - LON0;

    const sinPhi = Math.sin(phi);
    const cosLambda = Math.cos(dLambda);
    const t = Math.sinh(atanh(sinPhi) - E * atanh(E * sinPhi));
    const xiPrime = Math.atan2(t, cosLambda);
    // Denominator is hypot(t, cos dLambda) — using hypot(1, t) instead leaves
    // northing correct but throws easting off by kilometres.
    const etaPrime = asinh(Math.sin(dLambda) / Math.hypot(t, cosLambda));

    let xi = xiPrime;
    let eta = etaPrime;
    ALPHA.forEach((alpha, index) => {
      const j = 2 * (index + 1);
      xi += alpha * Math.sin(j * xiPrime) * Math.cosh(j * etaPrime);
      eta += alpha * Math.cos(j * xiPrime) * Math.sinh(j * etaPrime);
    });

    return [FALSE_EASTING + K0 * A_RECT * eta, K0 * A_RECT * xi];
  }

  /* A lon/lat rectangle is not a rectangle in UTM, so the edges are sampled
   * rather than just the four corners; otherwise the projected polygon cuts
   * corners off large areas. */
  function bboxToWkt(lonMin, latMin, lonMax, latMax) {
    if (lonMin > lonMax) [lonMin, lonMax] = [lonMax, lonMin];
    if (latMin > latMax) [latMin, latMax] = [latMax, latMin];

    const steps = 8;
    const lerp = (a, b, i) => a + ((b - a) * i) / steps;
    const ring = [];
    for (let i = 0; i < steps; i++) ring.push([lerp(lonMin, lonMax, i), latMin]);
    for (let i = 0; i < steps; i++) ring.push([lonMax, lerp(latMin, latMax, i)]);
    for (let i = 0; i < steps; i++) ring.push([lerp(lonMax, lonMin, i), latMax]);
    for (let i = 0; i < steps; i++) ring.push([lonMin, lerp(latMax, latMin, i)]);
    ring.push([lonMin, latMin]);

    const points = ring
      .map(([lon, lat]) => forward(lon, lat).map((v) => v.toFixed(1)).join(" "))
      .join(", ");
    return `POLYGON((${points}))`;
  }

  return { forward, bboxToWkt };
})();
