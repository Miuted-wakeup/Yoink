"""Adapters: yt-dlp, gallery-dl and OpenGraph probes, HTTP download and ffmpeg conversion."""

from __future__ import annotations

import io
import itertools
import logging
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

import requests
import yt_dlp

from engine.core import (
    BLOCK_NOTICE,
    BLOCK_PAUSES,
    FFMPEG_HELP,
    DownloadCancelledError,
    LogCallback,
    ProgressCallback,
    _YDLLogger,
    detect_ffmpeg,
    detect_js_runtimes,
    is_youtube,
    light_first,
)
from engine.media import (
    AUDIO_EXTENSIONS,
    IMAGE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    MediaItem,
    MediaKind,
    ProbeResult,
    classify_kind,
    clean_message,
    is_bot_check,
)
from engine.options import CookieSource

COVER_LIMIT = 8_000_000  # bytes
PREVIEW_SIDE = 480  # pixels of the shorter side: enough to know what a video is
PREVIEW_RATE = 128  # kbps of a preview that is only sound
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0 Safari/537.36"
)
PLAYLIST_LIMIT = 200
GALLERY_LIMIT = 100
_GALLERY_QUEUE_LIMIT = 20
_GALLERY_MESSAGE_LIMIT = 1000
_HTML_LIMIT = 2 * 1024 * 1024
_MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS | AUDIO_EXTENSIONS | {"gif"}

_gallery_lock = threading.Lock()


class DownloadFailed(Exception):
    """A direct download or conversion that could not produce a valid file."""


def url_extension(url: str) -> str:
    parts = urlsplit(url)
    suffix = Path(unquote(parts.path)).suffix.lstrip(".").lower()
    if suffix in _MEDIA_EXTENSIONS:
        return suffix
    wanted = (parse_qs(parts.query).get("format") or [""])[0].lower()
    return wanted if wanted in _MEDIA_EXTENSIONS else ""


def _is_http(url: str) -> bool:
    return urlsplit(url).scheme.lower() in ("http", "https")


def _number(value: Any) -> int | None:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


# --- yt-dlp ---------------------------------------------------------------


def _format_bytes(fmt: dict[str, Any], duration: float | None) -> int | None:
    size = _number(fmt.get("filesize")) or _number(fmt.get("filesize_approx"))
    if size:
        return size
    bitrate = fmt.get("tbr")
    if bitrate and duration:
        return int(bitrate * 1000 / 8 * duration)
    return None


def _preview(info: dict[str, Any], audio_only: bool, silent: bool) -> list[tuple[str, dict[str, str]]]:
    """Addresses and headers of light versions of what yt-dlp found.

    Each has picture and sound in one file, or is a list of pieces (HLS), which phones can read.
    The best qualities come in two separate streams, so they are of no use here.
    """

    def in_pieces(fmt: dict[str, Any]) -> bool:
        return str(fmt.get("protocol") or "").startswith("m3u8")

    def whole(fmt: dict[str, Any]) -> bool:
        if fmt.get("ext") in ("mhtml", "flv", "f4m") or (fmt.get("vcodec") == "none") != audio_only:
            return False
        return silent or fmt.get("acodec") != "none"

    def distance(fmt: dict[str, Any]) -> float:
        """How far it is from the size that is enough."""
        if audio_only:
            value, wanted = _number(fmt.get("abr")) or _number(fmt.get("tbr")), PREVIEW_RATE
        else:
            sides = [side for side in map(_number, (fmt.get("width"), fmt.get("height"))) if side]
            value, wanted = min(sides, default=None), PREVIEW_SIDE
        return abs(math.log(value / wanted)) if value else 0

    formats = [fmt for fmt in info.get("formats") or [info]
               if _is_http(fmt.get("url") or "") and not fmt.get("has_drm")
               and (in_pieces(fmt) or fmt.get("protocol") in (None, "http", "https"))]
    ready = sorted(filter(whole, formats), key=distance)
    # A single file opens sooner than the pieces. The last one names picture and sound apart.
    chosen = [(fmt, fmt["url"]) for fmt in (
        next((fmt for fmt in ready if not in_pieces(fmt)), None), next(filter(in_pieces, ready), None)) if fmt]
    chosen += [(fmt, fmt["manifest_url"]) for fmt in formats if in_pieces(fmt) and _is_http(fmt.get("manifest_url") or "")][:1]
    return [(url, {name: value for name, value in (fmt.get("http_headers") or info.get("http_headers") or {}).items()
                   if name != "Accept-Encoding"}) for fmt, url in chosen]


