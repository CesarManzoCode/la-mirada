# Changelog

Cambios y decisiones del producto por versión.

## [Unreleased]

### Fundación

- Definido el producto: periódico estático con artículos redactados por IA solo a partir de documentos del BOE, PLACSP y BDNS, con verificación mecánica de cifras, fechas y nombres antes de publicar.
- Decidido el stack: Python 3.14 sin dependencias, sitio estático en Cloudflare Pages, flujo diario en GitHub Actions, redacción con Groq `openai/gpt-oss-120b`.
- Decidido el volumen: como máximo 12 artículos al día, seleccionados por importe o rango del documento.
- Decidido no atribuir partidos políticos sin respaldo documental y no publicar datos de personas físicas.
- Añadidos el comando de chequeo `make check` y el CI que lo ejecuta.
