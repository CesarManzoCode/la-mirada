"""Mechanical fidelity check of a written article against its source data (contract §7).

Every number, date and proper name in `headline`, `subheadline` and `body` must
appear in the corpus: the values of `facts` (amounts and their `_texto` keys
included), `text` and `source_url`.
"""

import datetime
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from lamirada.fmt import MESES

MONTHS = {m: i for i, m in enumerate(MESES, start=1)} | {"setiembre": 9}
WEEKDAYS = {"lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"}
CONNECTORS = {"de", "del", "la", "las", "los", "el", "y", "e"}
# Normalised names that never need support: the site, the three sources, España, Estado.
IGNORED = {
    "la mirada",
    "boe",
    "boletin oficial del estado",
    "agencia estatal boletin oficial del estado",
    "placsp",
    "plataforma de contratacion del sector publico",
    "bdns",
    "base de datos nacional de subvenciones",
    "espana",
    "estado",
}
MULTIPLIERS = {"mil": 1000, "millón": 10**6, "millon": 10**6, "millones": 10**6}

_MONTH_RE = "|".join(MONTHS)
_WRITTEN_DATE = re.compile(
    rf"(?<!\d)(\d{{1,2}})\s+de\s+({_MONTH_RE})\s+del?\s+(\d{{4}})(?!\d)", re.IGNORECASE
)
_SLASH_DATE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])")
_ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_COMPACT_DATE = re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)")
_NUMBER = re.compile(
    r"\d+(?:[.,]\d+)*(?:\s+(mil\s+millones|millones|millón|millon|mil)(?!\w))?", re.IGNORECASE
)
_THOUSANDS = re.compile(r"\d{1,3}(?:\.\d{3})+")
# A word starts with a letter or digit and may hold . ' ’ ´ - between word characters
# (S.A, Conde-Pumpido, D´ENGINYERIA); anything else is a one-character punctuation token.
_TOKEN = re.compile(r"[^\W_](?:\w|[.'’´\-](?=[^\W_]))*|\S")
_SENTENCE_END = {".", "!", "?", "…", ":"}
_OPENERS = {"¿", "¡", "«", '"', "“", "‘", "'", "(", "["}


