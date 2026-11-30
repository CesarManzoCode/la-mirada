"""verify lighthouse (contract §12, D22): mobile Lighthouse on the front page and
the newest article of a temporary build served by http.server."""

import functools
import http.server
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

from lamirada import config as config_mod
from lamirada import store
from lamirada.site import build, templates

LIGHTHOUSE = "lighthouse@13.6.0"
CHROME_NAMES = ("chromium", "chromium-browser", "google-chrome")
THRESHOLDS = {"performance": 0.90, "accessibility": 0.95, "seo": 0.95}
TIMEOUT = 300


def find_chrome():
    """Path of Chromium: CHROME_PATH if it is a file, else the first one on PATH."""
    env = os.environ.get("CHROME_PATH", "").strip()
    if env and Path(env).is_file():
        return env
    for name in CHROME_NAMES:
        path = shutil.which(name)
        if path:
            return path
    return None


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def command(npx, url, output):
    return [
        npx,
        "--yes",
        LIGHTHOUSE,
        url,
        "--output=json",
        f"--output-path={output}",
        "--only-categories=performance,accessibility,seo",
        "--form-factor=mobile",
        "--quiet",
        "--chrome-flags=--headless=new --no-sandbox",
        "--blocked-url-patterns=*googlesyndication.com*",
        "--blocked-url-patterns=*doubleclick.net*",
    ]


def evaluate(name, report):
    """(score lines, failure lines) of a Lighthouse JSON report."""
    scores, failures = [], []
    form_factor = (report.get("configSettings") or {}).get("formFactor")
    if form_factor != "mobile":
        failures.append(f"{name}: form factor is {form_factor}, expected mobile")
    categories = report.get("categories") or {}
    for category, minimum in THRESHOLDS.items():
        score = (categories.get(category) or {}).get("score")
        if not isinstance(score, (int, float)):
            scores.append(f"{name}: {category} none")
            failures.append(f"{name}: {category} has no score")
            continue
        scores.append(f"{name}: {category} {score:.2f}")
        if score < minimum:
            failures.append(f"{name}: {category} {score:.2f} < {minimum:.2f}")
    return scores, failures


def run(npx, chrome, url, output):
    """Run Lighthouse on `url`; return the parsed report or a failure reason (str)."""
    env = dict(os.environ, CHROME_PATH=chrome)
    try:
        result = subprocess.run(
            command(npx, url, output), env=env, capture_output=True, text=True, timeout=TIMEOUT
        )
    except subprocess.TimeoutExpired:
        return f"lighthouse timed out after {TIMEOUT} s"
    if result.returncode != 0:
        tail = (result.stderr or result.stdout).strip().splitlines()[-1:]
        return f"lighthouse exited with {result.returncode}: {' '.join(tail)}"
    try:
        return json.loads(Path(output).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return f"cannot read the report {output}: {e}"


def main(args):
    chrome = find_chrome()
    if not chrome:
        print("no Chromium found (CHROME_PATH, " + ", ".join(CHROME_NAMES) + ")")
        return 77
    npx = shutil.which("npx")
    if not npx:
        print("no npx found")
        return 77
    try:
        cfg = config_mod.load(args.config)
    except config_mod.ConfigError as e:
        print(e)
        return 2
    articles = build.published(store.load_articles(args.content))
    if not articles:
        print(f"{args.content}: no published article to measure")
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "site"
        port = free_port()
        base_url = f"http://127.0.0.1:{port}"
        try:
            build.build(args.content, site, cfg, base_url)
        except build.BuildError as e:
            print(e)
            return 1
        report_dir = getattr(args, "report_dir", None)
        report_dir = Path(report_dir) if report_dir else Path(tmp) / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        handler = functools.partial(QuietHandler, directory=str(site))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        scores, failures = [], []
        try:
            targets = [("home", "/"), ("article", templates.article_path(articles[0]))]
            for name, path in targets:
                report = run(npx, chrome, base_url + path, report_dir / f"{name}.json")
                if isinstance(report, str):
                    failures.append(f"{name}: {report}")
                    continue
                s, f = evaluate(name, report)
                scores += s
                failures += f
        finally:
            server.shutdown()
            server.server_close()
    for line in scores:
        print(line)
    if failures:
        for line in failures:
            print(line)
        return 1
    print("OK")
    return 0
