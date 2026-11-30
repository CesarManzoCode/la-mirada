"""HTML of every page of the static site, as text (contract §8–§10, D17–D20).

Every value that comes from an article, the credits or the config goes
through html.escape before it reaches the page.
"""

import datetime
import functools
import json
import re
import urllib.parse
from html import escape as e
from pathlib import Path

from lamirada import fmt, images, taxonomy

STATIC = Path(__file__).resolve().parent / "static"

PER_PAGE = 30
# Width of the credits' file_small; Commons only serves standard widths (k1-05).
SMALL_WIDTH = 960
ROBOTS = "index, follow, max-image-preview:large"
BYLINE = "Redacción automatizada de La Mirada"
HEADLINE_MAX = 110
CC_BY_URL = "https://creativecommons.org/licenses/by/4.0/deed.es"
NOTICE = "Artículo elaborado automáticamente a partir de documentos públicos oficiales"
PENDING = "pendiente de configurar"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
NEWS_NS = "http://www.google.com/schemas/sitemap-news/0.9"
# AdSense publisher ID: «pub-» + 16 digits (§10).
PUBLISHER_ID = re.compile(r"pub-[0-9]{16}")
# Google's certification authority ID for ads.txt (§10).
ADS_TXT_CERT = "f08c47fec0942fa0"

FIXED_PAGES = [
    ("aviso-legal", "Aviso legal"),
    ("privacidad", "Privacidad"),
    ("cookies", "Cookies"),
    ("sobre-nosotros", "Sobre nosotros"),
    ("contacto", "Contacto"),
    ("metodologia", "Metodología"),
]

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

SOURCES = {
    "boe": ("Agencia Estatal Boletín Oficial del Estado", "https://www.boe.es"),
    "placsp": ("Plataforma de Contratación del Sector Público", "https://contrataciondelestado.es"),
    "bdns": ("Base de Datos Nacional de Subvenciones", "https://www.infosubvenciones.es"),
}

# Readable labels of the facts keys (§3), in display order.
FACT_LABELS = {
    "titulo": "Título",
    "rango": "Rango",
    "numero_oficial": "Número oficial",
    "identificador": "Identificador",
    "departamento": "Departamento",
    "seccion": "Sección del BOE",
    "epigrafe": "Epígrafe",
    "fecha_disposicion": "Fecha de la disposición",
    "fecha_publicacion": "Fecha de publicación",
    "fecha_vigencia": "Fecha de vigencia",
    "diario_numero": "Número del diario",
    "pagina_inicial": "Página inicial",
    "pagina_final": "Página final",
    "origen_legislativo": "Origen legislativo",
    "materias": "Materias",
    "url_eli": "Enlace ELI",
    "url_pdf": "PDF oficial",
    "objeto": "Objeto del contrato",
    "expediente": "Expediente",
    "estado": "Estado",
    "tipo_contrato": "Tipo de contrato",
    "organismo": "Órgano de contratación",
    "organismo_nif": "NIF del órgano de contratación",
    "lugar": "Lugar de ejecución",
    "presupuesto_sin_iva": "Presupuesto base sin IVA",
    "adjudicatario": "Adjudicatario",
    "adjudicatario_nif": "NIF del adjudicatario",
    "importe_adjudicado_sin_iva": "Importe adjudicado sin IVA",
    "importe_adjudicado_con_iva": "Importe adjudicado con IVA",
    "fecha_adjudicacion": "Fecha de adjudicación",
    "ofertas_recibidas": "Ofertas recibidas",
    "lotes_adjudicados": "Lotes adjudicados",
    "lote": "Lote",
    "fecha_actualizacion": "Última actualización en la plataforma",
    "tipo_contrato_codigo": "Código de tipo de contrato",
    "tipo_poder_adjudicador_codigo": "Código de tipo de poder adjudicador",
    "procedimiento_codigo": "Código de procedimiento",
    "resultado_codigo": "Código de resultado",
    "convocatoria": "Convocatoria",
    "descripcion": "Descripción",
    "numero_convocatoria": "Número de convocatoria",
    "beneficiario": "Beneficiario",
    "beneficiario_nif": "NIF del beneficiario",
    "beneficiario_persona_juridica": "Beneficiario persona jurídica",
    "importe": "Importe",
    "presupuesto_total": "Presupuesto total",
    "codigo_concesion": "Código de concesión",
    "fecha_concesion": "Fecha de concesión",
    "instrumento": "Instrumento",
    "tipo_convocatoria": "Tipo de convocatoria",
    "finalidad": "Finalidad",
    "bases_reguladoras": "Bases reguladoras",
    "tipos_beneficiarios": "Tipos de beneficiarios",
    "fecha_recepcion": "Fecha de registro",
    "fecha_inicio_solicitud": "Inicio del plazo de solicitud",
    "fecha_fin_solicitud": "Fin del plazo de solicitud",
    "nivel1": "Administración",
    "nivel2": "Administración u organismo",
    "nivel3": "Órgano",
}

