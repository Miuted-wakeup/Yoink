"""What was downloaded, in a file next to the settings. It knows nothing about the window."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

LIMIT = 200


class History:
    """Entries from the newest: `title`, `label`, `url`, `files`, `kind`, `when`, and `error`."""

    def __init__(self, file: Path) -> None:
        self._file = file
        try:
            entries = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            entries = []
        self._entries: list[dict[str, Any]] = [one for one in entries if isinstance(one, dict)]

    def entries(self) -> list[dict[str, Any]]:
        """The ones that failed, and the ones whose files are still in their place."""
        return [one for one in self._entries
                if one.get("error") or any(os.path.exists(file) for file in one.get("files", []))]

    def add(self, title: str, label: str, url: str, files: list[str], kind: str,
            error: str = "") -> dict[str, Any]:
        entry = {"title": title, "label": label, "url": url, "files": files, "kind": kind,
                 "when": time.time(), "error": error}
        # A link that failed is only once in the list, and leaves it when it works.
        kept = [one for one in self._entries if not (one.get("error") and one.get("url") == url)]
        self._entries = [entry, *kept][:LIMIT]
        self._save()
        return entry

    def remove(self, entry: dict[str, Any]) -> None:
        self._entries = [one for one in self._entries if one is not entry]
        self._save()

    def _save(self) -> None:
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps(self._entries, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass  # the downloads matter more than their list


def moment(when: float, now: float | None = None) -> str:
    """Day and time in words: "hoy 14:05", "ayer", "12/03"."""
    then, today = time.localtime(when), time.localtime(now)
    days = (time.mktime((*today[:3], 12, 0, 0, 0, 0, -1)) - time.mktime((*then[:3], 12, 0, 0, 0, 0, -1))) / 86400
    if round(days) == 0:
        return time.strftime("hoy %H:%M", then)
    if round(days) == 1:
        return "ayer"
    return time.strftime("%d/%m" if then.tm_year == today.tm_year else "%d/%m/%Y", then)


def size(files: list[str]) -> str:
    total = 0
    for file in files:
        try:
            total += os.path.getsize(file)
        except OSError:
            pass
    if not total:
        return ""
    return f"{total / 1e6:.0f} MB" if total >= 1e7 else f"{total / 1e6:.1f} MB" if total >= 1e5 else f"{total / 1e3:.0f} KB"
