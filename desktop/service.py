"""The engine in a process of its own, which exists only while it is useful.

The extractors take more memory than the window, and Python cannot unload them. The window starts
this process when there is a link, talks to it through its standard input and output, and closes
it after a while without use, which gives all that memory back.
"""

from __future__ import annotations

import os
import pickle
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

FLAG = "--engine"  # given to `ytdl.exe`, which already contains the extractors
CLOSE_WAIT = 10.0  # seconds for a download to remove its temporary files
PROGRESS_EVERY = 0.2


class EngineError(Exception):
    """Something failed; the message is ready to be shown."""


def extractor_version() -> str:
    """Version of yt-dlp, from the name of its package folder: importing it is slow and large."""
    for place in dict.fromkeys(sys.path):
        for folder in Path(place).glob("yt_dlp-*.dist-info"):
            return folder.name.split("-")[1].removesuffix(".dist")
    return ""


# --- In the window ----------------------------------------------------------


class Engine:
    """Starts the process when it is needed and asks it for one job at a time."""

    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._gate = threading.Lock()

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> subprocess.Popen[bytes]:
        with self._gate:
            if not self.running:
                program, folder = Path(sys.executable), None
                command = [str(program.with_name("ytdl.exe")), FLAG]
                if not getattr(sys, "frozen", False):
                    command = [str(program.with_name("python.exe")), "-m", "desktop.service"]
                    folder = Path(__file__).resolve().parents[1]
                self._process = subprocess.Popen(
                    command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, cwd=folder,
                    # Its console is hidden and ffmpeg and the others share it; without one, each
                    # of them would open a window.
                    creationflags=subprocess.CREATE_NO_WINDOW)
            return self._process

    def close(self) -> None:
        """Let it end: a download in progress is cancelled and removes its temporary files."""
        process, self._process = self._process, None
        if process and process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass  # it had already ended

    def cancel(self) -> None:
        """Cancel the download in progress."""
        if self._process:
            try:
                self._send(self._process, "cancel")
            except OSError:
                pass

    def analyze(self, url: str, cookies: Any, allow_playlist: bool,
                log_cb: Callable[[str, str], None]) -> Any:
        return self._ask({"log": log_cb}, "analyze", url, cookies, allow_playlist)

    def download(self, analysis: Any, choice: Any, output_dir: Path, options: Any,
                 progress_cb: Callable[[dict[str, Any]], None],
                 log_cb: Callable[[str, str], None]) -> Any:
        return self._ask({"log": log_cb, "progress": progress_cb},
                         "download", analysis, choice, output_dir.absolute(), options)

    def _send(self, process: subprocess.Popen[bytes], *message: Any) -> None:
        with self._gate:
            pickle.dump(message, process.stdin, pickle.HIGHEST_PROTOCOL)  # type: ignore[arg-type]
            process.stdin.flush()  # type: ignore[union-attr]

    def _ask(self, hooks: dict[str, Callable[..., None]], *message: Any) -> Any:
        """Send a job and wait for its end; its messages go to `hooks` meanwhile."""
        try:
            process = self.start()
            self._send(process, *message)
            while True:
                kind, *values = pickle.load(process.stdout)  # type: ignore[arg-type]
                if kind == "done":
                    return values[0]
                if kind == "failed":
                    raise EngineError(values[0])
                hooks[kind](*values)
        except (EOFError, OSError, ValueError, pickle.UnpicklingError) as exc:
            raise EngineError("El motor de descargas se cerró. Vuelve a intentarlo.") from exc


# --- In the process of the engine -------------------------------------------

# Sessions opened with a site while analysing: they cannot travel, the window only has their key.
_sessions: dict[str, Any] = {}


