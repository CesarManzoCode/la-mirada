# La Mirada

Periódico digital independiente sobre gasto, contratos, subvenciones y resoluciones de la administración pública española. Cada día publica, sin intervención humana, artículos redactados por una IA gratuita **solo** con datos de documentos públicos oficiales —contratos de la Plataforma de Contratación del Sector Público, sumarios del BOE y subvenciones de la BDNS— y enlaza siempre el documento original. Cada cifra, fecha y nombre del texto se comprueba mecánicamente contra el documento antes de publicar.

El sitio es estático (Cloudflare Pages), el pipeline es Python 3.14 sin dependencias y corre en un flujo diario de GitHub Actions. Todo en niveles gratuitos.

- Qué hace y decisiones de diseño: [`vault/CONTRACT.md`](vault/CONTRACT.md)
- Fuentes: [`vault/RESEARCH.md`](vault/RESEARCH.md)
- Lo que no demuestra: [`LIMITATIONS.md`](LIMITATIONS.md)

## Estado

| Fase | Contenido | Estado |
| --- | --- | --- |
| K0 | Fundación: contrato, investigación, plan | Hecha |
| K1 | Producto completo verificable en local: ingesta, selección, redacción, fidelidad, imágenes, sitio, SEO, AdSense técnico, Lighthouse | Cerrada |
| K2 | Operación autónoma: pipeline `run`, despliegue, flujo diario, comprobación de programación y coste | Pendiente |

## Resultados

Esta sección recoge los resultados medidos al cerrar cada fase.

### K1 (30 nov 2026)

- `make check`: 195 tests, todos correctos.
- Verificación del cierre: 12 de 12 criterios cumplidos (configuración, tests, ingesta, deduplicación, fidelidad, imágenes, secciones, artículo, SEO, sitemap, AdSense y Lighthouse).
- Deduplicación: la segunda ingesta de los mismos datos no crea ni cambia ningún artículo.
- Fidelidad: los 9 artículos de prueba pasan; un importe y un nombre inyectados sin respaldo se rechazan.
- Imágenes: 17 fotos libres de Wikimedia Commons (2 en Administración, 3 en cada otro tema), a 1280 y 960 px.
- Sitio de prueba: portada y 9 secciones con artículos; cada página con SEO, Open Graph y JSON-LD `NewsArticle` comprobados.

## Uso

```sh
make check                       # compila y corre los tests
python3 -m lamirada --help       # disponible desde K1
```

## Licencia

Código: MIT ([`LICENSE`](LICENSE)). Artículos publicados y contenido de `content/`: CC BY 4.0. Los datos de origen pertenecen a sus organismos y se reutilizan según sus condiciones (ver `vault/RESEARCH.md`).
