/* Sopp og sånt — static front-end for the Artskart public API.
 *
 * Everything runs in the browser; the API allows cross-origin requests, so
 * there is no backend to keep alive. The awkward bits of the upstream payload
 * (Norwegian decimal commas, dd.MM.yyyy dates, HTML in names, records repeated
 * once per overlapping area) are normalised in parseObservation/dedupe below.
 */

const API = "https://artskart.artsdatabanken.no/publicapi";
const PAGE_SIZE = 100;
const THREATENED = new Set(["CR", "EN", "VU", "NT", "RE", "DD"]);

/* Red list categories the API accepts in filter.status. "RE" (regionally
 * extinct) is deliberately left out of the server-side sets: it is not in the
 * API's vocabulary, and asking for it returns nothing. */
const REDLIST_SETS = {
  redlisted: ["CR", "EN", "VU", "NT", "DD"],
  threatened: ["CR", "EN", "VU"],
};

/* filter.precision buckets: 0 = exact, 1 = 0-10 m, 2 = 10-100 m,
 * 3 = 100-1000 m, 4 = over 1000 m. "Within 100 m" therefore means 0, 1 and 2. */
const PRECISION_BUCKETS = { 10: [0, 1], 100: [0, 1, 2], 1000: [0, 1, 2, 3] };

const MONTHS = ["januar", "februar", "mars", "april", "mai", "juni", "juli",
  "august", "september", "oktober", "november", "desember"];

const el = (id) => document.getElementById(id);
const state = {
  regions: { fylker: [], kommuner: [] },
  groups: [],
  taxonId: null,
  observations: [],
  searching: false,
  area: null, // { wkt, bounds } from "search this map view"
};

/* ---------- utilities ---------- */

function stripHtml(value) {
  if (value === null || value === undefined) return null;
  const text = String(value).replace(/<[^>]+>/g, "").trim();
  return text || null;
}

function parseNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return value;
  let text = String(value).trim();
  if (text.includes(",") && text.includes(".")) text = text.replace(/\./g, "").replace(",", ".");
  else text = text.replace(",", ".");
  const number = Number(text);
  return Number.isFinite(number) ? number : null;
}

function parseDate(value) {
  if (!value) return null;
  const parts = String(value).trim().split(".");
  if (parts.length === 3 && parts[2].length === 4) {
    return `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`;
  }
  const iso = String(value).slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso : null;
}

/* Localities arrive as "Torgveien, Brønnøy, No" - drop the trailing
 * municipality and county abbreviation, which the table already shows. */
function cleanLocality(value, municipality) {
  if (!value) return null;
  let parts = value.split(",").map((part) => part.trim()).filter(Boolean);
  while (parts.length > 1) {
    const last = parts[parts.length - 1];
    const isCountyCode = last.length <= 3;
    const isMunicipality = municipality && last.toLowerCase() === municipality.toLowerCase();
    if (isCountyCode || isMunicipality) parts.pop();
    else break;
  }
  return parts.join(", ") || null;
}

function debounce(fn, ms) {
  let handle;
  return (...args) => {
    clearTimeout(handle);
    handle = setTimeout(() => fn(...args), ms);
  };
}

function capitalise(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

async function getJson(path, params) {
  const url = new URL(API + path);
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value === null || value === undefined || value === "") return;
    (Array.isArray(value) ? value : [value]).forEach((item) => url.searchParams.append(key, item));
  });
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`Artskart svarte ${response.status}`);
  return response.json();
}

/* ---------- observations ---------- */

function parseObservation(raw) {
  const municipality = stripHtml(raw.Municipality);
  return {
    id: stripHtml(raw.Id),
    catalogNumber: stripHtml(raw.CatalogNumber),
    scientificName: stripHtml(raw.ScientificName),
    vernacularName: stripHtml(raw.Name),
    date: parseDate(raw.CollectedDate),
    lat: parseNumber(raw.Latitude),
    lon: parseNumber(raw.Longitude),
    county: stripHtml(raw.County),
    municipality,
    locality: cleanLocality(stripHtml(raw.Locality), municipality),
    collector: stripHtml(raw.Collector),
    count: stripHtml(raw.Count),
    status: stripHtml(raw.Status),
    precision: parseNumber(raw.Precision),
    dataset: stripHtml(raw.DatasetName) || stripHtml(raw.Collection),
    image: (raw.ThumbImgUrls || []).map((img) => img && img.ImageUrl).find(Boolean) || null,
    url: stripHtml(raw.ObsUrl),
  };
}

