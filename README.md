# Descargador universal

Pega el link de una red social y elige qué descargar: video, audio, imagen, GIF o la galería completa. Muestra solo las opciones que existen para ese link. Funciona en Windows, en Android y desde la terminal.

![Las seis ediciones en el PC](docs/escritorio.jpg)

![Las seis ediciones en el celular](docs/celular.jpg)

Usa `yt-dlp` (video y audio), `gallery-dl` (imágenes y galerías), las etiquetas OpenGraph de la página como respaldo y `ffmpeg` para las conversiones.

## Instalación en Windows

Necesitas [Python 3.11](https://www.python.org/downloads/) y `ffmpeg` en el `PATH`. Desde la carpeta del proyecto:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gui.py
```

Para tener un ejecutable que no dependa de Python, consulta «Generar los ejecutables».

## Sitios y límites

Pensado para publicaciones de YouTube, X (Twitter), Instagram, Pinterest, TikTok, Imgur, Facebook, Giphy y muchos otros sitios admitidos por `yt-dlp` o `gallery-dl`, además de enlaces directos a un archivo. No se garantiza ningún sitio:

- Las fotos de Instagram, Reddit y cualquier contenido privado o restringido necesitan **tu propia sesión** (ver «Sesión y cookies»). No se evaden inicios de sesión ni protecciones DRM.
- Los sitios cambian con frecuencia. Si un link deja de funcionar, actualiza los extractores: `.\.venv\Scripts\python.exe -m pip install -U yt-dlp gallery-dl` y recompila.
- Las galerías muy largas se recortan a los primeros 100 archivos. Las playlists se descargan completas.
- Descarga únicamente contenido sobre el que tengas derechos o permiso.

## Sesión y cookies

Por defecto no se usan cookies. En el PC, si las activas, elige un archivo `cookies.txt` (formato Netscape) o el perfil de Firefox. El archivo se lee, pero nunca se modifica, y la elección no se guarda en la configuración. Las cookies dan acceso a tu cuenta: no compartas ese archivo.

YouTube a veces bloquea la red desde la que se descarga y pide una sesión incluso para videos públicos. Suele bastar con cambiar de red, apagar la VPN o esperar unas horas. Si no, usa una sesión, mejor de una cuenta secundaria: Google puede suspender las que descargan mucho.

## Programa de escritorio

La ventana tiene seis ediciones: **Rias**, **Riyo**, **Rebecca**, **Maka**, **School Days** y **Lain**. Cada una tiene su personaje, sus colores y un panel con adornos de su serie. Se cambian con los retratos en pixel art de la parte superior y la elección se recuerda. Las animaciones se desactivan si Windows tiene apagados los efectos de animación.

En la lista, un clic elige una opción por link; con Ctrl + clic (o clic en la marca) se eligen varias. La marca rellena indica lo que se va a descargar.

La edición **Lain** es una consola. Pega un link y pulsa Enter para ver sus opciones numeradas; escribe los números (`1 3`) o pulsa Enter para descargar las recomendadas. `mp3 <link>`, `mp4 <link>`, `gif <link>` e `imagen <link>` descargan directamente, y las teclas F1 a F9 son accesos directos. `ayuda` muestra todos los comandos.

Para añadir una edición: guarda la imagen en `assets/<clave>.jpg` y sus sprites en `assets/sprites/`, agrega las entradas de `THEMES`, `SPRITES` y `FIGURES` en `gui_theme.py` y dibuja su borde y su icono en `gui_art.py`.

Para descargar:

1. Pega uno o varios links (el botón **Pegar** inicia el análisis; también puedes pulsar **Analizar**).
2. Elige una o varias opciones de la lista (Ctrl o Shift para selección múltiple). La recomendada viene marcada; seleccionar la fila del link equivale a elegir su recomendada.
3. Pulsa **Descargar**.

Según el contenido se ofrecen video por resolución, audio (`mp3`, `m4a`, `wav`, `flac`, `opus`), GIF, imagen original, JPG/PNG, toda la galería o elementos sueltos, y la miniatura. También puedes elegir el contenedor de video (`mp4`, `mkv`, `webm`), la calidad de audio, metadatos, miniatura incrustada y subtítulos (`es,en`) para video y audio, playlist completa, sesión y carpeta de destino. La configuración se guarda en `%APPDATA%\YTDownloader\config.json`.

Nunca se sobrescribe un archivo existente (se agrega ` (2)`, ` (3)`...). Las galerías de varios archivos se guardan en una subcarpeta con el título.

## App para Android

La carpeta `android/` contiene la misma herramienta para el celular (Android 10 o superior, 64 bits), con las seis ediciones. El motor es el mismo código Python de escritorio.

![Panel al compartir un link y pantallas de carga](docs/compartir.jpg)

- **Compartir**: en cualquier red social, toca «Compartir» y elige **Descargar**. La descarga empieza sin salir de esa aplicación y el archivo queda en la galería. En Ajustes puedes hacer que pregunte el formato antes.
- **Pegar un link**: muestra las mismas opciones que el programa de escritorio.
- El icono, la entrada del menú de compartir y la pantalla de carga siguen la edición elegida. El icono cambia al salir de la aplicación.
- El contenido que exige una cuenta, o YouTube cuando bloquea la red, necesita iniciar sesión en Ajustes o importar un `cookies.txt`. La sesión se guarda solo en el celular.
- Si un sitio deja de funcionar, usa «Buscar actualización» en Ajustes.

Para generar `dist\Descargador.apk` se necesitan Android Studio (SDK y Java) y el entorno `.venv` con Python 3.11:

```powershell
.\build-android.ps1
```

El APK se firma con la clave de depuración del equipo donde se compila: sirve para instalarlo directamente, no para publicarlo en una tienda. Para actualizarlo sin desinstalar, compílalo siempre en el mismo equipo. Los dibujos se exportan desde el arte de escritorio con `tools/mobile_assets.py`.

## Uso por terminal

Puedes usar cualquiera de estas tres formas (con los mismos flags):
- `.\ytdl.cmd ...` (usa `.venv\Scripts\python.exe downloader.py`)
- `.\dist\ytdl.exe ...` (ejecutable autónomo sin depender de Python)
- `.\.venv\Scripts\python.exe downloader.py ...`

Sin `-f`, se analiza el link y se descarga la opción recomendada. Con `-f mp4|mkv|webm|mp3|m4a|wav|flac|opus` se descarga directamente con `yt-dlp`. `-f original|jpg|png|gif` analiza el link y busca ese formato. `-q` acepta `best` o una altura en píxeles.

| Flag | Función |
|---|---|
| `--list` | Muestra las opciones de cada link con su id (con `--json`, en JSON) |
| `--option ID` | Descarga esas opciones (repetible o separadas por comas) |
| `--cookies ARCHIVO` | Usa un `cookies.txt` |
| `--cookies-from-browser firefox` | Usa la sesión de Firefox |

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

Si ejecutas `downloader.py` o `ytdl.cmd` sin argumentos (o con `--interactive`), el asistente pide los links, muestra las opciones numeradas de cada uno y permite elegir una o varias.

## Generar los ejecutables

Crea o actualiza `dist\YTDownloader.exe` y `dist\ytdl.exe` ejecutando:

```powershell
.\build.ps1
```

## Transcriptor (`transcribir.py`)

Para transcribir archivos descargados usando `faster-whisper`:

```powershell
.\.venv\Scripts\python.exe transcribir.py
```

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

## Licencia y créditos

El código de este proyecto es libre, con [licencia MIT](LICENSE): cualquiera puede usarlo, modificarlo y compartirlo para lo que quiera, siempre que conserve el aviso de licencia.

La licencia no cubre los personajes ni las ilustraciones, que pertenecen a sus autores (ver [CREDITS.md](CREDITS.md)). Los ejecutables y el APK incluyen programas con licencia GPL: si los distribuyes, debes cumplir también sus términos.