ESTADOS = {
    "PRE": "Anuncio previo",
    "PUB": "En plazo",
    "EV": "Pendiente de adjudicación",
    "ADJ": "Adjudicada",
    "RES": "Resuelta",
    "ANUL": "Anulada",
}

CARD_SIZES = "(min-width: 960px) 25vw, (min-width: 640px) 50vw, 100vw"
LIST_SIZES = "(min-width: 640px) 240px, 100vw"
LEAD_SIZES = "(min-width: 960px) 60vw, 100vw"
HERO_SIZES = "(min-width: 800px) 760px, 100vw"


@functools.cache
def css():
    return (STATIC / "style.css").read_text(encoding="utf-8").strip()


@functools.cache
def logo():
    return (STATIC / "logo.svg").read_text(encoding="utf-8").strip()


# URLs (§8)


def absolute(config, path):
    return config["site"]["base_url"].rstrip("/") + path


def article_path(article):
    d = datetime.datetime.fromisoformat(article["date_published"]).astimezone(fmt.MADRID)
    return f"/{d.year:04d}/{d.month:02d}/{d.day:02d}/{article['slug']}/"


def section_path(slug, n=1):
    return f"/{slug}/" if n == 1 else f"/{slug}/pagina/{n}/"


def image_path(file):
    return "/assets/img/" + Path(file).name


def image_of(article, credits):
    return images.choose(article["tema"], article["key"], credits)


# Small pieces


def _date_time(iso_text):
    d = datetime.datetime.fromisoformat(iso_text).astimezone(fmt.MADRID)
    return f"{fmt.fecha_texto(d)}, {d:%H:%M}"


def _time(iso_text):
    return f'<time datetime="{e(iso_text)}">{e(_date_time(iso_text))}</time>'


def _today():
    d = fmt.now_madrid()
    text = f"{DIAS[d.weekday()]}, {fmt.fecha_texto(d)}"
    return f'<time datetime="{d.date().isoformat()}">{e(text[0].upper() + text[1:])}</time>'


def _kicker_text(article):
    return f"{taxonomy.TEMAS[article['tema']]} · {taxonomy.AMBITOS[article['ambito']]}"


def _img(img, sizes, priority=False):
    loading = 'fetchpriority="high"' if priority else 'loading="lazy" decoding="async"'
    srcset = (
        f"{image_path(img['file_small'])} {SMALL_WIDTH}w, "
        f"{image_path(img['file'])} {img['width']}w"
    )
    return (
        f'<img src="{e(image_path(img["file"]))}" srcset="{e(srcset)}" sizes="{sizes}" '
        f'width="{int(img["width"])}" height="{int(img["height"])}" alt="{e(img["alt"])}" {loading}>'
    )


def _credit(img):
    """«Foto: <autor> / Wikimedia Commons, <licencia>» with links (D13)."""
    author = f'<a href="{e(img["source_url"])}">{e(img["author"])}</a>'
    license = e(img["license"])
    if img.get("license_url"):
        license = f'<a href="{e(img["license_url"])}" rel="license">{license}</a>'
    return f"Foto: {author} / Wikimedia Commons, {license}"


def _mail(config):
    email = config["site"]["contact_email"].strip()
    if not email:
        return PENDING
    return f'<a href="mailto:{e(email)}">{e(email)}</a>'


def _value(text):
    return e(text) if str(text).strip() else PENDING


def _limitations_url(config):
    repo = config["github"]["repository"].strip()
    if not repo:
        return ""
    branch = config["deploy"]["production_branch"]
    return f"https://github.com/{repo}/blob/{branch}/LIMITATIONS.md"


def _card(article, credits, level, image=True, sizes=CARD_SIZES, priority=False, cls="card"):
    parts = [f'<article class="{cls}">']
    img = image_of(article, credits) if image else None
    if img:
        parts.append(_img(img, sizes, priority))
    parts.append("<div>")
    parts.append(f'<p class="kicker">{e(_kicker_text(article))}</p>')
    parts.append(
        f'<h{level}><a href="{e(article_path(article))}">{e(article["headline"])}</a></h{level}>'
    )
    if article.get("subheadline"):
        parts.append(f'<p class="sub">{e(article["subheadline"])}</p>')
    parts.append(f'<p class="meta">{_time(article["date_published"])}</p>')
    parts.append("</div></article>")
    return "".join(parts)


# Layout


