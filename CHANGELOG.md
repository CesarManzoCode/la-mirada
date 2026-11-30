# Changelog

Cambios y decisiones del producto por versión.

## [Unreleased]

### Fundación

- Definido el producto: periódico estático con artículos redactados por IA solo a partir de documentos del BOE, PLACSP y BDNS, con verificación mecánica de cifras, fechas y nombres antes de publicar.
- Decidido el stack: Python 3.14 sin dependencias, sitio estático en Cloudflare Pages, flujo diario en GitHub Actions, redacción con Groq `openai/gpt-oss-120b`.
- Decidido el volumen: como máximo 12 artículos al día, seleccionados por importe o rango del documento.
- Decidido no atribuir partidos políticos sin respaldo documental y no publicar datos de personas físicas.
- Añadidos el comando de chequeo `make check` y el CI que lo ejecuta.

### SEO, AdSense y verificación del sitio

- El build genera `sitemap.xml`, `sitemap-news.xml` (artículos de los últimos 2 días) y `robots.txt`; con un ID de editor de AdSense válido, añade el código de AdSense en el `head` de todas las páginas y `ads.txt`.
- Añadidos los comandos `verify sections`, `article`, `seo`, `sitemap`, `adsense` y `lighthouse`, que leen el sitio generado.
- Ampliado el área táctil de los enlaces del pie, del antetítulo y de «Ver todo».
