"""Use cases: analyze a link and download one of its choices."""

from __future__ import annotations

import gc
import os
import re
import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from engine import sources
from engine.core import (
    DownloadCancelledError,
    DownloadOptions,
    DownloadResult,
    LogCallback,
    ProgressCallback,
    download_media,
)
from engine.media import (
    AnalysisError,
    DownloadChoice,
    MediaAnalysis,
    MediaItem,
    MediaKind,
    clean_message,
    has_still_media,
    merge_probes,
)
from engine.sources import CookieSource, DownloadFailed

DEFAULT_TEMPLATE = "%(title)s.%(ext)s"
PLAYLIST_TEMPLATE = "%(playlist_index)03d - %(title).120B.%(ext)s"
MAX_NAME_LENGTH = 120
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
}
# Partial files and unmerged per-format streams such as "title.f137.mp4".
_INTERMEDIATE = re.compile(
    r"(\.part(-Frag\d+)?|\.ytdl|\.temp\.\w+|\.f(\d+|hls|dash|http)[\w=-]*\.\w+)$", re.IGNORECASE
)
_SUBTITLES = {".vtt", ".srt", ".ass"}


@dataclass
class UniversalOptions:
    video_format: str = "mp4"
    audio_quality: str = "0"
    embed_metadata: bool = False
    embed_thumbnail: bool = False
    download_subtitles: bool = False
    subtitle_langs: str = "es,en"
    filename_template: str = DEFAULT_TEMPLATE
    cookies: CookieSource = CookieSource()
    format_sort: tuple[str, ...] = ()  # preference between formats of the same choice


def normalize_url(url: str) -> str:
    text = (url or "").strip()
    invalid = AnalysisError("El link no es válido. Usa una dirección web http:// o https://.")
    if not text or any(c.isspace() for c in text):
        raise invalid
    # "host:8080/path" is not a scheme; "mailto:x" and "file:..." are.
    if "://" not in text and not re.match(r"^[a-zA-Z][\w+.-]*:(?!\d)", text):
        text = "https://" + text.lstrip("/")
    parts = urlsplit(text)
    host = parts.hostname or ""
    if parts.scheme.lower() not in ("http", "https") or not ("." in host or host == "localhost"):
        raise invalid
    return text


