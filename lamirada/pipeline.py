"""Command `run` (contract §1, §12): ingest → write → build → gate → deploy → commit.

It keeps no state of its own: everything that persists is in --content.
"""

import argparse
import importlib
import json
import os
import shutil
import subprocess

from lamirada import config, fmt, ingest, store, writer
from lamirada.site import build

REQUIRED_ENV = ("GROQ_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID")
WRANGLER = "wrangler@4.169.1"
# Verifications that must give 0, and those that may also give 77 (§12).
GATE_STRICT = ("sections", "article", "seo", "sitemap", "fidelity")
GATE_OPTIONAL = ("adsense", "lighthouse")


def count_published(content_dir):
    return sum(1 for a in store.load_articles(content_dir) if a.get("status") == "published")


def verify(name, args):
    """Exit code of `verify <name>` on --out and --content."""
    vargs = argparse.Namespace(
        config=args.config,
        content=args.content,
        out=args.out,
        site=args.out,
        report_dir=None,
        name=name,
    )
    return importlib.import_module(f"lamirada.verify.{name}").main(vargs)


def deploy_command(npx, out_dir, project_name, branch):
    return [
        npx,
        "--yes",
        WRANGLER,
        "pages",
        "deploy",
        str(out_dir),
        f"--project-name={project_name}",
        f"--branch={branch}",
        "--commit-dirty=true",
    ]


def commit_content(content_dir, day):
    """git add + commit `content: AAAA-MM-DD` (only with changes) + push; True if pushed."""
    if subprocess.run(["git", "add", str(content_dir)]).returncode != 0:
        return False
    staged = subprocess.run(["git", "diff", "--cached", "--quiet", "--", str(content_dir)])
    if staged.returncode == 0:
        print("commit: no content changes")
        return False
    if subprocess.run(["git", "commit", "-m", f"content: {day}"]).returncode != 0:
        return False
    return subprocess.run(["git", "push"]).returncode == 0


def main(args):
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        print("cannot run: missing environment variables: " + ", ".join(missing))
        return 77
    npx = shutil.which("npx")
    if not npx:
        print("cannot run: no npx found")
        return 77
    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:
        print(e)
        return 2
    branch = getattr(args, "deploy_branch", None) or cfg["deploy"]["production_branch"]

    before = count_published(args.content)
    code = ingest.main(
        argparse.Namespace(
            config=args.config, content=args.content, out=args.out, date=None, from_files=None
        )
    )
    if code == 77:
        return 77
    writer.main(argparse.Namespace(config=args.config, content=args.content, out=args.out, limit=None))
    after = count_published(args.content)

    gate = {}
    try:
        build.build(args.content, args.out, cfg)
    except build.BuildError as e:
        print(e)
        gate["build"] = 1
    else:
        for name in GATE_STRICT + GATE_OPTIONAL:
            gate[name] = verify(name, args)
    gate_ok = all(
        code == 0 or (code == 77 and name in GATE_OPTIONAL) for name, code in gate.items()
    )

    deployed = False
    if gate_ok:
        result = subprocess.run(
            deploy_command(npx, args.out, cfg["deploy"]["project_name"], branch),
            capture_output=True,
            text=True,
        )
        print(result.stdout, end="")
        print(result.stderr, end="")
        deployed = result.returncode == 0
    else:
        print("gate failed: not deploying")

    committed = False
    if args.commit:
        committed = commit_content(args.content, fmt.now_madrid().date().isoformat())

    new = after - before
    print(
        json.dumps(
            {
                "published_before": before,
                "published_after": after,
                "new": new,
                "gate": gate,
                "deployed": deployed,
                "committed": committed,
            }
        )
    )
    return 0 if gate_ok and deployed and new > 0 else 1
