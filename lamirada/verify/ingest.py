"""verify ingest (contract §12): the three sources give Records with id, organismo and date."""

import datetime
import xml.etree.ElementTree as ET

from lamirada import config
from lamirada.sources import bdns, boe, placsp
from lamirada.sources.net import NetworkUnavailable

DAY = datetime.date(2026, 11, 27)

# Fact that identifies the document in each source.
ID_FACT = {"boe": "identificador", "placsp": "expediente", "bdns": "codigo_concesion"}


def _boe(cfg):
    return [boe.to_record(item) for item in boe.fetch_sumario(cfg, DAY)]


def _placsp(cfg):
    records, _ = placsp.parse_feed(placsp.fetch_page(cfg))
    return records


def _bdns(cfg):
    records, _ = bdns.parse_concesiones(bdns.fetch_concesiones(cfg, DAY, DAY))
    return records


def check_records(name, records):
    """Failure lines for one source."""
    if not records:
        return [f"{name}: no records"]
    failures = []
    for record in records:
        key = record.get("key") or "(no key)"
        if not record.get("key") or not record["facts"].get(ID_FACT[name]):
            failures.append(f"{name}: {key}: no identifier")
        if not record.get("organismo"):
            failures.append(f"{name}: {key}: no organismo")
        try:
            datetime.date.fromisoformat(record.get("fecha") or "")
        except ValueError:
            failures.append(f"{name}: {key}: no valid date ({record.get('fecha')!r})")
    return failures


def main(args):
    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:
        print(e)
        return 2
    failures = []
    for name, fetch in [("boe", _boe), ("placsp", _placsp), ("bdns", _bdns)]:
        try:
            records = fetch(cfg)
        except NetworkUnavailable as e:
            print(f"no network: {e}")
            return 77
        except (OSError, ValueError, KeyError, ET.ParseError) as e:
            failures.append(f"{name}: {type(e).__name__}: {e}")
            continue
        print(f"{name}: {len(records)} records")
        failures += check_records(name, records)
    if failures:
        for line in failures:
            print(line)
        return 1
    print("OK")
    return 0
