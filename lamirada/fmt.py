"""Spanish formatting of amounts and dates, and Europe/Madrid time."""

import datetime
import re
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

MADRID = ZoneInfo("Europe/Madrid")

MESES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]

_DATE_FORMATS = [
    (re.compile(r"(\d{4})-(\d{2})-(\d{2})"), ("y", "m", "d")),
    (re.compile(r"(\d{4})(\d{2})(\d{2})"), ("y", "m", "d")),
    (re.compile(r"(\d{2})/(\d{2})/(\d{4})"), ("d", "m", "y")),
]


def euros_texto(x):
    """182059.39 -> "182.059,39 euros"; 80000 -> "80.000 euros"."""
    d = Decimal(str(x))
    if d == d.to_integral_value():
        s = f"{d.to_integral_value():,f}"
    else:
        s = f"{d.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,f}"
    s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{s} euros"


def fecha_texto(d):
    """date(2026, 11, 27) -> "27 de noviembre de 2026"."""
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def parse_date(s):
    """Parse AAAA-MM-DD, AAAAMMDD or DD/MM/AAAA into a date."""
    s = s.strip()
    for pattern, order in _DATE_FORMATS:
        m = pattern.fullmatch(s)
        if m:
            parts = dict(zip(order, (int(g) for g in m.groups())))
            return datetime.date(parts["y"], parts["m"], parts["d"])
    raise ValueError(f"unrecognised date: {s!r}")


def now_madrid():
    return datetime.datetime.now(MADRID)


def iso(dt):
    """ISO 8601 with UTC offset and without microseconds."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("iso() needs an aware datetime")
    return dt.replace(microsecond=0).isoformat()
