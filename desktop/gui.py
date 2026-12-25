from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from typing import TYPE_CHECKING, Any

# PyInstaller --windowed sets sys.stdout / sys.stderr to None; guard early.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Nothing here may load the extractors: they belong to the process of `desktop.service`.
from desktop import art, updates
from desktop import theme as look
from desktop.commands import SHORTCUTS, ConsoleCommands
from desktop.console import TABS, TITLE_BAR, NaviPane, Terminal
from desktop.service import Engine, EngineError
from desktop.widgets import (
    Button,
    Choice,
    EditionTab,
    OptionList,
    ProgressTrack,
    Stage,
    StatusLine,
    Toggle,
)
from engine import VERSION
from engine.options import (
    AUDIO_QUALITIES,
    FFMPEG_HELP,
    VIDEO_FORMATS,
    CookieSource,
    UniversalOptions,
    detect_ffmpeg,
)

if TYPE_CHECKING:
    from engine.media import DownloadChoice, DownloadResult, MediaAnalysis

NAME = "Yoink by Muted"
AUDIO_QUALITY_LABELS: dict[str, str] = {
    "0": "0 (Mejor VBR)",
    "320": "320 kbps",
    "256": "256 kbps",
    "192": "192 kbps",
    "128": "128 kbps",
    "96": "96 kbps",
}

SESSION_NONE = "Sin cookies"
SESSION_FILE = "Archivo cookies.txt..."
SESSION_FIREFOX = "Firefox"
_ENGINE_REST_MS = 60_000  # without work, before giving its memory back
_UPDATES_MS = 4_000  # after opening, when nothing else is being prepared


def _get_config_path(folder: str = "Yoink") -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / folder / "config.json"


def _default_output_dir() -> str:
    downloads = Path.home() / "Downloads"
    return str(downloads if downloads.exists() else Path.home())


def _load_config() -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "output_dir": _default_output_dir(),
        "video_format": "mp4",
        "audio_quality": "0",
        "allow_playlist": False,
        "embed_metadata": False,
        "embed_thumbnail": False,
        "download_subtitles": False,
        "auto_update": True,
        "theme": look.DEFAULT_THEME,
    }
    cfg_path = _get_config_path()
    if not cfg_path.is_file():
        cfg_path = _get_config_path("YTDownloader")  # its name before version 1.5
    try:
        if cfg_path.is_file():
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                defaults.update(loaded)
    except Exception:
        pass
    return defaults


def _save_config(data: dict[str, Any]) -> None:
    cfg_path = _get_config_path()
    try:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


def _format_speed(speed: float | None) -> str:
    if not speed or speed <= 0:
        return ""
    if speed >= 1024 * 1024:
        return f"{speed / (1024 * 1024):.2f} MiB/s"
    if speed >= 1024:
        return f"{speed / 1024:.0f} KiB/s"
    return f"{speed:.0f} B/s"


def _format_eta(eta: int | float | None) -> str:
    if eta is None or eta < 0:
        return ""
    total = int(eta)
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


