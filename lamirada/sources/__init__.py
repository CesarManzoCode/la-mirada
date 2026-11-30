"""Collect Records from BOE, PLACSP and BDNS, from the network or from disk (contract §4, §5)."""

import datetime
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from lamirada.sources import bdns, boe, placsp

BOOTSTRAP_DAYS = 7

# A failing source does not stop the others; no network at all does (NetworkUnavailable).
_SOURCE_ERRORS = (OSError, ValueError, KeyError, ET.ParseError)


def _warn(source, error):
    print(f"warning: {source}: {error}", file=sys.stderr)


def _dedupe(records):
    seen = set()
    unique = []
    for record in records:
        if record["key"] not in seen:
            seen.add(record["key"])
            unique.append(record)
    return unique


def _updated(record):
    value = record["facts"].get("fecha_actualizacion", "")
    try:
        return datetime.datetime.fromisoformat(value)
    except ValueError:
        return None


def _boe(config, first, last):
    records = []
    day = first
    while day <= last:
        try:
            records += [boe.to_record(item) for item in boe.fetch_sumario(config, day)]
        except _SOURCE_ERRORS as e:
            _warn(f"boe {day.isoformat()}", e)
        day += datetime.timedelta(days=1)
    return records


def _placsp(config, watermark):
    """Entries newer than the watermark, up to placsp_max_pages pages, and the new watermark."""
    limit = datetime.datetime.fromisoformat(watermark) if watermark else None
    newest, newest_value = limit, watermark
    records = []
    url = placsp.FEED_URL
    for _ in range(config["sources"]["placsp_max_pages"]):
        try:
            page, next_url = placsp.parse_feed(placsp.fetch_page(config, url))
        except _SOURCE_ERRORS as e:
            _warn("placsp", e)
            break
        reached = False
        for record in page:
            updated = _updated(record)
            if limit is not None and updated is not None and updated <= limit:
                reached = True
                continue
            records.append(record)
            if updated is not None and (newest is None or updated > newest):
                newest, newest_value = updated, record["facts"]["fecha_actualizacion"]
        if reached or not next_url:
            break
        url = next_url
    return records, newest_value


def _bdns_pages(config, fetch, parse, first, last):
    items = []
    for page in range(config["sources"]["bdns_max_pages"]):
        content, is_last = parse(fetch(config, first, last, page))
        items += content
        if is_last:
            break
    return items


def _bdns(config, first, last):
    records = []
    try:
        records += _bdns_pages(config, bdns.fetch_concesiones, bdns.parse_concesiones, first, last)
    except _SOURCE_ERRORS as e:
        _warn("bdns concesiones", e)
    try:
        convocatorias = _bdns_pages(
            config, bdns.fetch_convocatorias, bdns.parse_convocatorias, first, last
        )
    except _SOURCE_ERRORS as e:
        _warn("bdns convocatorias", e)
        convocatorias = []
    details = 0
    for item in convocatorias:
        detalle = None
        # Calls with nivel1 OTROS are never candidates (§5): no detail for them.
        if details < config["sources"]["bdns_max_detail"] and bdns.ambito(item.get("nivel1")):
            details += 1
            try:
                detalle = bdns.parse_detalle(bdns.fetch_detalle(config, item.get("numeroConvocatoria")))
            except _SOURCE_ERRORS as e:
                _warn(f"bdns convocatoria {item.get('numeroConvocatoria')}", e)
        records.append(bdns.convocatoria_record(item, detalle))
    return records


def _from_files(root):
    """Every file of the §4 tree, without date filters and without network."""
    records = []
    for path in sorted((root / "boe").glob("sumario-*.json")):
        records += [boe.to_record(item) for item in boe.parse_sumario(path.read_bytes())]
    for path in sorted((root / "placsp").glob("*.atom")):
        with path.open("rb") as f:
            page, _ = placsp.parse_feed(f)
        records += page
    for path in sorted((root / "bdns").glob("concesiones-*.json")):
        page, _ = bdns.parse_concesiones(path.read_bytes())
        records += page
    for path in sorted((root / "bdns").glob("convocatorias-*.json")):
        items, _ = bdns.parse_convocatorias(path.read_bytes())
        for item in items:
            detail_path = root / "bdns" / f"convocatoria-{item.get('numeroConvocatoria')}.json"
            detalle = bdns.parse_detalle(detail_path.read_bytes()) if detail_path.is_file() else None
            records.append(bdns.convocatoria_record(item, detalle))
    return records


def collect(config, date, from_files=None, bootstrap=False, watermark=None, bdns_date=None):
    """(records, new PLACSP watermark).

    `date` is the day to ingest (`bdns_date`, if given, for the BDNS); with
    `bootstrap`, BOE and BDNS cover the 7 days ending on their day. `watermark` is the last `updated` seen in PLACSP (ISO), or
    None. With `from_files`, the §4 tree is read entirely and the watermark is
    returned unchanged.
    """
    if from_files is not None:
        return _dedupe(_from_files(Path(from_files))), watermark
    if bdns_date is None:
        bdns_date = date
    days = BOOTSTRAP_DAYS - 1 if bootstrap else 0
    records = _boe(config, date - datetime.timedelta(days=days), date)
    placsp_records, new_watermark = _placsp(config, watermark)
    records += placsp_records
    records += _bdns(config, bdns_date - datetime.timedelta(days=days), bdns_date)
    return _dedupe(records), new_watermark