def normalize(text):
    """Lowercase, no accents, punctuation and spaces collapsed to single spaces."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    return re.sub(r"[\W_]+", " ", text).strip()


def _plain(d):
    return d.to_integral_value() if d == d.to_integral_value() else d.normalize()


def parse_number(token):
    """Values of a digit sequence read in Spanish format: '1.234.567,89' -> [1234567.89].

    Without a comma, dots in groups of three are thousands ('1.234' -> 1234) and a
    single other dot is a decimal point ('1234567.89', '13.3'); a sequence that is
    neither ('149.1.13') is a list of separate numbers.
    """
    try:
        if "," in token:
            if token.count(",") == 1:
                whole, frac = token.split(",")
                if "." in frac:
                    return [_plain(Decimal(token.replace(",", "")))]
                if "." not in whole or _THOUSANDS.fullmatch(whole):
                    return [_plain(Decimal(whole.replace(".", "") + "." + frac))]
                return [_plain(Decimal(p)) for p in whole.split(".")] + [Decimal(frac)]
            parts = token.split(",")
            if all(len(p) == 3 for p in parts[1:]) and "." not in token:
                return [_plain(Decimal(token.replace(",", "")))]
            return [_plain(Decimal(p.replace(".", ""))) for p in parts]
        if "." in token:
            if _THOUSANDS.fullmatch(token):
                return [Decimal(token.replace(".", ""))]
            if token.count(".") == 1:
                return [_plain(Decimal(token))]
            return [Decimal(p) for p in token.split(".")]
        return [Decimal(token)]
    except InvalidOperation:
        return []


def _alternatives(token):
    """Every reading of a corpus number: Spanish, dot-decimal and parse_number()."""
    values = set(parse_number(token))
    for candidate in (token.replace(".", "").replace(",", "."), token.replace(",", "")):
        try:
            values.add(_plain(Decimal(candidate)))
        except InvalidOperation:
            pass
    return values


def _multiplier(word):
    word = re.sub(r"\s+", " ", word.lower())
    return 10**9 if word == "mil millones" else MULTIPLIERS[word]


def _date(year, month, day):
    try:
        return datetime.date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def _written_dates(text):
    """(start, end, ISO or the raw text if impossible) for each written or DD/MM/AAAA date."""
    found = []
    for m in _WRITTEN_DATE.finditer(text):
        iso = _date(m.group(3), MONTHS[m.group(2).lower()], m.group(1))
        found.append((m.start(), m.end(), iso or m.group(0)))
    for m in _SLASH_DATE.finditer(text):
        iso = _date(m.group(3), m.group(2), m.group(1))
        found.append((m.start(), m.end(), iso or m.group(0)))
    return found


def _mask(text, spans):
    chars = list(text)
    for start, end in spans:
        chars[start:end] = " " * (end - start)
    return "".join(chars)


def _corpus_values(article):
    values = []
    for value in article.get("facts", {}).values():
        if isinstance(value, bool) or value is None:
            continue
        values.append(repr(value) if isinstance(value, float) else str(value))
    values.append(article.get("text") or "")
    values.append(article.get("source_url") or "")
    return [v for v in values if v]


def build_corpus(article):
    """(normalised texts, set of Decimal numbers, set of ISO dates) of the source data."""
    raw = _corpus_values(article)
    texts = [f" {normalize(v)} " for v in raw]
    numbers = set()
    dates = set()
    for value in raw:
        for m in _NUMBER.finditer(value):
            token = m.group(0).split()[0]
            readings = _alternatives(token)
            numbers |= readings
            if m.group(1):
                factor = _multiplier(m.group(1))
                numbers |= {_plain(r * factor) for r in readings}
        for start, end, iso in _written_dates(value):
            dates.add(iso)
        for pattern in (_ISO_DATE, _COMPACT_DATE):
            for m in pattern.finditer(value):
                iso = _date(*m.groups())
                if iso:
                    dates.add(iso)
    return texts, numbers, dates


def _numbers(text):
    found = []
    for m in _NUMBER.finditer(text):
        token = m.group(0).split()[0]
        values = parse_number(token)
        if m.group(1) and len(values) == 1:
            values = [_plain(values[0] * _multiplier(m.group(1)))]
        found += [(m.start(), v) for v in values]
    return found


def _is_connector(word):
    return word.lower() in CONNECTORS


def _is_name_word(word):
    return word[0].isupper() and normalize(word) not in MONTHS and normalize(word) not in WEEKDAYS


def _names(text):
    """(start, name) for each sequence of capitalised words joined by connectors."""
    tokens = [(m.start(), m.end(), m.group(0)) for m in _TOKEN.finditer(text)]
    found = []
    seq = []
    initial = False

    def flush():
        nonlocal seq
        words = seq
        seq = []
        while words and _is_connector(words[-1][2]):
            words.pop()
        first_initial = initial
        # A sentence-initial word only joins a name directly followed by another capitalised word.
        if first_initial and len(words) > 1 and _is_connector(words[1][2]):
            words = words[1:]
            first_initial = False
        while words and _is_connector(words[0][2]):
            words.pop(0)
        if not words or (first_initial and len(words) == 1):
            return
        name = text[words[0][0] : words[-1][1]]
        # A dropped leading connector still counts for the fixed list («La Mirada»).
        before = re.search(r"(\w+)\s+$", text[: words[0][0]])
        candidates = {normalize(name)}
        if before and _is_connector(before.group(1)):
            candidates.add(normalize(f"{before.group(1)} {name}"))
        if not candidates & IGNORED:
            found.append((words[0][0], name))

    sentence_start = True
    abbreviation_dot = set()
    for i, (start, end, tok) in enumerate(tokens):
        if i in abbreviation_dot:
            continue
        if not (tok[0].isalnum()):
            flush()
            if tok in _SENTENCE_END:
                sentence_start = True
            elif tok not in _OPENERS:
                sentence_start = False
            continue
        # The dot after a single-letter initial («J. Campoamor») does not end the
        # sentence; after «S.A» or «S.L.U» it may, so it is read as punctuation.
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        if nxt and nxt[2] == "." and nxt[0] == end and len(tok) == 1:
            abbreviation_dot.add(i + 1)
        if tok[0].isdigit():
            flush()
        elif _is_connector(tok):
            if seq:
                seq.append((start, end, tok))
        elif _is_name_word(tok):
            if not seq:
                initial = sentence_start
            seq.append((start, end, tok))
        else:
            flush()
        sentence_start = False
    flush()
    return found


def extract(text):
    """[(type, value)] in text order: ('number', Decimal), ('date', ISO), ('name', str)."""
    dates = _written_dates(text)
    masked = _mask(text, [(s, e) for s, e, _ in dates])
    items = [(s, "date", iso) for s, _, iso in dates]
    items += [(s, "number", v) for s, v in _numbers(masked)]
    items += [(s, "name", n) for s, n in _names(masked)]
    items.sort(key=lambda item: item[0])
    return [(kind, value) for _, kind, value in items]


def _name_supported(texts, name):
    """The normalised name is a whole-word substring of some corpus text; a name
    joined by «y»/«e» is also supported when each of its parts is."""
    norm = normalize(name)
    if any(f" {norm} " in t for t in texts):
        return True
    parts = re.split(r" (?:y|e) ", norm)
    return len(parts) > 1 and all(any(f" {p} " in t for t in texts) for p in parts)


def fields(article):
    """(field name, text) of the published text: headline, subheadline, body[i]."""
    result = [("headline", article.get("headline") or ""), ("subheadline", article.get("subheadline") or "")]
    result += [(f"body[{i}]", p) for i, p in enumerate(article.get("body") or [])]
    return result


def check(article):
    """[(type, value, field)] of every datum without support in the source data."""
    texts, numbers, dates = build_corpus(article)
    failures = []
    for field, text in fields(article):
        for kind, value in extract(text):
            if kind == "number":
                ok = value in numbers
            elif kind == "date":
                ok = value in dates
            else:
                ok = _name_supported(texts, value)
            if not ok and (kind, value, field) not in failures:
                failures.append((kind, value, field))
    return failures
