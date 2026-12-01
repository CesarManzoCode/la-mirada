import argparse
import contextlib
import datetime
import email.message
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from lamirada.verify import cost, schedule

ROOT = Path(__file__).resolve().parent.parent
SITE_TOML = ROOT / "config" / "site.toml"
DAILY = ROOT / ".github" / "workflows" / "daily.yml"
REPO = "cesar/la-mirada"
ENV = {
    "GROQ_API_KEY": "groq-test",
    "CLOUDFLARE_API_TOKEN": "cf-test",
    "CLOUDFLARE_ACCOUNT_ID": "acct-test",
}


class FakeResponse:
    def __init__(self, body, headers=None):
        self.body = json.dumps(body).encode("utf-8")
        self.headers = email.message.Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(url, code):
    return urllib.error.HTTPError(url, code, "error", email.message.Message(), None)


class OpsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write_config(self, repository=REPO, provider="cloudflare-pages"):
        text = SITE_TOML.read_text(encoding="utf-8")
        text = text.replace('repository = ""', f'repository = "{repository}"')
        text = text.replace('provider = "cloudflare-pages"', f'provider = "{provider}"')
        path = Path(self.tmp.name) / "site.toml"
        path.write_text(text, encoding="utf-8")
        return argparse.Namespace(config=str(path))

    def call(self, module, args, urlopen, env=ENV):
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict("os.environ", env, clear=True))
            opener = stack.enter_context(
                mock.patch.object(module.urllib.request, "urlopen", side_effect=urlopen)
            )
            stack.enter_context(contextlib.redirect_stdout(out))
            code = module.main(args)
        return code, out.getvalue(), opener


class DailyWorkflowTest(unittest.TestCase):
    def test_daily_yml(self):
        text = DAILY.read_text(encoding="utf-8")
        self.assertEqual(schedule.cron_expressions(text), ["23 8 * * *"])
        self.assertTrue(schedule.is_daily("23 8 * * *"))
        self.assertIn("workflow_dispatch:", text)
        self.assertIn("contents: write", text)
        self.assertIn("concurrency:", text)
        self.assertIn("timeout-minutes: 60", text)
        self.assertIn("python-version: '3.14'", text)
        self.assertIn("python3 -m lamirada run --commit", text)
        for name in ENV:
            self.assertIn(f"{name}: ${{{{ secrets.{name} }}}}", text)

    def test_is_daily(self):
        self.assertFalse(schedule.is_daily("*/5 * * * *"))
        self.assertFalse(schedule.is_daily("23 8 * * 1"))
        self.assertFalse(schedule.is_daily("23 24 * * *"))


class ScheduleTest(OpsTest):
    def runs(self, hours_ago):
        created = datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=hours_ago)
        stamp = created.strftime("%Y-%m-%dT%H:%M:%SZ")
        return lambda request, timeout: FakeResponse({"total_count": 1, "workflow_runs": [{"created_at": stamp}]})

    def test_empty_repository(self):
        code, out, opener = self.call(schedule, self.write_config(repository=""), self.runs(2))
        self.assertEqual(code, 77)
        opener.assert_not_called()

    def test_recent_run(self):
        code, out, opener = self.call(schedule, self.write_config(), self.runs(2))
        self.assertEqual(code, 0, out)
        self.assertIn("created_at", out)
        request = opener.call_args.args[0]
        self.assertEqual(
            request.full_url,
            f"https://api.github.com/repos/{REPO}/actions/workflows/daily.yml/runs?per_page=1",
        )
        self.assertEqual(request.get_header("Accept"), "application/vnd.github+json")
        self.assertIsNone(request.get_header("Authorization"))

    def test_token_header(self):
        env = dict(ENV, GITHUB_TOKEN="gh-test")
        code, out, opener = self.call(schedule, self.write_config(), self.runs(2), env=env)
        self.assertEqual(code, 0, out)
        self.assertEqual(opener.call_args.args[0].get_header("Authorization"), "Bearer gh-test")

    def test_old_run(self):
        code, out, _ = self.call(schedule, self.write_config(), self.runs(30))
        self.assertEqual(code, 1, out)

    def test_not_found(self):
        def urlopen(request, timeout):
            raise http_error(request.full_url, 404)

        code, out, _ = self.call(schedule, self.write_config(), urlopen)
        self.assertEqual(code, 77, out)

    def test_no_runs(self):
        code, out, _ = self.call(
            schedule, self.write_config(), lambda r, timeout: FakeResponse({"workflow_runs": []})
        )
        self.assertEqual(code, 77, out)

    def test_no_network(self):
        def urlopen(request, timeout):
            raise urllib.error.URLError("Name or service not known")

        code, out, _ = self.call(schedule, self.write_config(), urlopen)
        self.assertEqual(code, 77, out)

    def test_every_five_minutes(self):
        workflows = Path(self.tmp.name) / "workflows"
        workflows.mkdir()
        (workflows / "daily.yml").write_text(
            "on:\n  schedule:\n    - cron: '*/5 * * * *'\n", encoding="utf-8"
        )
        with mock.patch.object(schedule, "WORKFLOWS_DIR", workflows):
            code, out, _ = self.call(schedule, self.write_config(), self.runs(2))
        self.assertEqual(code, 1, out)


