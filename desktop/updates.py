"""Updates of the Windows program: the extractors change by themselves, and the window says when
there is a new version of Yoink.

Once a day, with the window already open, `ytdl.exe --update` does all of it and ends. The window
only reads its answer, so it needs neither the memory nor the time of the Internet libraries.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from engine import VERSION, number

FLAG = "--update"
REPOSITORY = "Miuted-wakeup/Yoink"
PAGE = f"https://github.com/{REPOSITORY}/releases/latest"
CHANGES = f"https://github.com/{REPOSITORY}/releases/tag/v{VERSION}"
EVERY = 24 * 3600  # seconds between looks
RETRY = 3600  # after one that failed, for example without connection

HOME = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Yoink"
EXTRACTORS = HOME / "extractors"
_STATE = HOME / "updates.json"


def _state() -> dict[str, Any]:
    try:
        state = json.loads(_STATE.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


# --- In the window ----------------------------------------------------------


def due() -> bool:
    """Whether it is time to look again."""
    return not 0 <= time.time() - _state().get("looked", 0) < EVERY


def news() -> str:
    """Version of Yoink newer than this one that the last look found, if any."""
    version = str(_state().get("yoink", ""))
    return version if number(version) > number(VERSION) else ""


def engine_version() -> str:
    """Version of yt-dlp, from the names of its folders: importing it is slow and large."""
    found = [folder.name.split("-")[1].removesuffix(".dist") for place in dict.fromkeys(sys.path)
             for folder in Path(place).glob("yt_dlp-*.dist-info")][:1]
    try:
        found.append((EXTRACTORS / "current").read_text(encoding="utf-8").split("-")[0])
    except OSError:
        pass
    return max(found, key=number, default="")


def ask(automatic: bool) -> dict[str, Any]:
    """Look for updates in another process and wait for its answer."""
    from desktop.service import tool

    command, folder = tool()
    done = subprocess.run(
        [*command, FLAG, "--json", *(["--auto"] if automatic else [])], cwd=folder,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=600,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    return json.loads(done.stdout)


# --- In the process of `ytdl.exe` -------------------------------------------


def use_newest(load: Callable[[], Any], log: Callable[[str, str], None] | None = None) -> None:
    """Run `load`, which imports the engine, with the newest extractors that work."""
    from engine import updates

    def note(level: str, message: str) -> None:
        try:
            (EXTRACTORS / "error.txt").write_text(message, encoding="utf-8")
        except OSError:
            pass
        if log:
            log("warning", "El motor actualizado falló; uso el que trae el programa.")

    updates.use(EXTRACTORS, load, note)


def look(automatic: bool) -> dict[str, Any]:
    """Update the extractors and ask which is the last version of Yoink."""
    from engine import updates

    trouble: list[str] = []
    engine = updates.update(EXTRACTORS, lambda _level, text: trouble.append(text), automatic)
    if engine["changed"]:
        # Trying them now also leaves them compiled: the next start is not slower.
        def load() -> None:
            import engine.universal  # noqa: F401

        use_newest(load)
        if updates.current(EXTRACTORS).split("-")[0] != engine["version"]:
            engine = {"changed": False, "version": updates.current(EXTRACTORS).split("-")[0],
                      "error": "El motor nuevo no funciona aquí; sigo con el anterior."}
    answer: dict[str, Any] = {"engine": engine, "yoink": _state().get("yoink", "")}
    try:
        answer["yoink"] = updates.newest(REPOSITORY)
    except Exception as exc:
        trouble.append(str(exc))
        answer["error"] = "No se pudo consultar GitHub."
    looked = time.time() - (EVERY - RETRY if trouble else 0)
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        _STATE.write_text(json.dumps(
            {"looked": looked, "yoink": answer["yoink"], "trouble": "\n".join(trouble)[-4000:]}),
            encoding="utf-8")
    except OSError:
        pass
    return answer


def main(arguments: list[str]) -> int:
    """`ytdl --update`; the window adds --json, and --auto when nobody asked for it."""
    answer = look("--auto" in arguments)
    if "--json" in arguments:
        print(json.dumps(answer))
        return 0
    engine, error = answer["engine"], answer.get("error") or answer["engine"].get("error")
    print(f"Motor {'actualizado a' if engine['changed'] else 'al día:'} yt-dlp {engine['version']}."
          if not engine.get("error") else engine["error"])
    if answer.get("error"):
        print(answer["error"])
    elif number(answer["yoink"]) > number(VERSION):
        print(f"Hay una versión nueva de Yoink, la {answer['yoink']} (tienes la {VERSION}): {PAGE}")
    else:
        print(f"Yoink {VERSION} es la última versión.")
    return 1 if error else 0
