"""verify cost (contract §12, §13): list the configured services with their plan
and check that each one is on a free plan and that the host allows commercial use."""

import json
import os
import urllib.error
import urllib.request

from lamirada import config as config_mod
from lamirada.sources import net

CREDENTIALS = ("GROQ_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID")
COMMERCIAL_HOSTS = ("cloudflare-pages",)
NON_COMMERCIAL_HOSTS = ("vercel-hobby",)
CLOUDFLARE_URL = "https://api.cloudflare.com/client/v4/accounts/{}/subscriptions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GITHUB_URL = "https://api.github.com/repos/{}"
FREE_TPM = 8000  # H1: Groq Free limit for openai/gpt-oss-120b
TIMEOUT_SECONDS = 30


def open_json(request):
    """(lower-cased headers, JSON body) of a request. HTTP errors propagate;
    no response at all raises NetworkUnavailable."""
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            headers = {k.lower(): v for k, v in response.headers.items()}
            return headers, json.loads(response.read())
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, OSError) as e:
        raise net.NetworkUnavailable(f"{request.full_url}: {getattr(e, 'reason', e)}") from e


def check_cloudflare(account_id, token, user_agent):
    request = urllib.request.Request(
        CLOUDFLARE_URL.format(account_id),
        headers={"Authorization": f"Bearer {token}", "User-Agent": user_agent},
    )
    try:
        _, data = open_json(request)
    except urllib.error.HTTPError as e:
        return [f"Cloudflare: HTTP {e.code} reading subscriptions"]
    except ValueError as e:
        return [f"Cloudflare: invalid JSON: {e}"]
    failures = []
    subscriptions = data.get("result") or []
    print(f"Cloudflare: {len(subscriptions)} subscriptions")
    for sub in subscriptions:
        price = sub.get("price") or 0
        name = (sub.get("rate_plan") or {}).get("public_name") or sub.get("id") or "?"
        print(f"Cloudflare: subscription {name}: price {price}")
        if float(price) > 0:
            failures.append(f"Cloudflare: paid subscription {name} (price {price})")
    return failures


def check_groq(api_key, model, user_agent):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "OK"}],
        "max_completion_tokens": 1,
    }
    request = urllib.request.Request(
        GROQ_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": user_agent,
        },
        method="POST",
    )
    try:
        headers, _ = open_json(request)
    except urllib.error.HTTPError as e:
        # A minimal call may be rejected for its size; the limits still come in the headers.
        headers = {k.lower(): v for k, v in (e.headers or {}).items()}
        if "x-ratelimit-limit-tokens" not in headers:
            return [f"Groq: HTTP {e.code} without rate limit headers"]
    except ValueError:
        headers = {}
    tokens = headers.get("x-ratelimit-limit-tokens")
    requests = headers.get("x-ratelimit-limit-requests")
    print(f"Groq: x-ratelimit-limit-tokens {tokens}, x-ratelimit-limit-requests {requests}")
    if tokens is None:
        return ["Groq: no x-ratelimit-limit-tokens header"]
    try:
        tpm = int(tokens)
    except ValueError:
        return [f"Groq: invalid x-ratelimit-limit-tokens {tokens!r}"]
    if tpm > FREE_TPM:
        return [f"Groq: token limit {tpm} per minute is above the Free plan ({FREE_TPM}, H1)"]
    return []


def check_github(repo, user_agent):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": user_agent}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(GITHUB_URL.format(repo), headers=headers)
    try:
        _, data = open_json(request)
    except urllib.error.HTTPError as e:
        return [f"GitHub: HTTP {e.code} reading {repo}"]
    except ValueError as e:
        return [f"GitHub: invalid JSON: {e}"]
    private = data.get("private")
    print(f"GitHub: {repo} private={private}")
    if private is not False:
        return [f"GitHub: {repo} is not public (Actions minutes are only free in public repositories)"]
    return []


def main(args):
    try:
        cfg = config_mod.load(args.config)
    except config_mod.ConfigError as e:
        print(e)
        return 2
    missing = [name for name in CREDENTIALS if not os.environ.get(name)]
    repo = cfg["github"]["repository"].strip()
    if not repo:
        missing.append("github.repository")
    if missing:
        print(f"missing credentials: {', '.join(missing)}")
        return 77

    provider = cfg["deploy"]["provider"]
    publisher_id = cfg["adsense"]["publisher_id"].strip()
    print(f"deploy.provider: {provider} (plan Free)")
    print(f"ai.provider: {cfg['ai']['provider']} {cfg['ai']['model']} (plan Free)")
    print(f"GitHub Actions: {repo} (public repository, standard runners free)")
    print(f"AdSense: {publisher_id or 'no publisher_id'} (free)")

    failures = []
    if provider in NON_COMMERCIAL_HOSTS:
        failures.append(f"deploy.provider {provider}: commercial use not allowed")
    elif provider not in COMMERCIAL_HOSTS:
        failures.append(f"deploy.provider {provider}: not in the commercial-use host list")

    user_agent = net.user_agent(cfg["site"]["base_url"])
    try:
        failures += check_cloudflare(
            os.environ["CLOUDFLARE_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"], user_agent
        )
        failures += check_groq(os.environ["GROQ_API_KEY"], cfg["ai"]["model"], user_agent)
        failures += check_github(repo, user_agent)
    except net.NetworkUnavailable as e:
        print(f"no network: {e}")
        return 77
    if failures:
        for line in failures:
            print(line)
        return 1
    print("OK")
    return 0
