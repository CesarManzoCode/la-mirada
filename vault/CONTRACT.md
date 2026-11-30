# Contrato de La Mirada

Fuente de verdad de qué hace el sistema y de las decisiones cerradas en K0 (30 nov 2026). Las fuentes de cada dato externo están en `vault/RESEARCH.md` con su identificador `[Rnn]`. Los límites del sistema solo están en `LIMITATIONS.md`.

Convención: **hecho** (observado y fuente citada), **diseño** (decidido aquí), **hipótesis** (no verificado; marcado con `H`).

## 1. Qué hace el sistema

La Mirada es un periódico digital estático. Cada día, sin intervención humana:

1. **Ingesta** descarga documentos públicos oficiales de tres fuentes: sumario del BOE y XML de cada disposición seleccionada `[R01–R03]`, feed Atom de PLACSP `[R04–R06]` y API de la BDNS `[R07–R08]`.
2. **Selección** elige, de lo ingerido, como máximo `ai.max_articles_per_day` documentos con valor informativo (reglas en §5) y crea para cada uno un artículo en estado `pending`. Un mismo documento nunca crea dos artículos (§6).
3. **Redacción** pide a la IA (Groq, `openai/gpt-oss-120b` `[R10–R13]`) un texto periodístico hecho solo con los datos extraídos del documento.
4. **Fidelidad** comprueba mecánicamente que cada cifra, importe, fecha y nombre propio del texto aparece en los datos extraídos (§7). Si no, el artículo queda `rejected` y no se publica.
5. **Construcción** genera el sitio estático completo (§8–§10) en `dist/`.
6. **Puerta** corre los comandos de verificación del producto (§12) sobre `dist/` y `content/`.
7. **Publicación** sube `dist/` a Cloudflare Pages con wrangler `[R15–R16]` y versiona `content/` con un commit en el repositorio.

Todo corre en un flujo programado diario de GitHub Actions `[R17–R19]`. Coste cero: solo niveles gratuitos (§13).

## 2. Arquitectura

- Lenguaje: Python 3.14, **solo biblioteca estándar** (urllib, xml.etree, json, html, tomllib, zoneinfo, http.server, unittest). Sin dependencias de pip.
- Paquete `lamirada/`, ejecutable como `python3 -m lamirada <comando>`. Tests con `unittest` en `tests/` (`tests/test_*.py`, fixtures en `tests/fixtures/`).
- Comando único de chequeo: `make check` (compila `lamirada/` y `tests/` con `compileall` y corre `python3 -m unittest discover -s tests`). Si aún no hay `tests/test_*.py`, solo informa y sale con 0.
- Herramientas externas que se invocan como subproceso, nunca como dependencia Python: `npx --yes wrangler@4.169.1` `[R15]` y `npx --yes lighthouse@13.6.0` con Chromium `[R20]`.
- Disposición del repositorio (producto):

```
lamirada/            paquete
  __main__.py        CLI (argparse)
  config.py          carga config/site.toml
  fmt.py             formato español de importes y fechas, hora de Europe/Madrid
  taxonomy.py        ámbitos, temas, secciones y sus slugs
  store.py           artículos en content/ (leer, escribir, slug, huella)
  sources/boe.py, sources/placsp.py, sources/bdns.py   descarga y parseo a Record
  select.py          clasificación, selección y deduplicación
  ingest.py          comando `ingest`
  writer.py          cliente Groq, prompt de redacción, presupuesto de cuota
  fidelity.py        extracción y verificación de datos del texto
  images.py          catálogo de imágenes y créditos
  site/              build.py, templates.py, static/ (CSS, logo SVG)
  verify/            un módulo por comando de verificación (§12) y common.py (lectura de páginas)
  pipeline.py        orquestación de `run`
config/site.toml     configuración (§11)
content/             artículos versionados (JSON), estado de ingesta
assets/img/          imágenes de sección + credits.json
scripts/fetch_images.py  descarga única de imágenes desde Wikimedia Commons
tests/               unittest + fixtures
.github/workflows/ci.yml     solo `make check`
.github/workflows/daily.yml  flujo programado diario (K2)
Makefile
```

## 3. Modelo de datos

### Record (salida de ingesta, en memoria)

`{"key", "source", "source_url", "source_urls", "organismo", "fecha", "ambito", "tema", "title", "facts", "text"}`

- `key`: clave de deduplicación (§6). `source`: `boe` | `placsp` | `bdns`.
- `source_url`: URL pública oficial del documento (dominio `boe.es`, `contrataciondelestado.es`, `contrataciondelsectorpublico.gob.es`, `infosubvenciones.es` o `pap.hacienda.gob.es`).
- `fecha`: fecha ISO `YYYY-MM-DD` del documento. `ambito` y `tema`: slugs de §8 o `null` si no se puede asignar (entonces no es candidato).
- `facts`: diccionario plano `clave → str | int | float` con los datos estructurados extraídos. Los importes se guardan como número y, además, como texto en formato español en una clave hermana con sufijo `_texto` (`182059.39` → `"182.059,39 euros"`).
- `text`: texto libre del documento (solo BOE: cuerpo del XML sin etiquetas, truncado a 6.000 caracteres), o `""`.

### Artículo (`content/articles/YYYY/MM/<slug>.json`)

