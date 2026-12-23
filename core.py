from __future__ import annotations

import io
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from yt_dlp.utils import DownloadError

VIDEO_FORMATS: tuple[str, ...] = ("mp4", "mkv", "webm")
AUDIO_FORMATS: tuple[str, ...] = ("mp3", "m4a", "wav", "flac", "opus")
ALL_FORMATS: tuple[str, ...] = VIDEO_FORMATS + AUDIO_FORMATS

VIDEO_QUALITIES: tuple[str, ...] = (
    "best",
    "2160",
    "1440",
    "1080",
    "720",
    "480",
    "360",
    "240",
)
AUDIO_QUALITIES: tuple[str, ...] = ("0", "320", "256", "192", "128", "96")


class DownloadCancelledError(Exception):
    """Raised when a download is cancelled by the user."""


@dataclass
class DownloadOptions:
    urls: list[str]
    output_dir: Path
    media_format: str = "mp4"
    video_quality: str = "best"
    audio_quality: str = "0"
    allow_playlist: bool = False
    embed_metadata: bool = False
    embed_thumbnail: bool = False
    download_subtitles: bool = False
    subtitle_langs: str = "es,en"
    filename_template: str = "%(title)s.%(ext)s"
    playlist_items: str | None = None
    cookies_text: str | None = None
    cookies_from_browser: str | None = None
    format_sort: tuple[str, ...] = ()


@dataclass
class DownloadResult:
    url: str
    success: bool
    title: str | None = None
    filepath: str | None = None
    error: str | None = None
    filepaths: list[str] = field(default_factory=list)


ProgressCallback = Callable[[dict[str, Any]], None]
LogCallback = Callable[[str, str], None]


class _YDLLogger:
    """Forwards yt-dlp messages to a callback so windowed builds never write to None."""

    def __init__(self, log_cb: LogCallback | None) -> None:
        self._log_cb = log_cb

    def debug(self, msg: str) -> None:
        if msg.startswith("[debug] "):
            return
        if self._log_cb:
            self._log_cb("info", msg)

    def info(self, msg: str) -> None:
        if self._log_cb:
            self._log_cb("info", msg)

    def warning(self, msg: str) -> None:
        if self._log_cb:
            self._log_cb("warning", msg)

    def error(self, msg: str) -> None:
        if self._log_cb:
            self._log_cb("error", msg)


def detect_ffmpeg() -> str | None:
    """Return the path to ffmpeg on PATH if available."""
    return shutil.which("ffmpeg")


def detect_js_runtimes() -> dict[str, dict[str, str | None]]:
    """Return JS runtime configuration recognized by yt-dlp."""
    runtimes: dict[str, dict[str, str | None]] = {}
    if shutil.which("deno"):
        runtimes["deno"] = {"path": None}
    node_path = shutil.which("node")
    if node_path:
        runtimes["node"] = {"path": None}
    quickjs_path = shutil.which("qjs")  # the only one available on Android
    if quickjs_path:
        runtimes["quickjs"] = {"path": quickjs_path}
    return runtimes


def is_audio_format(fmt: str) -> bool:
    """Return True if the target format is audio-only."""
    return fmt.lower().strip() in AUDIO_FORMATS


def _apply_cookies(
    ydl_opts: dict[str, Any], cookies_text: str | None, cookies_from_browser: str | None
) -> None:
    # A fresh in-memory copy, so yt-dlp never rewrites the user's cookies file.
    if cookies_text is not None:
        ydl_opts["cookiefile"] = io.StringIO(cookies_text)
    if cookies_from_browser:
        ydl_opts["cookiesfrombrowser"] = (cookies_from_browser,)


def _collect_heights_from_info(info: dict[str, Any] | None, heights: set[int]) -> None:
    if not info:
        return
    if "entries" in info and info["entries"]:
        for entry in info["entries"]:
            if isinstance(entry, dict):
                _collect_heights_from_info(entry, heights)
        return

    for fmt in info.get("formats", []) or []:
        height = fmt.get("height")
        if isinstance(height, int) and height > 0:
            heights.add(height)


def get_available_qualities(
    urls: list[str],
    allow_playlist: bool = False,
    cookies_text: str | None = None,
    cookies_from_browser: str | None = None,
) -> list[int]:
    """Inspect URLs and return available video heights sorted descending."""
    all_heights: set[int] = set()
    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": not allow_playlist,
        "no_color": True,
        "logger": _YDLLogger(None),
    }
    js_runtimes = detect_js_runtimes()
    if js_runtimes:
        ydl_opts["js_runtimes"] = js_runtimes

    for url in urls:
        clean_url = url.strip()
        if not clean_url:
            continue
        _apply_cookies(ydl_opts, cookies_text, cookies_from_browser)
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(clean_url, download=False)
            _collect_heights_from_info(info, all_heights)
        except Exception:
            continue

    return sorted(all_heights, reverse=True)


