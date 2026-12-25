"""The engine in a process of its own, which exists only while it is useful.

The extractors take more memory than the window, and Python cannot unload them. The window starts
this process when there is a link, talks to it through its standard input and output, and closes
it after a while without use, which gives all that memory back.
"""

from __future__ import annotations

import itertools
import os
import pickle
import queue
import subprocess
import sys
import threading
import time
from functools import partial
from pathlib import Path
from typing import Any, Callable

from desktop import updates

FLAG = "--engine"  # given to `ytdl.exe`, which already contains the extractors
CLOSE_WAIT = 10.0  # seconds for a download to remove its temporary files
PROGRESS_EVERY = 0.2


class EngineError(Exception):
    """Something failed; the message is ready to be shown."""


def tool() -> tuple[list[str], Path | None]:
    """Command that starts `ytdl.exe`, or the same from the code, and its folder."""
    program = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return [str(program.with_name("ytdl.exe"))], None
    return [str(program.with_name("python.exe")), "-m", "desktop.tool"], Path(__file__).resolve().parents[1]


# --- In the window ----------------------------------------------------------


class Engine:
    """Starts the process when it is needed and gives it jobs, several at a time if it is asked to."""

    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._gate = threading.Lock()
        self._numbers = itertools.count(1)
        # What the engine says of each job, and the process that has it.
        self._inboxes: dict[int, tuple[Any, queue.SimpleQueue[tuple[Any, ...]]]] = {}

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def busy(self) -> bool:
        return bool(self._inboxes)

    def start(self) -> subprocess.Popen[bytes]:
        with self._gate:
            if not self.running:
                command, folder = tool()
                self._process = subprocess.Popen(
                    [*command, FLAG], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, cwd=folder,
                    # Its console is hidden and ffmpeg and the others share it; without one, each
                    # of them would open a window.
                    creationflags=subprocess.CREATE_NO_WINDOW)
                threading.Thread(target=self._listen, args=(self._process,), daemon=True).start()
            return self._process

    def close(self) -> None:
        """Let it end: the downloads in progress are cancelled and remove their temporary files."""
        process, self._process = self._process, None
        if process and process.stdin:
            try:
                process.stdin.close()
            except OSError:
                pass  # it had already ended

    def job(self) -> int:
        """Number of a job, which is what `cancel` needs."""
        return next(self._numbers)

    def cancel(self, job: int) -> None:
        process = self._inboxes.get(job, (None,))[0]
        if process:
            try:
                self._send(process, job, "cancel")
            except OSError:
                pass

    def analyze(self, job: int, url: str, cookies: Any, allow_playlist: bool,
                log_cb: Callable[[str, str], None]) -> Any:
        return self._ask(job, {"log": log_cb}, "analyze", url, cookies, allow_playlist)

    def picture(self, url: str, headers: dict[str, str]) -> bytes:
        """A small picture of a link, or nothing if it cannot be read."""
        return self._ask(self.job(), {}, "picture", url, headers)

    def download(self, job: int, analysis: Any, choice: Any, output_dir: Path, options: Any,
                 progress_cb: Callable[[dict[str, Any]], None],
                 log_cb: Callable[[str, str], None]) -> Any:
        return self._ask(job, {"log": log_cb, "progress": progress_cb},
                         "download", analysis, choice, output_dir.absolute(), options)

    def _send(self, process: subprocess.Popen[bytes], *message: Any) -> None:
        with self._gate:
            pickle.dump(message, process.stdin, pickle.HIGHEST_PROTOCOL)  # type: ignore[arg-type]
            process.stdin.flush()  # type: ignore[union-attr]

    def _listen(self, process: subprocess.Popen[bytes]) -> None:
        """Give each message to its job, until the engine ends."""
        try:
            while True:
                job, *message = pickle.load(process.stdout)  # type: ignore[arg-type]
                if job in self._inboxes:
                    self._inboxes[job][1].put(tuple(message))
        except (EOFError, OSError, ValueError, pickle.UnpicklingError):
            pass
        for owner, inbox in list(self._inboxes.values()):
            if owner is process:
                inbox.put(("closed",))

    def _ask(self, job: int, hooks: dict[str, Callable[..., None]], *message: Any) -> Any:
        """Send a job and wait for its end; its messages go to `hooks` meanwhile."""
        try:
            process, inbox = self.start(), queue.SimpleQueue()
            self._inboxes[job] = process, inbox
            self._send(process, job, *message)
            while True:
                kind, *values = inbox.get()
                if kind == "done":
                    return values[0]
                if kind == "failed":
                    raise EngineError(values[0])
                if kind == "closed":
                    raise EOFError
                if kind in hooks:
                    hooks[kind](*values)
        except (EOFError, OSError, ValueError) as exc:
            raise EngineError("El motor de descargas se cerró. Vuelve a intentarlo.") from exc
        finally:
            self._inboxes.pop(job, None)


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
    from engine.sources import fetch_cover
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
        elif name == "picture":
            result = fetch_cover(*values)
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

    def load() -> None:
        import engine.universal  # noqa: F401

    updates.use_newest(load)  # before the first job arrives

    jobs: dict[int, tuple[threading.Thread, threading.Event]] = {}
    while True:
        try:
            job, name, *values = pickle.load(source)
        except (EOFError, OSError, pickle.UnpicklingError):
            break
        if name == "cancel":
            if job in jobs:
                jobs[job][1].set()
            continue
        jobs = {number: one for number, one in jobs.items() if one[0].is_alive()}
        if name == "analyze" and len(_sessions) > 200 and not jobs:
            _sessions.clear()
        cancel = threading.Event()
        thread = threading.Thread(
            target=_work, args=(name, values, cancel, partial(send, job)), daemon=True)
        jobs[job] = thread, cancel
        thread.start()
    for _thread, cancel in jobs.values():
        cancel.set()
    limit = time.monotonic() + CLOSE_WAIT
    for thread, _cancel in jobs.values():
        thread.join(max(0.0, limit - time.monotonic()))
    os._exit(0)