```json
{"key": "placsp:21025325", "slug": "...", "status": "pending|published|rejected",
 "source": "placsp", "source_url": "...", "source_urls": ["..."],
 "ambito": "local", "tema": "contratos", "fecha_documento": "2026-11-18",
 "facts": {}, "text": "", "fingerprint": "sha256 de facts+text",
 "created_at": "2026-11-30T09:20:00+01:00",
 "date_published": "2026-11-30T09:31:00+01:00", "date_modified": "...",
 "headline": "", "subheadline": "", "body": ["párrafo", "..."],
 "writer": {"model": "", "prompt_version": "", "attempts": 0, "usage": {}},
 "rejection": null}
```

- La ruta del archivo usa el año y mes de `created_at`. La imagen no se guarda: `build` la elige con `images.choose(tema, key)` (D13).
- `slug`: `slugify(title)[:80]` + `-` + 6 primeros hex de `sha256(key)`. Se fija al crear el artículo y no cambia nunca.
- `date_published` se fija al pasar a `published` la primera vez; `date_modified` cambia en cada reescritura. Ambas en ISO 8601 con desfase de `Europe/Madrid`.
- `facts` y `text` son la instantánea con la que se redactó; la fidelidad se comprueba contra ellos.
- `content/state.json`: `{"placsp_last_updated": "<atom updated ISO>"}`, marca de agua de PLACSP.

## 4. Fuentes y parseo

- **BOE** (hecho `[R01–R03]`): `GET https://boe.es/datosabiertos/api/boe/sumario/AAAAMMDD` con `Accept: application/json`. Respuesta `data.sumario.diario[].seccion[].departamento[]` con `epigrafe[].item[]` o `texto.epigrafe[]` o `item` directo; **cada nivel puede ser objeto o lista** (observado 4 y 25 nov 2026). El parser recorre el árbol y recoge todo objeto con `identificador` y `titulo`, conservando código de sección (`1`, `2A`, `2B`, `3`, `4`, `5A`, `5B`, `5C`, `T`), departamento y epígrafe. Sin BOE (domingos) la API responde con `status.code` 404: no es error. Documento: `GET https://www.boe.es/diario_boe/xml.php?id=<identificador>` (XML con `metadatos` y `texto`). URL pública: `url_html` del sumario.
- **PLACSP** (hecho `[R04–R06]`): feed `https://contrataciondelestado.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom`, páginas enlazadas con `link rel="next"`. Una página pesa ~10 MB y tardó 3,5 min en bajar (30 nov 2026): timeout de 300 s por petición y como máximo `sources.placsp_max_pages` páginas por ejecución, parando al llegar a entradas con `updated` ≤ marca de agua. Espacios de nombres: Atom, `cac-place-ext`, `cbc-place-ext` (`ContractFolderStatusCode` está en `cbc-place-ext`), `cbc`, `cac`. Datos usados: `entry/id`, `entry/link@href` (URL pública), `entry/updated`, `ContractFolderID`, `ContractFolderStatusCode` (PRE, PUB, EV, ADJ, RES, ANUL), `LocatedContractingParty/ContractingPartyTypeCode`, `Party/PartyName/Name`, `Party/PartyIdentification/ID@schemeName=NIF`, `ProcurementProject/Name`, `TypeCode`, `BudgetAmount/TaxExclusiveAmount`, `RealizedLocation/CountrySubentity`, `TenderingProcess/ProcedureCode`, `TenderResult/{ResultCode, AwardDate, ReceivedTenderQuantity, WinningParty/PartyName/Name, WinningParty/PartyIdentification/ID, AwardedTenderedProject/LegalMonetaryTotal/{TaxExclusiveAmount, PayableAmount}}`.
- **BDNS** (hecho `[R07–R08]`): `GET https://www.infosubvenciones.es/bdnstrans/api/concesiones/busqueda?vpd=GE&page=N&pageSize=50&fechaDesde=DD/MM/AAAA&fechaHasta=DD/MM/AAAA` y `.../api/convocatorias/busqueda?...` (mismos parámetros); detalle `GET .../api/convocatorias?numConv=<numeroConvocatoria>&vpd=GE` (`presupuestoTotal`, `organo.nivel1..3`, `tipoConvocatoria`, `descripcionFinalidad`, `fechaFinSolicitud`...). Paginación con `last`/`totalPages`. URL pública: `https://www.infosubvenciones.es/bdnstrans/GE/es/convocatorias/<numeroConvocatoria>`. Como máximo `sources.bdns_max_pages` páginas por consulta y `sources.bdns_max_detail` detalles por ejecución.
- Todas las peticiones llevan `User-Agent: la-mirada/<versión> (+<base_url>/contacto/)` y se hacen en serie.
- `ingest --from-files DIR` lee los mismos formatos de disco: `DIR/boe/sumario-AAAAMMDD.json`, `DIR/boe/docs/<identificador>.xml`, `DIR/placsp/*.atom`, `DIR/bdns/concesiones-*.json`, `DIR/bdns/convocatorias-*.json`, `DIR/bdns/convocatoria-<num>.json`. Los tests y el checker usan `tests/fixtures/raw/` con esa forma, recortado de respuestas reales.

## 5. Selección

Candidatos (diseño):

