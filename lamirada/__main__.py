"""Command line: python3 -m lamirada <command> (contract §12)."""

import argparse
import importlib
import sys

MODULES = {
    "ingest": "lamirada.ingest",
    "write": "lamirada.writer",
    "build": "lamirada.site.build",
    "run": "lamirada.pipeline",
}

VERIFY_NAMES = [
    "sections",
    "article",
    "seo",
    "sitemap",
    "lighthouse",
    "adsense",
    "ingest",
    "dedup",
    "fidelity",
    "schedule",
    "cost",
]


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default="config/site.toml")
    common.add_argument("--content", default="content")
    common.add_argument("--out", default="dist")

    parser = argparse.ArgumentParser(prog="python3 -m lamirada")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ingest", parents=[common])
    p.add_argument("--date", metavar="AAAA-MM-DD")
    p.add_argument("--from-files", metavar="DIR")

    p = sub.add_parser("write", parents=[common])
    p.add_argument("--limit", type=int, metavar="N")

    p = sub.add_parser("build", parents=[common])
    p.add_argument("--base-url", metavar="URL")

    p = sub.add_parser("run", parents=[common])
    p.add_argument("--commit", action="store_true")
    p.add_argument(
        "--deploy-branch",
        metavar="NAME",
        help="default: deploy.production_branch from the config",
    )

    p = sub.add_parser("verify", parents=[common])
    p.add_argument("name", choices=VERIFY_NAMES)
    p.add_argument("--site", metavar="DIR", help="default: the value of --out")
    p.add_argument("--report-dir", metavar="DIR")
    return parser


def dispatch(module_name, label, args):
    """Import `module_name` lazily and return its main(args)."""
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        # Only a missing target module (or a missing parent package) means
        # "not implemented"; a broken import inside the module must surface.
        if e.name is None or not (module_name == e.name or module_name.startswith(e.name + ".")):
            raise
        print(f"not implemented: {label}")
        return 2
    return module.main(args)


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "verify":
        if args.site is None:
            args.site = args.out
        return dispatch(f"lamirada.verify.{args.name}", f"verify {args.name}", args)
    if args.command == "run" and args.deploy_branch is None:
        from lamirada import config

        try:
            cfg = config.load(args.config)
        except config.ConfigError as e:
            print(e)
            return 2
        args.deploy_branch = cfg["deploy"]["production_branch"]
    return dispatch(MODULES[args.command], args.command, args)


if __name__ == "__main__":
    sys.exit(main())
