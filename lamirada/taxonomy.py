"""Ámbitos, temas and sections with their slugs (contract §8)."""

AMBITOS = {
    "nacional": "Nacional",
    "autonomico": "Autonómico",
    "local": "Local",
}

TEMAS = {
    "politica": "Política",
    "administracion": "Administración",
    "gasto-publico": "Gasto público",
    "contratos": "Contratos",
    "subvenciones": "Subvenciones",
    "tribunales": "Tribunales",
}

SECTIONS = [(slug, label, "ambito") for slug, label in AMBITOS.items()] + [
    (slug, label, "tema") for slug, label in TEMAS.items()
]
