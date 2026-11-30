"""Command `write` (contract §7): Groq drafts pending articles, fidelity decides publication."""

import json
import os
import time
import urllib.error
import urllib.request

from lamirada import config, fidelity, fmt, store

PROMPT_VERSION = "w1"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
TIMEOUT_SECONDS = 120
MAX_ATTEMPTS = 2

SYSTEM_PROMPT = """Eres redactor de La Mirada, un diario digital que informa solo con documentos públicos oficiales (BOE, Plataforma de Contratación del Sector Público y Base de Datos Nacional de Subvenciones).

Recibirás un JSON con `facts` (datos estructurados del documento), `text` (texto del documento, puede estar vacío), `tema`, `ambito` y `source_url`. Redacta una noticia siguiendo estas reglas sin excepción:

1. Usa solo los datos de `facts` y `text`. No añadas contexto, antecedentes ni consecuencias que no estén en ellos.
2. Copia los importes exactamente como aparecen en las claves terminadas en `_texto` (por ejemplo, «182.059,39 euros»). No redondees ni conviertas a millones.
3. Escribe las fechas en la forma «27 de noviembre de 2026».
4. No escribas ninguna cifra, fecha, nombre de persona, partido, empresa u organismo que no esté en los datos. Cada número, fecha y nombre propio del texto debe poder encontrarse en `facts` o en `text`.
5. No opines ni atribuyas intenciones, valoraciones o motivos a nadie.
6. No relaciones a nadie con partidos políticos salvo que el nombre del partido esté en los datos.
7. Titular (`headline`) de 110 caracteres como máximo, informativo y sin clickbait; subtítulo (`subheadline`) de una frase que complete el titular.
8. Cuerpo (`body`) de entre 150 y 450 palabras en total, repartidas en 3 a 6 párrafos (un elemento de la lista por párrafo).
9. Tono de diario de referencia, en tercera persona, frases claras y en español de España.

Responde solo con el JSON pedido: {"headline": "...", "subheadline": "...", "body": ["párrafo", "..."]}."""

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "subheadline": {"type": "string"},
        "body": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "subheadline", "body"],
    "additionalProperties": False,
}


class ApiError(Exception):
    """The Groq call failed or returned something that is not a draft."""


class RateLimited(ApiError):
    """Second 429 in a row: stop writing for the day."""


class BudgetExhausted(Exception):
    """ai.max_tokens_per_day reached."""