| Fuente | Regla | Tema | Ámbito |
| --- | --- | --- | --- |
| PLACSP | Estado ADJ o RES con `WinningParty`, `TaxExclusiveAmount` adjudicado ≥ 100.000 € | `contratos` | `ContractingPartyTypeCode` 1, 6, 9 → nacional; 2, 7, 10 → autonómico; 3, 8, 11 → local; 4, 5, 12 → sin ámbito, no candidato |
| BOE | Sección `T` con «Sentencia» en el título | `tribunales` | nacional |
| BOE | Secciones `1` o `3` con título que contiene «crédito extraordinario», «suplemento de crédito», «Presupuestos» o «concesión directa de» (+ «subvenci») | `gasto-publico` | §5.1 |
| BOE | Sección `1` con título que empieza por «Ley», «Ley Orgánica» o «Real Decreto-ley»; sección `2A` con título que empieza por «Real Decreto» | `politica` | §5.1 |
| BOE | Sección `1` con título que empieza por «Real Decreto» u «Orden» (no captado arriba) | `administracion` | §5.1 |
| BDNS | Convocatoria con `presupuestoTotal` ≥ 500.000 € y `nivel1` en ESTADO, AUTONOMICA o LOCAL | `subvenciones` | ESTADO → nacional, AUTONOMICA → autonómico, LOCAL → local |
| BDNS | Concesión con `importe` ≥ 100.000 € a persona jurídica (NIF que empieza por A, B, C, D, E, F, G, H, J, N, P, Q, R, S, U, V o W) | `subvenciones` | igual que arriba |

§5.1 Ámbito BOE, por el nombre del departamento en el sumario: contiene «COMUNIDAD AUTÓNOMA» → autonómico; contiene «ADMINISTRACIÓN LOCAL» → local; resto → nacional.

Las fuentes producen Records con `ambito` y `tema = null`; `select.classify` asigna el tema con esta tabla. El XML de una disposición del BOE solo se descarga para los candidatos elegidos (`text` y metadatos extra). En `--from-files` se ingieren todos los archivos sin filtrar por fecha.

Orden de elección cada día (diseño):
1. Excluir candidatos cuya `key` ya tiene artículo (salvo actualización, §6).
2. Primero, un candidato por cada sección (§8) que aún no tiene ningún artículo publicado, si existe.
3. Después, por cuotas: PLACSP 5, BOE 4, BDNS 3; dentro de cada fuente, por importe descendente (BOE: por orden del sumario), alternando ámbitos. La cuota que no se usa pasa a las otras fuentes.
4. Tope total: `ai.max_articles_per_day` (12) artículos nuevos por día, contando los ya creados ese día (`created_at`).

Arranque: si `content/articles/` no tiene artículos publicados, la ingesta mira BOE y BDNS de los últimos 7 días.

## 6. Deduplicación

- Claves: `boe:<identificador>` (p. ej. `boe:BOE-A-2026-24791`), `placsp:<número final de entry/id>` (p. ej. `placsp:21025325`), `bdns:conv:<numeroConvocatoria>`, `bdns:conc:<codConcesion>`.
- Una clave tiene como máximo un archivo de artículo. Repetir la ingesta sobre los mismos datos no crea archivos ni cambia los existentes.
- PLACSP repite una licitación en cada cambio de estado. Solo se crea artículo la primera vez que la licitación aparece en ADJ o RES con adjudicatario. Después, si cambian `WinningParty`, el importe adjudicado o el estado pasa a ANUL, el artículo publicado vuelve a `pending` con los hechos nuevos y se reescribe con la misma URL (nuevo `date_modified`). Cualquier otro cambio no genera nada.
- BOE y BDNS no tienen actualizaciones: una clave, un artículo.

## 7. Redacción y fidelidad

### Redacción (Groq)

- Endpoint `POST https://api.groq.com/openai/v1/chat/completions`, cabecera `Authorization: Bearer $GROQ_API_KEY` `[R11]`. Modelo `openai/gpt-oss-120b` (producción, contexto 131.072 `[R12]`). `response_format` tipo `json_schema` con `strict: true` `[R13]` y el esquema `{"headline": str, "subheadline": str, "body": [str]}` (todas requeridas, `additionalProperties: false`). `temperature` 0.2; `max_completion_tokens` 2.000; `reasoning_effort` `"low"`; `include_reasoning` `false` `[R14]`. Tokens leídos de `usage.total_tokens`.
- Prompt de sistema (versión `w1`, constante `PROMPT_VERSION` en `writer.py`), en español, con estas reglas: usar solo los datos de `facts` y `text`; copiar importes exactamente como en las claves `_texto`; fechas como «27 de noviembre de 2026»; no escribir ninguna cifra, fecha, nombre de persona, partido, empresa u organismo que no esté en los datos; no opinar ni atribuir intenciones; no relacionar con partidos políticos salvo que el nombre del partido esté en los datos; titular ≤ 110 caracteres, sin clickbait; entre 150 y 450 palabras en 3 a 6 párrafos; tono de diario de referencia, en tercera persona.
- Mensaje de usuario: JSON con `facts`, `text`, `tema`, `ambito` y `source_url`.
- Cuota: tope de `ai.max_tokens_per_day` (150.000) tokens sumando `usage.total_tokens`, mínimo `ai.min_seconds_between_calls` (20) entre llamadas, y en 429 espera `retry-after` una vez; si vuelve a fallar, para la redacción del día. Se guardan en el log las cabeceras `x-ratelimit-limit-requests` (RPD) y `x-ratelimit-limit-tokens` (TPM) `[R10]`.
- Intentos: si la fidelidad falla, un segundo intento con la lista de datos sin respaldo en el mensaje. Si vuelve a fallar → `rejected` con la lista en `rejection`.

