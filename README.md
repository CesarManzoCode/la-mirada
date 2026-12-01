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

## Operación

`python3 -m lamirada run` ejecuta el flujo diario completo: ingesta → redacción → build → puerta → despliegue en Cloudflare Pages → commit del contenido. No guarda estado propio: todo lo que persiste está en `content/`.

Necesita estas variables de entorno (sus valores nunca se guardan en el repositorio) y `npx` (Node.js) en el `PATH`:

| Variable | Para qué |
| --- | --- |
| `GROQ_API_KEY` | Redacción con la IA (Groq) |
| `CLOUDFLARE_API_TOKEN` | Despliegue con wrangler en Cloudflare Pages |
| `CLOUDFLARE_ACCOUNT_ID` | Cuenta de Cloudflare del proyecto |

Lanzamiento en local:

```sh
export GROQ_API_KEY=...
export CLOUDFLARE_API_TOKEN=...
export CLOUDFLARE_ACCOUNT_ID=...
python3 -m lamirada run --deploy-branch prueba   # despliegue de vista previa, sin commit
python3 -m lamirada run --commit                 # producción y commit + push de content/
```

Sin `--deploy-branch` se usa `deploy.production_branch` de `config/site.toml`. Si falta alguna variable o `npx`, sale con 77 sin tocar nada; con la puerta fallida no despliega. Con `--commit` versiona `content/` aunque la puerta falle, para no perder artículos ya redactados. Al final imprime una línea JSON con el resumen (`published_before`, `published_after`, `new`, `gate`, `deployed`, `committed`) y sale con 0 solo si la puerta pasó, el despliegue salió bien y hay al menos un artículo nuevo publicado.

### Puesta en marcha del flujo diario

El flujo `.github/workflows/daily.yml` corre `python3 -m lamirada run --commit` todos los días a las 08:23 UTC (09:23 en Madrid en invierno, 10:23 en verano) y se puede lanzar a mano desde la pestaña *Actions* (*Run workflow*). Para dejarlo funcionando:

1. **Repositorio público.** Cree el repositorio en GitHub como público (los minutos de Actions solo son gratuitos así) y suba la rama `k2`. GitHub solo ejecuta `schedule` en la rama por defecto: haga de `k2` la rama por defecto (*Settings → General → Default branch*) o fusiónela en `main` y deje `main` como rama por defecto. En *Settings → Actions → General → Workflow permissions*, deje permitido que `GITHUB_TOKEN` escriba, porque el flujo hace push del commit diario de `content/`.
2. **Proyecto de Cloudflare Pages.** Con Node.js instalado y la sesión iniciada en Cloudflare:

   ```sh
   npx --yes wrangler@4.169.1 pages project create la-mirada --production-branch main
   ```

   El nombre debe coincidir con `deploy.project_name` y la rama con `deploy.production_branch` de `config/site.toml`.
3. **Token de Cloudflare.** En *My Profile → API Tokens → Create Token → Custom token*, con alcance a su cuenta, dé estos permisos: *Account · Cloudflare Pages · Edit* (despliegue) y *Account · Billing · Read* (para `verify cost`). El identificador de cuenta está en la página de inicio del panel de Cloudflare.
4. **Secretos del repositorio.** En *Settings → Secrets and variables → Actions → New repository secret*, cree:

   | Secreto | Valor |
   | --- | --- |
   | `GROQ_API_KEY` | clave de `https://console.groq.com/keys` |
   | `CLOUDFLARE_API_TOKEN` | el token del paso 3 |
   | `CLOUDFLARE_ACCOUNT_ID` | el identificador de cuenta de Cloudflare |

   O con la CLI de GitHub: `gh secret set GROQ_API_KEY` (y lo mismo con los otros dos); pide el valor sin dejarlo en el historial.
5. **Configuración.** Rellene en `config/site.toml` `site.contact_email`, `[owner]` (nombre, NIF y dirección del titular, obligatorios por la LSSI), `adsense.publisher_id` cuando AdSense apruebe la cuenta, y `github.repository` con `propietario/nombre`. Si el sitio tendrá dominio propio, cambie `site.base_url`. Haga commit y push a la rama por defecto.
6. **Comprobación.** Lance el flujo a mano una vez y, cuando termine, compruebe en local:

   ```sh
   python3 -m lamirada verify schedule   # cron diario y última ejecución de las últimas 26 h
   GROQ_API_KEY=... CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=... python3 -m lamirada verify cost
   ```

   `verify cost` lista los servicios y su plan y falla si Cloudflare tiene alguna suscripción de pago, si el límite de tokens por minuto de Groq supera 8.000 (señal de que la cuenta no está en el plan Free), si el repositorio es privado o si el alojamiento no admite uso comercial. Con `GITHUB_TOKEN` en el entorno, ambos comandos se autentican ante la API de GitHub.

### Si el flujo falla

GitHub avisa por correo de cada ejecución fallida. Abra la ejecución en *Actions* y lea el resumen JSON de la última línea del paso *Run pipeline*:

- **Sale con 77**: falta un secreto o `npx`. Revise que los tres secretos existen con esos nombres exactos.
- **`gate` con fallos**: la puerta bloqueó el despliegue; el log lista cada comprobación fallida. El contenido redactado sí se versionó; corrija y relance con *Run workflow*.
- **`deployed: false`**: wrangler falló; suele ser el token (permisos o caducidad) o un `project_name` que no existe en Cloudflare.
- **`committed: false`**: el push falló; revise los permisos de escritura de `GITHUB_TOKEN` (paso 1).
- **`new: 0`**: no se publicó ningún artículo nuevo (domingo sin BOE, cuota de Groq agotada o artículos rechazados por fidelidad). Si se repite varios días, revise en el log las cabeceras `x-ratelimit-*` y los rechazos.
- **El flujo no corre**: `schedule` solo corre en la rama por defecto y GitHub lo desactiva tras 60 días sin actividad en el repositorio; reactívelo en *Actions* con *Enable workflow*. `verify schedule` sale con 1 si la última ejecución tiene más de 26 h.

## Licencia

Código: MIT ([`LICENSE`](LICENSE)). Artículos publicados y contenido de `content/`: CC BY 4.0. Los datos de origen pertenecen a sus organismos y se reutilizan según sus condiciones (ver `vault/RESEARCH.md`).
