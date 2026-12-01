import argparse
import contextlib
import datetime
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from lamirada import config, fmt, pipeline

ROOT = Path(__file__).resolve().parent.parent
SITE_TOML = ROOT / "config" / "site.toml"
NOW = datetime.datetime(2026, 11, 30, 9, 31, 0, tzinfo=fmt.MADRID)
ENV = {
    "GROQ_API_KEY": "groq-test",
    "CLOUDFLARE_API_TOKEN": "cf-test",
    "CLOUDFLARE_ACCOUNT_ID": "acct-test",
}
NPX = "/usr/bin/npx"


def make_args(commit=False, deploy_branch="main"):
    return argparse.Namespace(
        config=str(SITE_TOML),
        content="content-test",
        out="dist-test",
        commit=commit,
        deploy_branch=deploy_branch,
    )


class Runner:
    """Fake subprocess.run: records every command; `git diff --cached` reports changes."""

    def __init__(self, deploy_code=0, staged_changes=True):
        self.calls = []
        self.deploy_code = deploy_code
        self.staged_changes = staged_changes

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        code = 0
        if cmd[0] == NPX:
            code = self.deploy_code
        elif cmd[:3] == ["git", "diff", "--cached"]:
            code = 1 if self.staged_changes else 0
        return subprocess.CompletedProcess(cmd, code, stdout="https://abc.la-mirada.pages.dev\n", stderr="")

    def git(self):
        return [c for c in self.calls if c[0] == "git"]

    def deploys(self):
        return [c for c in self.calls if c[0] == NPX]


