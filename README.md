# YouTube Downloader (GUI + CLI)

Herramienta para descargar videos y audio de YouTube usando `yt-dlp` y `ffmpeg`, con interfaz gráfica de escritorio (`YTDownloader.exe`), CLI rápido (`ytdl.cmd` / `ytdl.exe`) y modo interactivo por consola.

## Requisitos
- Python 3.8+ (si ejecutas desde código fuente; el entorno virtual ya está en `.venv`)
- `ffmpeg` en el `PATH` (necesario para convertir audio a MP3/M4A/WAV/FLAC/OPUS, combinar video+audio y embeber metadatos/miniaturas)
- Conexión a internet

## 1. Ejecutable de escritorio (GUI)

Abre directamente:

```text
dist\YTDownloader.exe
```

Permite:
- Pegar uno o varios links de YouTube.
- Elegir **Video** (`mp4`, `mkv`, `webm`) o **Audio** (`mp3`, `m4a`, `wav`, `flac`, `opus`).
- Escoger calidad de video (`best`, `2160p`, `1440p`, `1080p`, `720p`, `480p`, `360p`, `240p`) o detectar automáticamente las resoluciones disponibles del link.
- Escoger calidad de audio (`0` mejor VBR, `320`, `256`, `192`, `128`, `96` kbps).
- Activar descarga de playlist completa, metadatos, miniatura (portada) y subtítulos (`es,en`).
- Elegir y abrir la carpeta de destino (la configuración se guarda automáticamente en `%APPDATA%\YTDownloader\config.json`).

## 2. Uso rápido por CLI

Puedes usar cualquiera de estas tres formas (con los mismos flags):
- `.\ytdl.cmd ...` (usa `.venv\Scripts\python.exe downloader.py`)
- `.\dist\ytdl.exe ...` (ejecutable autónomo sin depender de Python)
- `.\.venv\Scripts\python.exe downloader.py ...`

### Ejemplos rápidos

Descargar audio en MP3 a una carpeta específica:

```powershell
.\ytdl.cmd "https://youtu.be/-A5KfWE48BM" -f mp3 -o "$HOME\Music"
```

Descargar dos videos en MP4 hasta 1080p con metadatos y subtítulos:

```powershell
.\ytdl.cmd "URL1" "URL2" -f mp4 -q 1080 --embed-metadata --subtitles -o "$HOME\Videos"
```

Descargar una playlist completa en M4A (256 kbps) con carátula:

```powershell
.\ytdl.cmd "PLAYLIST_URL" --playlist -f m4a --audio-quality 256 --embed-metadata --embed-thumbnail -o "$HOME\Music"
```

Consultar calidades disponibles o recibir salida estructurada en JSON (útil para automatización):

```powershell
.\ytdl.cmd "https://youtu.be/-A5KfWE48BM" --list-qualities --json
.\ytdl.cmd "https://youtu.be/-A5KfWE48BM" -f mp3 -o "$HOME\Music" --json
```

Ver todas las opciones:

```powershell
.\ytdl.cmd --help
```

### Modo interactivo por consola

Si ejecutas `downloader.py` o `ytdl.cmd` sin argumentos (o con `--interactive`), inicia el asistente interactivo en terminal.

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
