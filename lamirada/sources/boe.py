"""BOE: daily summary (JSON) and document XML to Records (contract §4, §5.1)."""

import json
import re
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path

from lamirada import fmt
from lamirada.sources import net

SUMARIO_URL = "https://boe.es/datosabiertos/api/boe/sumario/{}"
DOC_URL = "https://www.boe.es/diario_boe/xml.php?id={}"
TEXT_LIMIT = 6000

# Metadata of the document XML copied to facts, with the fact name.
_DOC_FIELDS = [
    ("rango", "rango"),
    ("numero_oficial", "numero_oficial"),
    ("origen_legislativo", "origen_legislativo"),
    ("diario_numero", "diario_numero"),
    ("pagina_inicial", "pagina_inicial"),
    ("pagina_final", "pagina_final"),
    ("url_pdf", "url_pdf"),
    ("url_eli", "url_eli"),
]
_DOC_DATES = [("fecha_disposicion", "fecha_disposicion"), ("fecha_vigencia", "fecha_vigencia")]
_DOC_INTS = {"diario_numero", "pagina_inicial", "pagina_final"}


def _as_list(node):
    if node is None:
        return []
    return node if isinstance(node, list) else [node]


def _text(value):
    """Summary URLs may come as a string or as an object with `texto`."""
    if isinstance(value, dict):
        value = value.get("texto")
    return value.strip() if isinstance(value, str) else ""


def _walk(node, epigrafe, found):
    for n in _as_list(node):
        if not isinstance(n, dict):
            continue
        if "identificador" in n and "titulo" in n:
            found.append((n, epigrafe))
            continue
        for key, value in n.items():
            if key == "epigrafe":
                for e in _as_list(value):
                    if isinstance(e, dict):
                        _walk(e, e.get("nombre", ""), found)
            elif isinstance(value, (dict, list)):
                _walk(value, epigrafe, found)


def _status_404_xml(data):
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError(f"BOE summary is neither JSON nor XML: {e}") from e
    code = (root.findtext("status/code") or "").strip()
    if code == "404":
        return True
    raise ValueError(f"unexpected BOE XML response with status {code!r}")


def parse_sumario(data):
    """Items of a summary in document order; a 404 summary (no BOE) is []."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if data.lstrip().startswith(b"<"):
        _status_404_xml(data)
        return []
    doc = json.loads(data)
    code = str((doc.get("status") or {}).get("code", ""))
    if code == "404":
        return []
    if code != "200":
        raise ValueError(f"BOE summary with status {code!r}")
    sumario = doc["data"]["sumario"]
    fecha = fmt.parse_date(sumario["metadatos"]["fecha_publicacion"]).isoformat()
    items = []
    for diario in _as_list(sumario.get("diario")):
        for seccion in _as_list(diario.get("seccion")):
            for dep in _as_list(seccion.get("departamento")):
                found = []
                _walk(dep, "", found)
                for node, epigrafe in found:
                    items.append(
                        {
                            "identificador": node["identificador"].strip(),
                            "titulo": " ".join(node["titulo"].split()),
                            "seccion": seccion.get("codigo", ""),
                            "seccion_nombre": seccion.get("nombre", ""),
                            "departamento": dep.get("nombre", ""),
                            "epigrafe": epigrafe,
                            "url_html": _text(node.get("url_html")),
                            "url_xml": _text(node.get("url_xml")),
                            "fecha": fecha,
                        }
                    )
    return items


def ambito(departamento):
    """§5.1: by the department name of the summary."""
    name = departamento.upper()
    if "COMUNIDAD AUTÓNOMA" in name:
        return "autonomico"
    if "ADMINISTRACIÓN LOCAL" in name:
        return "local"
    return "nacional"


def to_record(item):
    url = item["url_html"] or DOC_URL.format(item["identificador"])
    return {
        "key": f"boe:{item['identificador']}",
        "source": "boe",
        "source_url": url,
        "source_urls": [url],
        "organismo": item["departamento"],
        "fecha": item["fecha"],
        "ambito": ambito(item["departamento"]),
        "tema": None,
        "title": item["titulo"],
        "facts": {
            "identificador": item["identificador"],
            "titulo": item["titulo"],
            "seccion": item["seccion"],
            "departamento": item["departamento"],
            "epigrafe": item["epigrafe"],
            "fecha_publicacion": item["fecha"],
        },
        "text": "",
    }


def _clean(element):
    return " ".join("".join(element.itertext()).split())


def parse_documento(data):
    """Extra metadata and the plain body (≤ 6.000 characters) of a document XML."""
    root = ET.fromstring(data)
    meta = root.find("metadatos")
    facts = {}
    if meta is not None:
        for tag, name in _DOC_FIELDS:
            element = meta.find(tag)
            value = _clean(element) if element is not None else ""
            if not value:
                continue
            if name in _DOC_INTS and value.isdigit():
                facts[name] = int(value)
            else:
                facts[name] = value
        for tag, name in _DOC_DATES:
            value = (meta.findtext(tag) or "").strip()
            if re.fullmatch(r"\d{8}", value):
                facts[name] = fmt.parse_date(value).isoformat()
    materias = [_clean(m) for m in root.findall("analisis/materias/materia")]
    if materias:
        facts["materias"] = "; ".join(m for m in materias if m)
    body = root.find("texto")
    paragraphs = []
    if body is not None:
        for child in body:
            line = _clean(child)
            if line:
                paragraphs.append(line)
    return {"facts": facts, "text": "\n".join(paragraphs)[:TEXT_LIMIT]}


def enrich(record, doc):
    """New Record with the document metadata in facts and its body in text."""
    facts = dict(record["facts"])
    for name, value in doc["facts"].items():
        facts.setdefault(name, value)
    return {**record, "facts": facts, "text": doc["text"]}


def fetch_sumario(config, date):
    """Items of the summary of `date`; a day without BOE (HTTP 404) is []."""
    url = SUMARIO_URL.format(date.strftime("%Y%m%d"))
    try:
        data = net.get(config, url, accept="application/json")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    return parse_sumario(data)


def fetch_documento(config, identificador, from_files=None):
    """Document XML from the network, or from DIR/boe/docs/ with --from-files."""
    if from_files is not None:
        return (Path(from_files) / "boe" / "docs" / f"{identificador}.xml").read_bytes()
    return net.get(config, DOC_URL.format(identificador), accept="application/xml")
