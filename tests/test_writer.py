import argparse
import contextlib
import copy
import datetime
import email.message
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from lamirada import __main__ as cli
from lamirada import config, fmt, store, writer

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "tests" / "fixtures" / "content"
SITE_TOML = ROOT / "config" / "site.toml"
NOW = datetime.datetime(2026, 11, 30, 9, 31, 0, tzinfo=fmt.MADRID)


def published_fixture():
    articles = store.load_articles(CONTENT)
    return next(a for a in articles if a["key"] == "placsp:21026829")


def as_pending(article, created_at="2026-11-30T09:20:00+01:00"):
    a = copy.deepcopy(article)
    a.update(
        status="pending",
        created_at=created_at,
        date_published=None,
        date_modified=None,
        headline="",
        subheadline="",
        body=[],
        writer={"model": "", "prompt_version": "", "attempts": 0, "usage": {}},
        rejection=None,
    )
    return a


def draft_of(article):
    return {k: article[k] for k in ("headline", "subheadline", "body")}


def unfaithful(draft):
    bad = copy.deepcopy(draft)
    bad["body"].append("El plazo de ejecución es de 36 meses.")
    return bad


class FakeResponse:
    def __init__(self, payload, headers=None):
        self.payload = payload
        self.headers = headers or {}

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def groq_payload(draft, total_tokens=1500):
    return {
        "choices": [{"message": {"role": "assistant", "content": json.dumps(draft, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": total_tokens - 500, "completion_tokens": 500, "total_tokens": total_tokens},
    }


def http_429(retry_after="7"):
    headers = email.message.Message()
    headers["retry-after"] = retry_after
    return urllib.error.HTTPError(writer.ENDPOINT, 429, "Too Many Requests", headers, None)


class FakeOpener:
    """Returns (or raises) the queued items in order and records each request."""

    def __init__(self, *items):
        self.items = list(items)
        self.requests = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def bodies(self):
        return [json.loads(r.data.decode("utf-8")) for r in self.requests]


LIMIT_HEADERS = {
    "x-ratelimit-limit-requests": "1000",
    "x-ratelimit-limit-tokens": "8000",
    "x-ratelimit-remaining-tokens": "6500",
}


class RequestTest(unittest.TestCase):
    def test_request_has_model_schema_and_parameters(self):
        article = as_pending(published_fixture())
        opener = FakeOpener(FakeResponse(groq_payload(draft_of(published_fixture())), LIMIT_HEADERS))
        client = writer.GroqClient("clave-de-prueba", "openai/gpt-oss-120b", opener=opener)
        data, usage, headers = client.complete(
            [
                {"role": "system", "content": writer.SYSTEM_PROMPT},
                {"role": "user", "content": writer.user_message(article)},
            ]
        )
        request = opener.requests[0]
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer clave-de-prueba")
        body = opener.bodies()[0]
        self.assertEqual(body["model"], "openai/gpt-oss-120b")
        self.assertEqual(
            body["response_format"],
            {
                "type": "json_schema",
                "json_schema": {"name": "article", "strict": True, "schema": writer.SCHEMA},
            },
        )
        self.assertEqual(body["temperature"], 0.2)
        self.assertEqual(body["max_completion_tokens"], 2000)
        self.assertEqual(body["reasoning_effort"], "low")
        self.assertIs(body["include_reasoning"], False)
        self.assertEqual(body["messages"][0], {"role": "system", "content": writer.SYSTEM_PROMPT})
        user = json.loads(body["messages"][1]["content"])
        self.assertEqual(set(user), {"facts", "text", "tema", "ambito", "source_url"})
        self.assertEqual(user["facts"], article["facts"])
        self.assertEqual(data, draft_of(published_fixture()))
        self.assertEqual(usage["total_tokens"], 1500)
        self.assertEqual(headers["x-ratelimit-limit-tokens"], "8000")
        self.assertEqual(client.total_tokens, 1500)

    def test_schema_and_prompt(self):
        self.assertEqual(writer.PROMPT_VERSION, "w1")
        self.assertEqual(writer.SCHEMA["required"], ["headline", "subheadline", "body"])
        self.assertIs(writer.SCHEMA["additionalProperties"], False)
        self.assertEqual(writer.SCHEMA["properties"]["body"], {"type": "array", "items": {"type": "string"}})
        for rule in ("_texto", "27 de noviembre de 2026", "110", "150", "450", "partido", "tercera persona"):
            self.assertIn(rule, writer.SYSTEM_PROMPT)

    def test_429_waits_retry_after_once(self):
        draft = draft_of(published_fixture())
        opener = FakeOpener(http_429("7"), FakeResponse(groq_payload(draft)))
        client = writer.GroqClient("k", "m", opener=opener)
        with mock.patch.object(writer.time, "sleep") as sleep:
            data, _, _ = client.complete([])
        self.assertEqual(data, draft)
        sleep.assert_called_once_with(7.0)
        self.assertEqual(len(opener.requests), 2)

    def test_second_429_stops(self):
        opener = FakeOpener(http_429("3"), http_429("3"))
        client = writer.GroqClient("k", "m", opener=opener)
        with mock.patch.object(writer.time, "sleep") as sleep:
            with self.assertRaises(writer.RateLimited):
                client.complete([])
        sleep.assert_called_once_with(3.0)

    def test_malformed_response_is_api_error(self):
        opener = FakeOpener(FakeResponse({"choices": []}))
        client = writer.GroqClient("k", "m", opener=opener)
        with self.assertRaises(writer.ApiError):
            client.complete([])


class WriteArticleTest(unittest.TestCase):
    def setUp(self):
        self.fixture = published_fixture()
        self.article = as_pending(self.fixture)
        self.draft = draft_of(self.fixture)
        self.config = config.load(SITE_TOML)

    def write(self, *responses):
        opener = FakeOpener(*responses)
        client = writer.GroqClient("k", "openai/gpt-oss-120b", opener=opener)
        with mock.patch.object(writer.time, "sleep"):
            result = writer.write_article(self.article, client, self.config, NOW)
        return result, opener

    def test_faithful_response_is_published(self):
        result, _ = self.write(FakeResponse(groq_payload(self.draft)))
        self.assertEqual(result["status"], "published")
        self.assertEqual(result["headline"], self.draft["headline"])
        self.assertEqual(result["body"], self.draft["body"])
        self.assertEqual(result["date_published"], "2026-11-30T09:31:00+01:00")
        self.assertEqual(result["date_modified"], "2026-11-30T09:31:00+01:00")
        self.assertIsNone(result["rejection"])
        self.assertEqual(result["writer"]["model"], "openai/gpt-oss-120b")
        self.assertEqual(result["writer"]["prompt_version"], "w1")
        self.assertEqual(result["writer"]["attempts"], 1)
        self.assertEqual(result["writer"]["usage"]["total_tokens"], 1500)
        self.assertEqual(result["slug"], self.article["slug"])
        self.assertEqual(result["created_at"], self.article["created_at"])

    def test_unfaithful_then_faithful_is_published_with_two_attempts(self):
        result, opener = self.write(
            FakeResponse(groq_payload(unfaithful(self.draft), 1000)),
            FakeResponse(groq_payload(self.draft, 1200)),
        )
        self.assertEqual(result["status"], "published")
        self.assertEqual(result["writer"]["attempts"], 2)
        self.assertEqual(result["writer"]["usage"]["total_tokens"], 2200)
        self.assertEqual(result["body"], self.draft["body"])
        second = opener.bodies()[1]["messages"]
        self.assertEqual(len(second), 4)
        self.assertEqual(second[2]["role"], "assistant")
        self.assertIn("36", second[3]["content"])

    def test_two_unfaithful_responses_are_rejected(self):
        result, _ = self.write(
            FakeResponse(groq_payload(unfaithful(self.draft))),
            FakeResponse(groq_payload(unfaithful(self.draft))),
        )
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["writer"]["attempts"], 2)
        self.assertEqual(
            result["rejection"], [{"type": "number", "value": "36", "field": f"body[{len(self.draft['body'])}]"}]
        )
        self.assertIsNone(result["date_published"])

    def test_rewrite_keeps_first_publication_date(self):
        self.article["date_published"] = "2026-11-29T09:34:00+01:00"
        result, _ = self.write(FakeResponse(groq_payload(self.draft)))
        self.assertEqual(result["date_published"], "2026-11-29T09:34:00+01:00")
        self.assertEqual(result["date_modified"], "2026-11-30T09:31:00+01:00")


class MainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.content = Path(self.tmp.name) / "content"
        self.fixture = published_fixture()
        self.draft = draft_of(self.fixture)
        first = as_pending(self.fixture, "2026-11-30T09:20:00+01:00")
        second = as_pending(published_fixture(), "2026-11-30T09:25:00+01:00")
        second.update(key="placsp:99", slug="segundo-pendiente-000000")
        self.later = second
        store.save_article(self.content, second)
        store.save_article(self.content, first)
        self.config = config.load(SITE_TOML)

    def run_main(self, opener, limit=None, max_tokens=None):
        cfg = copy.deepcopy(self.config)
        if max_tokens is not None:
            cfg["ai"]["max_tokens_per_day"] = max_tokens
        args = argparse.Namespace(config=str(SITE_TOML), content=str(self.content), limit=limit)
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"GROQ_API_KEY": "clave-de-prueba"}),
            mock.patch.object(writer.config, "load", return_value=cfg),
            mock.patch("urllib.request.urlopen", opener),
            mock.patch.object(writer.time, "sleep"),
            contextlib.redirect_stdout(out),
        ):
            code = writer.main(args)
        return code, out.getvalue()

    def statuses(self):
        return {a["key"]: a["status"] for a in store.load_articles(self.content)}

    def test_processes_pending_in_created_at_order_and_prints_headers(self):
        opener = FakeOpener(
            FakeResponse(groq_payload(self.draft), LIMIT_HEADERS),
            FakeResponse(groq_payload(self.draft), LIMIT_HEADERS),
        )
        code, out = self.run_main(opener)
        self.assertEqual(code, 0)
        self.assertEqual(self.statuses(), {"placsp:21026829": "published", "placsp:99": "published"})
        lines = out.splitlines()
        results = [l.split("\t")[0] for l in lines if "\tpublished\t" in l]
        self.assertEqual(results, ["placsp:21026829", "placsp:99"])
        self.assertIn("x-ratelimit-limit-requests: 1000", lines)
        self.assertIn("x-ratelimit-limit-tokens: 8000", lines)
        self.assertNotIn("x-ratelimit-remaining-tokens: 6500", lines)

    def test_limit(self):
        opener = FakeOpener(FakeResponse(groq_payload(self.draft)))
        code, _ = self.run_main(opener, limit=1)
        self.assertEqual(code, 0)
        self.assertEqual(self.statuses(), {"placsp:21026829": "published", "placsp:99": "pending"})
        self.assertEqual(len(opener.requests), 1)

    def test_token_budget_stops_writing(self):
        opener = FakeOpener(
            FakeResponse(groq_payload(self.draft, 5000)),
            FakeResponse(groq_payload(self.draft, 5000)),
        )
        code, out = self.run_main(opener, max_tokens=4000)
        self.assertEqual(code, 0)
        self.assertEqual(len(opener.requests), 1)
        self.assertEqual(self.statuses()["placsp:99"], "pending")
        self.assertIn("token budget", out)

    def test_rejection_is_not_an_error(self):
        bad = unfaithful(self.draft)
        opener = FakeOpener(*(FakeResponse(groq_payload(bad)) for _ in range(4)))
        code, _ = self.run_main(opener)
        self.assertEqual(code, 0)
        self.assertEqual(set(self.statuses().values()), {"rejected"})

    def test_api_error_exits_1(self):
        error = urllib.error.HTTPError(writer.ENDPOINT, 500, "Server Error", email.message.Message(), None)
        opener = FakeOpener(error, FakeResponse(groq_payload(self.draft)))
        code, _ = self.run_main(opener)
        self.assertEqual(code, 1)
        self.assertEqual(self.statuses(), {"placsp:21026829": "pending", "placsp:99": "published"})

    def test_write_without_api_key_is_77(self):
        env = {k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out):
            code = cli.main(["write", "--content", str(self.content)])
        self.assertEqual(code, 77)
        self.assertIn("GROQ_API_KEY", out.getvalue())
        self.assertEqual(set(self.statuses().values()), {"pending"})


if __name__ == "__main__":
    unittest.main()