function formatPrecision(metres) {
  if (metres === null || metres === undefined) return null;
  return metres >= 1000 ? `${Math.round(metres / 1000)} km` : `${metres} m`;
}

function dedupeKey(obs) {
  return [obs.id, obs.catalogNumber, obs.date, obs.lat, obs.lon, obs.scientificName].join("|");
}

/* "Siste 30 dager" and friends are just a from-date; the date inputs stay the
 * source of truth so the two cannot drift apart. */
function periodToDates(period) {
  if (!period || period === "custom") return null;
  const today = new Date();
  const iso = (d) => d.toISOString().slice(0, 10);
  if (period === "year") return { from: `${today.getFullYear()}-01-01`, to: "" };
  const days = Number(period);
  if (!Number.isFinite(days)) return null;
  const from = new Date(today);
  from.setDate(from.getDate() - days);
  return { from: iso(from), to: "" };
}

function readFilters() {
  const kommune = el("kommune").value;
  const fylke = el("fylke").value;
  const period = el("period").value;
  const dates = periodToDates(period) || { from: el("from").value, to: el("to").value };
  return {
    taxonId: state.taxonId,
    species: el("species").value.trim(),
    group: el("group").value,
    fylke,
    kommune,
    period,
    from: dates.from,
    to: dates.to,
    fromMonth: el("fromMonth").value,
    toMonth: el("toMonth").value,
    precision: el("precision").value,
    redlist: el("redlist").value,
    place: el("place").value.trim(),
    limit: Number(el("limit").value),
    imagesOnly: el("imagesOnly").checked,
    area: state.area,
  };
}

function toApiParams(filters) {
  const params = {
    "filter.includeChildTaxons": "true",
    crs: "EPSG:4326",
  };
  if (filters.taxonId) params["filter.taxons"] = String(filters.taxonId);
  if (filters.group) params["filter.taxongroups"] = filters.group;
  // A kommune is more specific than its fylke, so it wins when both are set.
  if (filters.kommune) params["filter.areas"] = filters.kommune;
  else if (filters.fylke) params["filter.countys"] = filters.fylke;
  if (filters.from) params["filter.fromDate"] = filters.from;
  if (filters.to) params["filter.toDate"] = filters.to;
  if (filters.imagesOnly) params["filter.onlyImageObs"] = "true";
  if (filters.area) params["filter.wktPolygon"] = filters.area.wkt;

  const buckets = PRECISION_BUCKETS[filters.precision];
  if (buckets) params["filter.precision"] = buckets.map(String);

  if (filters.redlist) {
    params["filter.status"] = REDLIST_SETS[filters.redlist] || [filters.redlist];
  }
  return params;
}

/* Season is filtered here because the API only understands absolute dates, so
 * "August, any year" cannot be expressed as a fromDate/toDate pair. */
function matchesSeason(obs, fromMonth, toMonth) {
  if (!fromMonth && !toMonth) return true;
  if (!obs.date) return false;
  const month = Number(obs.date.slice(5, 7));
  const start = Number(fromMonth) || 1;
  const end = Number(toMonth) || 12;
  // A season may wrap the new year, e.g. November to February.
  return start <= end ? month >= start && month <= end : month >= start || month <= end;
}

function matchesPlace(obs, needle) {
  if (!needle) return true;
  const hay = [obs.locality, obs.municipality, obs.county].filter(Boolean).join(" ").toLowerCase();
  return hay.includes(needle.toLowerCase());
}

function hasAnyFilter(filters) {
  return Boolean(
    filters.taxonId || filters.species || filters.group || filters.fylke ||
    filters.kommune || filters.from || filters.to || filters.area ||
    filters.fromMonth || filters.toMonth || filters.redlist || filters.place
  );
}