def layout(page, body, config, head_extra=""):
    """Whole HTML document. `page`: path, title, description and optionally
    og_type, og_title, image (absolute URL), robots and section (current slug)."""
    site = config["site"]
    canonical = absolute(config, page["path"])
    og = [
        ("og:title", page.get("og_title", page["title"])),
        ("og:description", page["description"]),
        ("og:url", canonical),
        ("og:type", page.get("og_type", "website")),
        ("og:site_name", site["name"]),
        ("og:locale", "es_ES"),
    ]
    if page.get("image"):
        og.append(("og:image", page["image"]))
    meta_og = "".join(f'<meta property="{p}" content="{e(v)}">' for p, v in og)
    current = page.get("section")
    menu = "".join(
        f'<li><a href="{section_path(slug)}"{" aria-current=\"page\"" if slug == current else ""}>'
        f"{e(label)}</a></li>"
        for slug, label, _ in taxonomy.SECTIONS
    )
    fixed = "".join(f'<li><a href="/{slug}/">{e(label)}</a></li>' for slug, label in FIXED_PAGES)
    return (
        "<!doctype html>\n"
        '<html lang="es">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{e(page['title'])}</title>\n"
        f'<meta name="description" content="{e(page["description"])}">\n'
        f'<link rel="canonical" href="{e(canonical)}">\n'
        f'<meta name="robots" content="{e(page.get("robots", ROBOTS))}">\n'
        f"{meta_og}\n"
        '<meta name="twitter:card" content="summary_large_image">\n'
        f"<style>{css()}</style>\n"
        f"{page.get('head', '')}"
        f"{head_extra}"
        "</head>\n<body>\n"
        '<a class="skip" href="#contenido">Saltar al contenido</a>\n'
        '<header class="site-header"><div class="wrap">'
        f'<div class="masthead"><a class="logo" href="/" aria-label="{e(site["name"])}, portada">'
        f"{logo()}</a>"
        f'<p class="today">{_today()}</p></div>'
        f'<nav class="menu" aria-label="Secciones"><ul>{menu}</ul></nav>'
        "</div></header>\n"
        f'<main id="contenido" class="wrap">\n{body}\n</main>\n'
        '<footer class="site-footer"><div class="wrap">'
        f'<nav aria-label="Información del sitio"><ul>{fixed}</ul></nav>'
        f"<p>{e(site['name'])} publica artículos elaborados automáticamente a partir de "
        "documentos públicos del BOE, la Plataforma de Contratación del Sector Público "
        'y la Base de Datos Nacional de Subvenciones. <a href="/metodologia/">Cómo se hace</a>.</p>'
        '<p>Los textos del sitio se publican bajo licencia '
        f'<a href="{CC_BY_URL}" rel="license">Creative Commons Atribución 4.0 (CC BY 4.0)</a>. '
        "Las fotografías tienen la licencia indicada en su crédito.</p>"
        "</div></footer>\n"
        "</body>\n</html>\n"
    )


# Pages


def front_page(articles, credits, config, head_extra=""):
    """`articles`: published, newest first."""
    name = config["site"]["name"]
    parts = [f'<h1 class="sr-only">{e(name)}: noticias a partir de documentos públicos oficiales</h1>']
    if not articles:
        parts.append('<p class="empty">Todavía no hay artículos publicados.</p>')
    else:
        parts.append(
            _card(articles[0], credits, 2, sizes=LEAD_SIZES, priority=True, cls="card lead")
        )
        latest = articles[1:7]
        if latest:
            items = "".join(
                f'<li><p class="kicker">{e(_kicker_text(a))}</p>'
                f'<h3><a href="{e(article_path(a))}">{e(a["headline"])}</a></h3>'
                f'<p class="meta">{_time(a["date_published"])}</p></li>'
                for a in latest
            )
            parts.append(
                '<section aria-labelledby="ultimas"><div class="section-head">'
                '<h2 id="ultimas">Últimas noticias</h2></div>'
                f'<ul class="latest">{items}</ul></section>'
            )
        for slug, label, kind in taxonomy.SECTIONS:
            block = [a for a in articles if a[kind] == slug][:4]
            if not block:
                continue
            cards = "".join(_card(a, credits, 3) for a in block)
            parts.append(
                f'<section aria-labelledby="s-{slug}"><div class="section-head">'
                f'<h2 id="s-{slug}"><a href="{section_path(slug)}">{e(label)}</a></h2>'
                f'<a href="{section_path(slug)}">Ver todo</a></div>'
                f'<div class="grid">{cards}</div></section>'
            )
    page = {
        "path": "/",
        "title": f"{name}: noticias a partir de documentos públicos oficiales",
        "description": (
            f"{name} publica cada día noticias sobre leyes, contratos, subvenciones y "
            "sentencias elaboradas a partir del BOE, la Plataforma de Contratación "
            "del Sector Público y la Base de Datos Nacional de Subvenciones."
        ),
        "image": og_image(articles[:1], credits, config),
    }
    return layout(page, "\n".join(parts), config, head_extra)


def og_image(articles, credits, config):
    img = image_of(articles[0], credits) if articles else None
    return absolute(config, image_path(img["file"])) if img else ""


