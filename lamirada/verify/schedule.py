"""verify schedule (contract §12): daily.yml declares a daily cron and the last
run of the workflow on GitHub was created in the last 26 hours."""

import datetime
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from lamirada import config as config_mod
from lamirada.sources import net

WORKFLOWS_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
RUNS_URL = "https://api.github.com/repos/{}/actions/workflows/{}/runs?per_page=1"
MAX_AGE = datetime.timedelta(hours=26)
TIMEOUT_SECONDS = 30
CRON_LINE = re.compile(r"^\s*-?\s*cron:\s*['\"]?([^'\"#]+?)['\"]?\s*(#.*)?$")


def is_daily(expr):
    """True for `M H * * *` with a fixed minute (0-59) and hour (0-23)."""
    fields = expr.split()
    if len(fields) != 5 or fields[2:] != ["*", "*", "*"]:
        return False
    minute, hour = fields[0], fields[1]
    return (
        minute.isdigit() and hour.isdigit() and int(minute) <= 59 and int(hour) <= 23
    )


def cron_expressions(text):
    """Every `cron:` value of a workflow file, read line by line."""
    found = []
    for line in text.splitlines():
        match = CRON_LINE.match(line)
        if match:
            found.append(match.group(1).strip())
    return found


def github_get(url, base_url):
    """JSON body of a GitHub API GET; NetworkUnavailable without a response."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": net.user_agent(base_url),
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, OSError) as e:
        raise net.NetworkUnavailable(f"{url}: {getattr(e, 'reason', e)}") from e


def main(args):
    try:
        cfg = config_mod.load(args.config)
    except config_mod.ConfigError as e:
        print(e)
        return 2
    workflow = cfg["github"]["workflow"]
    path = WORKFLOWS_DIR / workflow
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        print(f"{workflow}: cannot read: {e}")
        return 1
    crons = cron_expressions(text)
    if not any(is_daily(expr) for expr in crons):
        print(f"{workflow}: no daily cron (found: {crons or 'none'})")
        return 1
    print(f"{workflow}: cron {', '.join(crons)}")

    repo = cfg["github"]["repository"].strip()
    if not repo:
        print("github.repository is empty: nothing to check")
        return 77
    url = RUNS_URL.format(repo, workflow)
    try:
        data = github_get(url, cfg["site"]["base_url"])
    except net.NetworkUnavailable as e:
        print(f"no network: {e}")
        return 77
    except urllib.error.HTTPError as e:
        print(f"GitHub API: HTTP {e.code} for {url}")
        return 77
    except ValueError as e:
        print(f"GitHub API: invalid JSON: {e}")
        return 1
    runs = data.get("workflow_runs") or []
    if not runs:
        print(f"{repo}: {workflow} has no runs yet")
        return 77
    created = runs[0].get("created_at", "")
    print(f"last run created_at: {created}")
    try:
        created_at = datetime.datetime.fromisoformat(created)
    except ValueError:
        print(f"last run: invalid created_at {created!r}")
        return 1
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=datetime.UTC)
    age = datetime.datetime.now(datetime.UTC) - created_at
    if age > MAX_AGE:
        print(f"last run is older than 26 h ({age})")
        return 1
    print("OK")
    return 0