async function resolveTaxon(term) {
  const hits = await getJson("/api/taxon", { term });
  if (!hits || !hits.length) return null;
  const wanted = term.trim().toLowerCase();
  const exact = hits.filter((h) => (h.MatchedName || "").trim().toLowerCase() === wanted);
  const pool = exact.length ? exact : hits;
  // Shortest valid name avoids landing on a subspecies of the species asked for.
  return pool.reduce((best, hit) =>
    (hit.ValidScientificName || "").length < (best.ValidScientificName || "").length ? hit : best
  );
}

async function fetchObservations(filters, onProgress) {
  const base = toApiParams(filters);
  const seen = new Set();
  const results = [];
  let page = 0;
  let total = null;
  let scanned = 0;
  // Season and place are applied here rather than upstream, so keep scanning
  // past the requested limit — but not without end.
  const clientSide = Boolean(filters.fromMonth || filters.toMonth || filters.place);
  const maxScan = clientSide ? Math.max(filters.limit * 5, 2000) : filters.limit;

  while (results.length < filters.limit && scanned < maxScan) {
    const data = await getJson("/api/observations/list", {
      ...base,
      pageIndex: String(page),
      pageSize: String(PAGE_SIZE),
    });
    if (total === null) total = Number(data.TotalCount) || 0;
    const rows = data.Observations || [];
    if (!rows.length) break;

    for (const raw of rows) {
      scanned += 1;
      const obs = parseObservation(raw);
      const key = dedupeKey(obs);
      if (seen.has(key)) continue;
      seen.add(key);
      if (!matchesSeason(obs, filters.fromMonth, filters.toMonth)) continue;
      if (!matchesPlace(obs, filters.place)) continue;
      results.push(obs);
      if (results.length >= filters.limit) break;
    }

    onProgress(results.length, total);
    page += 1;
    if (page * PAGE_SIZE >= total) break;
  }
  return { observations: results, total, clientSide, scanned };
}

/* ---------- map ---------- */

let map;
let cluster;
let areaLayer;

function initMap() {
  map = L.map("map", { scrollWheelZoom: true }).setView([64.5, 13.0], 4);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: "&copy; OpenStreetMap",
  }).addTo(map);
  cluster = L.markerClusterGroup({ chunkedLoading: true, maxClusterRadius: 45 });
  map.addLayer(cluster);
}

/* Restrict the search to whatever the map is currently showing. Artskart only
 * accepts spatial filters in UTM33, hence the projection in geo.js. */
function useMapView() {
  const b = map.getBounds();
  state.area = {
    wkt: UTM33.bboxToWkt(b.getWest(), b.getSouth(), b.getEast(), b.getNorth()),
    bounds: [[b.getSouth(), b.getWest()], [b.getNorth(), b.getEast()]],
  };
  showArea();
  runSearch({ keepArea: true });
}

function showArea() {
  if (areaLayer) {
    map.removeLayer(areaLayer);
    areaLayer = null;
  }
  el("areaNote").hidden = !state.area;
  if (!state.area) return;
  areaLayer = L.rectangle(state.area.bounds, {
    color: "#c2571d", weight: 2, dashArray: "6 4", fill: false,
  }).addTo(map);
}

function clearArea() {
  state.area = null;
  showArea();
}