def _lighten(analysis: Any) -> Any:
    """Copy for the window, without open sessions and with what yt-dlp found compressed."""
    import zlib
    from dataclasses import replace

    keys: dict[int, str] = {}
    items = []
    for item in analysis.items:
        if item.session is not None:
            if id(item.session) not in keys:
                key = keys[id(item.session)] = f"{os.getpid()}-{len(_sessions)}"
                _sessions[key] = item.session
            item = replace(item, session=keys[id(item.session)])
        items.append(item)
    info = analysis.info and {"packed": zlib.compress(pickle.dumps(analysis.info))}
    return replace(analysis, items=items, info=info)


def _complete(analysis: Any, choice: Any, options: Any, log: Callable[[str, str], None],
              cancel: threading.Event) -> tuple[Any, Any]:
    """The opposite of `_lighten`. A link whose session is gone is analysed again."""
    import zlib
    from dataclasses import replace

    from engine.media import AnalysisError
    from engine.universal import analyze_url

    if any(item.session is not None and item.session not in _sessions for item in analysis.items):
        analysis = analyze_url(analysis.url, cookies=options.cookies, log_cb=log, cancel_event=cancel)
        again = analysis.choice(choice.id)
        if again is None:
            raise AnalysisError("Las opciones de este link cambiaron: vuelve a analizarlo.")
        return analysis, again
    items = [item if item.session is None else replace(item, session=_sessions[item.session])
             for item in analysis.items]
    info = analysis.info and pickle.loads(zlib.decompress(analysis.info["packed"]))
    return replace(analysis, items=items, info=info), choice


def _work(name: str, values: list[Any], cancel: threading.Event, send: Callable[..., None]) -> None:
    from engine.media import AnalysisError, clean_message
    from engine.universal import analyze_url, download_choice

    def log(level: str, message: str) -> None:
        send("log", level, message)

    last: list[Any] = [None, 0.0]

    def progress(info: dict[str, Any]) -> None:
        """Tell the window a few times per second: libraries report every block they receive."""
        state, now = (info.get("status"), info.get("index")), time.monotonic()
        if state != last[0] or now - last[1] >= PROGRESS_EVERY:
            last[:] = state, now
            send("progress", {key: info.get(key) for key in (
                "status", "percent", "speed", "eta", "index", "total") if key in info})

    try:
        if name == "analyze":
            url, cookies, allow_playlist = values
            result = _lighten(analyze_url(url, cookies=cookies, allow_playlist=allow_playlist,
                                          log_cb=log, cancel_event=cancel))
        else:
            analysis, choice, output_dir, options = values
            analysis, choice = _complete(analysis, choice, options, log, cancel)
            result = download_choice(analysis, choice, output_dir, options, progress_cb=progress,
                                     log_cb=log, cancel_event=cancel)
    except AnalysisError as exc:
        send("failed", str(exc))
    except Exception as exc:
        prefix = "No se pudo analizar el link: " if name == "analyze" else ""
        send("failed", prefix + clean_message(str(exc)))
    else:
        send("done", result)


def serve() -> None:
    """Do the jobs that the window asks for until it closes the pipe or ends."""
    # The programs started from here, such as ffmpeg, must not read or write in the pipes.
    source, sink = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_RDWR)
    for number in range(3):
        os.dup2(nothing, number)
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    gate = threading.Lock()

    def send(*message: Any) -> None:
        with gate:
            try:
                pickle.dump(message, sink, pickle.HIGHEST_PROTOCOL)
                sink.flush()
            except OSError:
                pass  # the window is gone

    import engine.universal  # noqa: F401  (ready before the first job arrives)

    job, cancel = None, threading.Event()
    while True:
        try:
            name, *values = pickle.load(source)
        except (EOFError, OSError, pickle.UnpicklingError):
            break
        if name == "cancel":
            cancel.set()
        else:
            if name == "analyze" and len(_sessions) > 200:
                _sessions.clear()
            cancel = threading.Event()
            job = threading.Thread(target=_work, args=(name, values, cancel, send), daemon=True)
            job.start()
    cancel.set()
    if job:
        job.join(CLOSE_WAIT)
    os._exit(0)


if __name__ == "__main__":
    serve()
