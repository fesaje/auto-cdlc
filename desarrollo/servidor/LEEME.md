# Servidor de envíos (Cloudflare Workers + R2)

> Esta carpeta (`desarrollo/`) es para quien mantiene auto-cdlc. Está en el repositorio, pero no va en el
> paquete de descarga ni en las actualizaciones.

Recibe los resultados que la gente envía de forma voluntaria al procesar canciones:

- el diagnóstico, el informe y la tablatura de cada canción;
- nunca el audio ni la letra, y sin rutas personales.

Cada envío es un `.json.gz` de unos 10 KB que se guarda en un bucket de R2. Solo quien tenga el token de
administración puede listarlos, descargarlos o borrarlos.

Entra de sobra en el plan gratuito de Cloudflare: 100.000 peticiones al día en Workers y 10 GB en R2.

## Ponerlo en marcha (una vez)

Necesitas una cuenta de Cloudflare y [Node.js](https://nodejs.org) (versión LTS).

1. En el panel de Cloudflare, activa **R2** (menú *R2 Object Storage*). Puede pedirte un método de pago
   aunque no cobre nada dentro del plan gratuito.
2. Abre una terminal en esta carpeta (`servidor`) y ejecuta:

   ```
   npx wrangler login
   npx wrangler r2 bucket create auto-cdlc-envios
   npx wrangler secret put ADMIN_TOKEN
   npx wrangler deploy
   ```

   - `login` abre el navegador para dar acceso a tu cuenta.
   - `secret put` pide el token de administración. Pon una clave larga e inventada, **solo con letras y
     números** (unos 40, al azar), y **guárdala**: es la que te deja descargar los envíos. Símbolos como
     `&`, `%` o `!` dan problemas en la ventana de comandos de Windows.
   - `deploy` muestra al final la dirección del servidor, del estilo
     `https://auto-cdlc-envios.TU-SUBDOMINIO.workers.dev`.
3. Comprueba que funciona: al abrir esa dirección en el navegador debe salir
   "auto-cdlc: servidor de envíos en marcha".
4. Pon esa dirección en `ENVIOS_URL` dentro de `auto_cdlc.py` (ahora: `https://auto-cdlc-envios.auto-cdlc.workers.dev`), o en `upload_server` de
   `config.txt` para probar. A partir de ahí, `process.bat` pregunta en cada tanda si enviar.

Si `deploy` da error por el límite de envíos por IP (`[[ratelimits]]` en `wrangler.toml`), borra ese bloque
y vuelve a desplegar.

## Aviso por Telegram de cada envío (opcional)

1. En Telegram, habla con **@BotFather**, envía `/newbot` y sigue los pasos. Al final te da el **token
   del bot**, del estilo `123456789:AAH...`.
2. Abre el chat con tu bot nuevo y mándale cualquier mensaje, por ejemplo "hola".
3. En el navegador, abre `https://api.telegram.org/botTOKEN_DEL_BOT/getUpdates`, cambiando
   `TOKEN_DEL_BOT` por el token. En la respuesta busca `"chat":{"id":` seguido de un número: es tu
   **chat id**.
4. En esta carpeta (`servidor`), ejecuta:

   ```
   npx wrangler secret put TELEGRAM_TOKEN
   npx wrangler secret put TELEGRAM_CHAT_ID
   npx wrangler deploy
   ```

   Pega el token del bot y el chat id cuando los pida.

Desde ese momento, cada canción enviada llega como un mensaje con:

- 🎵 si salió bien, o ⚠️ si dio error, y **🎸 GUITARRA** si lleva guitarra de acompañamiento (su tablatura viaja en el
  envío);
- la versión del programa;
- el archivo y el resumen;
- ⭐ la valoración de 1 a 5 de cada arreglo y el comentario, si la persona la dio;
- el inicio del identificador de la instalación.

Otros avisos: ✏️ CORRECCIONES (correcciones del visor), ⭐ VALORACIÓN (una valoración dada después del envío de la
canción, desde Canciones o desde la tanda de la interfaz) y 🛠️/🧯 de los informes de sistema. En R2, las claves llevan el
prefijo `correcciones_`, `valoracion_` o `sistema-…_`, y los metadatos `guitarra` (si/no) y `valoracion` (bajo/guitarra).

## Volver a desplegar el Worker desde el panel de Cloudflare (sin la terminal)

Cuando cambia `worker.js` (la última vez, el 14-12-2026: valoraciones, guitarra y prefijos):

1. Entra en https://dash.cloudflare.com y, en el menú de la izquierda, **Compute (Workers)** → **Workers & Pages**.
2. Pulsa el Worker **auto-cdlc-envios**.
3. Arriba a la derecha, **Edit code** (o el icono `</>`).
4. En el editor, a la izquierda, abre `worker.js` (puede llamarse `index.js` o `worker.js`). Selecciona todo
   (Ctrl+A) y bórralo.
5. Abre https://raw.githubusercontent.com/fesaje/auto-cdlc/main/desarrollo/servidor/worker.js, selecciona todo
   (Ctrl+A), copia (Ctrl+C) y pégalo en el editor (Ctrl+V).
6. Pulsa **Deploy** (arriba a la derecha) y confirma.
7. Comprueba: abre `https://auto-cdlc-envios.auto-cdlc.workers.dev` en el navegador; debe decir "auto-cdlc: servidor
   de envíos en marcha".

Los secretos (`ADMIN_TOKEN`, `TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID`), el bucket R2 y el límite por IP no se tocan: siguen
en **Settings** del Worker. Si al desplegar el editor avisa de algún error, no confirmes y vuelve a pegar el archivo.

Si Telegram fallara, el envío se guarda igual.

## Descargar los envíos

Desde la carpeta `desarrollo`:

```
python descargar_envios.py
```

- Pide el token sin mostrarlo en pantalla. Pégalo y pulsa Intro.
- Baja a `desarrollo/envios` los que aún no tengas.
- La dirección del servidor ya va puesta. También puedes usar `--url`, `--token` o las variables de
  entorno `AUTO_CDLC_ENVIOS_URL` y `AUTO_CDLC_ENVIOS_TOKEN`.
- Con `--borrar`, después los borra del servidor.
- Al terminar escribe un **resumen** de lo descargado ahora y lo guarda en `envios/resumen_<fecha>.txt`: envíos por
  tipo, versión e instalación, fallos, fiabilidad, separador, afinación, cuántas canciones llevan guitarra, las
  versiones que no son publicaciones nuestras (lo pregunta a GitHub) y las valoraciones (media del bajo y de la guitarra,
  por versión y por instalación, y los comentarios; si una canción se valoró varias veces cuenta la última).
- `python descargar_envios.py --resumen` hace solo el resumen de todo lo que hay en la carpeta, sin descargar ni pedir
  el token; con `--desde 2026-12-05`, solo desde ese día. `--sin-resumen` descarga sin resumen.

Cada archivo es un JSON comprimido con:

- versión, idioma y sistema;
- un identificador anónimo de la instalación;
- la configuración usada;
- por cada canción: nombre del archivo, estado, resumen, informe, diagnóstico completo y XML de los
  arreglos de bajo y, si la tiene, de la guitarra (y la traza del error, si falló);
- `valoracion` (desde la fase C2): `bajo` y `guitarra` de 1 a 5 (o `null`), `comentario`, `fecha`, `version` y
  `guitarra_modo`. Los envíos `tipo: "valoracion"` llevan la valoración, el diagnóstico, el informe y los XML de una
  canción ya enviada.

## Otras rutas del servidor (con `Authorization: Bearer TOKEN`)

| Petición | Qué hace |
|---|---|
| `GET /envios` | Lista los envíos (clave, tamaño, fecha, versión, instalación, estado). |
| `GET /envios/AAAA-MM-DD/....json.gz` | Descarga uno. |
| `DELETE /envios/AAAA-MM-DD/....json.gz` | Lo borra. |