def _pager(slug, n, total):
    if total <= 1:
        return ""
    links = []
    if n > 1:
        links.append(f'<a href="{section_path(slug, n - 1)}" rel="prev">Anterior</a>')
    for i in range(1, total + 1):
        if i == n:
            links.append(f'<span aria-current="page">{i}</span>')
        else:
            links.append(f'<a href="{section_path(slug, i)}">{i}</a>')
    if n < total:
        links.append(f'<a href="{section_path(slug, n + 1)}" rel="next">Siguiente</a>')
    return f'<nav class="pager" aria-label="Páginas">{"".join(links)}</nav>'


def section_page(slug, label, page_articles, n, total, credits, config, head_extra=""):
    """Page `n` of `total` of a section; `page_articles` are its ≤ 30 articles."""
    name = config["site"]["name"]
    suffix = f" (página {n})" if n > 1 else ""
    parts = [f"<h1>{e(label)}{e(suffix)}</h1>"]
    if page_articles:
        cards = "".join(
            _card(a, credits, 2, sizes=LIST_SIZES, priority=(n == 1 and i == 0))
            for i, a in enumerate(page_articles)
        )
        parts.append(f'<div class="list">{cards}</div>')
    else:
        parts.append('<p class="empty">Todavía no hay artículos en esta sección.</p>')
    parts.append(_pager(slug, n, total))
    page = {
        "path": section_path(slug, n),
        "title": f"{label}{suffix} | {name}",
        "description": (
            f"Noticias de la sección {label} de {name}, elaboradas a partir de "
            f"documentos públicos oficiales{suffix}."
        ),
        "section": slug,
        "image": og_image(page_articles, credits, config),
    }
    return layout(page, "\n".join(parts), config, head_extra)


def _fact_value(key, value):
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, (int, float)):
        return e(str(value))
    text = str(value)
    if key == "estado" and text in ESTADOS:
        return f"{e(ESTADOS[text])} ({e(text)})"
    if text.startswith(("https://", "http://")):
        return f'<a href="{e(text)}">{e(text)}</a>'
    try:
        if len(text) == 10:
            return e(fmt.fecha_texto(datetime.date.fromisoformat(text)))
        if len(text) > 10 and text[10] == "T":
            return e(_date_time(text))
    except ValueError:
        pass
    return e(text)


def fact_rows(facts):
    """(label, value HTML) of every fact; amounts only in their _texto form."""
    order = {key: i for i, key in enumerate(FACT_LABELS)}
    rows = []
    for key in facts:
        if f"{key}_texto" in facts:
            continue
        base = key[: -len("_texto")] if key.endswith("_texto") and key[:-6] in facts else key
        label = FACT_LABELS.get(base, base.replace("_", " ").capitalize())
        rows.append((order.get(base, len(order)), base, label, _fact_value(key, facts[key])))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [(label, value) for _, _, label, value in rows]


def json_ld(article, img, config):
    canonical = absolute(config, article_path(article))
    headline = article["headline"]
    if len(headline) > HEADLINE_MAX:
        headline = headline[: HEADLINE_MAX - 1].rstrip() + "…"
    data = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": headline,
        "description": article.get("subheadline", ""),
        "image": [absolute(config, image_path(img["file"]))] if img else [],
        "datePublished": article["date_published"],
        "dateModified": article.get("date_modified") or article["date_published"],
        "author": {
            "@type": "Organization",
            "name": BYLINE,
            "url": absolute(config, "/metodologia/"),
        },
        "publisher": {
            "@type": "Organization",
            "name": config["site"]["name"],
            "url": absolute(config, "/"),
        },
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
    }
    text = json.dumps(data, ensure_ascii=False, sort_keys=True)
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">{text}</script>\n'


def _source_block(article):
    name, home = SOURCES[article["source"]]
    if article["source"] == "boe":
        attribution = f'Basado en datos de la <a href="{home}">{e(name)}</a>.'
    else:
        attribution = f'Fuente: <a href="{home}">{e(name)}</a>.'
    urls = [article["source_url"]] + [
        u for u in article.get("source_urls") or [] if u != article["source_url"]
    ]
    items = "".join(
        f'<li><a href="{e(u)}">Documento oficial en {e(urllib.parse.urlsplit(u).hostname or u)}</a></li>'
        for u in urls
        if u
    )
    return (
        '<section class="box source" aria-labelledby="fuente"><h2 id="fuente">Fuente</h2>'
        f"<p>{attribution}</p><ul>{items}</ul>"
        "<p>El texto de este artículo es una elaboración propia a partir del documento "
        "oficial; ante cualquier diferencia, prevalece el documento.</p></section>"
    )


