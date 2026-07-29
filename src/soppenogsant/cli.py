"""Command line interface for soppenogsant."""

from __future__ import annotations

import argparse
import csv
import json
import sys

from . import __version__, geo
from .client import ArtskartClient, ArtskartError, ObservationFilter, summarise
from .models import CSV_FIELDS, to_geojson
from .regions import COUNTIES, LEGACY_COUNTIES


REDLIST_SETS = {
    "redlisted": ["CR", "EN", "VU", "NT", "DD"],
    "threatened": ["CR", "EN", "VU"],
}


def _redlist_status(values) -> list[str]:
    """Expand the shorthands 'redlisted' and 'threatened' into categories."""
    out: list[str] = []
    for value in values or []:
        out.extend(REDLIST_SETS.get(value.lower(), [value.upper()]))
    return out


def _build_filter(args, client: ArtskartClient) -> ObservationFilter:
    taxon_ids = list(args.taxon or [])
    for name in args.name or []:
        taxon_ids.append(client.resolve_taxon_id(name))

    bbox = geo.parse_bbox(args.bbox) if args.bbox else None
    return ObservationFilter(
        taxon_ids=taxon_ids,
        taxon_groups=list(args.group or []),
        counties=list(args.county or []),
        areas=list(args.kommune or []),
        from_date=getattr(args, "from_date", None),
        to_date=args.to_date,
        bbox=bbox,
        wkt=args.wkt,
        only_with_images=args.images_only,
        redlist_status=_redlist_status(args.status),
        max_precision_m=args.precision,
        include_child_taxa=not args.no_children,
    )


def _in_season(obs, from_month: int | None, to_month: int | None) -> bool:
    """Month-of-year filter, applied locally because the API only knows dates."""
    if from_month is None and to_month is None:
        return True
    if obs.date is None:
        return False
    month = obs.date.month
    start = from_month or 1
    end = to_month or 12
    # Seasons may wrap the new year, e.g. November to February.
    if start <= end:
        return start <= month <= end
    return month >= start or month <= end


def _apply_season(observations, args):
    from_month = getattr(args, "from_month", None)
    to_month = getattr(args, "to_month", None)
    if from_month is None and to_month is None:
        return observations
    return [o for o in observations if _in_season(o, from_month, to_month)]


def _write_csv(observations, path: str) -> None:
    stream = sys.stdout if path == "-" else open(path, "w", newline="", encoding="utf-8-sig")
    try:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for obs in observations:
            writer.writerow(obs.to_flat_dict())
    finally:
        if stream is not sys.stdout:
            stream.close()


def _write_json(payload, path: str) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if path == "-":
        print(text)
    else:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)


def _print_table(observations) -> None:
    for obs in observations:
        coords = (
            f"{obs.latitude:.4f}, {obs.longitude:.4f}"
            if obs.latitude is not None and obs.longitude is not None
            else "-"
        )
        name = obs.vernacular_name or obs.scientific_name or "?"
        print(
            f"{obs.date.isoformat() if obs.date else '?':10}  {name:28.28}  "
            f"{coords:>20}  {(obs.municipality or '-'):18.18}  {(obs.collector or '-'):24.24}"
        )


def cmd_taxa(args) -> int:
    client = ArtskartClient()
    hits = client.search_taxa(args.term)
    if args.json:
        _write_json(hits, "-")
        return 0
    if not hits:
        print(f"No taxon matched {args.term!r}", file=sys.stderr)
        return 1
    for hit in hits[: args.limit]:
        popular = hit.get("PrefferedPopularname") or ""
        status = next(
            (
                tag.get("Tag")
                for tag in hit.get("TaxonTags") or []
                if tag.get("Prefix") == "RL2021" and tag.get("Context") == "N"
            ),
            "",
        )
        status = f"[{status}]" if status else ""
        print(
            f"{hit.get('TaxonId'):>8}  {hit.get('ValidScientificName', ''):42.42} "
            f"{popular:22.22} {hit.get('TaxonGroup', ''):24.24} {status}"
        )
    return 0


def cmd_observations(args) -> int:
    client = ArtskartClient()
    filters = _build_filter(args, client)
    if filters.is_empty():
        print(
            "Refusing to download all of Norway - add --name/--taxon/--county/--bbox/"
            "--group or a date range.",
            file=sys.stderr,
        )
        return 2

    if args.count:
        # A season filter is applied locally, so the server-side total would
        # count records that are about to be discarded.
        if getattr(args, "from_month", None) or getattr(args, "to_month", None):
            print(len(_apply_season(client.observations(filters, limit=args.limit), args)))
        else:
            print(client.count(filters))
        return 0

    observations = _apply_season(client.observations(filters, limit=args.limit), args)

    if args.csv:
        _write_csv(observations, args.csv)
    elif args.geojson:
        _write_json(to_geojson(observations), args.geojson)
    elif args.json:
        _write_json([obs.to_dict() for obs in observations], "-")
    else:
        _print_table(observations)

    if not args.json and args.csv != "-" and args.geojson != "-":
        print(f"-- {len(observations)} observations", file=sys.stderr)
    return 0