def ytdl_item(info: dict[str, Any], playlist_index: int | None = None) -> MediaItem | None:
    """Convert one fully extracted yt-dlp info dict into a media item."""
    formats = info.get("formats") or []
    ext = (info.get("ext") or "").lower()
    if not formats and not info.get("url"):
        return None
    duration = info.get("duration")
    audio_only = bool(formats) and all(f.get("vcodec") == "none" for f in formats)
    if audio_only or (not formats and ext in AUDIO_EXTENSIONS):
        kind = MediaKind.AUDIO
    else:
        kind = MediaKind.VIDEO

    heights: dict[int, int | None] = {}
    widths: dict[int, int] = {}
    audio_sizes = [
        _format_bytes(f, duration)
        for f in formats
        if f.get("vcodec") == "none" and f.get("acodec") != "none"
    ]
    audio_size = max((s for s in audio_sizes if s), default=0)
    for fmt in formats:
        height = _number(fmt.get("height"))
        if not height or fmt.get("vcodec") == "none" or fmt.get("ext") in ("mhtml", "gif"):
            continue
        size = _format_bytes(fmt, duration)
        if size and fmt.get("acodec") == "none":
            size += audio_size
        heights[height] = max(heights.get(height) or 0, size or 0) or None
        width = _number(fmt.get("width"))
        if width:
            widths[height] = width

    if formats:
        has_audio = any(f.get("acodec") != "none" for f in formats)
    else:
        has_audio = None if info.get("acodec") != "none" else False
    thumbnail = info.get("thumbnail")
    return MediaItem(
        kind=kind,
        title=info.get("title") or "",
        ext=ext,
        width=_number(info.get("width")),
        height=_number(info.get("height")),
        duration=duration,
        engine="ytdl",
        playlist_index=playlist_index,
        heights=heights,
        widths=widths,
        has_audio=has_audio,
        thumbnail=thumbnail if thumbnail and _is_http(thumbnail) else None,
        preview=_preview(info, kind is MediaKind.AUDIO, has_audio is False),
    )


def ytdl_result(info: dict[str, Any]) -> ProbeResult:
    result = ProbeResult(
        source="ytdl",
        title=info.get("title") or "",
        site=info.get("extractor_key") or info.get("extractor") or "",
        extractor=str(info.get("extractor") or "").lower(),
    )
    if "entries" not in info:
        item = ytdl_item(info)
        result.items = [item] if item else []
    else:
        entries = [e for e in itertools.islice(info["entries"] or [], PLAYLIST_LIMIT) if e]
        if any(e.get("_type") in ("url", "url_transparent") for e in entries):
            result.is_playlist = True
            result.items = [
                MediaItem(MediaKind.VIDEO, title=e.get("title") or "", engine="ytdl",
                          playlist_index=position)
                for position, e in enumerate(entries, start=1)
            ]
            result.truncated = (_number(info.get("playlist_count")) or 0) > len(entries) or (
                len(entries) >= PLAYLIST_LIMIT
            )
        else:
            for position, entry in enumerate(entries, start=1):
                item = ytdl_item(entry, _number(entry.get("playlist_index")) or position)
                if item:
                    result.items.append(item)
    result.count = len(result.items)
    if result.is_playlist:
        # Only the first entries are listed, but the whole playlist is downloaded.
        result.count = max(result.count, _number(info.get("playlist_count")) or 0)
    if not result.items:
        result.error = "yt-dlp: no media found"
    return result