### Verificador de fidelidad (`fidelity.py`)

Corpus de origen = todos los valores de `facts` (y sus claves `_texto`) más `text`, más `source_url`. Del texto publicado (`headline`, `subheadline`, `body`) se extraen:
1. **Números**: toda secuencia de dígitos con separadores (`1.234.567,89`, `2026`, `68/2026`). Se normalizan a `Decimal` (formato español: `.` miles, `,` decimal) y se buscan en el conjunto de números del corpus, que se obtiene leyendo en ambos formatos (español y con punto decimal) cada número del corpus. Las cifras escritas con «millones» o «mil» cuentan como su número entero y deben estar en el corpus.
2. **Fechas**: «D de <mes> de AAAA» y `DD/MM/AAAA` se normalizan a ISO y se buscan en el conjunto de fechas del corpus (ISO, `AAAAMMDD`, `DD/MM/AAAA` y fechas escritas en español dentro de `text` y títulos).
3. **Nombres propios**: secuencias de palabras con mayúscula inicial o en mayúsculas, unidas por «de», «del», «la», «las», «los», «el», «y», «e». Se ignora una sola palabra con mayúscula al inicio de frase, los meses, los días de la semana y una lista fija pequeña (`La Mirada`, nombres de las tres fuentes, `España`, `Estado`). Cada nombre se busca, normalizado (minúsculas, sin tildes, espacios y puntuación colapsados), como subcadena del corpus normalizado.

Todo dato no encontrado es un fallo. El verificador devuelve la lista `[(tipo, valor, campo)]`.

## 8. Secciones y URLs

- Ámbitos: `nacional` (Nacional), `autonomico` (Autonómico), `local` (Local).
- Temas: `administracion` (Administración), `politica` (Política), `gasto-publico` (Gasto público), `contratos` (Contratos), `subvenciones` (Subvenciones), `tribunales` (Tribunales).
- Cada artículo tiene exactamente un ámbito y un tema y aparece en las dos secciones.
- URLs (con barra final, sin parámetros, nunca cambian):
  - Portada `/`; sección `/<slug-sección>/`, paginación `/<slug-sección>/pagina/<n>/` (30 artículos por página, desde la 2).
  - Artículo `/<AAAA>/<MM>/<DD>/<slug>/` con la fecha de `date_published`.
  - Páginas fijas: `/aviso-legal/`, `/privacidad/`, `/cookies/`, `/sobre-nosotros/`, `/contacto/`, `/metodologia/`.
  - `/sitemap.xml`, `/sitemap-news.xml`, `/robots.txt`, `/ads.txt`, `/404.html`, `/assets/...`.
- Cada URL es un `index.html` dentro de su carpeta.

## 9. Páginas

- **Cabecera común**: logotipo SVG en línea «La Mirada», fecha del día, menú con las 9 secciones; pie con enlaces a las 6 páginas fijas.
- **Portada**: noticia principal (la más reciente con imagen grande), bloque de últimas noticias, un bloque por cada sección con sus 4 últimos artículos (titular, subtítulo, imagen pequeña, sección y hora).
- **Sección**: título, lista paginada (titular, subtítulo, imagen, fecha).
- **Artículo**: antetítulo (tema · ámbito), un único `h1` con el titular, subtítulo, firma «Redacción automatizada de La Mirada» con enlace a `/metodologia/`, `<time datetime="ISO 8601">` de publicación y, si difiere, de actualización; `figure` con `img` (con `alt`, `width`, `height`, `srcset` 800/1200) y `figcaption` con el crédito; cuerpo; bloque «Ficha del documento» con los datos de `facts` en tabla; bloque «Fuente» con enlace al documento oficial (`source_url` y `source_urls`); aviso «Artículo elaborado automáticamente a partir de documentos públicos oficiales» con enlace a `/metodologia/`; hasta 4 relacionados de la misma sección; dos huecos de anuncio.
- **Rendimiento**: sin JavaScript propio, sin fuentes web, CSS único en línea en el `head` (≤ 14 KB), imagen principal con `fetchpriority="high"` y el resto con `loading="lazy"`.
- **Atribución de fuentes**: los artículos del BOE muestran «Basado en datos de la Agencia Estatal Boletín Oficial del Estado» con enlace a `https://www.boe.es`, y todos los artículos indican que el texto es una elaboración propia a partir del documento `[R02]`; los de PLACSP y BDNS citan la plataforma de origen con enlace.
- **Accesibilidad**: `lang="es"`, contraste AA, enlace «Saltar al contenido», jerarquía de encabezados sin saltos.

## 10. SEO y AdSense