def article_page(article, related, credits, config, head_extra=""):
    name = config["site"]["name"]
    img = image_of(article, credits)
    tema, ambito = article["tema"], article["ambito"]
    parts = ['<div class="story"><article>']
    parts.append(
        f'<p class="kicker"><a href="{section_path(tema)}">{e(taxonomy.TEMAS[tema])}</a> · '
        f'<a href="{section_path(ambito)}">{e(taxonomy.AMBITOS[ambito])}</a></p>'
    )
    parts.append(f"<h1>{e(article['headline'])}</h1>")
    if article.get("subheadline"):
        parts.append(f'<p class="sub">{e(article["subheadline"])}</p>')
    parts.append(f'<p class="byline">Por <a href="/metodologia/">{e(BYLINE)}</a></p>')
    dates = f"Publicado el {_time(article['date_published'])}"
    modified = article.get("date_modified")
    if modified and modified != article["date_published"]:
        dates += f" · Actualizado el {_time(modified)}"
    parts.append(f'<p class="dates">{dates}</p>')
    if img:
        parts.append(
            f'<figure class="hero">{_img(img, HERO_SIZES, priority=True)}'
            f"<figcaption>{_credit(img)}</figcaption></figure>"
        )
    body = []
    for i, paragraph in enumerate(article.get("body") or []):
        body.append(f"<p>{e(paragraph)}</p>")
        if i == 1:
            body.append('<div class="ad-slot"></div>')
    if len(article.get("body") or []) < 2:
        body.append('<div class="ad-slot"></div>')
    parts.append(f'<div class="body">{"".join(body)}</div>')
    rows = "".join(
        f'<tr><th scope="row">{e(label)}</th><td>{value}</td></tr>'
        for label, value in fact_rows(article.get("facts") or {})
    )
    parts.append(
        '<section class="box" aria-labelledby="ficha"><h2 id="ficha">Ficha del documento</h2>'
        f'<table class="facts"><tbody>{rows}</tbody></table></section>'
    )
    parts.append(_source_block(article))
    parts.append(
        f'<p class="notice">{NOTICE}. <a href="/metodologia/">Cómo se elabora</a>.</p>'
    )
    parts.append('<div class="ad-slot"></div>')
    parts.append("</article>")
    if related:
        cards = "".join(_card(a, credits, 3) for a in related)
        parts.append(
            '<section class="box related" aria-labelledby="relacionados">'
            f'<h2 id="relacionados">Relacionados</h2><div class="grid">{cards}</div></section>'
        )
    parts.append("</div>")
    page = {
        "path": article_path(article),
        "title": f"{article['headline']} | {name}",
        "og_title": article["headline"],
        "description": article.get("subheadline") or article["headline"],
        "og_type": "article",
        "image": absolute(config, image_path(img["file"])) if img else "",
        "head": json_ld(article, img, config),
    }
    return layout(page, "\n".join(parts), config, head_extra)


# Fixed pages (D17, D18, D20)


def _aviso_legal(config):
    site, owner = config["site"], config["owner"]
    return f"""<h2>Titular del sitio</h2>
<p>En cumplimiento del artículo 10 de la Ley 34/2002, de servicios de la sociedad de la información y de comercio electrónico (LSSI), se informa de los datos del titular de {e(site["name"])}:</p>
<ul>
<li>Titular: {_value(owner["name"])}</li>
<li>NIF: {_value(owner["tax_id"])}</li>
<li>Domicilio: {_value(owner["address"])}</li>
<li>Correo electrónico: {_mail(config)}</li>
<li>Sitio web: <a href="{e(absolute(config, "/"))}">{e(absolute(config, "/"))}</a></li>
</ul>
<h2>Objeto</h2>
<p>{e(site["name"])} es un periódico digital que publica artículos elaborados automáticamente, con un modelo de inteligencia artificial, a partir de documentos públicos oficiales: el Boletín Oficial del Estado, la Plataforma de Contratación del Sector Público y la Base de Datos Nacional de Subvenciones. El procedimiento se explica en la página de <a href="/metodologia/">metodología</a>.</p>
<h2>Responsabilidad sobre los contenidos</h2>
<p>Los artículos no los revisa ninguna persona antes de publicarse. Cada artículo enlaza el documento oficial del que procede, que es la única fuente con valor oficial; ante cualquier diferencia entre el artículo y el documento, prevalece el documento. Si detecta un error, puede comunicarlo en la página de <a href="/contacto/">contacto</a>.</p>
<p>El sitio contiene enlaces a sitios de terceros, sobre cuyos contenidos el titular no tiene control.</p>
<h2>Propiedad intelectual y licencia</h2>
<p>Los textos publicados en el sitio se ofrecen bajo licencia <a href="{CC_BY_URL}" rel="license">Creative Commons Atribución 4.0 Internacional (CC BY 4.0)</a>: pueden copiarse y adaptarse para cualquier fin citando a {e(site["name"])} y enlazando el artículo.</p>
<p>Los datos de origen pertenecen a sus organismos publicadores y se reutilizan con atribución. Las fotografías proceden de Wikimedia Commons y se publican con la licencia y la autoría indicadas en su pie.</p>
<h2>Publicidad</h2>
<p>El sitio muestra anuncios servidos por Google. Su tratamiento de datos y sus cookies se describen en las páginas de <a href="/privacidad/">privacidad</a> y de <a href="/cookies/">cookies</a>.</p>"""


