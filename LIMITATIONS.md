# Limitaciones

Fuente única de lo que La Mirada no demuestra o no garantiza. Ningún otro archivo las repite.

## Contenido

- **Fidelidad parcial.** El verificador comprueba cifras, fechas y nombres propios contra el documento de origen. No detecta errores de sentido sin dato nuevo (p. ej. decir «licita» donde el documento dice «adjudica», atribuir mal un dato correcto o una negación), ni un nombre común mal usado.
- **Sin revisión humana.** Nadie lee los artículos antes de publicarse. Hay riesgo legal residual al nombrar organismos, empresas y cargos públicos aunque el dato sea literal del documento.
- **Texto del BOE truncado.** Solo se pasan a la IA los primeros 6.000 caracteres del cuerpo de cada disposición; el artículo puede omitir lo que venga después.
- **Sin partidos políticos.** No se atribuye ningún partido salvo que su nombre esté en el documento de origen.
- **Sin personas físicas.** Las concesiones a personas físicas y los edictos de juzgados se excluyen; la cobertura de subvenciones es solo a entidades.
- **Cobertura.** Solo BOE, PLACSP y BDNS. Sin boletines autonómicos ni provinciales ni portales de transparencia. Tribunales: solo sentencias del Tribunal Constitucional publicadas en el BOE; el CENDOJ solo se enlaza.
- **Selección por reglas fijas.** Importe y rango deciden qué se publica, no un criterio editorial.
- **Calidad del español del modelo** no medida; se observará en los rechazos del verificador.
- **Redactor sin probar contra la API real.** Hasta K1, ningún artículo lo escribió el modelo: los artículos de prueba se redactaron a mano y el verificador de fidelidad solo se comprobó sobre ellos y con un importe y un nombre inyectados.
- **Contratos con varios lotes.** Solo se toma el primer lote con adjudicatario; el resto de lotes adjudicados no se describen.
- **Procedimientos de contratación como código.** El tipo de procedimiento de PLACSP se muestra con su código, no con su nombre, porque la lista oficial de códigos no se pudo leer.
- **Pocas imágenes.** 17 fotos para 6 temas (2 en Administración, 3 en el resto): los artículos de un mismo tema repiten foto.

## Servicios y cuotas

- **Límites de Groq no confirmados en la cuenta.** El diseño usa la tabla oficial (200.000 tokens y 1.000 peticiones al día para gpt-oss-120b); la página no separa con claridad los planes Free y Developer.
- **Uso comercial del nivel gratuito de Groq** no está permitido ni prohibido de forma explícita en los términos leídos.
- **Sin modelo de respaldo.** Si Groq falla o se agota la cuota, ese día se publican menos artículos o ninguno.
- **Programación.** GitHub puede retrasar el `cron` en horas de carga y lo desactiva tras 60 días sin actividad en el repositorio.
- **Límite de archivos.** Cloudflare Pages Free admite 20.000 archivos por sitio; al ritmo previsto se alcanza en unos tres años y entonces hará falta migrar el archivo histórico.
- **Condiciones de reutilización** de la BDNS y de PLACSP no se pudieron leer; se atribuyen las fuentes y se excluyen datos personales.

## Calidad y monetización

- **AdSense** puede rechazar el sitio; la aprobación es decisión de Google y no se puede comprobar con un comando.
- **Rendimiento medido sin anuncios.** Lighthouse bloquea los scripts de Google; con anuncios reales el rendimiento será menor.
- **Rendimiento medido en local.** Lighthouse se corrió sobre el sitio de prueba servido en la propia máquina, no sobre el sitio publicado, y las puntuaciones de K1 no quedaron registradas.
- **Abuso de contenido a escala.** El volumen bajo, la ficha de datos, el enlace a la fuente y el aviso de automatización reducen el riesgo, no lo eliminan.
- **Aspecto profesional** comparable a los grandes diarios: no auditado contra ellos; queda a revisión humana.
- **Páginas legales** son plantillas con los datos del titular; no son asesoría jurídica.