- Cada página: `<title>` propio, `meta description`, `link rel="canonical"` absoluto con `site.base_url`, `meta viewport`, `meta robots` `index, follow, max-image-preview:large` `[R24]`, Open Graph (`og:title`, `og:description`, `og:url`, `og:image`, `og:type`, `og:site_name`, `og:locale` = `es_ES`) y `twitter:card` = `summary_large_image`.
- Cada artículo: JSON-LD `NewsArticle` con `headline` (≤ 110 caracteres `[R23]`), `image` (lista con la URL absoluta de 1200 px), `datePublished`, `dateModified`, `author` (`Organization`, nombre «Redacción automatizada de La Mirada», `url` de `/metodologia/`), `publisher` (`Organization`, `name`, `url`), `mainEntityOfPage` `[R22]`.
- `sitemap.xml`: `urlset` con portada, secciones, páginas fijas y todos los artículos publicados, con `lastmod`. `sitemap-news.xml`: artículos de los últimos 2 días, máximo 1.000, con `news:publication` (`name` = `site.name`, `language` = `es`), `news:publication_date`, `news:title` `[R23]`. `robots.txt` enlaza ambos.
- AdSense `[R25–R27]`: si `adsense.publisher_id` (`pub-` + 16 dígitos) está configurado, cada página lleva en el `head` `<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-<publisher_id>" crossorigin="anonymous"></script>` y `/ads.txt` contiene `google.com, <publisher_id>, DIRECT, f08c47fec0942fa0`. Sin ID, no hay script y `ads.txt` no se genera. Los huecos de anuncio son `div.ad-slot` con altura reservada (sin desplazamiento de contenido); los rellena Auto ads.
- Consentimiento: el del CMP certificado de Google (mensaje «Normativas europeas» de Privacidad y mensajes en AdSense), que César activa en su cuenta. El sitio no pone cookies propias ni analítica.

## 11. Configuración (`config/site.toml`)

```toml
[site]
name = "La Mirada"
base_url = "https://la-mirada.pages.dev"
language = "es"
timezone = "Europe/Madrid"
contact_email = ""            # obligatorio, lo da César

[owner]                       # identificación del titular (LSSI art. 10), lo da César
name = ""
tax_id = ""
address = ""

[adsense]
publisher_id = ""             # pub-XXXXXXXXXXXXXXXX, lo da César

[ai]
provider = "groq"
model = "openai/gpt-oss-120b"
max_articles_per_day = 12
max_tokens_per_day = 150000
min_seconds_between_calls = 20

[sources]
placsp_max_pages = 3
bdns_max_pages = 20
bdns_max_detail = 60
timeout_seconds = 300

[deploy]
provider = "cloudflare-pages"
project_name = "la-mirada"
production_branch = "main"

[github]
repository = ""               # owner/nombre, lo da César
workflow = "daily.yml"
```

- Secretos solo por entorno, nunca en el repositorio: `GROQ_API_KEY`, `CLOUDFLARE_API_TOKEN` (permisos *Account · Cloudflare Pages · Edit* y *Billing · Read* `[R15–R16]`), `CLOUDFLARE_ACCOUNT_ID`; `GITHUB_TOKEN` opcional para `verify schedule`/`verify cost`.
- Todas las claves anteriores deben existir aunque estén vacías; `config.py` falla con un mensaje claro si falta una.

## 12. Comandos (CLI) y códigos de salida

`python3 -m lamirada <comando>`; opciones comunes `--config FILE` (por defecto `config/site.toml`), `--content DIR` (por defecto `content`), `--out DIR` (por defecto `dist`).

| Comando | Qué hace |
| --- | --- |
| `ingest [--date AAAA-MM-DD] [--from-files DIR]` | Ingesta + selección + creación de artículos `pending` (§4–§6) |
| `write [--limit N]` | Redacta y verifica los `pending` (§7) |
| `build [--base-url URL]` | Genera `dist/` con los artículos `published` |
| `run [--commit] [--deploy-branch NAME]` | Flujo completo: ingest → write → build → puerta → deploy → commit |
| `verify <nombre>` | Verificaciones de la tabla siguiente |

Códigos: `0` correcto (imprime `OK`), `1` fallo (imprime la lista de fallos, uno por línea), `2` uso incorrecto, `77` no se puede comprobar (imprime el motivo).

| `verify` | Criterio de la idea | 77 solo si |
| --- | --- | --- |
| `sections [--site DIR]` | Portada y una página por sección, cada una con ≥ 1 enlace a artículo | — |
| `article [--site DIR]` | Cada artículo: un `h1`, `time[datetime]` ISO 8601, imagen con `alt` y crédito, enlace a dominio oficial | — |
| `seo [--site DIR]` | `title`, `meta description`, canonical absoluto, Open Graph; JSON-LD `NewsArticle` con los 6 campos | — |
| `sitemap [--site DIR]` | `sitemap.xml` válido, contiene todas las URLs de artículo, ninguna con `?` | — |
| `lighthouse [--report-dir DIR]` | Construye a un directorio temporal con `base_url` = servidor local, sirve con `http.server`, corre Lighthouse móvil sobre `/` y el artículo más reciente; umbrales: rendimiento ≥ 0,90, accesibilidad ≥ 0,95, SEO ≥ 0,95 | no hay Chromium (`CHROME_PATH`, `chromium`, `google-chrome`) o `npx` |
| `adsense [--site DIR]` | `/ads.txt` con la línea de §10, script en el `head` de todas las páginas y las 5 páginas legales y de contacto; con ID configurado, falla si `site.contact_email` u `[owner]` están vacíos | `adsense.publisher_id` vacío |
| `ingest` | BOE del 27 nov 2026, primera página del feed PLACSP y BDNS (concesiones del 27/11/2026): cada uno da registros con identificador, organismo y fecha | no hay red (error de DNS o conexión, no un HTTP de error) |
| `dedup` | Copia `content/` a un temporal, ingiere dos veces `tests/fixtures/raw/` y compara el número de artículos | — |
| `fidelity` | Corre el verificador de §7 sobre todos los `published` | — |
| `schedule` | `daily.yml` declara un `cron` diario y la última ejecución del flujo en GitHub (`GET /repos/{repo}/actions/workflows/{workflow}/runs?per_page=1`, `created_at`) es de las últimas 26 h | `github.repository` vacío o la API no responde o da 404 |
| `cost` | Lista los servicios configurados y comprueba plan gratuito (§13) y que el alojamiento admite uso comercial | falta alguna credencial |

