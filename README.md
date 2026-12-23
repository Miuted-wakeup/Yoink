# Descargador universal (GUI + CLI)

Herramienta para descargar videos, audio, imágenes, GIF y galerías desde un link, con interfaz gráfica de escritorio (`YTDownloader.exe`), CLI (`ytdl.cmd` / `ytdl.exe`) y modo interactivo por consola. Al analizar un link muestra las opciones de descarga que realmente existen para él.

Usa `yt-dlp` (video y audio), `gallery-dl` (imágenes y galerías), las etiquetas OpenGraph de la página como respaldo y `ffmpeg` para las conversiones.

## Requisitos
- Python 3.9+ (si ejecutas desde código fuente; el entorno virtual ya está en `.venv`) y las dependencias de `requirements.txt`
- `ffmpeg` en el `PATH` (necesario para convertir audio, imágenes y GIF, combinar video+audio e incrustar metadatos/miniaturas)
- Conexión a internet

## Sitios y límites

Probado con enlaces públicos de YouTube, X (Twitter), Instagram (videos), Pinterest, TikTok, Imgur, Facebook y Giphy. También pueden funcionar muchos otros sitios admitidos por `yt-dlp` o `gallery-dl`, y los enlaces directos a un archivo. No se garantiza ningún sitio:

- Las fotos de Instagram, Reddit y cualquier contenido privado o restringido necesitan **tu propia sesión** (ver «Sesión y cookies»). No se evaden inicios de sesión ni protecciones DRM.
- Los sitios cambian con frecuencia. Si un link deja de funcionar, actualiza los extractores: `.\.venv\Scripts\python.exe -m pip install -U yt-dlp gallery-dl` y recompila.
- Las listas y galerías muy largas se recortan (100 archivos en galerías, 200 elementos en playlists).
- Descarga únicamente contenido sobre el que tengas derechos o permiso.

## Sesión y cookies

Por defecto no se usan cookies. Si las activas, elige un archivo `cookies.txt` (formato Netscape) o el perfil de Firefox. El archivo se lee, pero nunca se modifica, y la elección no se guarda en la configuración. Las cookies dan acceso a tu cuenta: no compartas ese archivo.

## 1. Ejecutable de escritorio (GUI)

Abre directamente:

```text
dist\YTDownloader.exe
```

1. Pega uno o varios links (el botón **Pegar** inicia el análisis; también puedes pulsar **Analizar**).
2. Elige una o varias opciones de la lista (Ctrl o Shift para selección múltiple). La recomendada viene marcada; seleccionar la fila del link equivale a elegir su recomendada.
3. Pulsa **Descargar**.

Según el contenido se ofrecen video por resolución, audio (`mp3`, `m4a`, `wav`, `flac`, `opus`), GIF, imagen original, JPG/PNG, toda la galería o elementos sueltos, y la miniatura. También puedes elegir el contenedor de video (`mp4`, `mkv`, `webm`), la calidad de audio, metadatos, miniatura incrustada y subtítulos (`es,en`) para video y audio, playlist completa, sesión y carpeta de destino. La configuración se guarda en `%APPDATA%\YTDownloader\config.json`.

Nunca se sobrescribe un archivo existente (se agrega ` (2)`, ` (3)`...). Las galerías de varios archivos se guardan en una subcarpeta con el título.

## 2. Uso por CLI

Puedes usar cualquiera de estas tres formas (con los mismos flags):
- `.\ytdl.cmd ...` (usa `.venv\Scripts\python.exe downloader.py`)
- `.\dist\ytdl.exe ...` (ejecutable autónomo sin depender de Python)
- `.\.venv\Scripts\python.exe downloader.py ...`

Sin `-f`, se analiza el link y se descarga la opción recomendada. Con `-f mp4|mkv|webm|mp3|m4a|wav|flac|opus` se descarga directamente con `yt-dlp`, como antes. `-f original|jpg|png|gif` analiza el link y busca ese formato. `-q` acepta `best` o una altura en píxeles.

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

## 3. Recompilar los ejecutables

Si actualizas `yt-dlp` o modificas el código, regenera `dist\YTDownloader.exe` y `dist\ytdl.exe` ejecutando:

```powershell
.\build.ps1
```

## 4. Transcriptor (`transcribir.py`)

Para transcribir archivos descargados usando `faster-whisper`:

```powershell
.\.venv\Scripts\python.exe transcribir.py
```

## 5. Pruebas

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

## Licencias

`gallery-dl` se distribuye bajo GPL-2.0. Esto solo es relevante si distribuyes los ejecutables a terceros: en ese caso debes cumplir los términos de esa licencia.
