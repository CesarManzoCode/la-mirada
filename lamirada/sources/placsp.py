"""PLACSP: Atom feed of tenders to Records (contract §4, §5)."""

import io
import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from lamirada import fmt
from lamirada.sources import net

FEED_URL = (
    "https://contrataciondelestado.es/sindicacion/sindicacion_643/"
    "licitacionesPerfilesContratanteCompleto3.atom"
)

ATOM = "http://www.w3.org/2005/Atom"
NS = {
    "atom": ATOM,
    "cac-place-ext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
    "cbc-place-ext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonBasicComponents-2",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
}
_ENTRY = f"{{{ATOM}}}entry"
_LINK = f"{{{ATOM}}}link"

# ContractingPartyTypeCode (ContractingAuthorityCode-2.10) → ámbito; 4, 5, 12 → None.
AMBITOS = {
    "1": "nacional", "6": "nacional", "9": "nacional",
    "2": "autonomico", "7": "autonomico", "10": "autonomico",
    "3": "local", "8": "local", "11": "local",
}

# ContractCode-2.08, observed at contrataciondelestado.es/codice/cl/2.08/ContractCode-2.08.gc.
TIPOS = {
    "1": "Suministros",
    "2": "Servicios",
    "3": "Obras",
    "21": "Gestión de Servicios Públicos",
    "22": "Concesión de Servicios",
    "31": "Concesión de Obras Públicas",
    "32": "Concesión de Obras",
    "40": "Colaboración entre el sector público y sector privado",
    "7": "Administrativo especial",
    "8": "Privado",
    "50": "Patrimonial",
}


def _find_text(element, path):
    found = element.find(path, NS)
    if found is None or found.text is None:
        return ""
    return " ".join(found.text.split())


def _amount(text):
    """'854144.15' → 854144.15; '80000' → 80000; '' → None."""
    if not text:
        return None
    try:
        d = Decimal(text)
    except InvalidOperation:
        return None
    return int(d) if d == d.to_integral_value() else float(d)


def _put_amount(facts, name, value):
    if value is not None:
        facts[name] = value
        facts[f"{name}_texto"] = fmt.euros_texto(value)


def _party_nif(party):
    for ident in party.findall("cac:PartyIdentification/cbc:ID", NS):
        if ident.get("schemeName") == "NIF" and ident.text:
            return ident.text.strip()
    return ""


def _entry_record(entry):
    entry_id = _find_text(entry, "atom:id")
    number = re.search(r"(\d+)\s*$", entry_id)
    if number is None:
        return None
    link = entry.find("atom:link", NS)
    url = link.get("href", "").strip() if link is not None else ""
    updated = _find_text(entry, "atom:updated")
    status = entry.find("cac-place-ext:ContractFolderStatus", NS)
    if status is None:
        return None

    party_box = status.find("cac-place-ext:LocatedContractingParty", NS)
    party = party_box.find("cac:Party", NS) if party_box is not None else None
    party_type = _find_text(party_box, "cbc:ContractingPartyTypeCode") if party_box is not None else ""
    organismo = _find_text(party, "cac:PartyName/cbc:Name") if party is not None else ""
    project = status.find("cac:ProcurementProject", NS)
    objeto = _find_text(project, "cbc:Name") if project is not None else ""
    if not objeto:
        objeto = _find_text(entry, "atom:title")
    tipo = _find_text(project, "cbc:TypeCode") if project is not None else ""

    facts = {
        "expediente": _find_text(status, "cbc:ContractFolderID"),
        "estado": _find_text(status, "cbc-place-ext:ContractFolderStatusCode"),
        "objeto": objeto,
        "tipo_contrato_codigo": tipo,
    }
    if tipo in TIPOS:
        facts["tipo_contrato"] = TIPOS[tipo]
    facts["organismo"] = organismo
    if party is not None:
        nif = _party_nif(party)
        if nif:
            facts["organismo_nif"] = nif
    facts["tipo_poder_adjudicador_codigo"] = party_type
    if project is not None:
        _put_amount(
            facts,
            "presupuesto_sin_iva",
            _amount(_find_text(project, "cac:BudgetAmount/cbc:TaxExclusiveAmount")),
        )
        lugar = _find_text(project, "cac:RealizedLocation/cbc:CountrySubentity")
        if lugar:
            facts["lugar"] = lugar
    procedimiento = _find_text(status, "cac:TenderingProcess/cbc:ProcedureCode")
    if procedimiento:
        facts["procedimiento_codigo"] = procedimiento

    # With several lots, the facts of the first result with a winner are used.
    results = status.findall("cac:TenderResult", NS)
    winners = [r for r in results if r.find("cac:WinningParty", NS) is not None]
    award_date = ""
    if winners:
        result = winners[0]
        winner = result.find("cac:WinningParty", NS)
        award_date = _find_text(result, "cbc:AwardDate")
        facts["resultado_codigo"] = _find_text(result, "cbc:ResultCode")
        if award_date:
            facts["fecha_adjudicacion"] = award_date
        ofertas = _find_text(result, "cbc:ReceivedTenderQuantity")
        if ofertas.isdigit():
            facts["ofertas_recibidas"] = int(ofertas)
        facts["adjudicatario"] = _find_text(winner, "cac:PartyName/cbc:Name")
        nif = _party_nif(winner)
        if nif:
            facts["adjudicatario_nif"] = nif
        total = "cac:AwardedTenderedProject/cac:LegalMonetaryTotal/"
        _put_amount(
            facts,
            "importe_adjudicado_sin_iva",
            _amount(_find_text(result, total + "cbc:TaxExclusiveAmount")),
        )
        _put_amount(
            facts,
            "importe_adjudicado_con_iva",
            _amount(_find_text(result, total + "cbc:PayableAmount")),
        )
        if len(winners) > 1:
            facts["lotes_adjudicados"] = len(winners)
            lote = _find_text(result, "cac:AwardedTenderedProject/cbc:ProcurementProjectLotID")
            if lote:
                facts["lote"] = lote
    facts["fecha_actualizacion"] = updated

    if award_date:
        fecha = award_date[:10]
    else:
        fecha = updated[:10]
    return {
        "key": f"placsp:{number.group(1)}",
        "source": "placsp",
        "source_url": url,
        "source_urls": [url] if url else [],
        "organismo": organismo,
        "fecha": fecha,
        "ambito": AMBITOS.get(party_type),
        "tema": None,
        "title": objeto,
        "facts": facts,
        "text": "",
    }


def parse_feed(data):
    """(records, next_url) of one feed page; each entry is freed once parsed."""
    source = io.BytesIO(data) if isinstance(data, bytes) else data
    records = []
    next_url = None
    root = None
    depth_in_entry = 0
    for event, element in ET.iterparse(source, events=("start", "end")):
        if event == "start":
            if root is None:
                root = element
            elif element.tag == _ENTRY:
                depth_in_entry += 1
            continue
        if element.tag == _ENTRY:
            depth_in_entry -= 1
            record = _entry_record(element)
            if record is not None:
                records.append(record)
            element.clear()
            root.remove(element)
        elif element.tag == _LINK and depth_in_entry == 0 and element.get("rel") == "next":
            next_url = element.get("href", "").strip() or None
    return records, next_url


def fetch_page(config, url=FEED_URL):
    return net.get(config, url)
