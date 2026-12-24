"""Bridge between the Android app and the engine of the desktop program.

Kotlin only exchanges text, numbers and a progress listener with this module.
"""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from pathlib import Path
from typing import Any

# H.264 and AAC play in every gallery and can be sent by any chat; resolution goes first.
FORMAT_SORT = ("res", "vcodec:h264", "lang", "quality", "fps", "hdr:12", "acodec:aac")
KEPT_ANALYSES = 20
KEPT_PLAYERS = 3
LOG_LIMIT = 200_000

_files = Path(".")
_analyses: dict[int, Any] = {}
_numbers = itertools.count(1)
_events: dict[int, threading.Event] = {}
_log_lock = threading.Lock()


# --- Start ------------------------------------------------------------------


def _unpack(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as package:
        for info in package.infolist():
            path = target / info.filename
            if info.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if stat.S_ISLNK(info.external_attr >> 16):
                os.symlink(package.read(info).decode(), path)
            else:
                with package.open(info) as source, open(path, "wb") as copy:
                    shutil.copyfileobj(source, copy)


def _unpack_libraries(native: Path, files: Path) -> Path:
    """Shared libraries of ffmpeg; they come zipped because some are symbolic links."""
    archives = [native / "libffmpeg.zip.so", native / "libsupport.zip.so"]
    target = files / "ffmpeg"
    stamp, mark = " ".join(str(a.stat().st_size) for a in archives), target / "stamp"
    if not (mark.is_file() and mark.read_text() == stamp):
        shutil.rmtree(target, ignore_errors=True)
        for archive in archives:
            _unpack(archive, target)
        mark.write_text(stamp)
    return target / "usr/lib"


def _link_programs(native: Path, files: Path) -> Path:
    """Give the programs their usual names, so the engine finds them on PATH."""
    folder = files / "bin"
    mark = folder / "stamp"  # see _check_programs
    if mark.is_file() and mark.read_text() == str(native):
        return folder
    shutil.rmtree(folder, ignore_errors=True)  # the native folder moves with every update
    folder.mkdir(parents=True)
    for name in ("ffmpeg", "ffprobe", "qjs"):
        os.symlink(native / f"lib{name}.so", folder / name)
    return folder


def _check_programs(mark: Path, native: str) -> None:
    """Leave in the record why a program does not start; yt-dlp only says that it is missing.

    Once they have started, they are not tried again until the app is updated.
    """
    fine = True
    for name, option in (("ffmpeg", "-version"), ("ffprobe", "-version"), ("qjs", "--help")):
        try:
            result = subprocess.run(
                [name, option], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20)
            output = result.stdout.decode("utf-8", "replace").strip()
            broken = "CANNOT LINK" in output or not output
        except (OSError, subprocess.SubprocessError) as exc:
            broken, output = True, str(exc)
        if broken:
            fine = False
            log("error", f"{name} does not start: {output[:600]}")
    if fine:
        mark.write_text(native)


def _use_updates(files: Path) -> None:
    """Prefer the extractors downloaded by `update`; fall back to the ones in the app."""
    pointer = files / "extractors" / "current"
    if not pointer.is_file():
        return
    folder = str(files / "extractors" / pointer.read_text().strip())
    sys.path.insert(0, folder)
    try:
        import gallery_dl  # noqa: F401
        import yt_dlp  # noqa: F401
    except Exception:
        log("error", "Updated extractors failed:\n" + traceback.format_exc())
        sys.path.remove(folder)
        for name in [n for n in sys.modules if n.split(".")[0] in ("yt_dlp", "gallery_dl", "yt_dlp_ejs")]:
            del sys.modules[name]
        pointer.unlink()


def _keep_players(files: Path) -> None:
    """Keep the player of YouTube once prepared: QuickJS takes half the time with a session.

    yt-dlp has this cache turned off because it never removes the old files, of 5 MB each.
    """
    from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP
    from yt_dlp.version import __version__

    folder = files / ".cache/yt-dlp/challenge-solver"
    mark = folder / "stamp"
    if not (mark.is_file() and mark.read_text() == __version__):
        # What another version prepared may not work with this one.
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        mark.write_text(__version__)
    for old in sorted(folder.glob("player*"), key=os.path.getmtime)[:-KEPT_PLAYERS]:
        old.unlink()
    EJSBaseJCP._ENABLE_PREPROCESSED_PLAYER_CACHE = True


def setup(files_dir: str, native_dir: str, cache_dir: str, about: str) -> str:
    global _files
    _files, native = Path(files_dir), Path(native_dir)
    os.environ["HOME"] = files_dir
    os.environ["TMPDIR"] = cache_dir
    os.environ["LD_LIBRARY_PATH"] = str(_unpack_libraries(native, _files))
    os.environ["PATH"] = f"{_link_programs(native, _files)}:{os.environ.get('PATH', '/system/bin')}"
    _use_updates(_files)
    from engine import universal  # noqa: F401  (loads the extractors)

    try:
        _keep_players(_files)
    except Exception:  # it only saves time, and an update of yt-dlp may change it
        log("warning", traceback.format_exc())

    found = versions()
    log("info", f"{about} · {found}")
    mark = _files / "bin" / "stamp"
    if not mark.is_file():
        threading.Thread(target=_check_programs, args=(mark, native_dir), name="programs").start()
    return found


def versions() -> str:
    from gallery_dl.version import __version__ as gallery
    from yt_dlp.version import __version__ as ytdlp

    return json.dumps({"yt-dlp": ytdlp, "gallery-dl": gallery})


def log(level: str, message: str) -> None:
    """Keep recent messages in a file that can be copied from the settings."""
    if re.match(r"\[download\]\s+[\d.]+%", message):  # would push the useful messages out
        return
    path = _files / "log.txt"
    with _log_lock:
        try:
            if path.exists() and path.stat().st_size > LOG_LIMIT:
                path.write_text(path.read_text(encoding="utf-8")[-LOG_LIMIT // 2:], encoding="utf-8")
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(f"{time.strftime('%m-%d %H:%M:%S')} {level}: {message}\n")
        except OSError:
            pass


# --- Analysis ---------------------------------------------------------------


def _side(analysis: Any, choice: Any) -> int:
    """Shorter side of a video choice: 1080 for both 1920x1080 and 1080x1920."""
    if not choice.quality.isdigit() or len(choice.items) != 1:
        return 0
    height = int(choice.quality)
    width = analysis.items[choice.items[0]].widths.get(height)
    return min(width, height) if width else height


def analyze(job: int, url: str, cookies: str, playlist: bool, listener: Any) -> str:
    """`job` only serves to `cancel` it."""
    from engine import universal
    from engine.media import AnalysisError
    from engine.sources import CookieSource

    def report(level: str, message: str) -> None:
        log(level, message)
        if level == "warning":
            listener.onNotice(message)

    source = CookieSource("file", cookies) if cookies else CookieSource()
    event = _events.setdefault(job, threading.Event())
    try:
        analysis = universal.analyze_url(
            url, cookies=source, allow_playlist=playlist, log_cb=report, cancel_event=event)
    except AnalysisError as exc:
        log("error", " | ".join([f"{url}: {exc}", *exc.causes]))
        return json.dumps({"error": str(exc), "login": exc.needs_login, "blocked": exc.blocked})
    except Exception as exc:
        log("error", traceback.format_exc())
        return json.dumps({"error": f"No se pudo analizar el link: {exc}", "login": False})
    finally:
        _events.pop(job, None)
    number = next(_numbers)
    _analyses[number] = analysis
    for old in sorted(_analyses)[:-KEPT_ANALYSES]:
        del _analyses[old]
    return json.dumps({
        "id": number, "url": analysis.url, "site": analysis.site, "title": analysis.title,
        "count": analysis.count, "playlist": analysis.is_playlist,
        "choices": [{
            "id": c.id, "kind": c.kind.value, "label": c.label, "detail": c.detail,
            "target": c.target, "recommended": c.recommended, "side": _side(analysis, c),
        } for c in analysis.choices],
    })


# --- Download ---------------------------------------------------------------


def download(job: int, number: int, choice_id: str, folder: str, settings: str, listener: Any) -> str:
    from engine import universal
    from engine.media import is_bot_check
    from engine.sources import CookieSource

    event = _events.setdefault(job, threading.Event())
    analysis = _analyses.get(number)
    choice = analysis.choice(choice_id) if analysis else None
    if choice is None:
        return json.dumps({"files": [], "error": "Las opciones caducaron. Pega el link otra vez."})
    wanted = json.loads(settings)
    cookies = wanted.pop("cookies", "")
    options = universal.UniversalOptions(
        cookies=CookieSource("file", cookies) if cookies else CookieSource(),
        format_sort=FORMAT_SORT, **wanted)
    last = [0.0, ""]

    def progress(info: dict[str, Any]) -> None:
        now, status = time.monotonic(), str(info.get("status") or "")
        if status == last[1] and now - last[0] < 0.25:
            return
        last[:] = [now, status]
        value = lambda key: float(info[key]) if info.get(key) is not None else -1.0  # noqa: E731
        listener.onProgress(status, value("percent"), value("speed"), value("eta"),
                            int(info.get("index") or 1), int(info.get("total") or 1))

    try:
        result = universal.download_choice(
            analysis, choice, Path(folder), options, progress, log, event)
        blocked = is_bot_check(result.error)
        return json.dumps({"files": result.filepaths, "error": result.error or "",
                           "login": blocked, "blocked": blocked, "cancelled": event.is_set()})
    except Exception as exc:
        log("error", traceback.format_exc())
        return json.dumps({"files": [], "error": f"No se pudo descargar: {exc}",
                           "cancelled": event.is_set()})
    finally:
        _events.pop(job, None)


def cancel(job: int) -> None:
    _events.setdefault(job, threading.Event()).set()


# --- Update of the extractors -----------------------------------------------


def _release(name: str, version: str = "") -> tuple[str, dict[str, Any], list[str]]:
    import requests

    page = f"{name}/{version}" if version else name
    response = requests.get(f"https://pypi.org/pypi/{page}/json", timeout=20)
    response.raise_for_status()
    data = response.json()
    wheel = next(f for f in data["urls"] if f["filename"].endswith("-py3-none-any.whl"))
    return data["info"]["version"], wheel, data["info"].get("requires_dist") or []


def _install(wheel: dict[str, Any], folder: Path) -> None:
    import requests

    response = requests.get(wheel["url"], timeout=60)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != wheel["digests"]["sha256"]:
        raise ValueError(f"{wheel['filename']}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(response.content)) as package:
        package.extractall(folder)


def update() -> str:
    """Download the newest extractors from PyPI; they are used from the next start."""
    current = json.loads(versions())
    try:
        ytdlp, ytdlp_wheel, requirements = _release("yt-dlp")
        gallery, gallery_wheel, _ = _release("gallery-dl")
        if current == {"yt-dlp": ytdlp, "gallery-dl": gallery}:
            return json.dumps({"changed": False, "version": ytdlp})
        wheels = [ytdlp_wheel, gallery_wheel]
        for requirement in requirements:  # the scripts for YouTube must match yt-dlp
            match = re.match(r"yt-dlp-ejs\s*==\s*([\w.]+)", requirement)
            if match:
                wheels.append(_release("yt-dlp-ejs", match.group(1))[1])
                break
        home = _files / "extractors"
        folder = home / f"{ytdlp}-{gallery}"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for wheel in wheels:
            _install(wheel, folder)
        (home / "current").write_text(folder.name)
        for old in home.iterdir():
            if old.is_dir() and old != folder and str(old) not in sys.path:
                shutil.rmtree(old, ignore_errors=True)
        return json.dumps({"changed": True, "version": ytdlp})
    except Exception as exc:
        log("error", traceback.format_exc())
        return json.dumps({"error": f"No se pudo actualizar: {exc}"})
