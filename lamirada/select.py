"""Classification, daily choice and deduplication of Records (contract §5, §6)."""

import datetime
import re

from lamirada import store, taxonomy
from lamirada.fmt import MADRID
from lamirada.sources import bdns

PLACSP_MIN = 100000
BDNS_CONV_MIN = 500000
BDNS_CONC_MIN = 100000

# Quotas per source in the order they are applied (§5, step 3).
QUOTAS = [("placsp", 5), ("boe", 4), ("bdns", 3)]

_POLITICA_1 = re.compile(r"(Ley|Ley Orgánica|Real Decreto-ley)\b")
_REAL_DECRETO = re.compile(r"Real Decreto\b")
_ADMINISTRACION_1 = re.compile(r"(Real Decreto|Orden)\b")

# Facts compared to decide a PLACSP update (§6): winner, awarded amount, ANUL.
_UPDATE_FACTS = [
    "adjudicatario",
    "adjudicatario_nif",
    "importe_adjudicado_sin_iva",
    "importe_adjudicado_con_iva",
]


def _gasto_publico(title):
    lower = title.casefold()
    return (
        "crédito extraordinario" in lower
        or "suplemento de crédito" in lower
        or "Presupuestos" in title
        or ("concesión directa de" in lower and "subvenci" in lower)
    )


def _boe_tema(record):
    seccion = record["facts"].get("seccion", "")
    title = record["title"]
    if seccion == "T" and "Sentencia" in title:
        return "tribunales"
    if seccion in ("1", "3") and _gasto_publico(title):
        return "gasto-publico"
    if seccion == "1" and _POLITICA_1.match(title):
        return "politica"
    if seccion == "2A" and _REAL_DECRETO.match(title):
        return "politica"
    if seccion == "1" and _ADMINISTRACION_1.match(title):
        return "administracion"
    return None


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _placsp_tema(record):
    facts = record["facts"]
    importe = _number(facts.get("importe_adjudicado_sin_iva"))
    if (
        facts.get("estado") in ("ADJ", "RES")
        and facts.get("adjudicatario")
        and importe is not None
        and importe >= PLACSP_MIN
    ):
        return "contratos"
    return None


def _bdns_tema(record):
    facts = record["facts"]
    if bdns.ambito(facts.get("nivel1")) is None:
        return None
    if record["key"].startswith("bdns:conv:"):
        presupuesto = _number(facts.get("presupuesto_total"))
        if presupuesto is not None and presupuesto >= BDNS_CONV_MIN:
            return "subvenciones"
        return None
    importe = _number(facts.get("importe"))
    if (
        importe is not None
        and importe >= BDNS_CONC_MIN
        and facts.get("beneficiario_persona_juridica") is True
        and bdns.is_persona_juridica(facts.get("beneficiario_nif", ""))
    ):
        return "subvenciones"
    return None


def classify(record):
    """Tema of a candidate Record by the §5 table, or None if it is not a candidate."""
    if record.get("ambito") not in taxonomy.AMBITOS:
        return None
    rule = {"boe": _boe_tema, "placsp": _placsp_tema, "bdns": _bdns_tema}.get(record["source"])
    return rule(record) if rule else None


def _importe(record):
    facts = record["facts"]
    for name in ("importe_adjudicado_sin_iva", "presupuesto_total", "importe"):
        value = _number(facts.get(name))
        if value is not None:
            return value
    return 0


def _alternate(records):
    """Round-robin over ámbitos, keeping the order inside each ámbito."""
    groups = {}
    for record in records:
        groups.setdefault(record["ambito"], []).append(record)
    queues = list(groups.values())
    result = []
    while queues:
        for queue in queues:
            result.append(queue.pop(0))
        queues = [q for q in queues if q]
    return result


def _ranked(candidates, source):
    """Candidates of one source in choice order (§5, step 3)."""
    indexed = [(i, r) for i, r in enumerate(candidates) if r["source"] == source]
    if source != "boe":
        indexed.sort(key=lambda item: (-_importe(item[1]), item[0]))
    return _alternate([r for _, r in indexed])


def _created_today(articles, now):
    today = now.astimezone(MADRID).date()
    count = 0
    for article in articles:
        created = article.get("created_at")
        if created and datetime.datetime.fromisoformat(created).astimezone(MADRID).date() == today:
            count += 1
    return count


def choose(records, articles, config, now):
    """Records to turn into new articles today, with their tema set (§5)."""
    existing = {a["key"] for a in articles}
    candidates = []
    for record in records:
        if record["key"] in existing:
            continue
        tema = classify(record)
        if tema is not None:
            candidates.append({**record, "tema": tema})
    limit = config["ai"]["max_articles_per_day"] - _created_today(articles, now)
    if limit <= 0:
        return []

    ranked = {source: _ranked(candidates, source) for source, _ in QUOTAS}
    chosen = []
    used = {source: 0 for source, _ in QUOTAS}

    def take(record):
        chosen.append(record)
        ranked[record["source"]].remove(record)
        used[record["source"]] += 1

    published = [a for a in articles if a.get("status") == "published"]
    for slug, _, kind in taxonomy.SECTIONS:
        if len(chosen) >= limit:
            break
        if any(a.get(kind) == slug for a in published):
            continue
        if any(r[kind] == slug for r in chosen):
            continue
        for source, _ in QUOTAS:
            match = next((r for r in ranked[source] if r[kind] == slug), None)
            if match is not None:
                take(match)
                break

    for source, quota in QUOTAS:
        while used[source] < quota and ranked[source] and len(chosen) < limit:
            take(ranked[source][0])
    # Unused quota goes to the other sources, in the same source order.
    for source, _ in QUOTAS:
        while ranked[source] and len(chosen) < limit:
            take(ranked[source][0])
    return chosen


def _changed(article, record):
    old, new = article["facts"], record["facts"]
    if new.get("estado") == "ANUL":
        return old.get("estado") != "ANUL"
    if not new.get("adjudicatario"):
        return False
    return any(old.get(name) != new.get(name) for name in _UPDATE_FACTS)


def updates(records, articles):
    """(article, record) for PLACSP articles whose tender changed winner, amount or became ANUL (§6)."""
    by_key = store.by_key(a for a in articles if a.get("source") == "placsp")
    result = []
    for record in records:
        article = by_key.get(record["key"])
        if article is not None and record["source"] == "placsp" and _changed(article, record):
            result.append((article, record))
    return result


def apply(content_dir, chosen, updates, now):
    """Save new pending articles and send updated ones back to pending; (new, updated)."""
    new = []
    for record in chosen:
        article = store.new_article(record, now)
        store.save_article(content_dir, article)
        new.append(article)
    updated = []
    for article, record in updates:
        facts = dict(record["facts"])
        text = record["text"]
        article = {
            **article,
            "status": "pending",
            "facts": facts,
            "text": text,
            "fingerprint": store.fingerprint(facts, text),
            "rejection": None,
        }
        store.save_article(content_dir, article)
        updated.append(article)
    return new, updated