def probe_ytdl(
    url: str,
    cookies: CookieSource,
    allow_playlist: bool,
    log_cb: LogCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ProbeResult:
    pauses = iter(BLOCK_PAUSES)
    cancelled = cancel_event or threading.Event()

    def ask(source: CookieSource, runtimes: dict[str, Any], patient: bool = True) -> ProbeResult:
        while True:
            result = _probe_ytdl(url, source, allow_playlist, runtimes)
            pause = next(pauses, None) if patient and is_bot_check(result.error) else None
            if pause is None:
                return result
            if log_cb:
                log_cb("warning", BLOCK_NOTICE.format(pause))
            if cancelled.wait(pause):
                return result

    if light_first(url):
        # A session is what YouTube asks for: use it instead of waiting.
        result = ask(CookieSource(), {}, patient=cookies.kind == "none")
        if result.items or cancelled.is_set():
            return result
    return ask(cookies, detect_js_runtimes())


def _probe_ytdl(
    url: str, cookies: CookieSource, allow_playlist: bool, runtimes: dict[str, Any]
) -> ProbeResult:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": not allow_playlist,
        "extract_flat": "in_playlist",
        "playlistend": PLAYLIST_LIMIT,
        "socket_timeout": 20,
        "no_color": True,
        "logger": _YDLLogger(None),
        "js_runtimes": runtimes,
    }
    try:
        text = cookies.read_text()
        if text is not None:
            opts["cookiefile"] = io.StringIO(text)
        if cookies.kind == "firefox":
            opts["cookiesfrombrowser"] = ("firefox",)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        if not info:
            return ProbeResult(source="ytdl", error="yt-dlp: no information")
        result = ytdl_result(info)
        for where, headers in (one for item in result.items for one in item.preview):
            if cookie := ydl.cookiejar.get_cookie_header(where):
                headers["Cookie"] = cookie  # some sites only serve who visited the page
        if is_youtube(url) and "entries" not in info:
            result.info = ydl.sanitize_info(info, remove_private_keys=True)
        return result
    except Exception as exc:
        return ProbeResult(source="ytdl", error=clean_message(f"{type(exc).__name__}: {exc}"))


# --- gallery-dl -----------------------------------------------------------


def gallery_item(url: str, data: dict[str, Any], session: Any = None) -> MediaItem | None:
    """Convert one gallery-dl file message into a media item."""
    engine = "direct"
    if url.startswith("text:"):
        return None
    if url.startswith("ytdl:"):
        url, engine = url[5:], "ytdl"
    if not _is_http(url):
        return None
    ext = str(data.get("extension") or "").lower() or url_extension(url)
    if engine == "ytdl" and ext not in _MEDIA_EXTENSIONS:
        ext = "mp4"
    kind = classify_kind(ext, str(data.get("type") or ""))
    if kind is None:
        return None
    try:
        fallback = [u for u in itertools.islice(data.get("_fallback") or (), 5) if _is_http(u)]
    except Exception:
        fallback = []
    title = data.get("title") or data.get("content") or data.get("description") or data.get("filename")
    title = " ".join(re.sub(r"https?://\S+", "", str(title or "")).split())[:100]
    return MediaItem(
        kind=kind,
        title=title,
        ext=ext,
        width=_number(data.get("width")),
        height=_number(data.get("height")),
        duration=data.get("duration") or None,
        url=url,
        headers=dict(data.get("_http_headers") or {}),
        fallback=fallback,
        session=session,
        engine=engine,
    )


def _collect_gallery(extr: Any, result: ProbeResult, follow: bool, budget: list[int]) -> None:
    from gallery_dl import extractor

    extr.initialize()
    queued = 0
    for message in extr:
        budget[0] -= 1
        if budget[0] < 0 or len(result.items) >= GALLERY_LIMIT:
            result.truncated = True
            return
        kind = message[0]
        if kind == 3:
            item = gallery_item(message[1], message[-1], extr.session)
            if item:
                result.items.append(item)
        elif kind == 6 and follow:
            queued += 1
            if queued > _GALLERY_QUEUE_LIMIT:
                result.truncated = True
                return
            child_url = message[1]
            child_class = message[-1].get("_extractor")
            child = child_class.from_url(child_url) if child_class else extractor.find(child_url)
            if child is not None:
                _collect_gallery(child, result, False, budget)


def _gallery_error(exc: Exception) -> str:
    status = getattr(exc, "status", None)
    status_text = f" {status}" if status else ""
    return clean_message(f"{type(exc).__name__}{status_text}: {exc}")