def build_ydl_opts(
    options: DownloadOptions,
    *,
    fallback: bool = False,
    log_cb: LogCallback | None = None,
    progress_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
    postprocessor_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
) -> dict[str, Any]:
    """Build a yt-dlp options dictionary from DownloadOptions."""
    fmt = options.media_format.lower().strip()
    if fmt not in ALL_FORMATS:
        raise ValueError(f"Formato no soportado: {options.media_format}")

    # Long titles would exceed the Windows path limit.
    template = options.filename_template.replace("%(title)s", "%(title).150B")
    outtmpl = str(options.output_dir / template)
    ydl_opts: dict[str, Any] = {
        "outtmpl": outtmpl,
        "noplaylist": not options.allow_playlist,
        "no_color": True,
        "logger": _YDLLogger(log_cb),
    }

    js_runtimes = detect_js_runtimes()
    if js_runtimes:
        ydl_opts["js_runtimes"] = js_runtimes
    if options.playlist_items:
        ydl_opts["playlist_items"] = options.playlist_items
    if options.format_sort:
        ydl_opts["format_sort"] = list(options.format_sort)
    _apply_cookies(ydl_opts, options.cookies_text, options.cookies_from_browser)

    if progress_hooks:
        ydl_opts["progress_hooks"] = progress_hooks
    if postprocessor_hooks:
        ydl_opts["postprocessor_hooks"] = postprocessor_hooks

    postprocessors: list[dict[str, Any]] = []

    if is_audio_format(fmt):
        ydl_opts["format"] = "bestaudio/best"
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": fmt,
                "preferredquality": options.audio_quality,
            }
        )
        if options.embed_metadata:
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
        if options.embed_thumbnail:
            if fmt == "wav":
                if log_cb:
                    log_cb(
                        "warning",
                        "WAV no soporta carátula incrustada; se omitirá la miniatura.",
                    )
            else:
                ydl_opts["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail"})
    else:
        quality = options.video_quality.lower().strip()
        if quality == "best":
            ydl_opts["format"] = "best" if fallback else "bestvideo+bestaudio/best"
        else:
            # Vertical videos have heights such as 1920 or 640.
            if not (quality.isascii() and quality.isdigit() and int(quality) > 0):
                raise ValueError(f"Calidad de video no soportada: {options.video_quality}")
            # "<=?" also accepts formats that do not declare a height (e.g. Imgur MP4).
            ydl_opts["format"] = (
                f"best[height<=?{quality}]"
                if fallback
                else f"bestvideo[height<={quality}]+bestaudio/best[height<=?{quality}]"
            )

        if not fallback:
            ydl_opts["merge_output_format"] = fmt

        if options.embed_metadata:
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})

        if options.embed_thumbnail and fmt in ("mp4", "mkv"):
            ydl_opts["writethumbnail"] = True
            postprocessors.append({"key": "EmbedThumbnail"})
        elif options.embed_thumbnail and fmt == "webm" and log_cb:
            log_cb(
                "warning",
                "WEBM no soporta miniatura incrustada; se omitirá la miniatura.",
            )

        if options.download_subtitles:
            langs = [s.strip() for s in options.subtitle_langs.split(",") if s.strip()]
            ydl_opts["writesubtitles"] = True
            ydl_opts["writeautomaticsub"] = True
            if langs:
                ydl_opts["subtitleslangs"] = langs
            if fmt in ("mp4", "mkv"):
                ydl_opts["embedsubtitles"] = True

    if postprocessors:
        ydl_opts["postprocessors"] = postprocessors

    return ydl_opts


def _resolve_output_filepath(
    ydl: yt_dlp.YoutubeDL,
    info: dict[str, Any] | None,
    last_filepath: str | None,
    target_fmt: str,
) -> str | None:
    if last_filepath and Path(last_filepath).exists():
        return last_filepath
    if not info:
        return last_filepath
    if "entries" in info and info["entries"]:
        return str(Path(ydl.params["outtmpl"]["default"]).parent)
    prepared = Path(ydl.prepare_filename(info))
    if is_audio_format(target_fmt):
        candidate = prepared.with_suffix(f".{target_fmt}")
        if candidate.exists():
            return str(candidate)
    if prepared.exists():
        return str(prepared)
    return str(prepared.with_suffix(f".{target_fmt}")) if is_audio_format(target_fmt) else str(prepared)


