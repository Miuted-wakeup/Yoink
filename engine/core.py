from __future__ import annotations

import copy
import io
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.utils import YoutubeDLError

from engine.media import is_bot_check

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

# YouTube rejects some requests at random and accepts the same one a little later. Asking often
# makes it reject more, so the pauses are few and grow.
BLOCK_PAUSES: tuple[int, ...] = (4, 10, 20, 40)
BLOCK_NOTICE = "YouTube está ocupado; reintento en {} s…"
# The links of an analysis expire after about six hours.
ANALYSIS_LIFE = 2 * 3600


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
    info: dict[str, Any] | None = None  # what yt-dlp already found for the only link of `urls`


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


def is_youtube(url: str) -> bool:
    host = (urlsplit(url if "://" in url else f"https://{url}").hostname or "").lower()
    return any(host == site or host.endswith(f".{site}")
               for site in ("youtube.com", "youtu.be", "youtube-nocookie.com"))


def light_first(url: str) -> bool:
    """Whether to try YouTube without JavaScript and without a session before anything else.

    QuickJS needs tens of seconds to solve the challenge of YouTube, and public videos offer
    the same qualities without it.
    """
    return is_youtube(url) and set(detect_js_runtimes()) == {"quickjs"}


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
    light: bool = False,
    hls: bool = False,
    log_cb: LogCallback | None = None,
    progress_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
    postprocessor_hooks: list[Callable[[dict[str, Any]], None]] | None = None,
) -> dict[str, Any]:
    """Build a yt-dlp options dictionary from DownloadOptions.

    `fallback` avoids merging, `light` avoids JavaScript and cookies, and `hls` only accepts
    formats made of fragments.
    """
    fmt = options.media_format.lower().strip()
    if fmt not in ALL_FORMATS:
        raise ValueError(f"Formato no soportado: {options.media_format}")

    # Long titles would exceed the Windows path limit.
    template = options.filename_template.replace("%(title)s", "%(title).150B")
    ydl_opts: dict[str, Any] = {
        "outtmpl": template,
        # Also holds the files that test a format; the working folder is read-only on Android.
        "paths": {"home": str(options.output_dir)},
        "noplaylist": not options.allow_playlist,
        "no_color": True,
        "logger": _YDLLogger(log_cb),
    }

    js_runtimes = {} if light else detect_js_runtimes()
    if js_runtimes or light:
        ydl_opts["js_runtimes"] = js_runtimes
    if options.playlist_items:
        ydl_opts["playlist_items"] = options.playlist_items
    if options.format_sort:
        ydl_opts["format_sort"] = list(options.format_sort)
    if not light:
        _apply_cookies(ydl_opts, options.cookies_text, options.cookies_from_browser)
    if any(is_youtube(url) for url in options.urls):
        # YouTube lists links that it then rejects with a 403: try each one before choosing it.
        ydl_opts["check_formats"] = "selected"
        ydl_opts["concurrent_fragment_downloads"] = 4
    only = "[protocol^=m3u8]" if hls else ""

    if progress_hooks:
        ydl_opts["progress_hooks"] = progress_hooks
    if postprocessor_hooks:
        ydl_opts["postprocessor_hooks"] = postprocessor_hooks

    postprocessors: list[dict[str, Any]] = []

    if is_audio_format(fmt):
        ydl_opts["format"] = f"bestaudio{only}/best{only}"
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
            ydl_opts["format"] = (
                "best" if fallback else f"bestvideo{only}+bestaudio{only}/best{only}"
            )
        else:
            # Vertical videos have heights such as 1920 or 640.
            if not (quality.isascii() and quality.isdigit() and int(quality) > 0):
                raise ValueError(f"Calidad de video no soportada: {options.video_quality}")
            # "<=?" also accepts formats that do not declare a height (e.g. Imgur MP4).
            ydl_opts["format"] = (
                f"best[height<=?{quality}]"
                if fallback
                else f"bestvideo[height<={quality}]{only}+bestaudio{only}/best[height<=?{quality}]{only}"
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
        return ydl.params["paths"]["home"]
    prepared = Path(ydl.prepare_filename(info))
    if is_audio_format(target_fmt):
        candidate = prepared.with_suffix(f".{target_fmt}")
        if candidate.exists():
            return str(candidate)
    if prepared.exists():
        return str(prepared)
    return str(prepared.with_suffix(f".{target_fmt}")) if is_audio_format(target_fmt) else str(prepared)


def _attempts(
    url: str, fmt: str, has_ffmpeg: bool, saved: bool = False
) -> list[tuple[dict[str, bool], str]]:
    """Ways of downloading a link, in order, each with the message that announces it.

    `saved` starts with the links of the analysis, without asking the site again.
    """
    attempts: list[tuple[dict[str, bool], str]] = [({"saved": True}, "")] if saved else []
    light = light_first(url)
    if is_youtube(url):
        fragments = "YouTube rechazó la descarga; intentando por fragmentos..."
        if saved:
            attempts.append(({"saved": True, "hls": True}, fragments))
        attempts += [
            ({"light": light}, "Pidiendo el video otra vez a YouTube..." if saved else ""),
            ({"light": light, "hls": True}, fragments),
        ]
        if light:
            attempts.append(({}, "Intentando el método completo de YouTube; puede tardar un poco..."))
    else:
        attempts.append(({}, "Pidiendo el contenido otra vez al sitio..." if saved else ""))
    if not is_audio_format(fmt) and not (is_youtube(url) and has_ffmpeg):
        attempts.append((
            {"fallback": True}, "No se pudo combinar video+audio; intentando método alterno..."))
    return attempts


_NO_FFMPEG = "ffmpeg is not installed"  # yt-dlp says it too when the program does not start


def _main_error(url: str, errors: list[str]) -> str:
    """Error that explains a failed download: a missing format is only a consequence."""
    if _NO_FFMPEG in errors[-1]:
        return "El programa ffmpeg no funciona en este equipo, y sin él no se pueden unir video y audio."
    causes = [e for e in errors if "Requested format is not available" not in e]
    if is_youtube(url) and (not causes or "HTTP Error 403" in causes[-1]):
        return "YouTube rechazó la descarga. Espera unos minutos y vuelve a intentarlo."
    return (causes or errors)[-1]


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

        def _fetch(saved: bool = False, **attempt: bool) -> tuple[str | None, str | None]:
            """Download once and return the title and the path of the file."""
            last_filepath[0] = None
            ydl_opts = build_ydl_opts(
                options,
                **attempt,
                log_cb=log_cb,
                progress_hooks=[_progress_hook],
                postprocessor_hooks=[_postprocessor_hook],
            )
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                if saved:
                    info = ydl.process_ie_result(copy.deepcopy(options.info), download=True)
                else:
                    info = ydl.extract_info(url, download=True)
                filepath = _resolve_output_filepath(ydl, info, last_filepath[0], fmt)
                return info.get("title") if isinstance(info, dict) else None, filepath

        pauses = iter(BLOCK_PAUSES)
        has_session = options.cookies_text is not None or bool(options.cookies_from_browser)

        def _fetch_patiently(attempt: dict[str, bool]) -> tuple[str | None, str | None]:
            while True:
                try:
                    return _fetch(**attempt)
                except YoutubeDLError as exc:
                    # A session is what YouTube asks for: use it instead of waiting.
                    wait = is_bot_check(str(exc)) and not (attempt.get("light") and has_session)
                    pause = next(pauses, None) if wait else None
                    if pause is None:
                        raise
                    if log_cb:
                        log_cb("warning", BLOCK_NOTICE.format(pause))
                    if (cancel_event or threading.Event()).wait(pause):
                        raise DownloadCancelledError("Descarga cancelada por el usuario.") from exc

        info = options.info
        saved = info is not None and time.time() - (info.get("epoch") or 0) < ANALYSIS_LIFE
        attempts = _attempts(url, fmt, bool(ffmpeg_path), saved)
        errors: list[str] = []
        while attempts:
            attempt, note = attempts.pop(0)
            if errors and log_cb:
                log_cb("warning", note)
            try:
                title, filepath = _fetch_patiently(attempt)
            except DownloadCancelledError as exc:
                results.append(DownloadResult(url=url, success=False, error=str(exc)))
                if log_cb:
                    log_cb("warning", f"Cancelado [{idx}/{total}]: {url}")
                break
            except Exception as exc:
                errors.append(str(exc))
                if log_cb:
                    log_cb("error", f"Error [{idx}/{total}], intento {len(errors)}: {exc}")
                if is_bot_check(str(exc)):  # fragments need the request that was just rejected
                    attempts = [a for a in attempts if not a[0].get("hls")]
                if isinstance(exc, YoutubeDLError) and attempts and not (ffmpeg_path and _NO_FFMPEG in str(exc)):
                    continue
                results.append(DownloadResult(url=url, success=False, error=_main_error(url, errors)))
                break
            results.append(DownloadResult(url=url, success=True, title=title, filepath=filepath))
            if log_cb:
                log_cb("success", f"Completado [{idx}/{total}]: {filepath or title or url}")
            break

    return results