def probe_gallery(url: str, cookies: CookieSource) -> ProbeResult:
    result = ProbeResult(source="gallery")
    try:
        from gallery_dl import config, extractor

        root = logging.getLogger()
        if not root.handlers:
            # gallery-dl logs through logging; keep its raw messages off the console.
            root.addHandler(logging.NullHandler())
        with _gallery_lock:
            path = str(Path(cookies.path).expanduser()) if cookies.path else None
            source = {"file": path, "firefox": ["firefox"]}.get(cookies.kind)
            config.set(("extractor",), "timeout", 15)
            config.set(("extractor",), "retries", 1)
            config.set(("extractor",), "cookies-update", False)
            config.set(("extractor",), "cookies", source)
            try:
                extr = extractor.find(url)
                if extr is None:
                    result.error = "gallery-dl: unsupported URL"
                    return result
                result.site = str(extr.category).capitalize()
                if extr.category == "directlink":  # a file on its own: its address says more
                    result.site = urlsplit(url).hostname or result.site
                _collect_gallery(extr, result, True, [_GALLERY_MESSAGE_LIMIT])
            finally:
                config.set(("extractor",), "cookies", None)
    except Exception as exc:
        result.error = _gallery_error(exc)
    result.count = len(result.items)
    result.title = next((i.title for i in result.items if i.title), "")
    if not result.items and not result.error:
        result.error = "gallery-dl: no media found"
    return result


def fetch_cover(url: str, headers: dict[str, str], limit: int = COVER_LIMIT) -> bytes:
    """The picture that `engine.media.cover` found; nothing if it is too large for a small one."""
    headers = {"User-Agent": USER_AGENT, **headers}
    with requests.get(url, headers=headers, timeout=10, stream=True) as answer:
        answer.raise_for_status()
        data = answer.raw.read(limit + 1, decode_content=True)
    return data if len(data) <= limit else b""


def address(item: MediaItem) -> tuple[str, dict[str, str]]:
    """Where `engine.media.sample` can be seen, with what its site asks for."""
    for where, headers in item.preview[:-1]:  # YouTube gives some addresses that it rejects later
        try:
            with requests.get(where, headers={**headers, "Range": "bytes=0-1"}, stream=True, timeout=8) as answer:
                if answer.ok:
                    return where, headers
        except requests.RequestException:
            pass
    if item.preview:
        return item.preview[-1]
    session = item.session or requests.Session()
    headers = item.headers if item.session else {"User-Agent": USER_AGENT, **item.headers}
    request = session.prepare_request(requests.Request("GET", item.url, headers=headers))
    return request.url, {name: value for name, value in request.headers.items()
                         if name.lower() not in ("accept-encoding", "connection")}


# --- OpenGraph ------------------------------------------------------------


class _MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: list[tuple[str, str]] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        if tag != "meta":
            return
        values = dict(attrs)
        key = (values.get("property") or values.get("name") or "").lower()
        content = values.get("content")
        if key and content:
            self.meta.append((key, content.strip()))

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data


def parse_opengraph(html: str, base_url: str) -> ProbeResult:
    parser = _MetaParser()
    parser.feed(html)
    images: list[dict[str, str]] = []
    videos: list[dict[str, str]] = []
    title = ""
    site = ""
    for key, content in parser.meta:
        if key == "og:title":
            title = title or content
        elif key == "og:site_name":
            site = content
        for prefix, found in (("og:image", images), ("og:video", videos), ("twitter:image", images)):
            if key in (prefix, f"{prefix}:url", f"{prefix}:secure_url", f"{prefix}:src"):
                found.append({"url": urljoin(base_url, content)})
            elif key.startswith(f"{prefix}:") and found:
                found[-1].setdefault(key.rsplit(":", 1)[1], content)

    title = " ".join((title or parser.title).split())[:120]
    result = ProbeResult(source="opengraph", title=title, site=site or urlsplit(base_url).hostname or "")

    def ext_of(entry: dict[str, str]) -> str:
        subtype = entry.get("type", "").partition("/")[2].lower().replace("jpeg", "jpg")
        return url_extension(entry["url"]) or (subtype if subtype in _MEDIA_EXTENSIONS else "")

    def make(entry: dict[str, str], kind: MediaKind, ext: str) -> MediaItem:
        return MediaItem(
            kind=kind,
            title=title,
            ext=ext,
            width=_number(entry.get("width")),
            height=_number(entry.get("height")),
            url=entry["url"],
        )

    images = [i for i in images if _is_http(i["url"])]
    if images:
        best = next((i for i in images if ext_of(i) == "gif"), images[0])
        ext = ext_of(best)
        result.items.append(make(best, MediaKind.GIF if ext == "gif" else MediaKind.IMAGE, ext or "jpg"))
    for entry in videos:
        ext = ext_of(entry)
        if _is_http(entry["url"]) and ext in VIDEO_EXTENSIONS:
            result.items.append(make(entry, MediaKind.VIDEO, ext))
            break
    result.count = len(result.items)
    if not result.items:
        result.error = "OpenGraph: no media tags"
    return result


