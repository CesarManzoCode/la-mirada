# Changelog

Cambios y decisiones del producto por versión.

## [Unreleased]

### Fundación

- Definido el producto: periódico estático con artículos redactados por IA solo a partir de documentos del BOE, PLACSP y BDNS, con verificación mecánica de cifras, fechas y nombres antes de publicar.
- Decidido el stack: Python 3.14 sin dependencias, sitio estático en Cloudflare Pages, flujo diario en GitHub Actions, redacción con Groq `openai/gpt-oss-120b`.
- Decidido el volumen: como máximo 12 artículos al día, seleccionados por importe o rango del documento.
- Decidido no atribuir partidos políticos sin respaldo documental y no publicar datos de personas físicas.
- Añadidos el comando de chequeo `make check` y el CI que lo ejecuta.

### K1: producto completo verificable en local

- Añadido el comando `python3 -m lamirada` con `ingest`, `write`, `build` y `verify`, y la configuración en `config/site.toml`.
- La ingesta lee el sumario del BOE, el feed de PLACSP y la API de la BDNS (o archivos guardados), y no guarda nombre ni NIF de personas físicas.
- La selección elige cada día hasta 12 documentos por importe y rango, con cuotas por fuente, y nunca crea dos artículos para el mismo documento; un contrato que cambia de adjudicatario, de importe o se anula se reescribe con la misma URL.
- La redacción usa Groq con dos intentos por artículo y tope diario de tokens; un artículo con una cifra, fecha o nombre sin respaldo en el documento queda rechazado y no se publica.
- Añadidas 17 fotos libres de Wikimedia Commons por tema, con crédito y licencia visibles; se sirven a 1280 y 960 px porque Commons ya no sirve 1200 y 800.
- El build genera el sitio estático: portada, 9 secciones paginadas, páginas de artículo con ficha del documento, fuente oficial y aviso de automatización, 6 páginas fijas y 404, sin JavaScript propio ni fuentes web.
- El build genera `sitemap.xml`, `sitemap-news.xml` (artículos de los últimos 2 días) y `robots.txt`; con un ID de editor de AdSense válido, añade el código de AdSense en el `head` de todas las páginas y `ads.txt`.
- Añadidos los comandos `verify sections`, `article`, `seo`, `sitemap`, `adsense` y `lighthouse`, que leen el sitio generado.
- Ampliado el área táctil de los enlaces del pie, del antetítulo y de «Ver todo».

### K2: operación autónoma

- Añadido el flujo diario de GitHub Actions, que cada día a las 08:23 UTC ingiere, redacta, construye, pasa la puerta, despliega en Cloudflare Pages y versiona `content/`; también se puede lanzar a mano.
- Añadido `verify schedule`, que comprueba que el flujo tiene un `cron` diario y que su última ejecución en GitHub es de las últimas 26 horas.
- Añadido `verify cost`, que lista los servicios con su plan y falla si Cloudflare tiene una suscripción de pago, si el límite de Groq no es el del plan gratuito, si el repositorio es privado o si el alojamiento no admite uso comercial.
- El README explica cómo dejar el flujo funcionando (repositorio, proyecto de Pages, token, secretos, configuración) y qué hacer si falla.