def cmd_stats(args) -> int:
    client = ArtskartClient()
    filters = _build_filter(args, client)
    if filters.is_empty():
        print("Add at least one filter before asking for stats.", file=sys.stderr)
        return 2
    observations = _apply_season(client.observations(filters, limit=args.limit), args)
    rows = summarise(observations, args.by)
    width = max((len(name) for name, _ in rows), default=10)
    for name, number in rows[: args.top]:
        print(f"{name:<{width}}  {number:>6}")
    print(f"-- {len(observations)} observations grouped by {args.by}", file=sys.stderr)
    return 0


def cmd_counties(_args) -> int:
    for name, number in sorted(COUNTIES.items(), key=lambda item: item[1]):
        print(f"{number:>4}  {name}")
    print("\nLegacy merged counties (2018-2024):", file=sys.stderr)
    for name, number in sorted(LEGACY_COUNTIES.items(), key=lambda item: item[1]):
        print(f"{number:>4}  {name}", file=sys.stderr)
    return 0


def cmd_kommuner(args) -> int:
    from .regions import municipalities

    county_names = {county_id: name.title() for name, county_id in COUNTIES.items()}
    for kommune in municipalities():
        if args.search and args.search.lower() not in kommune["name"].lower():
            continue
        print(f"{kommune['id']:>5}  {kommune['name']:<24} {county_names.get(kommune['fylke'], '')}")
    return 0


def cmd_groups(_args) -> int:
    for row in ArtskartClient().taxon_groups():
        print(f"{row.get('Key'):>4}  {row.get('Value')}")
    return 0


def _add_filter_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", action="append", help="species name, Norwegian or scientific")
    parser.add_argument("--taxon", action="append", type=int, help="taxon id")
    parser.add_argument("--group", action="append", type=int, help="taxon group id (see 'groups')")
    parser.add_argument("--county", action="append", help="county name or id (see 'counties')")
    parser.add_argument("--kommune", action="append", help="kommune name or number (see 'kommuner')")
    parser.add_argument("--from", dest="from_date", help="start date, YYYY-MM-DD")
    parser.add_argument("--to", dest="to_date", help="end date, YYYY-MM-DD")
    parser.add_argument("--bbox", help="lonMin,latMin,lonMax,latMax in WGS84")
    parser.add_argument("--wkt", help="POLYGON((lon lat, ...)) in WGS84")
    parser.add_argument("--status", action="append",
                        help="red list status: a category (EN, VU, NT ...) or the "
                             "shorthands 'redlisted' or 'threatened'")
    parser.add_argument("--precision", type=int, choices=[10, 100, 1000],
                        help="only records located to within this many metres")
    parser.add_argument("--from-month", type=int, choices=range(1, 13), metavar="1-12",
                        help="season start month, any year")
    parser.add_argument("--to-month", type=int, choices=range(1, 13), metavar="1-12",
                        help="season end month, any year")
    parser.add_argument("--images-only", action="store_true", help="only records with photos")
    parser.add_argument("--no-children", action="store_true", help="exclude subordinate taxa")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sopp",
        description="Query Norwegian species observations from the Artskart public API.",
    )
    parser.add_argument("--version", action="version", version=f"soppenogsant {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_taxa = sub.add_parser("taxa", help="search for taxa by name")
    p_taxa.add_argument("term")
    p_taxa.add_argument("--limit", type=int, default=20)
    p_taxa.add_argument("--json", action="store_true")
    p_taxa.set_defaults(func=cmd_taxa)

    p_obs = sub.add_parser("obs", help="search observations")
    _add_filter_arguments(p_obs)
    p_obs.add_argument("--limit", type=int, default=100, help="max records (default 100)")
    p_obs.add_argument("--count", action="store_true", help="print only the total count")
    p_obs.add_argument("--csv", help="write CSV to path ('-' for stdout)")
    p_obs.add_argument("--geojson", help="write GeoJSON to path ('-' for stdout)")
    p_obs.add_argument("--json", action="store_true")
    p_obs.set_defaults(func=cmd_observations)

    p_stats = sub.add_parser("stats", help="group observations by a field")
    _add_filter_arguments(p_stats)
    p_stats.add_argument(
        "--by", default="municipality",
        help="field to group by, e.g. municipality, county, scientific_name, collector",
    )
    p_stats.add_argument("--top", type=int, default=25)
    p_stats.add_argument("--limit", type=int, default=1000)
    p_stats.set_defaults(func=cmd_stats)

    p_counties = sub.add_parser("counties", help="list county ids")
    p_counties.set_defaults(func=cmd_counties)

    p_kommuner = sub.add_parser("kommuner", help="list kommune numbers")
    p_kommuner.add_argument("search", nargs="?", help="filter by name fragment")
    p_kommuner.set_defaults(func=cmd_kommuner)

    p_groups = sub.add_parser("groups", help="list taxon group ids")
    p_groups.set_defaults(func=cmd_groups)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ArtskartError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
