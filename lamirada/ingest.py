"""Command `ingest` (contract §4–§6): collect, choose and save pending articles."""

import datetime
import sys
import xml.etree.ElementTree as ET

from lamirada import config, fmt, select, sources, store
from lamirada.sources import boe
from lamirada.sources.net import NetworkUnavailable


def _enrich(cfg, record, from_files):
    """BOE record with its document XML; without the document it is kept as it is."""
    try:
        data = boe.fetch_documento(cfg, record["facts"]["identificador"], from_files)
        return boe.enrich(record, boe.parse_documento(data))
    except (OSError, ET.ParseError) as e:
        print(f"warning: boe document {record['key']}: {e}", file=sys.stderr)
        return record


def main(args):
    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:
        print(e)
        return 2
    now = fmt.now_madrid()
    if args.date:
        try:
            boe_date = bdns_date = datetime.date.fromisoformat(args.date)
        except ValueError:
            print(f"invalid --date: {args.date!r}")
            return 2
    else:
        boe_date = now.date()
        bdns_date = boe_date - datetime.timedelta(days=1)

    articles = store.load_articles(args.content)
    bootstrap = not any(a.get("status") == "published" for a in articles)
    state = store.load_state(args.content)
    watermark = state.get("placsp_last_updated")
    try:
        records, new_watermark = sources.collect(
            cfg,
            boe_date,
            from_files=args.from_files,
            bootstrap=bootstrap,
            watermark=watermark,
            bdns_date=bdns_date,
        )
        chosen = select.choose(records, articles, cfg, now)
        changes = select.updates(records, articles)
        chosen = [
            _enrich(cfg, r, args.from_files) if r["source"] == "boe" else r for r in chosen
        ]
    except NetworkUnavailable as e:
        print(f"no network: {e}")
        return 77
    new, updated = select.apply(args.content, chosen, changes, now)
    if new_watermark and new_watermark != watermark:
        store.save_state(args.content, {**state, "placsp_last_updated": new_watermark})
    print(f"ingest: {len(new)} new, {len(updated)} updated")
    return 0