def _privacidad(config):
    site, owner = config["site"], config["owner"]
    return f"""<h2>Responsable</h2>
<p>El responsable del tratamiento es {_value(owner["name"])}, con NIF {_value(owner["tax_id"])} y domicilio en {_value(owner["address"])}. Correo de contacto: {_mail(config)}.</p>
<h2>Qué datos trata el sitio</h2>
<p>{e(site["name"])} no tiene formularios, registro de usuarios ni comentarios, no instala cookies propias y no usa herramientas de analítica. Si escribe al correo de contacto, sus datos se usan solo para responderle y se conservan el tiempo necesario para ello.</p>
<p>El sitio se sirve desde Cloudflare Pages. Como cualquier servidor web, el proveedor de alojamiento recibe la dirección IP y los datos técnicos de cada petición para poder entregar las páginas.</p>
<h2>Publicidad de Google</h2>
<p>El sitio muestra anuncios de Google AdSense. Google, como proveedor de anuncios, y sus socios publicitarios pueden usar cookies de terceros e identificadores del dispositivo para mostrar anuncios, limitar su frecuencia, medir su rendimiento y prevenir el fraude, y, si usted lo consiente, para mostrar anuncios personalizados según sus intereses.</p>
<p>La base legal es su consentimiento, que se recoge con el mensaje de consentimiento de Google que aparece en su primera visita. Puede consultar cómo usa Google los datos de los sitios que utilizan sus servicios en <a href="https://policies.google.com/technologies/partner-sites">policies.google.com/technologies/partner-sites</a> y su política de privacidad en <a href="https://policies.google.com/privacy">policies.google.com/privacy</a>. Puede gestionar la personalización de los anuncios de Google en <a href="https://myadcenter.google.com/">My Ad Center</a>.</p>
<h2>Retirar el consentimiento</h2>
<p>Puede retirar o cambiar su consentimiento en cualquier momento desde el enlace de privacidad del mensaje de consentimiento de Google, que permanece disponible en el sitio, o borrando las cookies desde la configuración de su navegador. Retirar el consentimiento es tan sencillo como darlo y no afecta a la licitud del tratamiento anterior. Más detalles en la página de <a href="/cookies/">cookies</a>.</p>
<h2>Sus derechos</h2>
<p>Puede ejercer los derechos de acceso, rectificación, supresión, oposición, limitación y portabilidad escribiendo a {_mail(config)}. Sobre los datos que trata Google, puede ejercerlos ante Google. Si considera que sus derechos no se han atendido, puede reclamar ante la <a href="https://www.aepd.es">Agencia Española de Protección de Datos</a>.</p>"""


def _cookies(config):
    site = config["site"]
    return f"""<h2>Qué son las cookies</h2>
<p>Las cookies son pequeños archivos que un sitio web guarda en su navegador para recordar información entre visitas o para medir y personalizar contenidos.</p>
<h2>Cookies propias</h2>
<p>{e(site["name"])} no instala cookies propias ni usa analítica.</p>
<h2>Cookies de terceros: Google</h2>
<p>Los anuncios del sitio los sirve Google AdSense. Google y sus socios publicitarios pueden instalar cookies de terceros y usar identificadores similares para:</p>
<ul>
<li>mostrar anuncios y limitar cuántas veces ve el mismo anuncio;</li>
<li>medir el rendimiento de los anuncios y detectar el fraude;</li>
<li>personalizar los anuncios según sus intereses, solo si usted lo consiente.</li>
</ul>
<p>El nombre, la finalidad y la duración de cada cookie de Google están en su página <a href="https://policies.google.com/technologies/cookies">Cómo utiliza Google las cookies</a>. La lista de socios publicitarios aparece en el propio mensaje de consentimiento.</p>
<h2>Cómo gestionarlas</h2>
<p>En su primera visita, el mensaje de consentimiento de Google le permite aceptar, rechazar o elegir por finalidad y por proveedor. Puede cambiar su elección en cualquier momento desde el enlace de privacidad de ese mensaje, que permanece disponible en el sitio. Si rechaza las cookies de publicidad personalizada, puede seguir viendo anuncios no personalizados.</p>
<p>También puede bloquear o borrar las cookies desde la configuración de su navegador; consulte la ayuda de su navegador para hacerlo.</p>
<p>Más información sobre el tratamiento de datos en la página de <a href="/privacidad/">privacidad</a>.</p>"""