class YoinkApp:
    MARGIN = 26
    WIDTH = 1200

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(NAME)
        height = max(660, min(780, self.root.winfo_screenheight() - 100))
        self.root.geometry(f"{self.WIDTH}x{height}")
        self.root.minsize(1060, 660)

        self._config = _load_config()
        self._theme = look.THEMES.get(
            str(self._config.get("theme")), look.THEMES[look.DEFAULT_THEME]
        )
        self._cancel_event: threading.Event | None = None
        self._engine = Engine()
        self._engine_rest: str | None = None  # timer that ends it
        self._worker_running = False
        self._analyzing = False
        self._generation = 0
        self._closed = False
        self._progress_indeterminate = False
        self._started = time.monotonic()
        self._has_ffmpeg: bool | None = None  # not known yet
        self.ytdlp_version = updates.engine_version()
        self.news = updates.news()  # a version of Yoink newer than this one
        self._looking = False

        # Analysis results, the inputs that produced them and the rows of the tree.
        self._analyzed: tuple[Any, ...] | None = None
        self._analyzed_cookies = CookieSource()
        self._rows: dict[str, tuple[MediaAnalysis, DownloadChoice | None]] = {}
        self._outdated = False

        self._audio_label_to_val = {v: k for k, v in AUDIO_QUALITY_LABELS.items()}

        self.output_dir_var = tk.StringVar(
            value=str(self._config.get("output_dir") or _default_output_dir())
        )
        self.playlist_var = tk.BooleanVar(
            value=bool(self._config.get("allow_playlist", False))
        )
        self.metadata_var = tk.BooleanVar(
            value=bool(self._config.get("embed_metadata", False))
        )
        self.thumbnail_var = tk.BooleanVar(
            value=bool(self._config.get("embed_thumbnail", False))
        )
        self.subtitles_var = tk.BooleanVar(
            value=bool(self._config.get("download_subtitles", False))
        )
        self.updates_var = tk.BooleanVar(value=bool(self._config.get("auto_update", True)))
        video_format = str(self._config.get("video_format") or "mp4")
        self.format_var = tk.StringVar(
            value=video_format if video_format in VIDEO_FORMATS else "mp4"
        )
        audio_quality = str(self._config.get("audio_quality") or "0")
        self.audio_quality_var = tk.StringVar(
            value=AUDIO_QUALITY_LABELS.get(audio_quality, AUDIO_QUALITY_LABELS["0"])
        )
        # The session is deliberately never persisted.
        self.session_var = tk.StringVar(value=SESSION_NONE)
        self.cookies_name_var = tk.StringVar()
        self._cookies_path: str | None = None
        self._last_session = SESSION_NONE

        self._build_ui()
        self._refresh_controls()
        self.stage.open(self.WIDTH, height)
        self._style_title_bar()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(300, self._look_for_ffmpeg)
        self.root.after(_UPDATES_MS, self._look_if_due)

    def _look_for_ffmpeg(self) -> None:
        self._has_ffmpeg = bool(detect_ffmpeg())
        if not self._has_ffmpeg:
            self._append_log(
                "warning",
                f"Falta ffmpeg, que convierte audio, imágenes y GIF y une los videos de alta calidad. {FFMPEG_HELP}",
            )

    def _build_ui(self) -> None:
        self.root.iconphoto(True, tk.PhotoImage(file=str(look.ASSETS / "icon.png")))
        self.stage = stage = Stage(self.root, self._draw)
        stage.pack(fill="both", expand=True)

        self.tabs = [
            EditionTab(stage, theme, self._select_theme, self._name_edition)
            for theme in look.THEMES.values()
        ]
        self.status = StatusLine(stage, "Pega un link y pulsa Analizar.")

        # Links
        self.urls_text = tk.Text(
            stage, height=3, width=20, relief="flat", bd=0, highlightthickness=0,
            wrap="none", undo=True,
        )
        self.urls_text.bind("<<Modified>>", self._on_links_modified)
        self.paste_btn = Button(stage, "Pegar", self._paste_url)
        self.clear_btn = Button(stage, "Limpiar", self._clear_urls)
        self.analyze_btn = Button(stage, "Analizar", self._start_analysis, "accent", "strong")
        self.session_combo = Choice(
            stage, self.session_var, (SESSION_NONE, SESSION_FILE, SESSION_FIREFOX),
            self._on_session_selected,
        )
        self.playlist_check = Toggle(
            stage, "Playlist completa", self.playlist_var, self._on_setting_changed
        )

        # Download options
        self.options = OptionList(stage, self._refresh_controls)

        # Settings
        self.format_combo = Choice(
            stage, self.format_var, VIDEO_FORMATS, self._on_container_selected
        )
        self.audio_combo = Choice(
            stage, self.audio_quality_var, [AUDIO_QUALITY_LABELS[q] for q in AUDIO_QUALITIES],
            self._persist_settings,
        )
        self.metadata_check = Toggle(
            stage, "Metadatos", self.metadata_var, self._persist_settings
        )
        self.thumbnail_check = Toggle(stage, "Portada", self.thumbnail_var, self._persist_settings)
        self.subtitles_check = Toggle(
            stage, "Subtítulos", self.subtitles_var, self._persist_settings
        )

        # Destination, actions and progress
        self.output_entry = tk.Entry(
            stage, textvariable=self.output_dir_var, relief="flat", bd=0, highlightthickness=0,
        )
        self.browse_btn = Button(stage, "Examinar...", self._browse_folder)
        self.open_dir_btn = Button(stage, "Abrir carpeta", self._open_folder)
        self.download_btn = Button(stage, "Descargar", self._start_download, "accent", "action")
        self.cancel_btn = Button(stage, "Cancelar", self._cancel_work, "danger")
        self.progress = ProgressTrack(stage)

        # Console edition
        self.navi = NaviPane(stage, self._navi_info)
        self.commands = ConsoleCommands(self)
        self.terminal = Terminal(
            stage, self.progress, SHORTCUTS, self.commands.run, self.commands.click,
            self.commands.names,
        )
        self.terminal.input.trace_add("write", self._on_console_typed)
        self.commands.welcome()

        self.log_text = tk.Text(
            stage, height=3, width=20, relief="flat", bd=0, highlightthickness=0,
            state="disabled", wrap="word",
        )

    def _draw(self, _width: int, height: int) -> None:
        theme = self._theme
        scene = self.stage.begin(theme)
        if theme.console:
            self._draw_console(scene)
        else:
            self._draw_panel(scene, height)

    def _draw_console(self, scene: look.Scene) -> None:
        """A terminal window: small portraits as tabs, the console and the NAVI pane."""
        stage, theme = self.stage, self._theme
        stage.show_scene()
        x, size = 10, EditionTab.SIZE // 2
        for control in self.tabs:
            active = control.edition.key == theme.key
            name = control.edition.label.lower()
            width = 46 + (stage.fonts["strong"].measure(name) if active else -10)
            if active:
                stage.create_rectangle(x, 5, x + width, TABS, fill=theme.sheet, outline="")
                stage.write(x + 38, TABS // 2 + 2, name, "strong")
            control.place((x + 6, 8, x + 6 + size, 8 + size))
            x += width + 6
        self._edition_label = stage.write(x + 10, TABS // 2 + 1, "", fill="#a8a8a8")
        self.terminal.place((0, TABS + 4, scene.data[1], scene.height))
        self.navi.place((scene.data[1], TABS, scene.width, scene.height))
        stage.finish()

    def _draw_panel(self, scene: look.Scene, height: int) -> None:
        """Lay out the panel of the edition, from both ends towards the options list."""
        stage, theme, fonts = self.stage, self._theme, self.stage.fonts
        left, right = scene.data[0] + self.MARGIN, scene.data[1] - self.MARGIN
        if theme.side == "left":
            left += 14
        else:
            right -= 14

        def label(x: int, y: int, text: str) -> int:
            """Write a caption and return where its control starts."""
            stage.write(x, y, text, fill=theme.muted)
            return x + fonts["body"].measure(text) + 10

        links = (left, 128, right - 104, 190)
        log = (left, height - 56, right, height - 10)
        action = (left, log[1] - 50, right, log[1] - 10)
        folder_y = action[1] - 40
        settings_y = folder_y - 62
        folder = (left + fonts["body"].measure("Destino") + 12, folder_y, right - 220,
                  folder_y + 30)
        sections = ((112, "Links"), (246, "Opciones de descarga"), (settings_y - 16, "Ajustes"),
                    (folder_y - 14, "Descarga"))
        options = (left, 260, right, settings_y - 28)

        for y, title in sections:
            start = left + fonts["section"].measure(title) + 12
            scene.paste(art.divider(theme, right - start), start, y - 7)
        title_width = fonts["title"].measure(NAME)
        title = None
        if theme.key == "rias":
            # The portraits take 60 pixels each at the end of the same line.
            limit = right - left - 60 * len(self.tabs) - 8
            title = art.title_image(NAME, theme, limit)
        if title:
            scene.paste(title, left - 10, 24 - title.height // 2)
        scene.paste(art.title_mark(theme.key, title_width, theme), left, 38)
        self.urls_text.configure(font=fonts["mono"])
        self.output_entry.configure(font=fonts["body"])
        self.log_text.configure(font=fonts["log"])
        stage.embed(self.urls_text, links)
        stage.embed(self.output_entry, folder)
        stage.embed(self.log_text, log)
        size, gap = EditionTab.SIZE, 8
        x, tabs = right - len(self.tabs) * (size + gap) + gap, []
        for control in self.tabs:
            tabs.append((control, (x, 12, x + size, 12 + size)))
            control.frame(tabs[-1][1])
            x += size + gap
        stage.show_scene()
        stage.place_embedded()
        for level, colour in (
            ("info", theme.text), ("success", theme.success),
            ("warning", theme.warning), ("error", theme.error),
        ):
            self.log_text.tag_configure(level, foreground=colour)
        stage.after_idle(self.log_text.see, "end")

        # Title, editions and status
        if not title:
            stage.write(left, 24, NAME, "title")
        self._edition_label = stage.write(left, 60, "", "edition", theme.link)
        self._name_edition(None)
        for control, box in tabs:
            control.place(box)
        self.status.place((left, 72, right, 94))
        for y, title in sections:
            stage.write(left, y, title, "section", theme.link)

        # Links
        self.paste_btn.place((right - 94, 128, right, 156))
        self.clear_btn.place((right - 94, 162, right, 190))
        self.analyze_btn.place((left, 200, left + 116, 230))
        x = label(left + 134, 214, "Sesión")
        session_end = x + 160
        self.session_combo.place((x, 201, session_end, 229))
        x = right - self.playlist_check.width
        self.playlist_check.place((x, 200, right, 230))
        stage.write(session_end + 10, 214, stage.fit(
            self.cookies_name_var.get(), "small", x - session_end - 22), "small", theme.muted)

        self.options.place(options)

        # Settings
        top, bottom = settings_y, settings_y + 28
        x = label(left, top + 13, "Video")
        self.format_combo.place((x, top, x + 78, bottom))
        x = label(x + 92, top + 13, "Audio")
        self.audio_combo.place((x, top, x + 134, bottom))
        x += 150
        toggles = (self.metadata_check, self.thumbnail_check, self.subtitles_check)
        spare = right - x - sum(toggle.width for toggle in toggles)
        for toggle in toggles:
            toggle.place((x, top, x + toggle.width, bottom))
            x += toggle.width + max(6, spare // 2)

        # Destination, actions and progress
        label(left, folder_y + 14, "Destino")
        self.browse_btn.place((right - 210, folder_y, right - 116, folder_y + 30))
        self.open_dir_btn.place((right - 108, folder_y, right, folder_y + 30))
        self.download_btn.place((left, action[1], left + 146, action[3]))
        self.cancel_btn.place((left + 156, action[1] + 5, left + 246, action[3] - 5))
        self.progress.place((left + 262, action[1] + 4, right, action[3] - 5))
        stage.finish()

    def _name_edition(self, theme: look.Theme | None) -> None:
        """Name of the edition in use or, while pointing at a portrait, of that one."""
        shown = theme or self._theme
        text = f"{shown.label} Edition" + (f" · {shown.series}" if shown.series else "")
        if self._theme.console and theme in (None, self._theme):
            text = ""
        self.stage.itemconfigure(self._edition_label, text=text)

    def _navi_info(self) -> dict[str, Any]:
        """Live data for the side pane of the console edition."""
        moods = {"calm": "en espera", "busy": "trabajando", "happy": "listo", "worried": "revisar"}
        minutes = int(time.monotonic() - self._started) // 60
        hours, minutes = divmod(minutes, 60)
        info: dict[str, Any] = {
            "estado": moods[self.status.mood],
            "links": str(len(self._get_urls())),
            "opciones": str(sum(1 for _, choice in self._rows.values() if choice is not None)),
            "elegidas": str(len(self._selected_downloads())),
            "sesión": self.session_var.get().lower().rstrip("."),
            "uptime": f"{hours} h {minutes} min" if hours else f"{minutes} min",
            "yt-dlp": self.ytdlp_version,
            "ffmpeg": {None: "", True: "ok", False: "no encontrado"}[self._has_ffmpeg],
        }
        folder = Path(self.output_dir_var.get().strip() or _default_output_dir()).expanduser()
        try:
            disk = shutil.disk_usage(folder.anchor or folder)
        except OSError:
            info["espacio"] = "sin acceso"
        else:
            info["disco"] = round(disk.used / disk.total * 100)
            info["espacio"] = f"{disk.free / 1024 ** 3:.1f} GiB libres"
        return info

    def _select_theme(self, key: str) -> None:
        if key == self._theme.key:
            return
        self._theme = look.THEMES[key]
        self._style_title_bar()
        self.stage.focus_set()
        self.stage.redraw()
        self._persist_settings()

    def _style_title_bar(self) -> None:
        theme = self._theme
        look.style_title_bar(self.root, TITLE_BAR if theme.console else theme.sheet, theme.light)

    def _say(self, text: str, mood: str = "calm", console: str | None = None) -> None:
        """Report the status; `console` is its wording for the console edition."""
        self.status.say(text, mood)
        if mood == "busy":
            self.terminal.work(text)
        elif self.terminal.live is not None:
            self.terminal.work(None)
            if console != "":
                role = {"happy": "success", "worried": "warning"}.get(mood, "text")
                self.terminal.print((console or text, role))

    def _on_links_modified(self, _event: Any = None) -> None:
        if self.urls_text.edit_modified():
            self.urls_text.edit_modified(False)
            self._on_setting_changed(persist=False)
            if any("://" in url for url in self._get_urls()):
                self._prepare_engine()

    def _on_console_typed(self, *_args: str) -> None:
        if "://" in self.terminal.input.get():
            self._prepare_engine()

    def _prepare_engine(self) -> None:
        """Start the engine as soon as there is a link, so it is ready for the analysis."""
        if not self._engine.running:
            threading.Thread(target=self._engine.start, daemon=True).start()
        self._rest_engine()

    def _rest_engine(self) -> None:
        """End the engine after a while without work: it takes more memory than the window."""

        def end() -> None:
            self._engine_rest = None
            if not self._worker_running:
                self._engine.close()

        if self._engine_rest:
            self.root.after_cancel(self._engine_rest)
        self._engine_rest = self.root.after(_ENGINE_REST_MS, end)

    # --- Updates ----------------------------------------------------------

    def _look_if_due(self) -> None:
        """Once a day; an open window looks again when it ends some work."""
        if self.updates_var.get() and updates.due():
            self.look_for_updates(automatic=True)

    def look_for_updates(self, automatic: bool = False) -> None:
        """Only the console asks for it; by itself it just leaves a line in the record."""
        if self._looking:
            return
        self._looking = True
        if not automatic:
            self._say("Buscando actualizaciones…", "busy")

        def _worker() -> None:
            try:
                answer = updates.ask(automatic)
            except (OSError, ValueError, subprocess.SubprocessError):
                answer = {"error": "No se pudo buscar actualizaciones."}
            self._post(self._show_updates, answer, automatic)

        threading.Thread(target=_worker, daemon=True).start()

    def _show_updates(self, answer: dict[str, Any], automatic: bool) -> None:
        self._looking = False
        engine, self.news = answer.get("engine", {}), updates.news()
        if engine.get("changed"):
            self.ytdlp_version = engine["version"]
            if not self._worker_running:
                self._engine.close()  # the next one starts with the new extractors
            self._append_log("success", f"Motor actualizado a yt-dlp {engine['version']}.")
        if automatic:
            return
        error = answer.get("error") or engine.get("error")
        if error:
            self._say(error, "worried")
        elif self.news:
            self._say(f"Ya está Yoink {self.news}. Repite actualizar para abrir su página.", "happy")
        else:
            self._say(f"Todo al día: Yoink {VERSION}, yt-dlp {self.ytdlp_version}.", "happy")

    def open_news(self) -> None:
        """The page of the new version, with what it brings."""
        try:
            os.startfile(updates.PAGE)
        except OSError as exc:
            self._warn("Error", f"No se pudo abrir la página:\n{exc}", "showerror")

    # --- Settings ---------------------------------------------------------

    def _on_setting_changed(self, persist: bool = True) -> None:
        """Links, playlist mode and session define the analysis; changing them outdates it."""
        if persist:
            self._persist_settings()
        if self._analyzed is None or self._analyzing:
            return
        outdated = self._analyzed != self._inputs()
        if outdated != self._outdated:
            self._outdated = outdated
            self._say(
                "Cambiaron los links o la sesión: vuelve a analizar."
                if outdated
                else "Análisis vigente."
            )
        self._refresh_controls()

    def set_audio_quality(self, quality: str) -> None:
        self.audio_quality_var.set(AUDIO_QUALITY_LABELS[quality])
        self._persist_settings()

    def select_session(self, name: str) -> None:
        self.session_var.set(
            {"archivo": SESSION_FILE, "firefox": SESSION_FIREFOX}.get(name, SESSION_NONE))
        self._on_session_selected()

    def _on_container_selected(self, _event: Any = None) -> None:
        for iid, (analysis, choice) in self._rows.items():
            if choice is not None:
                self.options.set_text(iid, self._choice_label(analysis, choice))
        self._persist_settings()

    def _on_session_selected(self, _event: Any = None) -> None:
        selected = self.session_var.get()
        if selected == SESSION_FILE:
            from tkinter import filedialog

            path = filedialog.askopenfilename(
                title="Elegir archivo cookies.txt",
                filetypes=[("Cookies (*.txt)", "*.txt"), ("Todos los archivos", "*.*")],
            )
            if not path:
                self.session_var.set(self._last_session)
                return
            self._cookies_path = path
        self.cookies_name_var.set(
            Path(self._cookies_path).name if selected == SESSION_FILE else ""
        )
        self._last_session = selected
        self.stage.redraw()
        self._on_setting_changed(persist=False)

    def _cookie_source(self) -> CookieSource:
        selected = self.session_var.get()
        if selected == SESSION_FILE and self._cookies_path:
            return CookieSource("file", self._cookies_path)
        if selected == SESSION_FIREFOX:
            return CookieSource("firefox")
        return CookieSource()

    def _inputs(self) -> tuple[Any, ...]:
        return (tuple(self._get_urls()), bool(self.playlist_var.get()), self._cookie_source())

    def _get_urls(self) -> list[str]:
        raw = self.urls_text.get("1.0", "end")
        return [line.strip() for line in raw.splitlines() if line.strip()]

    def _paste_url(self) -> None:
        try:
            clip = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        if not clip:
            return
        existing = self.urls_text.get("1.0", "end").strip()
        if existing:
            self.urls_text.insert("end", "\n" + clip)
        else:
            self.urls_text.delete("1.0", "end")
            self.urls_text.insert("1.0", clip)
        self._start_analysis()

    def _clear_urls(self) -> None:
        self.urls_text.delete("1.0", "end")

    def _browse_folder(self) -> None:
        from tkinter import filedialog

        initial = self.output_dir_var.get().strip() or _default_output_dir()
        if not Path(initial).exists():
            initial = _default_output_dir()
        selected = filedialog.askdirectory(initialdir=initial, title="Elegir carpeta de destino")
        if selected:
            self.output_dir_var.set(selected)
            self._persist_settings()

    def _open_folder(self) -> None:
        target = Path(self.output_dir_var.get().strip() or _default_output_dir()).expanduser()
        target.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(target))
        except Exception as exc:
            self._warn("Error", f"No se pudo abrir la carpeta:\n{exc}", "showerror")

    @staticmethod
    def _warn(title: str, message: str, kind: str = "showwarning") -> None:
        from tkinter import messagebox

        getattr(messagebox, kind)(title, message)

    def _append_log(self, level: str, message: str) -> None:
        tag = level if level in {"info", "success", "warning", "error"} else "info"
        if not (message.startswith("[download]") and "% of" in message):  # the bar shows it
            self.terminal.print((message, "muted" if tag == "info" else tag))
        self.log_text.configure(state="normal")
        # No trailing newline: it would waste one of the few visible lines.
        separator = "\n" if self.log_text.index("end-1c") != "1.0" else ""
        self.log_text.insert("end", separator + message, tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _post(self, callback: Any, *args: Any) -> None:
        """Run callback on the Tk thread; ignored once the window is closing."""

        def _run() -> None:
            if not self._closed:
                callback(*args)

        try:
            self.root.after(0, _run)
        except (RuntimeError, tk.TclError):
            pass

    def _refresh_controls(self) -> None:
        busy = self._worker_running
        state = "disabled" if busy else "normal"
        for widget in (
            self.analyze_btn, self.paste_btn, self.clear_btn, self.browse_btn,
            self.playlist_check, self.metadata_check, self.thumbnail_check, self.subtitles_check,
        ):
            widget.configure(state=state)
        for combo in (self.format_combo, self.audio_combo, self.session_combo):
            combo.configure(state=state)
        ready = not busy and not self._outdated and bool(self._rows) and bool(
            self._selected_downloads()
        )
        self.download_btn.configure(state="normal" if ready else "disabled")
        self.cancel_btn.configure(state="normal" if busy else "disabled")

    def _set_busy(self, busy: bool) -> None:
        self._worker_running = busy
        self._refresh_controls()
        self._rest_engine()
        if not busy:
            self._look_if_due()

    def _set_indeterminate(self, active: bool) -> None:
        if active != self._progress_indeterminate:
            self._progress_indeterminate = active
            self.progress.set_indeterminate(active)

    # --- Analysis ---------------------------------------------------------

    def _clear_results(self) -> None:
        self.options.clear()
        self._rows.clear()
        self.commands.reset()
        self._analyzed = None
        self._outdated = False

    def _start_analysis(self) -> None:
        if self._worker_running:
            return
        urls = self._get_urls()
        if not urls:
            self._warn("Faltan links", "Pega al menos un link.")
            return

        self._clear_results()
        inputs = self._inputs()
        cookies = self._analyzed_cookies = inputs[2]
        allow_playlist = inputs[1]
        self._analyzed = inputs
        self._generation += 1
        generation = self._generation
        self._analyzing = True
        self._cancel_event = cancel = threading.Event()
        self._set_busy(True)
        self.progress.set(0.0)
        self._set_indeterminate(True)
        self._say(f"Analizando 1 de {len(urls)}...", "busy")

        def _on_log(level: str, msg: str) -> None:
            self._post(self._append_log, level, msg)

        def _worker() -> None:
            for position, url in enumerate(urls, start=1):
                if cancel.is_set():
                    return
                analysis, error = None, None
                try:
                    analysis = self._engine.analyze(url, cookies, allow_playlist, _on_log)
                except EngineError as exc:
                    error = str(exc)
                self._post(
                    self._add_result, generation, url, analysis, error, position, len(urls)
                )
            self._post(self._finish_analysis, generation)

        threading.Thread(target=_worker, daemon=True).start()

    def _choice_label(self, analysis: MediaAnalysis, choice: DownloadChoice) -> str:
        label = choice.label
        if choice.target == "mp4" and analysis.items[choice.items[0]].engine == "ytdl":
            label = label.replace("MP4", self.format_var.get().upper())
        return label

    def _add_result(
        self,
        generation: int,
        url: str,
        analysis: MediaAnalysis | None,
        error: str | None,
        position: int,
        total: int,
    ) -> None:
        if generation != self._generation:
            return
        if analysis is None:
            self.options.insert("", url, error or "", "failed")
            self._append_log("error", f"{url}: {error}")
        else:
            parent = self.options.insert(
                "", f"{analysis.site} · {analysis.title}",
                f"{len(analysis.choices)} opciones", "link",
            )
            self._rows[parent] = (analysis, None)
            numbered = []
            for choice in analysis.choices:
                detail = choice.detail
                if choice.recommended:
                    detail = f"Recomendada · {detail}" if detail else "Recomendada"
                child = self.options.insert(
                    parent, self._choice_label(analysis, choice), detail
                )
                self._rows[child] = (analysis, choice)
                numbered.append((child, self._choice_label(analysis, choice), choice))
                if choice.recommended:
                    self.options.select(child)
            self.commands.show_result(analysis, numbered)
        if position < total:
            self._say(f"Analizando {position + 1} de {total}...", "busy")

    def _finish_analysis(self, generation: int) -> None:
        if generation != self._generation:
            return
        self._analyzing = False
        self._cancel_event = None
        self._set_indeterminate(False)
        found = sum(1 for _, choice in self._rows.values() if choice is None)
        if found:
            self._say("Elige las opciones y pulsa Descargar.", "happy",
                      self.commands.finished_text)
        else:
            self._say("No se encontraron opciones de descarga.", "worried")
        self._set_busy(False)
        self._on_setting_changed(persist=False)
        self.commands.analysis_ready()

    # --- Download ---------------------------------------------------------

    def _selected_downloads(self) -> list[tuple[MediaAnalysis, DownloadChoice]]:
        """Selected options in tree order; a selected link means its recommended option."""
        selected = self.options.selection()
        downloads: list[tuple[MediaAnalysis, DownloadChoice]] = []
        seen: set[tuple[int, str]] = set()
        for iid, (analysis, choice) in self._rows.items():
            if iid not in selected:
                continue
            choice = choice or analysis.recommended
            key = (id(analysis), choice.id)
            if key not in seen:
                seen.add(key)
                downloads.append((analysis, choice))
        return downloads

    def _start_download(self) -> None:
        if self._worker_running or self._outdated:
            return
        downloads = self._selected_downloads()
        if not downloads:
            self._warn("Sin selección", "Elige al menos una opción de la lista.")
            return
        out_str = self.output_dir_var.get().strip()
        if not out_str:
            self._warn("Carpeta inválida", "Selecciona una carpeta de destino.")
            return

        output_dir = Path(out_str).expanduser()
        self._persist_settings()
        options = UniversalOptions(
            video_format=self.format_var.get(),
            audio_quality=self._audio_label_to_val.get(self.audio_quality_var.get(), "0"),
            embed_metadata=self.metadata_var.get(),
            embed_thumbnail=self.thumbnail_var.get(),
            download_subtitles=self.subtitles_var.get(),
            cookies=self._analyzed_cookies,
        )

        self._cancel_event = cancel = threading.Event()
        self._set_busy(True)
        self._set_indeterminate(False)
        self.progress.set(0.0)
        self._say("Iniciando descarga...", "busy")
        self._append_log("info", f"Iniciando descarga hacia: {output_dir}")

        def _on_log(level: str, msg: str) -> None:
            self._post(self._append_log, level, msg)

        def _worker() -> None:
            from engine.media import DownloadResult

            results: list[DownloadResult] = []
            total = len(downloads)
            for position, (analysis, choice) in enumerate(downloads, start=1):
                if cancel.is_set():
                    break

                def _on_progress(info: dict[str, Any], position: int = position) -> None:
                    if total > 1:
                        info = {**info, "index": position, "total": total}
                    self._post(self._handle_progress, info)

                try:
                    result = self._engine.download(
                        analysis, choice, output_dir, options, _on_progress, _on_log)
                except EngineError as exc:
                    _on_log("error", str(exc))
                    result = DownloadResult(url=analysis.url, success=False, error=str(exc))
                results.append(result)
            self._post(self._finish_download, results, total)

        threading.Thread(target=_worker, daemon=True).start()

    def _handle_progress(self, info: dict[str, Any]) -> None:
        idx = info.get("index", 1)
        total = info.get("total", 1)
        status = info.get("status", "")
        percent = info.get("percent")

        if status == "postprocessing":
            self._set_indeterminate(True)
            self._say(f"[{idx}/{total}] Procesando con ffmpeg...", "busy")
            return

        self._set_indeterminate(False)
        if percent is not None:
            self.progress.set(percent)
            pct_text = f"{percent:.1f}%"
        else:
            pct_text = "..."

        parts = [f"[{idx}/{total}] {pct_text}"]
        speed_txt = _format_speed(info.get("speed"))
        eta_txt = _format_eta(info.get("eta"))
        if speed_txt:
            parts.append(speed_txt)
        if eta_txt:
            parts.append(f"ETA {eta_txt}")

        if status == "finished":
            self.progress.set(100.0)
            parts = [f"[{idx}/{total}] 100% · Descargado"]

        self._say(" · ".join(parts), "busy")

    def _cancel_work(self) -> None:
        if not self._cancel_event or self._cancel_event.is_set():
            return
        self._cancel_event.set()
        if self._analyzing:
            # A running probe cannot be interrupted: leave that engine and discard what it returns.
            self._engine.close()
            self._generation += 1
            self._analyzing = False
            self._clear_results()
            self._set_indeterminate(False)
            self._say("Análisis cancelado.")
            self._append_log("warning", "Análisis cancelado.")
            self._set_busy(False)
        else:
            self._engine.cancel()
            self.cancel_btn.configure(state="disabled")
            self._say("Cancelando descarga...", "busy")
            self._append_log("warning", "Solicitud de cancelación enviada...")

    def _finish_download(self, results: list[DownloadResult], total: int) -> None:
        cancelled = bool(self._cancel_event and self._cancel_event.is_set())
        self._cancel_event = None
        self._set_indeterminate(False)
        self._set_busy(False)

        ok_count = sum(1 for r in results if r.success)
        if cancelled:
            self.progress.set(0.0)
            self._say(f"Descarga cancelada ({ok_count}/{total} completado(s)).")
        elif ok_count == total:
            self.progress.set(100.0)
            self._say(f"¡Completado! ({ok_count}/{total})", "happy")
        else:
            self._say(
                f"Finalizado: {ok_count}/{total} completado(s). Mira el registro.", "worried"
            )

    def _persist_settings(self) -> None:
        self._config.update(
            {
                "output_dir": self.output_dir_var.get().strip() or _default_output_dir(),
                "video_format": self.format_var.get(),
                "audio_quality": self._audio_label_to_val.get(self.audio_quality_var.get(), "0"),
                "allow_playlist": self.playlist_var.get(),
                "embed_metadata": self.metadata_var.get(),
                "embed_thumbnail": self.thumbnail_var.get(),
                "download_subtitles": self.subtitles_var.get(),
                "auto_update": self.updates_var.get(),
                "theme": self._theme.key,
            }
        )
        _save_config(self._config)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._persist_settings()
        self._closed = True
        if self._cancel_event:
            self._cancel_event.set()
        self._engine.close()  # it cancels the download in progress and removes its files
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    root.withdraw()  # until everything is drawn
    YoinkApp(root)
    look.reveal(root)
    root.mainloop()


if __name__ == "__main__":
    main()