class PipelineTest(unittest.TestCase):
    def run_pipeline(
        self,
        args,
        gate=None,
        published=(3, 5),
        ingest_code=0,
        runner=None,
        env=ENV,
        npx=NPX,
    ):
        gate = gate or {}
        runner = runner or Runner()
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict("os.environ", env, clear=True))
            stack.enter_context(mock.patch.object(pipeline.shutil, "which", return_value=npx))
            self.ingest = stack.enter_context(
                mock.patch.object(pipeline.ingest, "main", return_value=ingest_code)
            )
            self.writer = stack.enter_context(mock.patch.object(pipeline.writer, "main", return_value=0))
            stack.enter_context(
                mock.patch.object(pipeline, "count_published", side_effect=list(published))
            )
            self.build = stack.enter_context(mock.patch.object(pipeline.build, "build", return_value=10))
            self.verify = stack.enter_context(
                mock.patch.object(pipeline, "verify", side_effect=lambda name, a: gate.get(name, 0))
            )
            stack.enter_context(mock.patch.object(pipeline.subprocess, "run", side_effect=runner))
            stack.enter_context(mock.patch.object(pipeline.fmt, "now_madrid", return_value=NOW))
            stack.enter_context(contextlib.redirect_stdout(out))
            code = pipeline.main(args)
        self.runner = runner
        self.output = out.getvalue()
        return code

    def summary(self):
        return json.loads(self.output.strip().splitlines()[-1])

    def test_missing_env_variable_is_77(self):
        for name in pipeline.REQUIRED_ENV:
            env = {k: v for k, v in ENV.items() if k != name}
            with self.subTest(name=name):
                code = self.run_pipeline(make_args(commit=True), env=env)
                self.assertEqual(code, 77)
                self.assertIn(name, self.output)
                self.ingest.assert_not_called()
                self.assertEqual(self.runner.calls, [])

    def test_no_npx_is_77(self):
        code = self.run_pipeline(make_args(commit=True), npx=None)
        self.assertEqual(code, 77)
        self.assertIn("npx", self.output)
        self.ingest.assert_not_called()
        self.assertEqual(self.runner.calls, [])

    def test_happy_path_deploys_and_returns_0(self):
        code = self.run_pipeline(make_args(deploy_branch="preview"))
        self.assertEqual(code, 0)
        project = config.load(SITE_TOML)["deploy"]["project_name"]
        self.assertEqual(
            self.runner.deploys(),
            [
                [
                    NPX,
                    "--yes",
                    "wrangler@4.169.1",
                    "pages",
                    "deploy",
                    "dist-test",
                    f"--project-name={project}",
                    "--branch=preview",
                    "--commit-dirty=true",
                ]
            ],
        )
        self.assertEqual(self.runner.git(), [])
        self.assertIn("https://abc.la-mirada.pages.dev", self.output)
        ingest_args = self.ingest.call_args.args[0]
        self.assertEqual((ingest_args.content, ingest_args.date, ingest_args.from_files), ("content-test", None, None))
        self.assertIsNone(self.writer.call_args.args[0].limit)
        self.build.assert_called_once()
        checked = [c.args[0] for c in self.verify.call_args_list]
        self.assertEqual(
            checked, ["sections", "article", "seo", "sitemap", "fidelity", "adsense", "lighthouse"]
        )
        summary = self.summary()
        self.assertEqual(
            (summary["published_before"], summary["published_after"], summary["new"]), (3, 5, 2)
        )
        self.assertTrue(summary["deployed"])
        self.assertFalse(summary["committed"])
        self.assertEqual(summary["gate"]["lighthouse"], 0)

    def test_commit_runs_add_commit_push_after_deploy(self):
        code = self.run_pipeline(make_args(commit=True))
        self.assertEqual(code, 0)
        self.assertEqual(
            self.runner.git(),
            [
                ["git", "add", "content-test"],
                ["git", "diff", "--cached", "--quiet", "--", "content-test"],
                ["git", "commit", "-m", "content: 2026-11-30"],
                ["git", "push"],
            ],
        )
        self.assertEqual(self.runner.calls[0][0], NPX)
        self.assertTrue(self.summary()["committed"])

    def test_commit_without_changes_does_not_commit(self):
        self.run_pipeline(make_args(commit=True), runner=Runner(staged_changes=False))
        self.assertNotIn("commit", [c[1] for c in self.runner.git()])
        self.assertNotIn(["git", "push"], self.runner.git())
        self.assertFalse(self.summary()["committed"])

    def test_failed_gate_does_not_deploy_but_commits(self):
        code = self.run_pipeline(make_args(commit=True), gate={"seo": 1})
        self.assertEqual(code, 1)
        self.assertEqual(self.runner.deploys(), [])
        self.assertIn(["git", "push"], self.runner.git())
        summary = self.summary()
        self.assertFalse(summary["deployed"])
        self.assertTrue(summary["committed"])
        self.assertEqual(summary["gate"]["seo"], 1)

    def test_strict_check_at_77_fails_gate(self):
        code = self.run_pipeline(make_args(), gate={"fidelity": 77})
        self.assertEqual(code, 1)
        self.assertEqual(self.runner.deploys(), [])

    def test_failed_gate_without_commit_does_nothing_in_git(self):
        code = self.run_pipeline(make_args(), gate={"article": 1})
        self.assertEqual(code, 1)
        self.assertEqual(self.runner.calls, [])

    def test_no_new_article_is_1(self):
        code = self.run_pipeline(make_args(), published=(4, 4))
        self.assertEqual(code, 1)
        self.assertEqual(len(self.runner.deploys()), 1)
        self.assertEqual(self.summary()["new"], 0)

    def test_failed_deploy_is_1(self):
        code = self.run_pipeline(make_args(), runner=Runner(deploy_code=1))
        self.assertEqual(code, 1)
        self.assertFalse(self.summary()["deployed"])

    def test_lighthouse_and_adsense_at_77_do_not_block(self):
        code = self.run_pipeline(make_args(), gate={"lighthouse": 77, "adsense": 77})
        self.assertEqual(code, 0)
        self.assertEqual(len(self.runner.deploys()), 1)
        self.assertEqual(self.summary()["gate"]["lighthouse"], 77)

    def test_ingest_without_network_is_77(self):
        code = self.run_pipeline(make_args(commit=True), ingest_code=77)
        self.assertEqual(code, 77)
        self.writer.assert_not_called()
        self.build.assert_not_called()
        self.assertEqual(self.runner.calls, [])


if __name__ == "__main__":
    unittest.main()