def _sobre_nosotros(config):
    site, owner = config["site"], config["owner"]
    repo = config["github"]["repository"].strip()
    code = (
        f'<p>El código del sistema es público en <a href="https://github.com/{e(repo)}">github.com/{e(repo)}</a>.</p>'
        if repo
        else ""
    )
    return f"""<p>{e(site["name"])} es un periódico digital que cuenta cada día qué decide y en qué gasta el sector público en España a partir de sus propios documentos oficiales: leyes y reales decretos, contratos adjudicados, subvenciones y sentencias del Tribunal Constitucional.</p>
<h2>Cómo trabajamos</h2>
<p>No hay redacción humana. Un sistema automático descarga cada día los documentos públicos del <a href="https://www.boe.es">Boletín Oficial del Estado</a>, la <a href="https://contrataciondelestado.es">Plataforma de Contratación del Sector Público</a> y la <a href="https://www.infosubvenciones.es">Base de Datos Nacional de Subvenciones</a>, elige los más relevantes por su importe o su rango, y un modelo de inteligencia artificial redacta con sus datos un artículo que se verifica de forma automática antes de publicarse. Todo el proceso está en la página de <a href="/metodologia/">metodología</a>.</p>
<h2>Principios</h2>
<ul>
<li>Solo datos de documentos oficiales: cada artículo enlaza su documento de origen e incluye una ficha con sus datos.</li>
<li>Sin opinión ni atribución de intenciones, y sin vincular organismos con partidos políticos salvo que el documento los nombre.</li>
<li>Sin datos de personas físicas beneficiarias de ayudas ni edictos de particulares: solo entidades, organismos y cargos públicos.</li>
<li>Aviso visible de que cada texto se ha elaborado automáticamente.</li>
</ul>
<h2>Quién está detrás</h2>
<p>Titular: {_value(owner["name"])}. Contacto: {_mail(config)}. Más datos en el <a href="/aviso-legal/">aviso legal</a>.</p>
<h2>Licencia</h2>
<p>Los textos se publican bajo licencia <a href="{CC_BY_URL}" rel="license">CC BY 4.0</a>.</p>
{code}"""


def _contacto(config):
    return f"""<p>Puede escribirnos a {_mail(config)}.</p>
<h2>Correcciones</h2>
<p>Si encuentra un error en un artículo, indique su dirección y el dato que considera incorrecto. Los artículos se comprueban contra el documento oficial que enlazan, y ese documento prevalece siempre.</p>
<h2>Datos personales</h2>
<p>Los datos que nos envíe se usan solo para responderle. Consulte la página de <a href="/privacidad/">privacidad</a>.</p>"""


def _metodologia(config):
    site = config["site"]
    model = config["ai"]["model"]
    limits_url = _limitations_url(config)
    limits_link = (
        f' La lista completa de límites conocidos está en <a href="{e(limits_url)}">LIMITATIONS.md</a>.'
        if limits_url
        else ""
    )
    return f"""<p>Los artículos de {e(site["name"])} los elabora un sistema automático, sin intervención humana, a partir de documentos públicos oficiales. Esta página explica cada paso y sus límites.</p>
<h2>Fuentes</h2>
<ul>
<li><a href="https://www.boe.es">Boletín Oficial del Estado</a> (Agencia Estatal Boletín Oficial del Estado): sumario diario y texto de cada disposición.</li>
<li><a href="https://contrataciondelestado.es">Plataforma de Contratación del Sector Público</a>: adjudicaciones de contratos.</li>
<li><a href="https://www.infosubvenciones.es">Base de Datos Nacional de Subvenciones</a>: convocatorias y concesiones de subvenciones.</li>
</ul>
<h2>Selección</h2>
<p>Cada día se eligen como máximo {int(config["ai"]["max_articles_per_day"])} documentos con reglas fijas:</p>
<ul>
<li>contratos adjudicados por 100.000 euros o más sin IVA;</li>
<li>sentencias del Tribunal Constitucional publicadas en el BOE;</li>
<li>leyes, reales decretos-leyes, reales decretos y órdenes;</li>
<li>créditos extraordinarios, suplementos de crédito, presupuestos y concesiones directas de subvenciones;</li>
<li>convocatorias de subvenciones con un presupuesto de 500.000 euros o más y concesiones de 100.000 euros o más a personas jurídicas.</li>
</ul>
<p>Un mismo documento nunca da lugar a dos artículos. Si una adjudicación cambia de adjudicatario o de importe, o se anula, el artículo se reescribe con la misma dirección y su fecha de actualización.</p>
<h2>Redacción automática</h2>
<p>El texto lo redacta el modelo de inteligencia artificial {e(model)}, a través del servicio Groq, solo con los datos extraídos del documento. Las instrucciones le exigen copiar los importes tal como figuran, no escribir ninguna cifra, fecha o nombre que no esté en los datos, no opinar ni atribuir intenciones y no relacionar a nadie con partidos políticos salvo que el documento los nombre.</p>
<h2>Verificación</h2>
<p>Antes de publicar, un programa comprueba que cada cifra, importe, fecha y nombre propio del texto aparece en los datos del documento. Si encuentra alguno sin respaldo, pide una segunda redacción; si vuelve a fallar, el artículo no se publica. Nunca se publica un texto de plantilla en su lugar.</p>
<p>Cada artículo incluye la ficha con los datos del documento, el enlace al documento oficial y este aviso de automatización. Las fotografías son ilustraciones del tema, no del hecho concreto, y proceden de Wikimedia Commons.</p>
<h2>Límites</h2>
<p>La verificación comprueba datos, no el sentido de las frases: un artículo puede contener un error de interpretación sin ningún dato inventado. Nadie revisa los textos antes de publicarse, y la selección depende de reglas fijas, no de un criterio editorial. Ante cualquier duda, el documento oficial enlazado prevalece.{limits_link}</p>
<p>Si encuentra un error, escríbanos desde la página de <a href="/contacto/">contacto</a>.</p>"""


