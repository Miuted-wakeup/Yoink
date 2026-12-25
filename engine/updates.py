"""Newer extractors without a new version of the program.

The sites change every week and yt-dlp follows them, so a program that only had the extractors it
was published with would stop working. The newest ones come from PyPI to a folder of their own and
the engine takes them in its next start. If they fail, it takes the ones of the program.
"""

from __future__ import annotations

import re
import shutil
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from engine import number

LogCallback = Callable[[str, str], None]

# Name in PyPI and repository, whose last release says the version.
EXTRACTORS = {"yt-dlp": "yt-dlp/yt-dlp", "gallery-dl": "mikf/gallery-dl"}
SCRIPTS = "yt-dlp-ejs"  # for YouTube; every yt-dlp asks for one version of them
# Hours before installing a version without being asked: a malicious one is usually withdrawn before.
WAIT = 24
# What has the extractors inside: it has to be loaded again to change them.
MODULES = ("yt_dlp", "yt_dlp_ejs", "gallery_dl", "engine.core", "engine.sources", "engine.universal")


# --- Which ones are used ----------------------------------------------------


def _read(file: Path) -> str:
    try:
        return file.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _versions(name: str) -> list[tuple[int, ...]]:
    return [number(version) for version in name.split("-")]


def current(home: Path) -> str:
    """The newest extractors of this device, as in "2026.12.12-1.32.23": yt-dlp and gallery-dl."""
    from importlib.metadata import version

    own, downloaded = "-".join(version(name) for name in EXTRACTORS), _read(home / "current")
    newer = downloaded and _versions(downloaded) > _versions(own) and (home / downloaded).is_dir()
    return downloaded if newer else own


def use(home: Path, load: Callable[[], Any], log: LogCallback) -> None:
    """Run `load`, which imports the engine, with the newest extractors that work."""
    folder = home / current(home)
    if folder.is_dir():
        sys.path.insert(0, str(folder))
        # A packed program does not keep what Python compiles, and would compile it in every start.
        sys.dont_write_bytecode = False
        try:
            load()
            return
        except Exception:
            log("error", "The downloaded extractors failed:\n" + traceback.format_exc())
        sys.path.remove(str(folder))
        for name in list(sys.modules):
            if any(name == one or name.startswith(one + ".") for one in MODULES):
                del sys.modules[name]
        (home / "current").replace(home / "failed")
    load()


# --- Getting newer ones -----------------------------------------------------


def newest(repository: str) -> str:
    """Version of the last release of a GitHub repository.

    The address of "the last one" answers with the address of its tag: 5 KB, and without the limit
    of requests that the API has.
    """
    import requests

    answer = requests.head(f"https://github.com/{repository}/releases/latest", timeout=20)
    answer.raise_for_status()
    version = number(answer.headers.get("Location", "").rpartition("/tag/")[2])
    if not version:
        raise ValueError(f"{repository}: no release found")
    return ".".join(map(str, version))


def _file(name: str, version: str) -> dict[str, Any]:
    """What PyPI says of a version: its file, its checksum and what it needs."""
    import requests

    answer = requests.get(f"https://pypi.org/pypi/{name}/{version}/json", timeout=20)
    answer.raise_for_status()
    data = answer.json()
    wheel = next(file for file in data["urls"]
                 if file["filename"].endswith("-py3-none-any.whl") and not file["yanked"])
    return {**wheel, "needs": data["info"]["requires_dist"] or [],
            "python": data["info"]["requires_python"] or ""}


def _runs_here(python: str) -> bool:
    oldest = re.search(r">=\s*(\d+)\.(\d+)", python)
    return not oldest or sys.version_info[:2] >= (int(oldest[1]), int(oldest[2]))


def _hours_old(file: dict[str, Any]) -> float:
    from datetime import datetime, timezone

    published = datetime.fromisoformat(file["upload_time_iso_8601"].replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - published).total_seconds() / 3600


def _install(file: dict[str, Any], folder: Path) -> None:
    import hashlib
    import io
    import zipfile

    import requests

    answer = requests.get(file["url"], timeout=60)
    answer.raise_for_status()
    if hashlib.sha256(answer.content).hexdigest() != file["digests"]["sha256"]:
        raise ValueError(f"{file['filename']}: checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(answer.content)) as package:
        package.extractall(folder)


def update(home: Path, log: LogCallback, automatic: bool = False) -> dict[str, Any]:
    """Download the newest extractors, which are used from the next start of the engine.

    Without being asked (`automatic`) it waits for the ones that were just published and does not
    try again what already failed here.
    """
    used = current(home)
    nothing = {"changed": False, "version": used.split("-")[0]}
    try:
        versions = {name: newest(repository) for name, repository in EXTRACTORS.items()}
        name = "-".join(versions.values())
        if _versions(name) <= _versions(used) or automatic and name == _read(home / "failed"):
            return nothing
        files = [_file(*one) for one in versions.items()]
        for need in files[0]["needs"]:
            if match := re.match(SCRIPTS + r"\s*==\s*([\w.]+)", need):
                files.append(_file(SCRIPTS, match[1]))
                break
        if automatic and min(map(_hours_old, files)) < WAIT:
            return nothing
        if not all(_runs_here(file["python"]) for file in files):
            return {**nothing, "error": "El motor más nuevo necesita una versión más nueva de Yoink."}
        folder = home / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for file in files:
            _install(file, folder)
        (home / "current").write_text(name, encoding="utf-8")
        for old in home.iterdir():  # an engine that is working may still need the one before
            if old.is_dir() and old.name not in (name, used):
                shutil.rmtree(old, ignore_errors=True)
        return {"changed": True, "version": versions["yt-dlp"], "name": name}
    except Exception as exc:
        import requests

        log("error", traceback.format_exc())
        offline = isinstance(exc, (requests.ConnectionError, requests.Timeout))
        reason = "revisa tu conexión." if offline else exc
        return {**nothing, "error": f"No se pudo actualizar el motor: {reason}"}
