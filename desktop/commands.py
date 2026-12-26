"""Commands of the console edition; they drive the same actions as the buttons."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from desktop import theme as look
from engine import VERSION
from engine.options import AUDIO_QUALITIES, VIDEO_FORMATS

if TYPE_CHECKING:
    from engine.media import DownloadChoice, MediaAnalysis

SHORTCUTS = (("F1", "ayuda"), ("F2", "mp4"), ("F3", "mp3"), ("F4", "gif"), ("F5", "imagen"),
             ("F6", "pegar"), ("F7", "carpeta"), ("F8", "abrir"), ("F9", "ajustes"),
             ("Esc", "cancelar"))

KINDS: dict[str, Callable[[DownloadChoice], bool]] = {
    "mp4": lambda choice: choice.kind == "video",
    "mp3": lambda choice: choice.target == "mp3",
    "gif": lambda choice: choice.kind == "gif",
    "imagen": lambda choice: choice.kind == "image",
}

HELP = (
    ("<link>", "muestra las opciones de descarga; acepta varios links"),
    ("1 3", "descarga las opciones 1 y 3; Enter solo, las recomendadas (*)"),
    ("mp4 <link>", "descarga directo en video"),
    ("mp3 <link>", "descarga directo en audio"),
    ("gif <link>", "descarga directo como GIF"),
    ("imagen <link>", "descarga directo la imagen o la miniatura"),
    ("pegar", "usa el link copiado (también clic derecho)"),
    ("carpeta <ruta>", "cambia el destino; sin ruta abre el selector"),
    ("abrir", "abre la carpeta de destino"),
    ("ajustes", "formato, calidad, metadatos, portada, subs, playlist, autoactualizar y sesión"),
    ("actualizar", "busca un motor y una versión de Yoink más nuevos"),
    ("cambios", "abre la página con los cambios de esta versión"),
    ("tema <nombre>", "cambia de edición: " + ", ".join(look.THEMES)),
    ("limpiar", "vacía la pantalla"),
    ("cancelar", "detiene el trabajo en marcha (Esc o Ctrl+C)"),
)


class ConsoleCommands:
    def __init__(self, app: Any) -> None:
        self.app = app
        self._numbers: list[str] = []  # row of each numbered option
        self._pending = ""  # what to download as soon as the analysis ends
        self._commands: dict[str, Callable[[list[str]], None]] = {
            **{kind: lambda args, kind=kind: self._direct(kind, args) for kind in KINDS},
            "ayuda": self._help, "pegar": self._paste, "carpeta": self._folder,
            "abrir": lambda _args: app._open_folder(), "ajustes": self._settings,
            "cancelar": self._cancel, "limpiar": self._clear, "cls": self._clear,
            "clear": self._clear, "formato": self._format, "calidad": self._quality,
            "metadatos": lambda _args: self._toggle("metadatos", app.metadata_var),
            "portada": lambda _args: self._toggle("portada", app.thumbnail_var),
            "subs": lambda _args: self._toggle("subs", app.subtitles_var),
            "playlist": lambda _args: self._toggle("playlist", app.playlist_var),
            "actualizar": self._update, "cambios": lambda _args: app.open_changes(),
            "autoactualizar": lambda _args: self._toggle("autoactualizar", app.updates_var),
            "sesion": self._session, "tema": self._theme,
            "salir": lambda _args: app._on_close(), "exit": lambda _args: app._on_close(),
        }
        self.names = tuple(self._commands)

    @property
    def _term(self) -> Any:
        return self.app.terminal

    def welcome(self) -> None:
        term = self._term
        term.print(("present day, present time", "title"))
        term.print((f"NAVI · yoink by muted {VERSION} · yt-dlp {self.app.ytdlp_version}", "quiet"))
        term.print("")
        term.print("Pega un link y pulsa Enter para ver sus opciones.")
        term.print("O descarga directo: ", ("mp3", "command"), (" <link>", "accent"), ", ",
                   ("mp4", "command"), (" <link>", "accent"), ", ", ("gif", "command"),
                   (" <link>", "accent"), ", ", ("imagen", "command"), (" <link>", "accent"), ".")
        term.print(("Las teclas de abajo usan el link que tengas copiado.", "muted"))
        term.print("")

    # --- Entry points ---

    def run(self, text: str) -> None:
        words = text.split()
        if words or self._numbers:
            self._term.echo(text)
        if not words:
            self._download_recommended()
            return
        name = words[0].lower().replace("ó", "o")
        if name in self._commands:
            self._commands[name](words[1:])
        elif self._busy():
            return
        elif all(word.strip(",").isdigit() for word in words):
            self._pick([int(word.strip(",")) for word in words])
        elif self._links(words):
            self._pending = ""
            self._analyze(self._links(words))
        else:
            self._term.print((f"{words[0]}: ese comando no existe. Escribe ayuda para ver la lista.",
                              "error"))

    def click(self, action: str) -> None:
        """A click on a line of the output: `run:`, `type:` or `pick:<analysis>:<number>`."""
        kind, _, value = action.partition(":")
        if kind == "run":
            self.run(value)
        elif kind == "type":
            self._term.type(value)
        else:
            generation, _, number = value.partition(":")
            if int(generation) != self.app._generation or not self._numbers:
                return
            words = self._term.input.get().split()
            words = words if all(word.isdigit() for word in words) else []
            if number in words:
                words.remove(number)
            else:
                words.append(number)
            self._term.type(" ".join(words))

    # --- Events of the application ---

    def reset(self) -> None:
        self._numbers = []

    def show_result(self, analysis: MediaAnalysis,
                    rows: list[tuple[str, str, DownloadChoice]]) -> None:
        term = self._term
        term.print((f"// {analysis.site} · {analysis.title}", "title"))
        for iid, label, choice in rows:
            self._numbers.append(iid)
            number = len(self._numbers)
            star = [(" *", "bright")] if choice.recommended else []
            term.print((f"{number:>4}  ", "accent"), (label, "text"), *star,
                       tail=[(choice.detail, "muted")] if choice.detail else None,
                       action=f"pick:{self.app._generation}:{number}")

    @property
    def finished_text(self) -> str:
        if self._pending:
            return ""
        return "Escribe o pulsa los números que quieras, o Enter para bajar lo recomendado (*)."

    def analysis_ready(self) -> None:
        pending, self._pending = self._pending, ""
        if pending and self._numbers:
            self._download_kind(pending)

    # --- Downloads ---

    @staticmethod
    def _links(words: list[str]) -> list[str]:
        return [word for word in words if "://" in word or ("." in word and "/" in word)]

    def _busy(self) -> bool:
        if self.app._worker_running:
            self._term.print(("Hay un trabajo en marcha: Esc para cancelarlo.", "warning"))
        return self.app._worker_running

    def _copied(self) -> list[str]:
        try:
            words = self.app.root.clipboard_get().split()
        except tk.TclError:
            return []
        return [word for word in words if word.startswith(("http://", "https://"))]

    def _analyze(self, links: list[str]) -> None:
        self.app.urls_text.delete("1.0", "end")
        self.app.urls_text.insert("1.0", "\n".join(links))
        self.app._start_analysis()

    def _direct(self, kind: str, args: list[str]) -> None:
        """`mp3 <link>`; without a link, the one just copied or the one on screen."""
        if self._busy():
            return
        links = self._links(args)
        if args and not links:
            self._term.print((f"{args[0]}: no parece un link.", "error"))
            return
        if not links:
            copied = self._copied()
            if copied and copied != self.app._get_urls():
                links = copied
                self._term.print((f"Link copiado: {' '.join(links)}", "muted"))
            elif not self._numbers or self.app._outdated:
                links = self.app._get_urls()
        if links:
            self._pending = kind
            self._analyze(links)
        elif self._numbers:
            self._download_kind(kind)
        else:
            self._term.print(("Copia un link o escríbelo después del comando.", "muted"))
            self._term.type(kind + " ")

    def _download(self, rows: list[str]) -> None:
        if self.app._outdated:
            self._term.print(("Cambió la sesión o el modo playlist: vuelve a pegar el link.",
                              "warning"))
            return
        self.app.options.choose(rows)
        self.app._start_download()

    def _download_kind(self, kind: str) -> None:
        found: dict[int, str | None] = {}
        titles: dict[int, str] = {}
        for iid in self._numbers:
            analysis, choice = self.app._rows[iid]
            key = id(analysis)
            found.setdefault(key, None)
            titles[key] = analysis.title
            if KINDS[kind](choice) and (found[key] is None or choice.recommended):
                found[key] = iid
        for key, iid in found.items():
            if iid is None:
                self._term.print((f"{titles[key]}: no se puede bajar como {kind}. "
                                  "Elige un número de la lista.", "warning"))
        rows = [iid for iid in found.values() if iid is not None]
        if rows:
            self._download(rows)

    def _download_recommended(self) -> None:
        rows = [iid for iid in self._numbers if self.app._rows[iid][1].recommended]
        if rows and not self._busy():
            self._download(rows)

    def _pick(self, numbers: list[int]) -> None:
        wrong = [number for number in numbers if not 0 < number <= len(self._numbers)]
        if not self._numbers:
            self._term.print(("Todavía no hay opciones: pega un link primero.", "warning"))
        elif wrong:
            self._term.print((f"{wrong[0]}: elige entre 1 y {len(self._numbers)}.", "error"))
        else:
            self._download([self._numbers[number - 1] for number in dict.fromkeys(numbers)])

    def _paste(self, _args: list[str]) -> None:
        links = self._copied()
        if not links:
            self._term.print(("No hay ningún link copiado.", "warning"))
        elif not self._busy():
            self._pending = ""
            self._term.print((" ".join(links), "accent"))
            self._analyze(links)

    def _cancel(self, _args: list[str]) -> None:
        self._pending = ""
        if self.app._worker_running:
            self.app._cancel_work()
        else:
            self._term.print(("No hay nada que cancelar.", "muted"))

    # --- Settings ---

    def _update(self, _args: list[str]) -> None:
        if self.app.news:
            self.app.open_news()
        elif not self._busy():
            self.app.look_for_updates()

    def _help(self, _args: list[str]) -> None:
        for usage, meaning in HELP:
            name, _, rest = usage.partition(" ")
            known = name in self._commands
            self._term.print((f"  {name}", "command" if known else "accent"),
                             (f" {rest}".ljust(17 - len(name)), "accent"), meaning,
                             action=f"type:{name} " if known else "")

    def _settings(self, _args: list[str]) -> None:
        app = self.app
        rows = [
            ("formato", app.format_var.get(), "formato " + "|".join(VIDEO_FORMATS), "type"),
            ("calidad", app.audio_quality_var.get(), "calidad " + "|".join(AUDIO_QUALITIES),
             "type"),
        ]
        for name, variable in (("metadatos", app.metadata_var), ("portada", app.thumbnail_var),
                               ("subs", app.subtitles_var), ("playlist", app.playlist_var),
                               ("autoactualizar", app.updates_var)):
            rows.append((name, "[x]" if variable.get() else "[ ]", name, "run"))
        rows.append(("sesion", app.session_var.get(), "sesion ninguna|archivo|firefox", "type"))
        rows.append(("carpeta", app.output_dir_var.get(), "carpeta <ruta>", "type"))
        for name, value, usage, action in rows:
            self._term.print((f"  {name:<15}", "command"), value, tail=[(usage, "muted")],
                             action=f"{action}:{name}" + (" " if action == "type" else ""))

    def _say(self, name: str, value: str) -> None:
        self._term.print((f"  {name:<15}", "command"), (value, "success"))

    def _toggle(self, name: str, variable: tk.BooleanVar) -> None:
        if not self._busy():
            variable.set(not variable.get())
            self.app._on_setting_changed()
            self._say(name, "[x]" if variable.get() else "[ ]")

    def _option(self, name: str, args: list[str], allowed: tuple[str, ...]) -> str:
        """Value typed after the command, or empty when it is not one of the allowed ones."""
        value = args[0].lower() if args else ""
        if value not in allowed:
            self._term.print((f"{name}: elige entre {', '.join(allowed)}.", "warning"))
            return ""
        return "" if self._busy() else value

    def _format(self, args: list[str]) -> None:
        value = self._option("formato", args, tuple(VIDEO_FORMATS))
        if value:
            self.app.format_var.set(value)
            self.app._persist_settings()
            self._say("formato", value)

    def _quality(self, args: list[str]) -> None:
        value = self._option("calidad", args, tuple(AUDIO_QUALITIES))
        if value:
            self.app.set_audio_quality(value)
            self._say("calidad", self.app.audio_quality_var.get())

    def _session(self, args: list[str]) -> None:
        value = self._option("sesion", args, ("ninguna", "archivo", "firefox"))
        if value:
            self.app.select_session(value)
            self._say("sesion", self.app.session_var.get())

    def _folder(self, args: list[str]) -> None:
        if self._busy():
            return
        if args:
            folder = Path(" ".join(args).strip('"')).expanduser()
            if not folder.is_dir():
                self._term.print((f"{folder}: esa carpeta no existe.", "error"))
                return
            self.app.output_dir_var.set(str(folder))
            self.app._persist_settings()
        else:
            self.app._browse_folder()
        self._say("carpeta", self.app.output_dir_var.get())

    def _theme(self, args: list[str]) -> None:
        value = self._option("tema", args, tuple(look.THEMES))
        if value:
            self.app._select_theme(value)

    def _clear(self, _args: list[str]) -> None:
        self._term.clear()