class GroqClient:
    def __init__(self, api_key, model, opener=None):
        self.api_key = api_key
        self.model = model
        self.opener = opener or urllib.request.urlopen
        self.min_interval = 0
        self.total_tokens = 0
        self.last_headers = {}
        self._last_call = None

    def request(self, messages):
        body = {
            "model": self.model,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "article", "strict": True, "schema": SCHEMA},
            },
            "temperature": 0.2,
            "max_completion_tokens": 2000,
            "reasoning_effort": "low",
            "include_reasoning": False,
        }
        return urllib.request.Request(
            ENDPOINT,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

    def _throttle(self):
        if self._last_call is not None:
            wait = self.min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
        self._last_call = time.monotonic()

    def _send(self, messages):
        self._throttle()
        with self.opener(self.request(messages), timeout=TIMEOUT_SECONDS) as response:
            return response.read(), {k.lower(): v for k, v in response.headers.items()}

    def complete(self, messages):
        """One chat completion: (draft dict, usage dict, lower-cased response headers)."""
        try:
            try:
                raw, headers = self._send(messages)
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    raise
                retry_after = e.headers.get("retry-after") if e.headers else None
                try:
                    wait = float(retry_after)
                except (TypeError, ValueError):
                    wait = 1.0
                time.sleep(wait)
                try:
                    raw, headers = self._send(messages)
                except urllib.error.HTTPError as again:
                    if again.code == 429:
                        raise RateLimited(f"429 twice (retry-after {retry_after})") from again
                    raise
        except urllib.error.HTTPError as e:
            raise ApiError(f"HTTP {e.code}") from e
        except (urllib.error.URLError, OSError) as e:
            raise ApiError(f"network: {e}") from e
        self.last_headers = headers
        try:
            payload = json.loads(raw)
            usage = payload.get("usage") or {}
            data = json.loads(payload["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ApiError(f"unexpected response: {e}") from e
        self.total_tokens += int(usage.get("total_tokens") or 0)
        if not (
            isinstance(data, dict)
            and isinstance(data.get("headline"), str)
            and isinstance(data.get("subheadline"), str)
            and isinstance(data.get("body"), list)
            and all(isinstance(p, str) for p in data["body"])
        ):
            raise ApiError("response does not match the schema")
        return data, usage, headers


def user_message(article):
    return json.dumps(
        {
            "facts": article["facts"],
            "text": article["text"],
            "tema": article["tema"],
            "ambito": article["ambito"],
            "source_url": article["source_url"],
        },
        ensure_ascii=False,
    )


def feedback_message(failures):
    lines = [f"- {kind} «{value}» en {field}" for kind, value, field in failures]
    return (
        "El artículo anterior contiene datos que no aparecen en `facts` ni en `text`:\n"
        + "\n".join(lines)
        + "\nReescríbelo completo sin esos datos, usando solo los datos recibidos y las mismas reglas."
    )


def _add_usage(total, usage):
    for name, value in usage.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total[name] = total.get(name, 0) + value


def write_article(article, client, config, now):
    """Draft `article` with up to two attempts; return it published or rejected."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message(article)},
    ]
    usage = {}
    failures = []
    draft = article
    attempts = 0
    for attempt in range(MAX_ATTEMPTS):
        if attempt > 0:
            if client.total_tokens >= config["ai"]["max_tokens_per_day"]:
                raise BudgetExhausted(f"{client.total_tokens} tokens used")
            messages = messages + [
                {"role": "assistant", "content": json.dumps(data, ensure_ascii=False)},
                {"role": "user", "content": feedback_message(failures)},
            ]
        data, call_usage, _ = client.complete(messages)
        attempts += 1
        _add_usage(usage, call_usage)
        draft = {
            **article,
            "headline": data["headline"],
            "subheadline": data["subheadline"],
            "body": list(data["body"]),
        }
        failures = fidelity.check(draft)
        if not failures:
            break
    stamp = fmt.iso(now)
    result = {
        **draft,
        "writer": {
            "model": client.model,
            "prompt_version": PROMPT_VERSION,
            "attempts": attempts,
            "usage": usage,
        },
    }
    if failures:
        result["status"] = "rejected"
        result["rejection"] = [
            {"type": kind, "value": str(value), "field": field} for kind, value, field in failures
        ]
    else:
        result["status"] = "published"
        result["rejection"] = None
        result["date_published"] = article.get("date_published") or stamp
        result["date_modified"] = stamp
    return result


def main(args):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        print("cannot write: GROQ_API_KEY is not set")
        return 77
    try:
        cfg = config.load(args.config)
    except config.ConfigError as e:
        print(e)
        return 2
    ai = cfg["ai"]
    limit = ai["max_articles_per_day"] if args.limit is None else args.limit
    pending = [a for a in store.load_articles(args.content) if a.get("status") == "pending"]
    pending.sort(key=lambda a: (a["created_at"], a["key"]))

    client = GroqClient(api_key, ai["model"])
    client.min_interval = ai["min_seconds_between_calls"]
    errors = 0
    counts = {"published": 0, "rejected": 0}
    for article in pending[: max(limit, 0)]:
        if client.total_tokens >= ai["max_tokens_per_day"]:
            print(f"token budget reached: {client.total_tokens} >= {ai['max_tokens_per_day']}")
            break
        try:
            result = write_article(article, client, cfg, fmt.now_madrid())
        except BudgetExhausted as e:
            print(f"{article['key']}\tpending\ttoken budget reached: {e}")
            break
        except RateLimited as e:
            print(f"{article['key']}\terror\t{e}; stopping for today")
            errors += 1
            break
        except ApiError as e:
            print(f"{article['key']}\terror\t{e}")
            errors += 1
            continue
        finally:
            for name, value in sorted(client.last_headers.items()):
                if name.startswith("x-ratelimit-limit-"):
                    print(f"{name}: {value}")
        store.save_article(args.content, result)
        counts[result["status"]] += 1
        tokens = result["writer"]["usage"].get("total_tokens", 0)
        line = f"{result['key']}\t{result['status']}\tattempts={result['writer']['attempts']}\ttokens={tokens}"
        if result["status"] == "rejected":
            line += "\t" + "; ".join(f"{r['type']}:{r['value']}@{r['field']}" for r in result["rejection"])
        print(line)
    print(
        f"write: {counts['published']} published, {counts['rejected']} rejected, "
        f"{errors} errors, {client.total_tokens} tokens"
    )
    return 1 if errors else 0