FIXED_BODIES = {
    "aviso-legal": (_aviso_legal, "Datos del titular de {name}, condiciones de uso y licencia de los contenidos."),
    "privacidad": (_privacidad, "Cómo trata {name} los datos personales y cómo retirar el consentimiento para la publicidad de Google."),
    "cookies": (_cookies, "Qué cookies usan {name} y Google y cómo gestionarlas desde el mensaje de consentimiento."),
    "sobre-nosotros": (_sobre_nosotros, "Qué es {name}, cómo trabaja y quién está detrás."),
    "contacto": (_contacto, "Cómo contactar con {name} y comunicar correcciones."),
    "metodologia": (_metodologia, "Fuentes, selección, redacción automática, verificación y límites de los artículos de {name}."),
}


def fixed_page(slug, label, config, image="", head_extra=""):
    render, description = FIXED_BODIES[slug]
    name = config["site"]["name"]
    body = f'<div class="page"><h1>{e(label)}</h1>\n{render(config)}</div>'
    page = {
        "path": f"/{slug}/",
        "title": f"{label} | {name}",
        "description": description.format(name=name),
        "image": image,
    }
    return layout(page, body, config, head_extra)


def not_found_page(config, image="", head_extra=""):
    name = config["site"]["name"]
    links = "".join(
        f'<li><a href="{section_path(slug)}">{e(label)}</a></li>'
        for slug, label, _ in taxonomy.SECTIONS
    )
    body = (
        '<div class="page"><h1>Página no encontrada</h1>'
        '<p>La dirección no existe o ha cambiado. Puede volver a la <a href="/">portada</a> '
        f"o consultar una sección:</p><ul>{links}</ul></div>"
    )
    page = {
        "path": "/404.html",
        "title": f"Página no encontrada | {name}",
        "description": f"La página buscada no existe en {name}.",
        "robots": "noindex, follow",
        "image": image,
    }
    return layout(page, body, config, head_extra)


# SEO and AdSense files (§10)


def publisher_id(config):
    """The configured AdSense publisher ID, or "" if it is empty or malformed."""
    value = config["adsense"]["publisher_id"].strip()
    return value if PUBLISHER_ID.fullmatch(value) else ""


def adsense_script(pub_id):
    return (
        '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
        f'?client=ca-{e(pub_id)}" crossorigin="anonymous"></script>\n'
    )


def ads_txt(pub_id):
    return f"google.com, {pub_id}, DIRECT, {ADS_TXT_CERT}\n"


def sitemap_xml(entries, config):
    """`entries`: (path, lastmod ISO) of every indexable URL."""
    urls = "".join(
        f"<url><loc>{e(absolute(config, path))}</loc><lastmod>{e(lastmod)}</lastmod></url>\n"
        for path, lastmod in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="{SITEMAP_NS}">\n{urls}</urlset>\n'
    )


def news_sitemap_xml(articles, config):
    """`articles`: the ones published in the last 2 days, newest first (≤ 1.000)."""
    name = config["site"]["name"]
    urls = "".join(
        f"<url><loc>{e(absolute(config, article_path(a)))}</loc>"
        "<news:news><news:publication>"
        f"<news:name>{e(name)}</news:name><news:language>es</news:language>"
        "</news:publication>"
        f"<news:publication_date>{e(a['date_published'])}</news:publication_date>"
        f"<news:title>{e(a['headline'])}</news:title>"
        "</news:news></url>\n"
        for a in articles
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="{SITEMAP_NS}" xmlns:news="{NEWS_NS}">\n{urls}</urlset>\n'
    )


def robots_txt(config):
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {absolute(config, '/sitemap.xml')}\n"
        f"Sitemap: {absolute(config, '/sitemap-news.xml')}\n"
    )
