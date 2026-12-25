# Yoink by Muted

Pega el link de una red social y elige qué descargar: video, audio, imagen, GIF o la galería completa. Muestra solo las opciones que existen para ese link. Funciona en Windows, en Android y desde la terminal.

![Las seis ediciones en el PC](docs/escritorio.jpg)

![Las seis ediciones en el celular](docs/celular.jpg)

Usa `yt-dlp` (video y audio), `gallery-dl` (imágenes y galerías), las etiquetas OpenGraph de la página como respaldo y `ffmpeg` para las conversiones.

## Descargar

En [Releases](https://github.com/Miuted-wakeup/Yoink/releases) están listos el programa y la app, con lo que cambió en cada versión.

- **Windows**: baja `Yoink-1.8-windows.zip`, descomprímelo y abre `Yoink.exe`. No necesita Python, pero sí `ffmpeg`; si no lo tienes, instálalo con `winget install Gyan.FFmpeg` y vuelve a abrir el programa.
- **Android** (10 o superior, 64 bits): baja `Yoink-1.8.apk` en el celular y ábrelo. Android pide permiso para instalar aplicaciones desde el navegador.

No están firmados con un certificado comercial, así que Windows y Android avisan que el autor es desconocido. En Windows se continúa con «Más información» y «Ejecutar de todas formas».

## Carpetas

| Carpeta | Contenido |
|---|---|
| `engine/` | Motor común en Python: analiza los links, elige formatos y descarga |
| `desktop/` | Programa de Windows y herramienta de terminal, con su arte en `assets/` |
| `android/` | App para el celular (Kotlin y Compose), que usa el mismo motor |
| `tools/` | Scripts que exportan el arte de escritorio al celular y dibujan los marcos de los widgets |
| `tests/` | Pruebas del motor y de la terminal |
| `docs/` y `odd/` | Imágenes de esta página y de las versiones, y notas de desarrollo |
| `licenses/` | Licencias GPL de los programas incluidos |

## Ejecutar desde el código

Necesitas [Python 3.11](https://www.python.org/downloads/) y `ffmpeg` en el `PATH`. Desde la carpeta del proyecto:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m desktop.gui
```

Para compilar tu propio ejecutable, consulta «Generar los ejecutables».

## Sitios y límites

Pensado para publicaciones de YouTube, X (Twitter), Instagram, Pinterest, TikTok, Imgur, Facebook, Giphy y muchos otros sitios admitidos por `yt-dlp` o `gallery-dl`, además de enlaces directos a un archivo. No se garantiza ningún sitio:

- Las fotos de Instagram, Reddit y cualquier contenido privado o restringido necesitan **tu propia sesión** (ver «Sesión y cookies»). No se evaden inicios de sesión ni protecciones DRM.
- Los sitios cambian con frecuencia, por eso el motor se actualiza solo (ver «Actualizaciones»).
- Las galerías muy largas se recortan a los primeros 100 archivos. Las playlists se descargan completas.
- Descarga únicamente contenido sobre el que tengas derechos o permiso.

## Actualizaciones

Una vez al día, con Yoink abierto, revisa dos cosas:

- **El motor** (`yt-dlp` y `gallery-dl`): si hay uno más nuevo, lo descarga de PyPI, comprueba su suma SHA-256 y lo usa a partir del siguiente link; en el celular, a partir de la siguiente vez que abras la aplicación. Si falla, vuelve al que trae el programa. Espera 24 horas desde que se publica, por si lo retiran, y en el celular solo lo descarga con una red sin límite de datos.
- **Yoink**: si este repositorio tiene una versión nueva, sale en Ajustes un botón que abre su página. No se instala sola.

Solo consulta GitHub y PyPI, sin enviar datos tuyos. Se apaga con «Autoactualizar», en Ajustes. Ahí mismo puedes buscar a mano, que no espera las 24 horas. También sirven `actualizar` en la edición de Lain y `ytdl.exe --update`.

## Sesión y cookies

Por defecto no se usan cookies. En el PC, si las activas, elige un archivo `cookies.txt` (formato Netscape) o el perfil de Firefox. El archivo se lee, pero nunca se modifica, y la elección no se guarda en la configuración. Las cookies dan acceso a tu cuenta: no compartas ese archivo.

YouTube rechaza por ratos las peticiones de algunas redes y pide una sesión incluso para videos públicos. El programa espera y vuelve a intentarlo varias veces, durante algo más de un minuto. Si aun así no responde, prueba más tarde, cambia de red o apaga la VPN. Como último recurso usa una sesión, mejor de una cuenta secundaria: Google puede suspender las que descargan mucho.

## Programa de escritorio

La ventana tiene seis ediciones: **Rias**, **Riyo**, **Rebecca**, **Maka**, **School Days** y **Lain**. Cada una tiene su personaje, sus colores y un panel con adornos de su serie. Se cambian con los retratos en pixel art de la parte superior y la elección se recuerda. Para no gastar procesador, los personajes se quedan quietos unos segundos después de que dejas de usar la ventana y vuelven a moverse en cuanto pasas el ratón por ella. Las animaciones se desactivan del todo si Windows tiene apagados los efectos de animación.

La ventana muestra solo lo que toca en cada momento:

1. **Pega un link** con el botón o con Ctrl+V en cualquier parte. La búsqueda empieza sola.
2. **Elige** el tipo (video, audio, GIF o imagen) y la calidad. La miniatura confirma que es el contenido que querías, y la opción recomendada ya viene marcada. Con Ctrl + clic se eligen varias.
3. **Descarga.** El progreso ocupa el sitio del botón, y mientras tanto puedes pegar otro link: lo que elijas se pone en cola.

Si pegas varios links a la vez, salen en una sola lista con sus opciones. **Mis descargas** guarda lo que bajaste, con un clic para abrirlo o ver su carpeta, y lo que falló, para reintentarlo. Lo demás está en **Ajustes**: formato de video, calidad de audio, metadatos, portada, subtítulos, listas completas, sesión, carpeta, qué hacer al terminar, actualizaciones y registro.

La edición **Lain** es una consola. Pega un link y pulsa Enter para ver sus opciones numeradas; escribe los números (`1 3`) o pulsa Enter para descargar las recomendadas. `mp3 <link>`, `mp4 <link>`, `gif <link>` e `imagen <link>` descargan directamente, y las teclas F1 a F9 son accesos directos. `ayuda` muestra todos los comandos.

Para añadir una edición: guarda la imagen en `desktop/assets/<clave>.jpg` y sus sprites en `desktop/assets/sprites/`, agrega las entradas de `THEMES`, `SPRITES` y `FIGURES` en `desktop/theme.py` y dibuja su borde y su icono en `desktop/art.py`.

Según el contenido se ofrecen video por resolución, audio (`mp3`, `m4a`, `wav`, `flac`, `opus`), GIF, imagen original, JPG/PNG, toda la galería o elementos sueltos, y la miniatura. Los subtítulos son `es,en`. La configuración se guarda en `%APPDATA%\Yoink\config.json` y la lista de descargas, a su lado, en `downloads.json`.

Nunca se sobrescribe un archivo existente (se agrega ` (2)`, ` (3)`...). Las galerías de varios archivos se guardan en una subcarpeta con el título.

## App para Android

La carpeta `android/` contiene la misma herramienta para el celular (Android 10 o superior, 64 bits), con las seis ediciones. El motor es el mismo código Python de escritorio.

![Panel al compartir un link y pantallas de carga](docs/compartir.jpg)

- **Compartir**: en cualquier red social, toca «Compartir» y elige **Yoink**. Un panel pregunta el formato y la calidad sin salir de esa aplicación, y el archivo queda en la galería. En Ajustes puedes hacer que descargue directo.
- **Pegar un link**: el botón grande de abajo busca el link copiado y muestra su miniatura, los tipos de archivo y las calidades. Al abrir la aplicación también están tus tres últimas descargas.
- **Vista previa**: toca la miniatura —en la pantalla principal o en el panel al compartir— para ver el video, el GIF o la imagen, o para oír el audio, antes de descargarlo. Usa una versión ligera y no guarda nada. Si el sitio no la ofrece, queda solo la miniatura.
- **Reproductor**: los videos y audios que bajaste se abren en la misma aplicación y se controlan deslizando el dedo (ver «Reproductor»).
- **Widget**: copia un link, toca «Pegar link» en la pantalla de inicio y elige el formato. También muestra el progreso y abre la última descarga.
- **Mis descargas**: lista con miniaturas (videos, música con carátula y artista, GIF y fotos), duración, filtros (Todo, Videos, Música y Fotos) y grupos por fecha (Hoy, Esta semana y Antes). Toca una fila para abrir el archivo y usa `⋮` para compartir o quitar de la lista (no borra el archivo). En la edición **Lain**, `carpeta` muestra la lista dentro de la consola con miniaturas, filtros, `mas` (de 10 en 10), `abrir <n>`, `compartir <n>`, `buscar <texto>`, `reintentar` y `quitar`.
- El icono, la entrada del menú de compartir, el widget y la pantalla de carga siguen la edición elegida. El icono cambia al salir de la aplicación.
- El contenido que exige una cuenta, o YouTube cuando rechaza la red, puede necesitar que inicies sesión en Ajustes o importes un `cookies.txt`. La sesión se guarda solo en el celular.
- Si un sitio deja de funcionar, usa «Buscar actualizaciones» en Ajustes.
- **Consumo**: los personajes descansan 11 segundos después del último toque y, al salir, la aplicación se cierra sola si no tiene nada pendiente. Así no usa memoria ni batería en segundo plano.

![Widgets grande y pequeño de cada edición](docs/widgets.jpg)

El widget se añade desde Ajustes o desde el menú de widgets de la pantalla de inicio, en tamaño grande o pequeño, y se puede estirar. Su marco lleva las texturas de la serie.

### Reproductor

| Gesto | Qué hace |
|---|---|
| Deslizar arriba o abajo en la mitad derecha | Volumen |
| Deslizar arriba o abajo en la mitad izquierda | Brillo, solo mientras el reproductor está abierto |
| Deslizar hacia los lados | Adelantar o retroceder |
| Dos toques en un lado | 10 segundos; cada toque más suma otros 10 |
| Dos toques en el centro | Pausar o seguir |
| Mantener el dedo | Velocidad 2x |
| Separar o juntar dos dedos | Llenar la pantalla o ver el video completo |

También hay botones para todo eso, y para la velocidad (de 0.5x a 2x), repetir, pasar al anterior o al siguiente, girar la pantalla, bloquearla y dejar el video en una ventana pequeña. Los videos de más de dos minutos siguen donde los dejaste. Al salir se detiene, también el audio.

Si prefieres otro reproductor, elígelo en Ajustes, en «Ver videos y audios».

### Generar el APK

Para generar `dist\Yoink.apk` se necesitan Android Studio (SDK y Java) y el entorno `.venv` con Python 3.11:

```powershell
.\android\build.ps1
```

El APK se firma con la clave de depuración del equipo donde se compila: sirve para instalarlo directamente, no para publicarlo en una tienda. Para actualizarlo sin desinstalar, compílalo siempre en el mismo equipo. Los dibujos se exportan desde el arte de escritorio con `tools/mobile_assets.py`.

## Uso por terminal

Puedes usar cualquiera de estas tres formas, con los mismos flags:

- `.\ytdl.cmd ...` (usa el entorno `.venv` y se puede llamar desde cualquier carpeta)
- `ytdl.exe ...` (en la carpeta de `Yoink.exe`; no depende de Python)
- `.\.venv\Scripts\python.exe -m desktop.cli ...` (desde la carpeta del proyecto)

Sin `-f`, se analiza el link y se descarga la opción recomendada. Con `-f mp4|mkv|webm|mp3|m4a|wav|flac|opus` se descarga directamente con `yt-dlp`. `-f original|jpg|png|gif` analiza el link y busca ese formato. `-q` acepta `best` o una altura en píxeles.

| Flag | Función |
|---|---|
| `--list` | Muestra las opciones de cada link con su id (con `--json`, en JSON) |
| `--option ID` | Descarga esas opciones (repetible o separadas por comas) |
| `--cookies ARCHIVO` | Usa un `cookies.txt` |
| `--cookies-from-browser firefox` | Usa la sesión de Firefox |
| `--update` | Actualiza el motor y dice si hay una versión nueva de Yoink |

Con `--json`, la salida estándar contiene únicamente JSON; los mensajes van a la salida de error.

### Ejemplos

```powershell
# Ver qué ofrece un link
.\ytdl.cmd "https://twitter.com/usuario/status/123" --list

# Descargar la opción recomendada
.\ytdl.cmd "https://giphy.com/gifs/..." -o "$HOME\Pictures"

# Elegir opciones concretas
.\ytdl.cmd "https://youtu.be/-A5KfWE48BM" --option video-720,audio-mp3

# Fotos con tu sesión
.\ytdl.cmd "https://www.instagram.com/p/..." --cookies "C:\ruta\cookies.txt"

# Audio MP3 a una carpeta específica
.\ytdl.cmd "https://youtu.be/-A5KfWE48BM" -f mp3 -o "$HOME\Music"

# Dos videos en MP4 hasta 1080p con metadatos y subtítulos
.\ytdl.cmd "URL1" "URL2" -f mp4 -q 1080 --embed-metadata --subtitles -o "$HOME\Videos"

# Playlist completa en M4A (256 kbps) con carátula
.\ytdl.cmd "PLAYLIST_URL" --playlist -f m4a --audio-quality 256 --embed-metadata --embed-thumbnail

# Resoluciones disponibles en JSON (automatización)
.\ytdl.cmd "https://youtu.be/-A5KfWE48BM" --list-qualities --json
```

Ver todas las opciones con `.\ytdl.cmd --help`.

### Modo interactivo por consola

Si ejecutas `ytdl.cmd` sin argumentos (o con `--interactive`), el asistente pide los links, muestra las opciones numeradas de cada uno y permite elegir una o varias.

## Generar los ejecutables

```powershell
.\desktop\build.ps1
```

Crea o actualiza la carpeta `dist\Yoink`, con el programa (`Yoink.exe`) y la herramienta de terminal (`ytdl.exe`). Comparten librerías y el programa usa la herramienta como motor de descargas: para moverlo o compartirlo, copia la carpeta completa.

## Transcriptor (`transcribir.py`)

Para transcribir archivos descargados usando `faster-whisper`:

```powershell
.\.venv\Scripts\python.exe transcribir.py
```

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

## Licencia y créditos

El código de este proyecto es libre, con [licencia BSD de 2 cláusulas](LICENSE): cualquiera puede usar la app, modificarla, hacer un fork y compartirla para lo que quiera. La única condición es **dar créditos**: conserva siempre el aviso de la licencia, que lleva el nombre del autor y el enlace a este repositorio, tanto si compartes el código como si compartes solo el programa o el APK. Y si pones una línea como esta en un lugar visible, mucho mejor:

> Basado en [Yoink by Muted](https://github.com/Miuted-wakeup/Yoink)

La licencia cubre el código, no los personajes ni las ilustraciones. Los ejecutables y el APK incluyen programas de otras personas ([CREDITS.md](CREDITS.md)), algunos con [licencia GPL](licenses): si los distribuyes, debes cumplir también sus términos.