class CostTest(OpsTest):
    def services(self, price=0, tpm="8000", private=False):
        def urlopen(request, timeout):
            url = request.full_url
            if url.startswith("https://api.cloudflare.com/"):
                self.assertEqual(request.get_header("Authorization"), "Bearer cf-test")
                return FakeResponse(
                    {"success": True, "result": [{"id": "s1", "price": price, "rate_plan": {"public_name": "Free"}}]}
                )
            if url.startswith("https://api.groq.com/"):
                body = json.loads(request.data)
                self.assertEqual(body["max_completion_tokens"], 1)
                return FakeResponse(
                    {"choices": []},
                    {"x-ratelimit-limit-tokens": tpm, "x-ratelimit-limit-requests": "1000"},
                )
            if url == f"https://api.github.com/repos/{REPO}":
                return FakeResponse({"full_name": REPO, "private": private})
            raise AssertionError(url)

        return urlopen

    def test_no_credentials(self):
        code, out, opener = self.call(cost, self.write_config(), self.services(), env={})
        self.assertEqual(code, 77)
        opener.assert_not_called()

    def test_no_repository(self):
        code, out, opener = self.call(cost, self.write_config(repository=""), self.services())
        self.assertEqual(code, 77)
        opener.assert_not_called()

    def test_all_free(self):
        code, out, _ = self.call(cost, self.write_config(), self.services())
        self.assertEqual(code, 0, out)
        self.assertIn("cloudflare-pages", out)
        self.assertIn("groq", out)
        self.assertIn("GitHub Actions", out)
        self.assertIn("AdSense", out)
        self.assertIn("x-ratelimit-limit-tokens 8000", out)
        self.assertIn("x-ratelimit-limit-requests 1000", out)
        self.assertTrue(out.rstrip().endswith("OK"))

    def test_paid_subscription(self):
        code, out, _ = self.call(cost, self.write_config(), self.services(price=5))
        self.assertEqual(code, 1, out)
        self.assertIn("paid subscription", out)

    def test_high_tpm(self):
        code, out, _ = self.call(cost, self.write_config(), self.services(tpm="250000"))
        self.assertEqual(code, 1, out)
        self.assertIn("250000", out)

    def test_private_repository(self):
        code, out, _ = self.call(cost, self.write_config(), self.services(private=True))
        self.assertEqual(code, 1, out)

    def test_vercel_hobby(self):
        code, out, _ = self.call(cost, self.write_config(provider="vercel-hobby"), self.services())
        self.assertEqual(code, 1, out)
        self.assertIn("commercial use not allowed", out)

    def test_no_network(self):
        def urlopen(request, timeout):
            raise urllib.error.URLError("Name or service not known")

        code, out, _ = self.call(cost, self.write_config(), urlopen)
        self.assertEqual(code, 77, out)


if __name__ == "__main__":
    unittest.main()