def download_media(
    options: DownloadOptions,
    progress_cb: ProgressCallback | None = None,
    log_cb: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> list[DownloadResult]:
    """Download all URLs according to options and return per-URL results."""
    clean_urls = [u.strip() for u in options.urls if u.strip()]
    if not clean_urls:
        raise ValueError("Debes proporcionar al menos una URL.")

    fmt = options.media_format.lower().strip()
    ffmpeg_path = detect_ffmpeg()
    needs_ffmpeg = (
        is_audio_format(fmt)
        or options.embed_metadata
        or options.embed_thumbnail
        or options.download_subtitles
    )
    if needs_ffmpeg and not ffmpeg_path:
        raise RuntimeError(
            "No se encontró 'ffmpeg' en PATH. Es requerido para convertir audio o incrustar metadatos/miniaturas."
        )
    if not is_audio_format(fmt) and not ffmpeg_path and log_cb:
        log_cb(
            "warning",
            "No se encontró 'ffmpeg' en PATH; algunas combinaciones de video+audio podrían usar el método alterno.",
        )

    options.output_dir.mkdir(parents=True, exist_ok=True)
    results: list[DownloadResult] = []
    total = len(clean_urls)

    for idx, url in enumerate(clean_urls, start=1):
        if cancel_event and cancel_event.is_set():
            results.append(
                DownloadResult(url=url, success=False, error="Cancelado por el usuario.")
            )
            continue

        last_filepath: list[str | None] = [None]

        def _progress_hook(d: dict[str, Any]) -> None:
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("Descarga cancelada por el usuario.")
            if not progress_cb:
                return
            status = d.get("status", "")
            downloaded = d.get("downloaded_bytes") or 0
            total_bytes = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            percent: float | None = None
            if total_bytes > 0:
                percent = min(100.0, max(0.0, (downloaded / total_bytes) * 100.0))
            elif status == "finished":
                percent = 100.0

            progress_cb(
                {
                    "index": idx,
                    "total": total,
                    "url": url,
                    "status": status,
                    "percent": percent,
                    "speed": d.get("speed"),
                    "eta": d.get("eta"),
                    "filename": d.get("filename"),
                }
            )

        def _postprocessor_hook(d: dict[str, Any]) -> None:
            if cancel_event and cancel_event.is_set():
                raise DownloadCancelledError("Descarga cancelada por el usuario.")
            pp_status = d.get("status")
            if pp_status == "started" and progress_cb:
                progress_cb(
                    {
                        "index": idx,
                        "total": total,
                        "url": url,
                        "status": "postprocessing",
                        "percent": 100.0,
                        "speed": None,
                        "eta": None,
                        "filename": d.get("postprocessor"),
                    }
                )
            elif pp_status == "finished":
                info_dict = d.get("info_dict") or {}
                fp = info_dict.get("filepath")
                if fp:
                    last_filepath[0] = fp

        if log_cb:
            log_cb("info", f"[{idx}/{total}] Procesando: {url}")

        preferred_opts = build_ydl_opts(
            options,
            fallback=False,
            log_cb=log_cb,
            progress_hooks=[_progress_hook],
            postprocessor_hooks=[_postprocessor_hook],
        )

        try:
            with yt_dlp.YoutubeDL(preferred_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                filepath = _resolve_output_filepath(ydl, info, last_filepath[0], fmt)
                title = info.get("title") if isinstance(info, dict) else None
            results.append(
                DownloadResult(
                    url=url,
                    success=True,
                    title=title,
                    filepath=filepath,
                )
            )
            if log_cb:
                log_cb("success", f"Completado [{idx}/{total}]: {filepath or title or url}")
        except DownloadCancelledError as exc:
            results.append(DownloadResult(url=url, success=False, error=str(exc)))
            if log_cb:
                log_cb("warning", f"Cancelado [{idx}/{total}]: {url}")
        except DownloadError as exc:
            if is_audio_format(fmt):
                results.append(DownloadResult(url=url, success=False, error=str(exc)))
                if log_cb:
                    log_cb("error", f"Error [{idx}/{total}]: {exc}")
                continue

            if log_cb:
                log_cb(
                    "warning",
                    "No se pudo combinar video+audio; intentando método alterno...",
                )
            fallback_opts = build_ydl_opts(
                options,
                fallback=True,
                log_cb=log_cb,
                progress_hooks=[_progress_hook],
                postprocessor_hooks=[_postprocessor_hook],
            )
            try:
                with yt_dlp.YoutubeDL(fallback_opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    filepath = _resolve_output_filepath(ydl, info, last_filepath[0], fmt)
                    title = info.get("title") if isinstance(info, dict) else None
                results.append(
                    DownloadResult(
                        url=url,
                        success=True,
                        title=title,
                        filepath=filepath,
                    )
                )
                if log_cb:
                    log_cb(
                        "success",
                        f"Completado (método alterno) [{idx}/{total}]: {filepath or title or url}",
                    )
            except DownloadCancelledError as cancel_exc:
                results.append(
                    DownloadResult(url=url, success=False, error=str(cancel_exc))
                )
            except Exception as fallback_exc:
                results.append(
                    DownloadResult(url=url, success=False, error=str(fallback_exc))
                )
                if log_cb:
                    log_cb("error", f"Error [{idx}/{total}]: {fallback_exc}")
        except Exception as exc:
            results.append(DownloadResult(url=url, success=False, error=str(exc)))
            if log_cb:
                log_cb("error", f"Error [{idx}/{total}]: {exc}")

    return results
