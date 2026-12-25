"""Start of `ytdl.exe`: the terminal tool, the engine of the window and the search for updates.

It loads nothing before knowing which one is needed, and gives the engine the newest extractors.
"""

from __future__ import annotations

import sys

from desktop import updates
from desktop.service import FLAG, serve


def main() -> int:
    if sys.argv[1:] == [FLAG]:
        serve()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    if updates.FLAG in sys.argv[1:]:
        return updates.main(sys.argv[1:])

    def load() -> None:
        import desktop.cli  # noqa: F401

    updates.use_newest(load, lambda _level, text: print(text, file=sys.stderr))
    from desktop import cli

    return cli.run()


if __name__ == "__main__":
    sys.exit(main())