class _HttpOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_http(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def probe_opengraph(url: str) -> ProbeResult:
    """Read the page meta tags. urllib is used because some sites reject requests with 403."""
    if not _is_http(url):
        return ProbeResult(source="opengraph", error="OpenGraph: unsupported scheme")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        },
    )
    try:
        opener = urllib.request.build_opener(_HttpOnlyRedirect)
        with opener.open(request, timeout=15) as response:
            final_url = response.geturl()
            content_type = response.headers.get_content_type()
            main = content_type.partition("/")[0]
            if main in ("image", "video", "audio"):
                ext = url_extension(final_url) or CONTENT_TYPE_EXTENSIONS.get(content_type, "")
                kind = classify_kind(ext, "video" if main == "video" else "")
                if kind is None:
                    return ProbeResult(source="opengraph", error="OpenGraph: unsupported media")
                title = Path(unquote(urlsplit(final_url).path)).stem[:100]
                item = MediaItem(kind=kind, title=title, ext=ext, url=final_url)
                return ProbeResult(
                    source="opengraph", items=[item], title=title,
                    site=urlsplit(final_url).hostname or "", count=1,
                )
            raw = response.read(_HTML_LIMIT)
            charset = response.headers.get_content_charset() or "utf-8"
        try:
            html = raw.decode(charset, errors="replace")
        except LookupError:
            html = raw.decode("utf-8", errors="replace")
        return parse_opengraph(html, final_url)
    except urllib.error.HTTPError as exc:
        return ProbeResult(source="opengraph", error=f"OpenGraph HTTP {exc.code}")
    except Exception as exc:
        return ProbeResult(source="opengraph", error=clean_message(f"OpenGraph: {exc}"))


# --- HTTP download --------------------------------------------------------

CONTENT_TYPE_EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/avif": "avif",
    "video/mp4": "mp4",
    "video/webm": "webm",
    "video/quicktime": "mov",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/flac": "flac",
}
_SAME_CONTAINER = ({"jpg", "jpeg"}, {"mp4", "m4v", "m4a"}, {"ogg", "opus"})


def _fixed_extension(current: str, content_type: str, sniffed: str | None = None) -> str:
    actual = sniffed or CONTENT_TYPE_EXTENSIONS.get(content_type.split(";")[0].strip().lower())
    if not actual or actual == current:
        return current or "bin"
    if any(actual in group and current in group for group in _SAME_CONTAINER):
        return current
    return actual


def _sniffed_extension(path: Path, kind: MediaKind) -> str | None:
    """Identify common containers by their first bytes; some servers mislabel files."""
    with open(path, "rb") as handle:
        head = handle.read(16)
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand == b"qt  ":
            return "mov"
        if brand in (b"M4A ", b"M4B "):
            return "m4a"
        if brand[:3] in (b"iso", b"mp4", b"avc", b"dby", b"M4V"):
            return "m4a" if kind is MediaKind.AUDIO else "mp4"
    return None


def _fetch(
    url: str,
    item: MediaItem,
    part: Path,
    progress: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> str:
    """Stream one URL into part and return its Content-Type."""
    session = item.session or requests.Session()
    headers = {"Accept-Encoding": "identity", **item.headers}
    if item.session is None:
        headers.setdefault("User-Agent", USER_AGENT)
    with session.get(url, headers=headers, stream=True, timeout=(15, 30)) as response:
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "")
        if content_type.lower().startswith(("text/html", "application/xhtml")):
            raise DownloadFailed("El servidor devolvió una página web en lugar del archivo.")
        encoded = response.headers.get("Content-Encoding", "identity") != "identity"
        total = 0 if encoded else _number(response.headers.get("Content-Length")) or 0
        done = 0
        started = time.monotonic()
        with open(part, "wb") as handle:
            for chunk in response.iter_content(64 * 1024):
                if cancel_event and cancel_event.is_set():
                    raise DownloadCancelledError("Descarga cancelada por el usuario.")
                handle.write(chunk)
                done += len(chunk)
                if progress:
                    speed = done / max(time.monotonic() - started, 0.001)
                    progress(
                        {
                            "status": "downloading",
                            "percent": min(100.0, done * 100 / total) if total else None,
                            "speed": speed,
                            "eta": (total - done) / speed if total else None,
                            "filename": part.stem,
                        }
                    )
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("Descarga cancelada por el usuario.")
        if not done or (total and done != total):
            raise DownloadFailed("La descarga llegó incompleta.")
        return content_type