Lighthouse se invoca como `npx --yes lighthouse@13.6.0 <url> --output=json --output-path=<archivo> --only-categories=performance,accessibility,seo --form-factor=mobile --quiet --chrome-flags="--headless=new --no-sandbox" --blocked-url-patterns=*googlesyndication.com* --blocked-url-patterns=*doubleclick.net*` con `CHROME_PATH` apuntando al binario `[R20]`. Las puntuaciones se leen de `categories.<id>.score` del JSON.

`run` sale con 77 si falta `GROQ_API_KEY`, `CLOUDFLARE_API_TOKEN` o `CLOUDFLARE_ACCOUNT_ID`, o no hay `npx`. Sale con 1 si no publica al menos un artículo nuevo o si falla la puerta. La puerta es: `sections`, `article`, `seo`, `sitemap`, `fidelity` (deben dar 0), `adsense` y `lighthouse` (0 o 77). Despliegue: `npx --yes wrangler@4.169.1 pages deploy <out> --project-name=<deploy.project_name> --branch=<deploy-branch> --commit-dirty=true` `[R15–R16]`. Con `--commit`, hace `git add content` + commit `content: AAAA-MM-DD` + `git push` después del despliegue; el contenido se versiona aunque la puerta falle, para no perder cuota de IA.

## 13. Coste cero

| Servicio | Plan | Cómo lo comprueba `verify cost` |
| --- | --- | --- |
| Cloudflare Pages | Free (20.000 archivos, 25 MiB por archivo, 500 builds/mes `[R15]`); el contrato self-serve no prohíbe uso comercial ni anuncios `[R16]` | `GET https://api.cloudflare.com/client/v4/accounts/{id}/subscriptions`: ninguna suscripción con `price` > 0 `[R16]`; alojamiento en lista de alojamientos con uso comercial permitido (`cloudflare-pages`; `vercel-hobby` está prohibido `[R30]`) |
| Groq | Free, sin tarjeta | Una llamada mínima; registra `x-ratelimit-limit-requests` y `x-ratelimit-limit-tokens`; plan gratuito si TPM ≤ 8.000 (H1) |
| GitHub Actions | Repositorio público: minutos de runners estándar gratis `[R17]` | `GET /repos/{repo}` → `private` es `false` |
| Google AdSense | Gratuito | Sin consulta |

`dist/` nunca debe superar 19.000 archivos: `build` falla si los supera (margen bajo el límite de 20.000).

## 14. Decisiones cerradas

### Delegadas por la idea

**D01. Framework, lenguaje y arquitectura.**
Decisión: generador estático propio en Python 3.14 solo con la biblioteca estándar, pipeline en el mismo paquete, sitio estático en Cloudflare Pages y contenido JSON versionado en el repositorio (§2).
Razón: en esta máquina no hay pip ni Jinja2 y no se instalan paquetes; un solo lenguaje sin dependencias corre igual en local y en GitHub Actions y es lo mínimo que cumple el alcance.

**D02. Orden de fases.**
Decisión: K1 construye y verifica en local todo el producto con datos y textos de fixtures (ingesta, selección, redacción, fidelidad, imágenes, sitio, SEO, AdSense técnico, Lighthouse); K2 lo hace autónomo (pipeline `run`, despliegue, flujo diario, `schedule`, `cost`).
Razón: todo lo de K1 se puede comprobar sin credenciales de César; K2 concentra lo que depende de servicios externos.

**D03. Modelo de IA y reparto entre modelos.**
Decisión: un solo modelo, Groq `openai/gpt-oss-120b`, para la redacción; la extracción la hace el parser (XML/JSON estructurado) y la verificación es mecánica, sin IA. Sin Gemini y sin repartir pasos entre modelos.
Razón: gpt-oss-120b está en producción con salidas estructuradas estrictas `[R12–R13]`; el acuerdo de Groq restringe el uso «intended to avoid incurring Fees» `[R11]`, que repartir cuota entre modelos podría rozar; y Gemini solo permite servicios de pago al poner clientes a disposición de usuarios del EEE y usa los datos gratuitos para entrenar `[R31]`.

**D04. Prompts del pipeline.**
Decisión: un único prompt de redacción (§7, versión `w1`) con salida JSON estricta; extracción por parser y verificación mecánica, sin prompts.
Razón: los campos de PLACSP, BOE y BDNS ya vienen estructurados; pedir a la IA que extraiga o verifique añadiría tokens y otro punto de invención.

**D05. Umbrales numéricos.**
Decisión: 12 artículos/día como máximo; presupuesto de 150.000 tokens/día y `max_completion_tokens` 2.000 por llamada; 150–450 palabras por artículo; Lighthouse móvil: rendimiento ≥ 0,90, accesibilidad ≥ 0,95, SEO ≥ 0,95.
Razón: 12 artículos con 2 intentos y ~5.000 tokens por llamada caben en 200.000 TPD con margen `[R10]`; un volumen bajo y seleccionado reduce el riesgo de abuso de contenido a escala `[R28]`; un sitio estático sin JS propio puede cumplir esos umbrales.