def analyze_url(
    url: str,
    *,
    cookies: CookieSource | None = None,
    allow_playlist: bool = False,
    log_cb: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> MediaAnalysis:
    """Inspect a link and return the download options that exist for it."""
    url = normalize_url(url)
    cookies = cookies or CookieSource()
    if cookies.kind == "file":
        try:
            cookies.read_text()
        except OSError as exc:
            raise AnalysisError(f"No se pudo leer el archivo de cookies: {cookies.path}") from exc
    if log_cb:
        log_cb("info", f"Analizando: {url}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        ytdl_future = pool.submit(
            sources.probe_ytdl, url, cookies, allow_playlist, log_cb, cancel_event)
        gallery_future = pool.submit(sources.probe_gallery, url, cookies)
        ytdl, gallery = ytdl_future.result(), gallery_future.result()

    opengraph = None
    ytdl_needs_help = not ytdl.items and not gallery.items or ytdl.extractor == "generic"
    if not has_still_media(gallery) and ytdl_needs_help:
        opengraph = sources.probe_opengraph(url)

    analysis = merge_probes(ytdl, gallery, opengraph, url=url)
    if log_cb and analysis.truncated:
        log_cb(
            "warning",
            "La lista es muy larga y se descargará completa; revisa el espacio disponible."
            if analysis.is_playlist
            else f"La galería es muy larga: solo se incluyen los primeros {analysis.count} archivos.",
        )
    return analysis


# --- File names -----------------------------------------------------------


def safe_name(name: str, max_length: int = MAX_NAME_LENGTH) -> str:
    """Return a Windows-safe file name, keeping its extension."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "")
    name = " ".join(name.split()).strip(" .")
    stem, ext = os.path.splitext(name)
    if len(ext) > 10 or " " in ext:
        stem, ext = name, ""
    stem = stem[: max_length - len(ext)].rstrip(" .") or "descarga"
    if stem.split(".")[0].strip().upper() in _RESERVED_NAMES:
        stem = f"_{stem}"
    return stem + ext


def _numbered(name: str, tail: str, number: int) -> str:
    return f"{name}{tail}" if number == 1 else f"{name} ({number}){tail}"


def _move_group(files: list[tuple[Path, str]], folder: Path, stem: str) -> list[Path]:
    """Move files sharing a stem, choosing one number that is free for all of them."""
    folder.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        targets = [folder / _numbered(stem, tail, number) for _, tail in files]
        if not any(t.exists() for t in targets):
            break
        number += 1
    for (source, _), target in zip(files, targets):
        # On Windows rename never replaces an existing file.
        os.rename(source, target)
    return targets


def move_unique(source: Path, folder: Path, name: str | None = None) -> Path:
    """Move a file into folder without ever overwriting anything."""
    stem, ext = os.path.splitext(safe_name(name or source.name))
    return _move_group([(source, ext)], folder, stem)[0]


def _new_folder(parent: Path, name: str) -> Path:
    base = safe_name(name, 60).replace(".", "_")
    number = 1
    while True:
        folder = parent / _numbered(base, "", number)
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            number += 1


def _finished_files(folder: Path) -> list[Path]:
    return sorted(
        p for p in folder.rglob("*") if p.is_file() and not _INTERMEDIATE.search(p.name)
    )


def _publish(files: list[Path], root: Path, destination: Path) -> list[Path]:
    """Move staged files to destination, keeping sidecars next to their media."""
    groups: dict[tuple[Path, str], list[tuple[Path, str]]] = {}
    media_stems = {(f.parent, f.stem) for f in files if f.suffix.lower() not in _SUBTITLES}
    for file in files:
        stem = file.stem
        if file.suffix.lower() in _SUBTITLES:
            shorter = Path(stem).stem
            if (file.parent, shorter) in media_stems:
                stem = shorter
        groups.setdefault((file.parent, stem), []).append((file, file.name[len(stem):]))
    moved: list[Path] = []
    for (parent, stem), group in groups.items():
        folder = destination
        for part in parent.relative_to(root).parts[1:]:  # parts[0] is the per-item folder
            folder /= safe_name(part)
        longest_tail = max(len(tail) for _, tail in group)
        clean = safe_name(stem + ".x", MAX_NAME_LENGTH - longest_tail + 2)[:-2]
        moved += _move_group(group, folder, clean)
    return moved


# --- Download -------------------------------------------------------------


class _Job:
    def __init__(
        self,
        analysis: MediaAnalysis,
        choice: DownloadChoice,
        options: UniversalOptions,
        progress_cb: ProgressCallback | None,
        log_cb: LogCallback | None,
        cancel_event: threading.Event | None,
    ) -> None:
        self.analysis = analysis
        self.choice = choice
        self.options = options
        self.progress_cb = progress_cb
        self.log_cb = log_cb
        self.cancel_event = cancel_event
        self.position = 1
        self.total = len(choice.items)

    def check_cancel(self) -> None:
        if self.cancel_event and self.cancel_event.is_set():
            raise DownloadCancelledError("Descarga cancelada por el usuario.")

    def progress(self, info: dict[str, Any]) -> None:
        if self.progress_cb:
            if not self.analysis.is_playlist:
                info = {**info, "index": self.position, "total": self.total}
            self.progress_cb({"url": self.analysis.url, **info})

    def log(self, level: str, message: str) -> None:
        if self.log_cb:
            self.log_cb(level, clean_message(message))

    def run_ytdl(
        self, url: str, folder: Path, media_format: str, quality: str,
        *, playlist_items: str | None = None, extras: bool = True,
    ) -> None:
        options = self.options
        template = options.filename_template
        if self.analysis.is_playlist and template == DEFAULT_TEMPLATE:
            template = PLAYLIST_TEMPLATE
        ytdl_options = DownloadOptions(
            urls=[url],
            output_dir=folder,
            media_format=media_format,
            video_quality=quality,
            audio_quality=options.audio_quality,
            allow_playlist=self.analysis.is_playlist or playlist_items is not None,
            embed_metadata=extras and options.embed_metadata,
            embed_thumbnail=extras and options.embed_thumbnail,
            download_subtitles=extras and options.download_subtitles,
            subtitle_langs=options.subtitle_langs,
            filename_template=template,
            playlist_items=playlist_items,
            cookies_text=options.cookies.read_text(),
            cookies_from_browser="firefox" if options.cookies.kind == "firefox" else None,
            format_sort=options.format_sort,
            info=self.analysis.info if url == self.analysis.url and playlist_items is None else None,
        )
        result = download_media(
            ytdl_options, progress_cb=self.progress, log_cb=self.log, cancel_event=self.cancel_event
        )[0]
        self.check_cancel()
        if not result.success:
            raise DownloadFailed(clean_message(result.error or "No se pudo descargar."))

    def convert(self, source: Path, target: str) -> Path:
        self.progress({"status": "postprocessing", "percent": 100.0, "speed": None,
                       "eta": None, "filename": target})
        destination = source.with_name(f"{source.stem}.{target}")
        if destination == source:
            destination = source.with_name(f"{source.stem} converted.{target}")
        sources.convert_with_ffmpeg(
            source, target, destination, self.cancel_event, self.options.audio_quality
        )
        source.unlink()
        if destination.stem.endswith(" converted"):
            os.rename(destination, source)
            return source
        return destination

    def item_stem(self, index: int) -> str:
        item = self.analysis.items[index]
        # Only gallery files are numbered; other sources offer forms of one content.
        if len(self.analysis.items) == 1 or self.analysis.engine != "gallery":
            return safe_name(item.title or self.analysis.title, 100).replace(".", "_")
        base = safe_name(self.analysis.title, 50).replace(".", "_")
        return f"{base} - {index + 1:02d}"

    def fetch_item(self, index: int, folder: Path) -> None:
        item = self.analysis.items[index]
        choice = self.choice
        if choice.id == "thumbnail":
            if not item.thumbnail:
                raise DownloadFailed("Este contenido no tiene miniatura.")
            thumbnail = MediaItem(MediaKind.IMAGE, url=item.thumbnail)
            sources.download_file(
                thumbnail, folder, self.progress, self.cancel_event, self.item_stem(index)
            )
        elif item.engine == "ytdl":
            self.fetch_with_ytdl(index, item, folder)
        else:
            self.fetch_direct(index, item, folder)

    def fetch_with_ytdl(self, index: int, item: MediaItem, folder: Path) -> None:
        choice = self.choice
        url = item.url or self.analysis.url
        items = str(item.playlist_index) if item.playlist_index and not item.url else None
        if choice.kind is MediaKind.AUDIO and choice.target != "original":
            self.run_ytdl(url, folder, choice.target, "best", playlist_items=items)
        elif choice.target == "gif":
            self.run_ytdl(url, folder, "mp4", "720", playlist_items=items, extras=False)
            for source in _finished_files(folder):
                self.convert(source, "gif")
        else:
            try:
                self.run_ytdl(url, folder, self.options.video_format, choice.quality,
                              playlist_items=items)
            except DownloadFailed:
                if not item.fallback:
                    raise
                direct = replace(item, url=item.fallback[0], fallback=item.fallback[1:])
                sources.download_file(
                    direct, folder, self.progress, self.cancel_event, self.item_stem(index)
                )

    def fetch_direct(self, index: int, item: MediaItem, folder: Path) -> None:
        source = sources.download_file(
            item, folder, self.progress, self.cancel_event, self.item_stem(index)
        )
        target = self.choice.target
        ext = source.suffix.lstrip(".").lower()
        if target != "original" and ext != target and not (target == "jpg" and ext == "jpeg"):
            self.convert(source, target)


def download_choice(
    analysis: MediaAnalysis,
    choice: DownloadChoice,
    output_dir: Path,
    options: UniversalOptions | None = None,
    progress_cb: ProgressCallback | None = None,
    log_cb: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> DownloadResult:
    """Download one choice through a private staging folder; never overwrites files."""
    job = _Job(analysis, choice, options or UniversalOptions(), progress_cb, log_cb, cancel_event)
    result = DownloadResult(url=analysis.url, success=False, title=analysis.title)
    staging: Path | None = None
    failures: list[str] = []
    try:
        output_dir = Path(output_dir).expanduser()
        output_dir.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".ytdl-", dir=output_dir))
        if analysis.is_playlist:
            folder = staging / "0"
            folder.mkdir()
            media_format = choice.target if choice.kind is MediaKind.AUDIO else job.options.video_format
            try:
                job.run_ytdl(analysis.url, folder, media_format, choice.quality)
            except DownloadFailed as exc:
                failures.append(str(exc))
        else:
            for position, index in enumerate(choice.items, start=1):
                job.check_cancel()
                job.position = position
                folder = staging / str(position)
                folder.mkdir()
                try:
                    job.fetch_item(index, folder)
                except (DownloadFailed, RuntimeError, OSError, ValueError) as exc:
                    failures.append(clean_message(str(exc)))
                    job.log("error", f"Elemento {index + 1}: {exc}")
                    shutil.rmtree(folder, ignore_errors=True)
        job.check_cancel()

        files = _finished_files(staging)
        if files:
            destination = output_dir
            gallery = not analysis.is_playlist and len(choice.items) > 1
            if gallery:
                destination = _new_folder(output_dir, analysis.title)
            moved = _publish(files, staging, destination)
            # Media first, so filepath never points at a subtitle sidecar.
            moved.sort(key=lambda p: p.suffix.lower() in _SUBTITLES)
            result.filepaths = [str(p) for p in moved]
            result.filepath = str(destination) if gallery else result.filepaths[0]
        if failures and analysis.is_playlist:
            result.error = (
                f"La lista no se completó ({len(result.filepaths)} archivo(s) guardado(s)): "
                f"{failures[0]}"
            )
        elif failures and len(choice.items) > 1:
            result.error = (
                f"Fallaron {len(failures)} de {len(choice.items)} archivos; "
                f"se guardaron {len(result.filepaths)}."
            )
        elif failures:
            result.error = failures[0]
        elif not files:
            result.error = "No se generó ningún archivo."
        else:
            result.success = True
    except DownloadCancelledError as exc:
        result.error = str(exc)
    except (OSError, RuntimeError, ValueError) as exc:
        result.error = clean_message(f"No se pudo guardar la descarga: {exc}")
    finally:
        if staging is not None:
            gc.collect()  # closes files left open by a cancelled download, which Windows keeps
            shutil.rmtree(staging, ignore_errors=True)
    if result.success:
        job.log("success", f"Completado: {result.filepath}")
    else:
        job.log("error", result.error or "Error desconocido.")
    return result


def pick_choice(
    analysis: MediaAnalysis, media_format: str | None = None, quality: str = "best"
) -> DownloadChoice:
    """Choose an option for non-interactive use from the requested format and quality.

    Raises AnalysisError when the requested format does not exist for this link.
    """
    recommended = analysis.recommended
    if media_format:
        wanted = {
            "original": [recommended.id] if recommended.target == "original"
            else ["all-original", "image-original", "video-best"],
            "jpg": ["all-jpg", "image-jpg", "image-original"],
            "png": ["all-png", "image-png", "image-original"],
            "gif": ["gif", "all-original"],
        }[media_format]
        for choice_id in wanted:
            choice = analysis.choice(choice_id)
            if choice is None:
                continue
            exts = {analysis.items[i].ext for i in choice.items}
            if choice_id in ("image-original", "all-original") and media_format != "original":
                accepted = {"jpg", "jpeg"} if media_format == "jpg" else {media_format}
                if not exts <= accepted:
                    continue
            return choice
        if media_format == "original" and recommended.kind is MediaKind.VIDEO:
            return recommended
        raise AnalysisError(f"Este link no ofrece el formato «{media_format}». Usa --list.")

    if quality == "best":
        return recommended
    if analysis.is_playlist and recommended.kind is MediaKind.VIDEO:
        return replace(recommended, quality=quality)
    heights = [c for c in analysis.choices if c.id.startswith("video-") and c.quality.isdigit()]
    if recommended.id.startswith("video-") and heights:
        # Choices are sorted by height, highest first.
        return next((c for c in heights if int(c.quality) <= int(quality)), heights[-1])
    return recommended
