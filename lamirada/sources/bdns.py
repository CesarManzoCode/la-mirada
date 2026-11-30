"""BDNS: grants awarded (concesiones) and calls (convocatorias) to Records (contract §4, §5)."""

import json
import urllib.parse

from lamirada import fmt
from lamirada.sources import net

API = "https://www.infosubvenciones.es/bdnstrans/api"
PUBLIC_URL = "https://www.infosubvenciones.es/bdnstrans/GE/es/convocatorias/{}"
PAGE_SIZE = 50

AMBITOS = {"ESTADO": "nacional", "AUTONOMICA": "autonomico", "LOCAL": "local"}

# §5: a NIF starting with one of these letters belongs to a legal person (D20).
JURIDICA = set("ABCDEFGHJNPQRSUVW")


def _str(value):
    return " ".join(str(value).split()) if value is not None else ""


def _number(value):
    if value is None or value == "":
        return None
    n = float(value)
    return int(n) if n.is_integer() else n


def _put_amount(facts, name, value):
    if value is not None:
        facts[name] = value
        facts[f"{name}_texto"] = fmt.euros_texto(value)


def _iso(value):
    """BDNS dates come as AAAA-MM-DD (sometimes with time) or DD/MM/AAAA."""
    text = _str(value)
    if not text:
        return ""
    return fmt.parse_date(text[:10]).isoformat()


def ambito(nivel1):
    """ESTADO, AUTONOMICA, LOCAL → slug; OTROS or anything else → None."""
    return AMBITOS.get(_str(nivel1).upper())


def split_beneficiario(text):
    """'B36691236 LEOMOTOR ASTURIAS SL' → ('B36691236', 'LEOMOTOR ASTURIAS SL')."""
    parts = _str(text).split(" ", 1)
    nif = parts[0] if parts else ""
    nombre = parts[1].strip() if len(parts) > 1 else ""
    return nif, nombre


def is_persona_juridica(nif):
    return bool(nif) and nif[0].upper() in JURIDICA


def _page(data):
    doc = json.loads(data)
    return doc.get("content") or [], bool(doc.get("last", True))


def _organismo(item):
    return _str(item.get("nivel3")) or _str(item.get("nivel2")) or _str(item.get("nivel1"))


def concesion_record(item):
    numero = _str(item.get("numeroConvocatoria"))
    nif, nombre = split_beneficiario(item.get("beneficiario"))
    juridica = is_persona_juridica(nif)
    url = PUBLIC_URL.format(numero)
    facts = {
        "codigo_concesion": _str(item.get("codConcesion")),
        "fecha_concesion": _iso(item.get("fechaConcesion")),
        "beneficiario_persona_juridica": juridica,
    }
    # D20: name and NIF of natural persons are not kept.
    if juridica:
        facts["beneficiario"] = nombre
        facts["beneficiario_nif"] = nif
    _put_amount(facts, "importe", _number(item.get("importe")))
    facts["instrumento"] = _str(item.get("instrumento"))
    facts["numero_convocatoria"] = numero
    facts["convocatoria"] = _str(item.get("convocatoria"))
    facts["nivel1"] = _str(item.get("nivel1"))
    facts["nivel2"] = _str(item.get("nivel2"))
    facts["nivel3"] = _str(item.get("nivel3"))
    return {
        "key": f"bdns:conc:{facts['codigo_concesion']}",
        "source": "bdns",
        "source_url": url,
        "source_urls": [url],
        "organismo": _organismo(item),
        "fecha": facts["fecha_concesion"],
        "ambito": ambito(item.get("nivel1")),
        "tema": None,
        "title": facts["convocatoria"],
        "facts": facts,
        "text": "",
    }


def parse_concesiones(data):
    """(records, last) of one page of concesiones/busqueda."""
    content, last = _page(data)
    return [concesion_record(item) for item in content], last


def parse_convocatorias(data):
    """(items, last) of one page of convocatorias/busqueda; items as the API gives them."""
    return _page(data)


def parse_detalle(data):
    return json.loads(data)


def convocatoria_record(item, detalle=None):
    """Record of a call; presupuestoTotal and other fields come from its detail."""
    numero = _str(item.get("numeroConvocatoria"))
    url = PUBLIC_URL.format(numero)
    facts = {
        "numero_convocatoria": numero,
        "descripcion": _str(item.get("descripcion")),
        "fecha_recepcion": _iso(item.get("fechaRecepcion")),
        "nivel1": _str(item.get("nivel1")),
        "nivel2": _str(item.get("nivel2")),
        "nivel3": _str(item.get("nivel3")),
    }
    if detalle:
        _put_amount(facts, "presupuesto_total", _number(detalle.get("presupuestoTotal")))
        for key, name in [
            ("tipoConvocatoria", "tipo_convocatoria"),
            ("descripcionFinalidad", "finalidad"),
            ("descripcionBasesReguladoras", "bases_reguladoras"),
        ]:
            value = _str(detalle.get(key))
            if value:
                facts[name] = value
        for key, name in [
            ("fechaInicioSolicitud", "fecha_inicio_solicitud"),
            ("fechaFinSolicitud", "fecha_fin_solicitud"),
        ]:
            value = _iso(detalle.get(key))
            if value:
                facts[name] = value
        beneficiarios = [
            _str(b.get("descripcion")) for b in detalle.get("tiposBeneficiarios") or []
        ]
        if any(beneficiarios):
            facts["tipos_beneficiarios"] = "; ".join(b for b in beneficiarios if b)
    return {
        "key": f"bdns:conv:{numero}",
        "source": "bdns",
        "source_url": url,
        "source_urls": [url],
        "organismo": _organismo(item),
        "fecha": facts["fecha_recepcion"],
        "ambito": ambito(item.get("nivel1")),
        "tema": None,
        "title": facts["descripcion"],
        "facts": facts,
        "text": "",
    }


def _search_url(kind, page, desde, hasta):
    query = urllib.parse.urlencode(
        {
            "vpd": "GE",
            "page": page,
            "pageSize": PAGE_SIZE,
            "fechaDesde": desde.strftime("%d/%m/%Y"),
            "fechaHasta": hasta.strftime("%d/%m/%Y"),
        },
        safe="/",
    )
    return f"{API}/{kind}/busqueda?{query}"


def fetch_concesiones(config, desde, hasta, page=0):
    return net.get(config, _search_url("concesiones", page, desde, hasta), accept="application/json")


def fetch_convocatorias(config, desde, hasta, page=0):
    return net.get(config, _search_url("convocatorias", page, desde, hasta), accept="application/json")


def fetch_detalle(config, numero):
    query = urllib.parse.urlencode({"numConv": numero, "vpd": "GE"})
    return net.get(config, f"{API}/convocatorias?{query}", accept="application/json")
