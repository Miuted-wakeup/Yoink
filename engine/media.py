"""Pure domain of the universal downloader: media items, download choices and merge rules.

No I/O and no extractor libraries are used here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Sequence
from urllib.parse import urlsplit

AUDIO_CHOICE_FORMATS: tuple[str, ...] = ("mp3", "m4a", "wav", "flac", "opus")
MAX_GIF_SECONDS = 60

IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff", "avif", "heic"})
VIDEO_EXTENSIONS = frozenset({"mp4", "mkv", "webm", "mov", "m4v", "avi", "flv", "ts", "3gp"})
AUDIO_EXTENSIONS = frozenset({"mp3", "m4a", "wav", "flac", "opus", "ogg", "aac"})


class MediaKind(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"
    IMAGE = "image"
    GIF = "gif"


@dataclass
class MediaItem:
    kind: MediaKind
    title: str = ""
    ext: str = ""
    width: int | None = None
    height: int | None = None
    duration: float | None = None
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    fallback: list[str] = field(default_factory=list)
    session: Any = field(default=None, repr=False, compare=False)
    engine: str = "direct"
    playlist_index: int | None = None
    heights: dict[int, int | None] = field(default_factory=dict)
    widths: dict[int, int] = field(default_factory=dict)
    has_audio: bool | None = None
    thumbnail: str | None = None
    # Address and headers of light versions that play without being downloaded, the best one first.
    preview: list[tuple[str, dict[str, str]]] = field(default_factory=list, repr=False)


@dataclass(frozen=True)
class DownloadChoice:
    id: str
    kind: MediaKind
    label: str
    detail: str = ""
    target: str = "original"
    quality: str = "best"
    items: tuple[int, ...] = (0,)
    recommended: bool = False


@dataclass
class ProbeResult:
    """What one source (yt-dlp, gallery-dl or OpenGraph) found for a link."""

    source: str
    items: list[MediaItem] = field(default_factory=list)
    title: str = ""
    site: str = ""
    extractor: str = ""
    is_playlist: bool = False
    truncated: bool = False
    count: int = 0
    error: str | None = None
    info: dict[str, Any] | None = None  # lets yt-dlp download without asking the site again


@dataclass
class MediaAnalysis:
    url: str
    site: str
    title: str
    engine: str
    items: list[MediaItem]
    choices: list[DownloadChoice]
    truncated: bool = False
    is_playlist: bool = False
    count: int = 0
    info: dict[str, Any] | None = None

    @property
    def recommended(self) -> DownloadChoice:
        return next(c for c in self.choices if c.recommended)

    def choice(self, choice_id: str) -> DownloadChoice | None:
        return next((c for c in self.choices if c.id == choice_id), None)


def cover(analysis: MediaAnalysis) -> tuple[str, dict[str, str]] | None:
    """Address and headers of a picture that shows what a link has, if there is one."""
    for item in analysis.items:
        if item.thumbnail:
            return item.thumbnail, item.headers
    first = analysis.items[0]
    if first.kind in (MediaKind.IMAGE, MediaKind.GIF) and first.url:
        return first.url, first.headers
    return None


def sample(analysis: MediaAnalysis) -> MediaItem | None:
    """What can be seen or heard of a link before downloading it: the recommended part or, if the
    site gives no address for it, the first one that has it."""
    order = [*(analysis.items[index] for index in analysis.recommended.items), *analysis.items]
    return next((item for item in order if item.preview or item.url and item.engine == "direct"), None)


@dataclass
class DownloadResult:
    url: str
    success: bool
    title: str | None = None
    filepath: str | None = None
    error: str | None = None
    filepaths: list[str] = field(default_factory=list)


class AnalysisError(Exception):
    """`blocked` means that the site rejects this network; `causes` are the raw extractor errors."""

    def __init__(
        self, message: str, needs_login: bool = False, blocked: bool = False, causes: Sequence[str] = ()
    ) -> None:
        super().__init__(message)
        self.needs_login = needs_login
        self.blocked = blocked
        self.causes = list(causes)


def classify_kind(ext: str, hint: str = "") -> MediaKind | None:
    """Map an extension and an extractor type hint to a kind; None if not media."""
    ext = (ext or "").lower()
    hint = (hint or "").lower()
    if hint == "animated_gif" or ext == "gif":
        return MediaKind.GIF
    if ext in VIDEO_EXTENSIONS:
        return MediaKind.VIDEO
    if ext in IMAGE_EXTENSIONS:
        return MediaKind.IMAGE
    if ext in AUDIO_EXTENSIONS:
        return MediaKind.AUDIO
    if hint == "video":
        return MediaKind.VIDEO
    if not ext or hint in {"photo", "image"}:
        return MediaKind.IMAGE
    return None


def format_size(size: int | None) -> str:
    if not size or size <= 0:
        return ""
    if size >= 1024**3:
        return f"{size / 1024**3:.1f} GB"
    if size >= 1024**2:
        return f"{size / 1024**2:.1f} MB"
    return f"{max(1, round(size / 1024))} KB"


def format_duration(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return ""
    minutes, secs = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _detail(*parts: str) -> str:
    return " · ".join(p for p in parts if p)


def _resolution(width: int | None, height: int | None) -> str:
    return f"{width}x{height}" if width and height else ""


def _ext_name(ext: str) -> str:
    return ext.upper() if ext else "formato original"


def _video_choices(item: MediaItem, index: int) -> list[DownloadChoice]:
    items = (index,)
    duration = format_duration(item.duration)
    choices: list[DownloadChoice] = []
    if item.engine == "ytdl" and item.heights:
        for height in sorted(item.heights, reverse=True):
            size = format_size(item.heights[height])
            choices.append(
                DownloadChoice(
                    f"video-{height}",
                    MediaKind.VIDEO,
                    f"Video MP4 · {height}p",
                    _detail(
                        _resolution(item.widths.get(height), height),
                        f"~{size}" if size else "",
                        duration,
                    ),
                    target="mp4",
                    quality=str(height),
                    items=items,
                )
            )
    else:
        ytdl = item.engine == "ytdl"
        label = "Video MP4 · mejor calidad" if ytdl else f"Video {_ext_name(item.ext)} original"
        choices.append(
            DownloadChoice(
                "video-best",
                MediaKind.VIDEO,
                label,
                _detail(_resolution(item.width, item.height), duration),
                target="mp4" if ytdl else "original",
                items=items,
            )
        )
    if item.has_audio is not False:
        for fmt in AUDIO_CHOICE_FORMATS:
            choices.append(
                DownloadChoice(
                    f"audio-{fmt}",
                    MediaKind.AUDIO,
                    f"Solo audio {fmt.upper()}",
                    duration,
                    target=fmt,
                    items=items,
                )
            )
    if item.duration is None or item.duration <= MAX_GIF_SECONDS:
        choices.append(
            DownloadChoice("gif", MediaKind.GIF, "GIF animado", duration, target="gif", items=items)
        )
    if item.thumbnail:
        choices.append(
            DownloadChoice(
                "thumbnail", MediaKind.IMAGE, "Miniatura (imagen)", target="original", items=items
            )
        )
    return choices


def _image_choices(item: MediaItem, index: int) -> list[DownloadChoice]:
    items = (index,)
    size = _resolution(item.width, item.height)
    choices = [
        DownloadChoice(
            "image-original",
            MediaKind.IMAGE,
            f"Imagen original ({_ext_name(item.ext)})",
            size,
            items=items,
        )
    ]
    if item.ext not in ("jpg", "jpeg"):
        choices.append(
            DownloadChoice("image-jpg", MediaKind.IMAGE, "Imagen JPG", size, "jpg", items=items)
        )
    if item.ext != "png":
        choices.append(
            DownloadChoice("image-png", MediaKind.IMAGE, "Imagen PNG", size, "png", items=items)
        )
    return choices


def _gif_choices(item: MediaItem, index: int) -> list[DownloadChoice]:
    items = (index,)
    size = _resolution(item.width, item.height)
    if item.ext == "gif":
        return [
            DownloadChoice("gif", MediaKind.GIF, "GIF original", size, items=items),
            DownloadChoice("video-best", MediaKind.VIDEO, "Video MP4", size, "mp4", items=items),
        ]
    return [
        DownloadChoice("gif", MediaKind.GIF, "GIF animado", size, "gif", items=items),
        DownloadChoice("video-best", MediaKind.VIDEO, "Video MP4 original", size, items=items),
    ]


def _single_choices(item: MediaItem, index: int = 0) -> list[DownloadChoice]:
    if item.kind is MediaKind.IMAGE:
        return _image_choices(item, index)
    if item.kind is MediaKind.GIF:
        return _gif_choices(item, index)
    if item.kind is MediaKind.AUDIO:
        return [
            DownloadChoice(
                f"audio-{fmt}",
                MediaKind.AUDIO,
                f"Audio {fmt.upper()}",
                format_duration(item.duration),
                target=fmt,
                items=(index,),
            )
            for fmt in AUDIO_CHOICE_FORMATS
        ]
    return _video_choices(item, index)


def _playlist_choices(
    items: Sequence[MediaItem], count: int, truncated: bool = False
) -> list[DownloadChoice]:
    every = tuple(range(len(items)))
    # A truncated listing without a declared total only gives a lower bound.
    at_least = truncated and count <= len(items)
    total = f"{count} elementos o más" if at_least else f"{count} elementos"
    choices = [
        DownloadChoice(
            f"all-{quality}",
            MediaKind.VIDEO,
            "Toda la lista en video · mejor calidad"
            if quality == "best"
            else f"Toda la lista en video · hasta {quality}p",
            total,
            target="mp4",
            quality=quality,
            items=every,
        )
        for quality in ("best", "1080", "720")
    ]
    choices += [
        DownloadChoice(
            f"all-{fmt}",
            MediaKind.AUDIO,
            f"Toda la lista en audio {fmt.upper()}",
            total,
            target=fmt,
            items=every,
        )
        for fmt in ("mp3", "m4a")
    ]
    return choices


def _gallery_choices(items: Sequence[MediaItem]) -> list[DownloadChoice]:
    every = tuple(range(len(items)))
    images = tuple(i for i, item in enumerate(items) if item.kind is MediaKind.IMAGE)
    choices = [
        DownloadChoice(
            "all-original",
            MediaKind.IMAGE if len(images) == len(items) else items[0].kind,
            f"Todo el contenido ({len(items)} archivos, originales)",
            items=every,
        )
    ]
    if images:
        for fmt in ("jpg", "png"):
            choices.append(
                DownloadChoice(
                    f"all-{fmt}",
                    MediaKind.IMAGE,
                    f"Todas las imágenes en {fmt.upper()}",
                    f"{len(images)} archivos",
                    target=fmt,
                    items=images,
                )
            )
    names = {
        MediaKind.IMAGE: "Imagen",
        MediaKind.VIDEO: "Video",
        MediaKind.GIF: "GIF",
        MediaKind.AUDIO: "Audio",
    }
    for index, item in enumerate(items):
        choices.append(
            DownloadChoice(
                f"item-{index + 1}-original",
                item.kind,
                f"{names[item.kind]} {index + 1} ({_ext_name(item.ext)})",
                _detail(_resolution(item.width, item.height), format_duration(item.duration)),
                items=(index,),
            )
        )
    return choices


def _representation_choices(items: Sequence[MediaItem]) -> list[DownloadChoice]:
    """Items that are alternative forms of one content (e.g. GIF and MP4 of a page)."""
    order = {MediaKind.GIF: 0, MediaKind.VIDEO: 1, MediaKind.AUDIO: 2, MediaKind.IMAGE: 3}
    choices: list[DownloadChoice] = []
    seen: set[str] = set()
    has_video = any(item.kind is MediaKind.VIDEO for item in items)
    for index in sorted(range(len(items)), key=lambda i: order[items[i].kind]):
        for choice in _single_choices(items[index], index):
            # A real video beats one converted from the GIF.
            converted = items[index].kind is MediaKind.GIF and choice.kind is MediaKind.VIDEO
            if choice.id not in seen and not (has_video and converted):
                seen.add(choice.id)
                choices.append(choice)
    return choices


def build_choices(
    items: Sequence[MediaItem],
    *,
    is_playlist: bool = False,
    count: int = 0,
    alternatives: bool = False,
    truncated: bool = False,
) -> list[DownloadChoice]:
    """Build the download options for the items; the first one is the recommended."""
    if not items:
        return []
    if is_playlist:
        choices = _playlist_choices(items, count or len(items), truncated)
    elif len(items) == 1:
        choices = _single_choices(items[0])
    elif alternatives:
        choices = _representation_choices(items)
    else:
        choices = _gallery_choices(items)

    recommended = 0
    # An animated_gif delivered as mp4 is what the user saw as a GIF.
    for position, choice in enumerate(choices):
        if choice.id == "gif" and items[choice.items[0]].kind is MediaKind.GIF:
            if len(choice.items) == 1 and (len(items) == 1 or alternatives):
                recommended = position
                break
    return [
        DownloadChoice(**{**choice.__dict__, "recommended": position == recommended})
        for position, choice in enumerate(choices)
    ]


_NOISE = re.compile(r"[;,.]?\s*please report this issue.*", re.IGNORECASE | re.DOTALL)
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def clean_message(message: str) -> str:
    """Strip tracebacks, colour codes and yt-dlp bug-report boilerplate."""
    text = _ANSI.sub("", str(message or ""))
    text = text.split("Traceback (most recent call last)")[0]
    text = _NOISE.sub("", text).strip()
    return text[:400]


_LOGIN = re.compile(
    r"\b401\b|\b403\b|log[\s-]?in|sign[\s-]?in|private|blocked|cookies|authenticat|authoriz"
    r"|authrequired|challenge|registered users",
    re.IGNORECASE,
)
_BOT_CHECK = re.compile(r"confirm you.re not a bot", re.IGNORECASE)
_NOT_FOUND = re.compile(r"\b404\b|\b410\b|not ?found|does not exist|removed|unavailable", re.IGNORECASE)
_NETWORK = re.compile(r"getaddrinfo|timed? ?out|connection|resolve host|network is unreachable", re.IGNORECASE)

LOGIN_MESSAGE = (
    "El sitio requiere una sesión para ver este contenido (inicio de sesión, contenido privado "
    "o acceso bloqueado). Selecciona un archivo cookies.txt o Firefox en «Sesión» "
    "(en la consola: --cookies o --cookies-from-browser firefox)."
)

BLOCKED_MESSAGE = (
    "YouTube bloqueó por ahora esta conexión y pide una sesión. Prueba con otra red o sin VPN, "
    "espera unas horas, o selecciona un archivo cookies.txt o Firefox en «Sesión» "
    "(en la consola: --cookies o --cookies-from-browser firefox)."
)


def is_bot_check(error: str | None) -> bool:
    """Whether YouTube asks for a session because of the network and not because of the video."""
    return bool(_BOT_CHECK.search(error or ""))


def needs_login(errors: Sequence[str]) -> bool:
    return any(_LOGIN.search(e) for e in errors)


def explain_failure(errors: Sequence[str]) -> AnalysisError:
    """Turn raw extractor errors into one clear Spanish explanation."""
    blocked, login = any(map(is_bot_check, errors)), needs_login(errors)
    if blocked:
        message = BLOCKED_MESSAGE
    elif login:
        message = LOGIN_MESSAGE
    elif any(_NOT_FOUND.search(e) for e in errors):
        message = "El contenido no existe o ya no está disponible. Revisa el link."
    elif any(_NETWORK.search(e) for e in errors):
        message = "No se pudo conectar con el sitio. Revisa tu conexión e intenta de nuevo."
    else:
        message = (
            "No se encontró contenido descargable en este link. Comprueba que apunte a una "
            "publicación con video, imagen o GIF; si el sitio cambió, actualiza los extractores."
        )
    return AnalysisError(message, blocked or login, blocked, errors)


def _has_media(probe: ProbeResult | None) -> bool:
    return probe is not None and bool(probe.items)


def has_still_media(probe: ProbeResult | None) -> bool:
    return probe is not None and any(
        i.kind in (MediaKind.IMAGE, MediaKind.GIF) for i in probe.items
    )


def merge_probes(
    ytdl: ProbeResult | None,
    gallery: ProbeResult | None,
    opengraph: ProbeResult | None,
    url: str = "",
) -> MediaAnalysis:
    """Decide which source describes the link best and build its choices."""
    errors = [p.error for p in (ytdl, gallery, opengraph) if p is not None and p.error]
    alternatives = False

    if has_still_media(gallery):
        chosen, items = gallery, list(gallery.items)
    elif _has_media(ytdl):
        chosen, items = ytdl, list(ytdl.items)
        if ytdl.extractor == "generic" and len(items) == 1 and _has_media(opengraph):
            video = items[0]
            extra = [
                i
                for i in opengraph.items
                if i.kind is MediaKind.GIF
                or (i.kind is MediaKind.IMAGE and i.url != video.thumbnail)
            ]
            if any(i.kind is MediaKind.GIF for i in extra):
                video.has_audio = False
                video.thumbnail = None
                extra = [i for i in extra if i.kind is MediaKind.GIF]
            items += extra[:1]
            alternatives = len(items) > 1
    elif _has_media(gallery):
        chosen, items = gallery, list(gallery.items)
    elif _has_media(opengraph):
        # A login wall or a missing post still has a preview image (often the site logo).
        preview_only = all(i.kind is MediaKind.IMAGE for i in opengraph.items)
        earlier = [p.error for p in (ytdl, gallery) if p is not None and p.error]
        if preview_only and (needs_login(earlier) or any(_NOT_FOUND.search(e) for e in earlier)):
            raise explain_failure(earlier)
        chosen, items = opengraph, list(opengraph.items)
        alternatives = len(items) > 1
    else:
        raise explain_failure(errors)

    playlist = chosen.is_playlist
    count = chosen.count or len(items)
    title = chosen.title or next((i.title for i in items if i.title), "") or "Sin título"
    site = chosen.site or chosen.source
    if chosen.extractor == "generic":
        host = urlsplit(url).hostname or ""
        site = host.removeprefix("www.") or site
    return MediaAnalysis(
        url=url,
        site=site,
        title=title,
        engine=chosen.source,
        items=items,
        choices=build_choices(
            items,
            is_playlist=playlist,
            count=count,
            alternatives=alternatives,
            truncated=chosen.truncated,
        ),
        truncated=chosen.truncated,
        is_playlist=playlist,
        count=count,
        info=chosen.info,
    )