function popupHtml(obs) {
  const title = obs.vernacularName || obs.scientificName || "Observasjon";
  const rows = [
    ["Dato", obs.date],
    ["Sted", [obs.locality, obs.municipality].filter(Boolean).join(", ")],
    ["Antall", obs.count],
    ["Nøyaktighet", formatPrecision(obs.precision)],
    ["Funnet av", obs.collector],
    ["Rødliste", obs.status],
    ["Datasett", obs.dataset],
  ].filter(([, value]) => value);

  return `<div class="popup">
    <h3>${escapeHtml(capitalise(title))}</h3>
    ${obs.scientificName ? `<div class="sci">${escapeHtml(obs.scientificName)}</div>` : ""}
    <dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${escapeHtml(String(v))}</dd>`).join("")}</dl>
    ${obs.image ? `<img src="${escapeHtml(obs.image)}" alt="" loading="lazy">` : ""}
    ${obs.url ? `<p><a href="${escapeHtml(obs.url)}" target="_blank" rel="noopener">Vis i Artskart</a></p>` : ""}
  </div>`;
}

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

function renderMap(observations) {
  cluster.clearLayers();
  const markers = [];
  observations.forEach((obs) => {
    if (obs.lat === null || obs.lon === null) return;
    const marker = L.circleMarker([obs.lat, obs.lon], {
      radius: 6,
      weight: 1,
      color: THREATENED.has(obs.status || "") ? "#a3231b" : "#4a6b3a",
      fillColor: THREATENED.has(obs.status || "") ? "#d9705f" : "#7fa363",
      fillOpacity: 0.85,
    }).bindPopup(() => popupHtml(obs));
    markers.push(marker);
  });
  cluster.addLayers(markers);
  if (markers.length && !state.area) {
    map.fitBounds(cluster.getBounds().pad(0.15), { maxZoom: 12 });
  }
  // The map is often hidden while results load; force a redraw once visible.
  setTimeout(() => map.invalidateSize(), 50);
}

/* ---------- table & places ---------- */

let sortKey = "date";
let sortAsc = false;

function sortValue(obs, key) {
  switch (key) {
    case "name": return (obs.vernacularName || obs.scientificName || "").toLowerCase();
    case "municipality": return (obs.municipality || "").toLowerCase();
    case "locality": return (obs.locality || "").toLowerCase();
    case "count": return parseNumber(obs.count) || 0;
    case "precision": return obs.precision === null ? Number.MAX_SAFE_INTEGER : obs.precision;
    case "status": return obs.status || "";
    default: return obs.date || "";
  }
}

function renderTable(observations) {
  const rows = [...observations].sort((a, b) => {
    const left = sortValue(a, sortKey);
    const right = sortValue(b, sortKey);
    if (left < right) return sortAsc ? -1 : 1;
    if (left > right) return sortAsc ? 1 : -1;
    return 0;
  });

  const shown = rows.slice(0, 500);
  el("table").querySelector("tbody").innerHTML = shown.map((obs) => `
    <tr>
      <td>${obs.date || "—"}</td>
      <td>${escapeHtml(capitalise(obs.vernacularName || obs.scientificName || "—"))}
          ${obs.vernacularName && obs.scientificName
            ? `<div class="sci">${escapeHtml(obs.scientificName)}</div>` : ""}</td>
      <td>${escapeHtml(obs.municipality || "—")}</td>
      <td>${escapeHtml(obs.locality || "—")}</td>
      <td>${escapeHtml(obs.count || "—")}</td>
      <td>${escapeHtml(formatPrecision(obs.precision) || "—")}</td>
      <td>${obs.status
        ? `<span class="rl ${THREATENED.has(obs.status) ? "is-threatened" : ""}">${escapeHtml(obs.status)}</span>`
        : ""}</td>
      <td>${obs.url ? `<a href="${escapeHtml(obs.url)}" target="_blank" rel="noopener">Artskart</a>` : "—"}</td>
    </tr>`).join("");

  el("tableNote").textContent = rows.length > shown.length
    ? `Viser de ${shown.length} første av ${rows.length} treff. Last ned CSV for alt.`
    : "";
}

function groupBy(observations, keyFn) {
  const counts = new Map();
  observations.forEach((obs) => {
    const name = keyFn(obs);
    if (!name) return;
    // Case-insensitive so "Skjelstad naturreservat" and "skjelstad
    // naturreservat" do not become two separate places.
    const key = name.toLowerCase();
    const entry = counts.get(key) || { label: name, n: 0, lat: 0, lon: 0, points: 0, obs: null };
    entry.n += 1;
    entry.obs = entry.obs || obs;
    if (obs.lat !== null && obs.lon !== null) {
      entry.lat += obs.lat;
      entry.lon += obs.lon;
      entry.points += 1;
    }
    counts.set(key, entry);
  });
  return [...counts.values()].sort((a, b) => b.n - a.n);
}

function renderPlaces(observations) {
  // Grouping by kommune is pointless when the user already picked one.
  const byLocality = Boolean(el("kommune").value);
  const ranked = groupBy(
    observations,
    byLocality
      ? (obs) => obs.locality || obs.municipality
      : (obs) => obs.municipality || "Ukjent kommune"
  ).slice(0, 100);

  el("placesHint").textContent = byLocality
    ? "Funnsteder innenfor kommunen. Klikk for å zoome i kartet."
    : "Hvor er det flest funn? Klikk på en kommune for å zoome i kartet.";

  el("places").innerHTML = ranked.map((entry, index) => `
    <li><button type="button" data-place="${index}">${escapeHtml(entry.label)}</button>
    <span class="n">${entry.n}</span></li>`).join("");

  el("places").querySelectorAll("button").forEach((button, index) => {
    button.addEventListener("click", () => {
      const entry = ranked[index];
      if (!entry.points) return;
      showView("map");
      map.setView([entry.lat / entry.points, entry.lon / entry.points], byLocality ? 13 : 10);
    });
  });
}

function renderSpecies(observations) {
  const ranked = groupBy(
    observations,
    (obs) => obs.vernacularName || obs.scientificName
  ).slice(0, 150);

  el("species-list").innerHTML = ranked.map((entry, index) => `
    <li><button type="button" data-species="${index}">${escapeHtml(capitalise(entry.label))}</button>
    ${entry.obs.scientificName && entry.obs.vernacularName
      ? `<span class="sci"> ${escapeHtml(entry.obs.scientificName)}</span>` : ""}
    <span class="n">${entry.n}</span></li>`).join("");

  el("species-list").querySelectorAll("button").forEach((button, index) => {
    button.addEventListener("click", () => {
      el("species").value = capitalise(ranked[index].label);
      state.taxonId = null;
      runSearch();
    });
  });
}

/* ---------- downloads ---------- */

const CSV_COLUMNS = [
  "date", "vernacularName", "scientificName", "county", "municipality", "locality",
  "lat", "lon", "precision", "count", "status", "collector", "dataset", "url",
];

function download(filename, text, type) {
  const blob = new Blob([text], { type });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function toCsv(observations) {
  const escape = (value) => {
    const text = value === null || value === undefined ? "" : String(value);
    return /[",;\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const lines = [CSV_COLUMNS.join(",")];
  observations.forEach((obs) => lines.push(CSV_COLUMNS.map((key) => escape(obs[key])).join(",")));
  return "\ufeff" + lines.join("\r\n");
}

function toGeoJson(observations) {
  return JSON.stringify({
    type: "FeatureCollection",
    features: observations
      .filter((obs) => obs.lat !== null && obs.lon !== null)
      .map((obs) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: [obs.lon, obs.lat] },
        properties: obs,
      })),
  }, null, 1);
}

function fileStem() {
  const filters = readFilters();
  const parts = [filters.species || "arter"];
  const kommune = state.regions.kommuner.find((k) => String(k.id) === filters.kommune);
  const fylke = state.regions.fylker.find((f) => String(f.id) === filters.fylke);
  if (kommune) parts.push(kommune.name);
  else if (fylke) parts.push(fylke.name);
  return parts.join("-").toLowerCase().replace(/[^a-z0-9æøå-]+/gi, "-");
}

/* ---------- view handling ---------- */

function showView(name) {
  document.querySelectorAll(".tab").forEach((tab) => {
    const active = tab.dataset.view === name;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  ["map", "table", "places", "species"].forEach((view) => {
    el(`view-${view}`).hidden = view !== name;
  });
  if (name === "map" && map) setTimeout(() => map.invalidateSize(), 50);
}

function setStatus(html, isError) {
  el("status").innerHTML = html;
  el("status").classList.toggle("error", Boolean(isError));
}

/* ---------- filters UI ---------- */

function fillKommuner(fylkeId, selected) {
  const select = el("kommune");
  const list = state.regions.kommuner.filter((k) => String(k.fylke) === String(fylkeId));
  select.innerHTML = '<option value="">Alle kommuner</option>' +
    list.map((k) => `<option value="${k.id}">${escapeHtml(k.name)}</option>`).join("");
  select.disabled = !list.length;
  if (selected) select.value = String(selected);
}

function fillMonths() {
  const options = (blank) => `<option value="">${blank}</option>` +
    MONTHS.map((name, index) =>
      `<option value="${index + 1}">${capitalise(name)}</option>`).join("");
  el("fromMonth").innerHTML = options("Hele året");
  el("toMonth").innerHTML = options("Hele året");
}

/* The date inputs only make sense when the period select says "custom". */
function syncDateFields() {
  el("customDates").hidden = el("period").value !== "custom";
}

function suggestionHtml(hit) {
  const popular = hit.PrefferedPopularname ? capitalise(hit.PrefferedPopularname) : "";
  const tag = (hit.TaxonTags || []).find((t) => t.Prefix === "RL2021" && t.Context === "N");
  return `${popular ? `<strong>${escapeHtml(popular)}</strong> ` : ""}
    <span class="sci">${escapeHtml(hit.ValidScientificName || "")}</span>
    ${tag ? `<span class="tag">${escapeHtml(tag.Tag)}</span>` : ""}`;
}

function closeSuggestions() {
  const list = el("species-suggestions");
  list.hidden = true;
  list.innerHTML = "";
  el("species").setAttribute("aria-expanded", "false");
}

const suggest = debounce(async (term) => {
  if (term.length < 3) return closeSuggestions();
  let hits;
  try {
    hits = await getJson("/api/taxon", { term });
  } catch {
    return closeSuggestions();
  }
  if (!hits || !hits.length) return closeSuggestions();

  const list = el("species-suggestions");
  list.innerHTML = hits.slice(0, 12)
    .map((hit, index) => `<li role="option" data-index="${index}">${suggestionHtml(hit)}</li>`)
    .join("");
  list.hidden = false;
  el("species").setAttribute("aria-expanded", "true");

  list.querySelectorAll("li").forEach((item, index) => {
    item.addEventListener("mousedown", (event) => {
      event.preventDefault();
      const hit = hits[index];
      state.taxonId = hit.TaxonId;
      el("species").value = hit.PrefferedPopularname || hit.ValidScientificName;
      closeSuggestions();
    });
  });
}, 280);

/* ---------- URL state ---------- */

function writeUrl(filters) {
  const params = new URLSearchParams();
  if (filters.species) params.set("art", filters.species);
  if (filters.taxonId) params.set("taxon", filters.taxonId);
  if (filters.group) params.set("gruppe", filters.group);
  if (filters.fylke) params.set("fylke", filters.fylke);
  if (filters.kommune) params.set("kommune", filters.kommune);
  if (filters.period) params.set("periode", filters.period);
  if (filters.period === "custom" || !filters.period) {
    if (filters.from) params.set("fra", filters.from);
    if (filters.to) params.set("til", filters.to);
  }
  if (filters.fromMonth) params.set("fraMnd", filters.fromMonth);
  if (filters.toMonth) params.set("tilMnd", filters.toMonth);
  if (filters.precision) params.set("presisjon", filters.precision);
  if (filters.redlist) params.set("rodliste", filters.redlist);
  if (filters.place) params.set("sted", filters.place);
  if (filters.imagesOnly) params.set("bilde", "1");
  if (filters.area) params.set("omrade", filters.area.bounds.flat().map((n) => n.toFixed(5)).join(","));
  if (filters.limit !== 1000) params.set("maks", String(filters.limit));
  history.replaceState(null, "", params.toString() ? `?${params}` : location.pathname);
}

function readUrl() {
  const params = new URLSearchParams(location.search);
  if (!params.toString()) return false;
  el("species").value = params.get("art") || "";
  state.taxonId = params.get("taxon") ? Number(params.get("taxon")) : null;
  el("group").value = params.get("gruppe") || "";
  el("fylke").value = params.get("fylke") || "";
  fillKommuner(el("fylke").value, params.get("kommune"));
  el("from").value = params.get("fra") || "";
  el("to").value = params.get("til") || "";
  el("period").value = params.get("periode") || (params.get("fra") || params.get("til") ? "custom" : "");
  el("fromMonth").value = params.get("fraMnd") || "";
  el("toMonth").value = params.get("tilMnd") || "";
  el("precision").value = params.get("presisjon") || "";
  // Older links used rodliste=1 for the plain "only red-listed" toggle.
  const redlist = params.get("rodliste");
  el("redlist").value = redlist === "1" ? "redlisted" : redlist || "";
  el("place").value = params.get("sted") || "";
  el("imagesOnly").checked = params.get("bilde") === "1";

  const area = (params.get("omrade") || "").split(",").map(Number);
  if (area.length === 4 && area.every(Number.isFinite)) {
    state.area = {
      wkt: UTM33.bboxToWkt(area[1], area[0], area[3], area[2]),
      bounds: [[area[0], area[1]], [area[2], area[3]]],
    };
  }
  if (params.get("maks")) el("limit").value = params.get("maks");
  syncDateFields();
  return true;
}

/* ---------- presets ---------- */

const PRESETS = {
  "kantarell-nordland": { species: "kantarell", fylke: "18" },
  "kantarell-presis": { species: "kantarell", fylke: "18", precision: "100" },
  "sopp-bodo": { group: "9", fylke: "18", kommune: "1804" },
  "soppsesong": { group: "9", fylke: "18", fromMonth: "8", toMonth: "10" },
  "steinsopp-trondelag": { species: "steinsopp", fylke: "50" },
  "rodlistet-sopp": { group: "9", fylke: "18", redlist: "threatened" },
};

function applyPreset(name) {
  const preset = PRESETS[name];
  if (!preset) return;
  resetForm();
  el("species").value = preset.species || "";
  state.taxonId = null;
  el("group").value = preset.group || "";
  el("fylke").value = preset.fylke || "";
  fillKommuner(preset.fylke || "", preset.kommune);
  el("period").value = "";
  el("from").value = "";
  el("to").value = "";
  el("fromMonth").value = preset.fromMonth || "";
  el("toMonth").value = preset.toMonth || "";
  el("precision").value = preset.precision || "";
  el("redlist").value = preset.redlist || "";
  el("place").value = "";
  el("imagesOnly").checked = Boolean(preset.imagesOnly);
  syncDateFields();
  runSearch();
  document.getElementById("resultat").scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ---------- search ---------- */

async function runSearch(options) {
  if (state.searching) return;
  // Any search started from the form replaces a map-area filter, otherwise the
  // old rectangle would silently keep narrowing later searches.
  if (!options || !options.keepArea) {
    if (state.area && options && options.fromForm) clearArea();
  }
  const filters = readFilters();

  if (!hasAnyFilter(filters)) {
    setStatus("Velg minst ett filter — art, artsgruppe, område eller tidsrom.", true);
    return;
  }

  state.searching = true;
  el("search").disabled = true;
  closeSuggestions();

  try {
    if (filters.species && !filters.taxonId) {
      setStatus(`Slår opp <strong>${escapeHtml(filters.species)}</strong> …`);
      const hit = await resolveTaxon(filters.species);
      if (!hit) {
        setStatus(`Fant ingen art som heter «${escapeHtml(filters.species)}».`, true);
        return;
      }
      filters.taxonId = hit.TaxonId;
      state.taxonId = hit.TaxonId;
      el("species").value = hit.PrefferedPopularname || hit.ValidScientificName;
      filters.species = el("species").value;
    }

    setStatus("Henter observasjoner …");
    const { observations, total, clientSide } = await fetchObservations(filters, (loaded, count) => {
      setStatus(`Henter … <strong>${loaded}</strong> av ${count} observasjoner`);
    });

    state.observations = observations;
    renderMap(observations);
    renderTable(observations);
    renderPlaces(observations);
    renderSpecies(observations);
    el("csv").disabled = !observations.length;
    el("geojson").disabled = !observations.length;
    writeUrl(filters);

    const where = describeArea(filters);
    if (!observations.length) {
      setStatus(`Ingen treff${where}. Prøv et større område eller fjern noen filtre.`);
    } else {
      // With a season or place filter the API's total counts rows we discarded,
      // so it must not be presented as "there are more where these came from".
      const capped = !clientSide && total > observations.length
        ? ` (av <strong>${total}</strong> totalt — øk «maks antall» for flere)` : "";
      setStatus(`<strong>${observations.length}</strong> observasjoner${where}${capped}.`);
    }
  } catch (error) {
    setStatus(`Noe gikk galt: ${escapeHtml(error.message)}`, true);
  } finally {
    state.searching = false;
    el("search").disabled = false;
  }
}

function describeArea(filters) {
  const parts = [];
  const kommune = state.regions.kommuner.find((k) => String(k.id) === String(filters.kommune));
  const fylke = state.regions.fylker.find((f) => String(f.id) === String(filters.fylke));
  if (filters.area) parts.push("i kartutsnittet");
  else if (kommune) parts.push(`i ${kommune.name}`);
  else if (fylke) parts.push(`i ${fylke.name}`);

  if (filters.fromMonth || filters.toMonth) {
    const from = MONTHS[(Number(filters.fromMonth) || 1) - 1];
    const to = MONTHS[(Number(filters.toMonth) || 12) - 1];
    parts.push(from === to ? `i ${from}` : `fra ${from} til ${to}`);
  }
  if (filters.precision) {
    parts.push(filters.precision === "1000"
      ? "stedfestet innenfor 1 km"
      : `stedfestet innenfor ${filters.precision} m`);
  }
  if (filters.place) parts.push(`med «${filters.place}» i stedsnavnet`);
  return parts.length ? ` ${parts.join(", ")}` : "";
}

/* ---------- bootstrap ---------- */

async function loadReferenceData() {
  const [regions, groups] = await Promise.all([
    fetch("data/regions.json").then((r) => r.json()),
    fetch("data/taxongroups.json").then((r) => r.json()),
  ]);
  state.regions = regions;
  state.groups = groups;

  el("fylke").innerHTML = '<option value="">Hele Norge</option>' +
    regions.fylker.map((f) => `<option value="${f.id}">${escapeHtml(f.name)}</option>`).join("");
  el("group").innerHTML = '<option value="">Alle grupper</option>' +
    groups.map((g) => `<option value="${g.id}">${escapeHtml(capitalise(g.name))}</option>`).join("");
}

/* Called via the prototype: a form exposes its fields as properties, so a
 * control with id="reset" would shadow the built-in method. */
function resetForm() {
  HTMLFormElement.prototype.reset.call(el("filters"));
  state.taxonId = null;
  fillKommuner("");
  clearArea();
  syncDateFields();
}

function wireEvents() {
  el("filters").addEventListener("submit", (event) => {
    event.preventDefault();
    runSearch({ fromForm: true });
  });

  el("species").addEventListener("input", (event) => {
    state.taxonId = null;
    suggest(event.target.value.trim());
  });
  el("species").addEventListener("blur", () => setTimeout(closeSuggestions, 120));

  el("fylke").addEventListener("change", (event) => fillKommuner(event.target.value));
  el("period").addEventListener("change", syncDateFields);
  el("searchHere").addEventListener("click", useMapView);
  el("clearArea").addEventListener("click", () => {
    clearArea();
    runSearch();
  });

  el("clearFilters").addEventListener("click", () => {
    resetForm();
    history.replaceState(null, "", location.pathname);
    setStatus("");
  });

  document.querySelectorAll(".tab").forEach((tab) =>
    tab.addEventListener("click", () => showView(tab.dataset.view))
  );

  document.querySelectorAll(".chip").forEach((chip) =>
    chip.addEventListener("click", () => applyPreset(chip.dataset.preset))
  );

  el("table").querySelectorAll("th[data-sort]").forEach((th) =>
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      sortAsc = key === sortKey ? !sortAsc : key !== "date";
      sortKey = key;
      renderTable(state.observations);
    })
  );

  el("csv").addEventListener("click", () =>
    download(`${fileStem()}.csv`, toCsv(state.observations), "text/csv;charset=utf-8")
  );
  el("geojson").addEventListener("click", () =>
    download(`${fileStem()}.geojson`, toGeoJson(state.observations), "application/geo+json")
  );
  el("copyLink").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      setStatus("Lenken er kopiert — den husker filtrene dine.");
    } catch {
      setStatus(location.href);
    }
  });
}

(async function start() {
  initMap();
  fillMonths();
  wireEvents();
  try {
    await loadReferenceData();
  } catch (error) {
    setStatus(`Klarte ikke å laste fylke- og gruppelister: ${escapeHtml(error.message)}`, true);
    return;
  }
  if (readUrl()) {
    showArea();
    runSearch({ keepArea: true });
  } else {
    setStatus("Velg art og område, eller prøv et av hurtigsøkene over.");
  }
})();