def download_file(
    item: MediaItem,
    dest_dir: Path,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    stem: str = "file",
) -> Path:
    """Download the item (trying its fallbacks) into dest_dir and return the file path."""
    part = Path(dest_dir) / f"{stem}.part"
    error = "No hay una dirección descargable."
    for url in [u for u in (item.url, *item.fallback) if u and _is_http(u)]:
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelledError("Descarga cancelada por el usuario.")
        try:
            content_type = _fetch(url, item, part, progress, cancel_event)
        except DownloadCancelledError:
            part.unlink(missing_ok=True)
            raise
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            error = f"El servidor respondió con el error HTTP {status}."
        except requests.RequestException:
            error = "Falló la conexión durante la descarga."
        except (DownloadFailed, OSError) as exc:
            error = str(exc)
        else:
            current = url_extension(url) if url != item.url else item.ext or url_extension(url)
            actual = _sniffed_extension(part, item.kind)
            extension = _fixed_extension(current, content_type, actual)
            target = part.with_name(f"{stem}.{extension}")
            os.replace(part, target)
            return target
        part.unlink(missing_ok=True)
    raise DownloadFailed(error)


# --- ffmpeg ---------------------------------------------------------------

_AUDIO_CODECS = {
    "mp3": ["-c:a", "libmp3lame"],
    "m4a": ["-c:a", "aac"],
    "wav": ["-c:a", "pcm_s16le"],
    "flac": ["-c:a", "flac"],
    "opus": ["-c:a", "libopus"],
}


def _ffmpeg_arguments(target: str, audio_quality: str) -> list[str]:
    if target == "jpg":
        flatten = (
            "[0:v]format=rgba,split[fg][bg];"
            "[bg]drawbox=color=white:t=fill:replace=1[white];"
            "[white][fg]overlay=format=auto,format=yuvj420p"
        )
        return ["-filter_complex", flatten, "-frames:v", "1", "-q:v", "2"]
    if target == "png":
        return ["-frames:v", "1"]
    if target == "gif":
        palette = (
            "fps=15,scale='min(480,iw)':-2:flags=lanczos,split[a][b];"
            "[a]palettegen[p];[b][p]paletteuse"
        )
        return ["-filter_complex", palette, "-loop", "0"]
    if target == "mp4":
        return [
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        ]
    codec = _AUDIO_CODECS.get(target)
    if codec is None:
        raise DownloadFailed(f"Conversión no soportada: {target}")
    arguments = ["-vn", *codec]
    if target in ("mp3", "m4a", "opus"):
        if audio_quality != "0":
            arguments += ["-b:a", f"{audio_quality}k"]
        elif target == "mp3":
            arguments += ["-q:a", "0"]
        else:
            arguments += ["-b:a", "192k"]
    return arguments


def convert_with_ffmpeg(
    source: Path,
    target: str,
    destination: Path,
    cancel_event: threading.Event | None = None,
    audio_quality: str = "0",
) -> Path:
    ffmpeg = detect_ffmpeg()
    if not ffmpeg:
        raise DownloadFailed(f"Falta ffmpeg, que convierte este archivo. {FFMPEG_HELP}")
    command = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-protocol_whitelist", "file,pipe", "-i", str(Path(source).resolve()),
        *_ffmpeg_arguments(target, audio_quality), str(Path(destination).resolve()),
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=errors, creationflags=flags,
        )
        try:
            while process.poll() is None:
                if cancel_event and cancel_event.is_set():
                    raise DownloadCancelledError("Conversión cancelada por el usuario.")
                time.sleep(0.1)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode != 0 or not Path(destination).is_file():
            errors.seek(0)
            lines = errors.read().decode("utf-8", errors="replace").strip().splitlines()
            reason = lines[-1][:200] if lines else f"código {process.returncode}"
            raise DownloadFailed(f"ffmpeg no pudo convertir el archivo: {reason}")
    return Path(destination)