**D06. Límites reales de Groq y Gemini.**
Decisión: se diseña con los límites del modelo en la página oficial (30 RPM, 1.000 RPD, 8.000 TPM, 200.000 TPD para gpt-oss-120b `[R10]`); 14.400 RPD es un valor ilustrativo de cabecera, no un límite `[R10]`. El pipeline registra las cabeceras `x-ratelimit-*` en cada ejecución; César confirma en su cuenta los límites del plan Free (H1). Gemini queda fuera (D03), así que su límite no se usa.
Razón: la página oficial no separa con claridad los límites Free de los Developer; solo la cuenta lo dice y las cabeceras lo registran sin estimar.

**D07. Uso comercial de Groq y Gemini.**
Decisión: Groq sí: su Services Agreement permite integrar los servicios en una aplicación propia y ofrecerla a usuarios finales, no excluye el uso comercial del nivel gratuito y no entrena con entradas ni salidas `[R11]`. Gemini no (D03).
Razón: es lo que dicen los textos leídos; no hay cláusula explícita sobre uso comercial del plan Free de Groq, y eso queda en `LIMITATIONS.md`.

**D08. Límites de GitHub Actions.**
Decisión: repositorio público; un flujo diario con `cron` fijo a las 08:23 UTC y `workflow_dispatch`; `timeout-minutes: 60`.
Razón: en repositorios públicos los runners estándar son gratis; `schedule` corre solo en la rama por defecto, en UTC, puede retrasarse y se desactiva tras 60 días sin actividad (el commit diario de contenido la mantiene); un job puede durar hasta 6 h `[R17–R19]`.

**D09. Límite de 20.000 archivos de Cloudflare Pages.**
Decisión: un `index.html` por URL e imágenes compartidas por sección (no por artículo); `build` falla por encima de 19.000 archivos. Cuando el sitio pase de 15.000 archivos se migrará a Workers con assets estáticos y R2 para el archivo histórico manteniendo las mismas URLs; no se construye ahora.
Razón: el Free sigue en 20.000 archivos tras el cambio de enero de 2026 `[R15]`; con 12 artículos/día y la paginación son ~5.000 archivos al año, así que el límite llega tras unos tres años y no hace falta pagarlo hoy.

**D10. Clave de deduplicación de PLACSP y estados.**
Decisión: clave `placsp:<número final del entry/id>`; artículo nuevo solo al primer ADJ/RES con adjudicatario; reescritura con la misma URL si cambia adjudicatario, importe adjudicado o pasa a ANUL (§6).
Razón: el `entry/id` es estable por licitación y el feed repite la licitación en cada cambio `[R04–R05]`; solo esos cambios alteran la noticia.

**D11. Verificación automática de fidelidad.**
Decisión: verificador mecánico de números, fechas y nombres propios contra el corpus de origen (§7), que bloquea la publicación; sin IA verificadora.
Razón: es determinista, se puede probar con tests y no gasta cuota; un verificador por IA podría equivocarse igual que el redactor.

**D12. Partidos políticos.**
Decisión: no se atribuyen partidos. Un partido solo aparece si su nombre está literalmente en el documento de origen (p. ej. «Grupo Parlamentario ...» en una sentencia del TC), y el verificador lo impone.
Razón: no hay fuente verificada que vincule órganos con partidos `[R32]`; inventarlo sería dato sin respaldo.

**D13. Imágenes.**
Decisión: 2–3 fotos por tema de Wikimedia Commons, solo con licencia CC0, dominio público, CC BY o CC BY-SA, descargadas una vez por `scripts/fetch_images.py` con la API `imageinfo`/`extmetadata` a 800 y 1200 px y guardadas en `assets/img/` con `credits.json`, una lista de objetos con `id`, `tema`, `file` (1200 px, ruta relativa a la raíz del repositorio), `file_small` (800 px), `width`, `height` (del archivo de 1200 px), `alt`, `author` (texto plano), `license`, `license_url` y `source_url` (página del archivo en Commons). Crédito visible: «Foto: <autor> / Wikimedia Commons, <licencia>» con enlaces a la página del archivo y a la licencia. Cada artículo usa una imagen de su tema elegida por `sha256(key)`.
Razón: la API devuelve licencia, autor y miniaturas `[R29]`; imágenes compartidas no consumen el límite de archivos y servirlas desde el propio dominio evita depender de terceros.

**D14. Cobertura judicial sin CENDOJ.**
Decisión: solo sentencias de la sección `T` (Tribunal Constitucional) del BOE, enlazadas a su página del BOE. No se usa la sección IV (edictos de juzgados) ni el CENDOJ.
Razón: el CGPJ prohíbe la descarga masiva y el uso comercial de su base `[R09]`; los edictos de la sección IV nombran a particulares.

**D15. Boletines autonómicos y portales de transparencia.**
Decisión: fuera del alcance. La cobertura autonómica y local sale de PLACSP, BDNS y de las disposiciones autonómicas que publica el BOE.
Razón: cada boletín tiene su formato y no se verificó ninguno; PLACSP y BDNS ya incluyen administraciones autonómicas y locales `[R04][R07]`.

