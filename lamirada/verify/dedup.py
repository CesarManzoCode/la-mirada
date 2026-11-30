"""verify dedup (contract §12): ingesting the same data twice creates and changes nothing."""

import argparse
import contextlib
import io
import shutil
import tempfile
from pathlib import Path

from lamirada import ingest

RAW = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raw"


def snapshot(content_dir):
    """Relative path → bytes of every file under `content_dir`."""
    root = Path(content_dir)
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def count_articles(content_dir):
    return len(list((Path(content_dir) / "articles").glob("*/*/*.json")))


def _ingest(config_path, content_dir):
    args = argparse.Namespace(
        config=config_path, content=str(content_dir), date=None, from_files=str(RAW)
    )
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = ingest.main(args)
    return code, out.getvalue().strip()


def main(args):
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        content = Path(tmp) / "content"
        if Path(args.content).is_dir():
            shutil.copytree(args.content, content)
        else:
            content.mkdir()
        counts = []
        snapshots = []
        for run in (1, 2):
            code, output = _ingest(args.config, content)
            if code != 0:
                print(f"ingest run {run} exited with {code}: {output}")
                return 1
            counts.append(count_articles(content))
            snapshots.append(snapshot(content))
    print(f"first: {counts[0]} articles")
    print(f"second: {counts[1]} articles")
    if counts[0] == 0:
        failures.append("first ingest left no articles")
    if counts[0] != counts[1]:
        failures.append(f"article count changed: {counts[0]} -> {counts[1]}")
    first, second = snapshots
    for name in sorted(set(first) | set(second)):
        if name not in first:
            failures.append(f"created by the second ingest: {name}")
        elif name not in second:
            failures.append(f"removed by the second ingest: {name}")
        elif first[name] != second[name]:
            failures.append(f"changed by the second ingest: {name}")
    if failures:
        for line in failures:
            print(line)
        return 1
    print("OK")
    return 0
