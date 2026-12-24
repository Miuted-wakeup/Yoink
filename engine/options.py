"""What can be asked of the engine.

This module and `engine.media` load no extractors, so a program can prepare a request and read
its answer without the memory and the time that yt-dlp and gallery-dl take. The window loads this
one when it opens: it avoids `dataclasses`, which takes 3 MB with everything it needs.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import NamedTuple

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
DEFAULT_TEMPLATE = "%(title)s.%(ext)s"


class CookieSource(NamedTuple):
    """Where session cookies come from. Nothing is read unless the user selects it."""

    kind: str = "none"  # "none" | "file" | "firefox"
    path: str | None = None

    def read_text(self) -> str | None:
        if self.kind != "file" or not self.path:
            return None
        return Path(self.path).expanduser().read_text(encoding="utf-8", errors="replace")


class UniversalOptions(NamedTuple):
    video_format: str = "mp4"
    audio_quality: str = "0"
    embed_metadata: bool = False
    embed_thumbnail: bool = False
    download_subtitles: bool = False
    subtitle_langs: str = "es,en"
    filename_template: str = DEFAULT_TEMPLATE
    cookies: CookieSource = CookieSource()
    format_sort: tuple[str, ...] = ()  # preference between formats of the same choice


FFMPEG_HELP = "Instálalo con «winget install Gyan.FFmpeg» y vuelve a abrir el programa."


def detect_ffmpeg() -> str | None:
    """Return the path to ffmpeg on PATH if available."""
    return shutil.which("ffmpeg")