**D16. Estructura de portada y artículo.**
Decisión: la de §9 (cabecera con secciones, noticia principal, bloques por sección; artículo con antetítulo, titular, subtítulo, firma, fecha, imagen con crédito, cuerpo, ficha, fuente, aviso y relacionados).
Razón: no se auditaron por dentro El País, El Mundo, elDiario.es ni El Confidencial (H2); §9 recoge la estructura común de un diario y los campos que piden Google News y Search `[R22–R24]`. La comparación con esos diarios queda como criterio no mecánico de revisión humana.

**D17. Google News, Discover, consentimiento y páginas legales.**
Decisión: fechas visibles e ISO con zona horaria, firma y página de metodología, contacto y titular visibles, `sitemap-news.xml`, imágenes de 1200 px y `max-image-preview:large` (§10). Consentimiento con el CMP certificado de Google de la propia cuenta AdSense. Páginas legales: aviso legal con los datos LSSI del titular (`[owner]`), privacidad con los proveedores de anuncios de Google y la retirada del consentimiento, cookies con las de Google y su gestión desde el mensaje del CMP. Sin asesoría jurídica.
Razón: Google exige un CMP certificado con TCF para anuncios personalizados en el EEE desde el 16 ene 2024 y el suyo está certificado `[R26]`; Google News pide fechas, firmas, información del editor y contacto `[R23]`; Discover pide imágenes de ≥ 1200 px y `max-image-preview:large` `[R24]`.

**D18. Diferenciación frente al abuso de contenido a escala.**
Decisión: volumen bajo (≤ 12/día) y seleccionado por importe o rango; cada artículo añade la ficha estructurada del documento, el enlace a la fuente y un aviso visible de automatización con página de metodología; nunca se publica un texto de plantilla si la IA falla.
Razón: Google considera spam generar muchas páginas sin valor para el usuario, con IA o sin ella, y recomienda explicar cómo se creó el contenido automático `[R28]`.

### Abiertas por el diseño

**D19. Visibilidad y licencia del repositorio.**
Decisión: repositorio público en GitHub; código con licencia MIT (`LICENSE`); los artículos de `content/` y del sitio, CC BY 4.0, indicado en el README y en el pie del sitio.
Razón: los minutos de Actions solo son gratis sin tope en repositorios públicos `[R17]`; los datos de origen son públicos y CC BY exige atribución.

**D20. Personas físicas.**
Decisión: no se publican datos de personas físicas beneficiarias (BDNS) ni edictos de particulares; solo personas jurídicas, organismos y cargos públicos que aparecen en el BOE.
Razón: reduce el riesgo legal de publicar nombres de particulares sin revisión humana; el valor periodístico está en el gasto a entidades.

**D21. Código de salida 77 en los checkers de K.**
Decisión: un checker solo acepta 77 de un comando del producto si comprueba por su cuenta la causa (sin red: no conecta a `boe.es:443`; sin clave: la variable no está en el entorno; sin servicio: la API no responde o da 404). Si la causa no se da, 77 es FAIL.
Razón: la idea define 77 como resultado válido sin red o credenciales; comprobar la causa evita que un 77 tape un fallo.

**D22. Puerta de publicación y Lighthouse.**
Decisión: Lighthouse se mide bloqueando las URLs de anuncios de Google; en la puerta diaria, 77 (sin navegador) no bloquea.
Razón: el código de AdSense es de terceros y su peso no lo controla el sitio; sin bloquearlo, un cambio de Google podría impedir publicar.

**D23. Fechas y zona horaria.**
Decisión: todas las fechas visibles y de metadatos en `Europe/Madrid` con desfase ISO 8601; el `cron` en UTC.
Razón: Google pide fechas con la zona correcta `[R23]` y GitHub programa en UTC `[R18]`.

**D24. Gemini como respaldo.**
Decisión: no hay modelo de respaldo; si Groq no responde o se agota la cuota, ese día se publican menos artículos.
Razón: D03; publicar de menos es mejor que publicar un texto sin verificar o de plantilla.

## 15. Contradicciones resueltas

- La idea menciona «qwen» como modelo posible; en Groq qwen está en *preview* y «should not be used in production environments» `[R12]`: no se usa.
- La investigación da Gemini como respaldo; sus términos lo descartan para usuarios del EEE (D03, D24).
- La idea pide «un comando» por criterio; se implementan como subcomandos `verify` de un solo CLI (§12), que son también la puerta del pipeline.

## 16. Hipótesis abiertas

- **H1**: los límites Free de Groq para gpt-oss-120b son los de la tabla oficial (TPM ≤ 8.000). Lo confirma César en `https://console.groq.com/settings/limits` y lo registran las cabeceras.
- **H2**: la estructura de §9 es comparable a la de los principales diarios españoles (no se auditaron).
- **H3**: el runner `ubuntu-latest` trae Node/`npx` y un Chrome para Lighthouse; si no, `run` sale con 77 (deploy) o la puerta registra 77 (Lighthouse).
- **H4**: el mensaje del CMP de Google se sirve con el mismo código de AdSense del `head` y no tiene coste.
- **H5**: `permissions: contents: write` basta para que `GITHUB_TOKEN` haga push del commit de contenido (la documentación leída solo dice que permite crear releases `[R19]`).
- **H6**: las condiciones de reutilización de la BDNS (su aviso legal es una aplicación JavaScript que no se pudo leer) permiten este uso con atribución; la propia API advierte de restricciones y de medidas ante abuso `[R07]`.
- **H7**: los datos de sindicación de PLACSP se reutilizan con atribución (la página de condiciones de Hacienda rechazó la conexión el 30 nov 2026).
