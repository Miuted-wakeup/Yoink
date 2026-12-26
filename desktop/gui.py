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
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

from PIL import Image, ImageTk

# PyInstaller --windowed sets sys.stdout / sys.stderr to None; guard early.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Nothing here may load the extractors: they belong to the process of `desktop.service`.
from desktop import art, updates
from desktop import theme as look
from desktop.notice import Notice
from desktop.commands import SHORTCUTS, ConsoleCommands
from desktop.console import TABS, TITLE_BAR, NaviPane, Terminal
from desktop.history import History, moment, size
from desktop.service import Engine, EngineError
from desktop.widgets import (
    Button,
    Choice,
    EditionTab,
    FileList,
    Link,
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

START = "También con Ctrl+V, en cualquier parte de la ventana."
KINDS = (("video", "Video"), ("audio", "Audio"), ("gif", "GIF"), ("image", "Imagen"))
WHEN_DONE = {"notify": "Avisar", "folder": "Abrir la carpeta", "nothing": "Nada"}
NOWHERE = (0, 0, 0, 0)

SESSION_NONE = "Sin cookies"
SESSION_FILE = "Archivo cookies.txt..."
SESSION_FIREFOX = "Firefox"
_ENGINE_REST_MS = 60_000  # without work, before giving its memory back
_UPDATES_MS = 4_000  # after opening, when nothing else is being prepared
_LARGE_PICTURE = 16_000_000  # pixels; more than this is too much memory for a thumbnail


def _get_config_path(folder: str = "Yoink") -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / folder / "config.json"


def _default_output_dir() -> str:
    downloads = Path.home() / "Downloads"
    return str(downloads if downloads.exists() else Path.home())


def _has_saved_config() -> bool:
    return _get_config_path().is_file() or _get_config_path("YTDownloader").is_file()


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
        "when_done": "notify",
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
    return f"{speed / 1e6:.1f} MB/s" if speed >= 1e6 else f"{speed / 1e3:.0f} KB/s"


def _format_eta(eta: int | float | None) -> str:
    if eta is None or eta < 0:
        return ""
    if eta < 60:
        return f"faltan {eta:.0f} s"
    hours, minutes = divmod(round(eta / 60), 60)
    return f"faltan {hours} h {minutes} min" if hours else f"faltan {minutes} min"


class Task(NamedTuple):
    """A download, which waits for its turn."""

    analysis: MediaAnalysis
    choice: DownloadChoice
    folder: Path
    options: UniversalOptions
    title: str
    label: str
    job: int


class YoinkApp:
    MARGIN = 26
    WIDTH = 1200
    FOOT = 78  # last part of the panel: where it is saved, the progress and the main button

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(NAME)
        height = max(660, min(780, self.root.winfo_screenheight() - 100))
        self.root.geometry(f"{self.WIDTH}x{height}")
        self.root.minsize(1060, 660)

        self._had_config = _has_saved_config()
        self._config = _load_config()
        self._theme = look.THEMES.get(
            str(self._config.get("theme")), look.THEMES[look.DEFAULT_THEME]
        )
        self._engine = Engine()
        self._engine_rest: str | None = None  # timer that ends it
        self._analyzing = False
        self._search_job = 0
        self._generation = 0
        self._closed = False
        self.history = History(_get_config_path().with_name("downloads.json"))
        self._queue: list[Task] = []  # downloads that wait
        self._task: Task | None = None  # and the one in progress
        self._stopping = False
        self._tally = [0, 0]  # finished and well finished since there was nothing to do
        self._progress_text = ""
        self._last: dict[str, Any] | None = None  # what ended last, for the foot of the panel

        # What the panel shows: see `_layout`.
        self._view = "main"  # or "settings", "files" and "record"
        self._area: tuple[int, int, int] | None = None  # left, right and height of the panel
        self._now: list[ImageTk.PhotoImage] = []
        self._windows: dict[tk.Widget, int] = {}  # native text widgets and their place
        self._field_state: tuple[Any, ...] = ()
        self._thumbnail: Image.Image | None = None
        self._failed: list[tuple[str, str]] = []  # links without options, and why
        self._sent = False  # the options in sight are already in the queue
        self._sheet: int | None = None  # text of the progress, if it is in sight, and its room
        self._sheet_room = 0
        self._started = time.monotonic()
        self._has_ffmpeg: bool | None = None  # not known yet
        self.ytdlp_version = updates.engine_version()
        self.news = updates.news()  # a version of Yoink newer than this one
        self._looking = False
        self._found = ""  # what the last search for updates said, for the settings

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
        self.when_var = tk.StringVar(
            value=WHEN_DONE.get(str(self._config.get("when_done")), WHEN_DONE["notify"]))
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
        self.notice = Notice(self)
        self.stage.open(self.WIDTH, height)
        self._style_title_bar()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Control-v>", self._on_paste_key)
        self.root.bind("<Escape>", self._on_escape)
        self.root.after(300, self._look_for_ffmpeg)
        self.root.after(_UPDATES_MS, self._look_if_due)
        self.root.after(100, lambda: self.notice.on_start(self._had_config))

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
        self.files_link = Link(stage, "Mis descargas", lambda: self._show_view("files"), "folder")
        self.settings_link = Link(stage, "Ajustes", lambda: self._show_view("settings"), "gear")

        # The link
        self.urls_text = tk.Text(
            stage, height=1, width=20, relief="flat", bd=0, highlightthickness=0,
            wrap="none", undo=True,
        )
        self.urls_text.bind("<<Modified>>", self._on_links_modified)
        self.urls_text.bind("<Return>", self._on_enter)
        self.urls_text.bind("<Shift-Return>", lambda _event: None)  # another line, as usual
        self.urls_text.bind("<Tab>", self._leave_field)
        self.hint = tk.Label(self.urls_text, text="Pega un link", bd=0, padx=0, cursor="xterm")
        self.hint.bind("<Button-1>", lambda _event: self.urls_text.focus_set())
        self.clear_link = Link(stage, "", self._clear_urls, "close")
        self.paste_btn = Button(stage, "Pegar", self._paste_or_search, "accent", "action")
        self.status = StatusLine(stage, START)

        # Its options
        self.options = OptionList(stage, self._on_selection)
        self.search = ProgressTrack(stage, figures=False)
        self.stop_link = Link(stage, "Cancelar", self._cancel_search)
        self.kind_btns = {kind: Button(stage, name, lambda kind=kind: self._show_kind(kind))
                          for kind, name in KINDS}
        self.again_btn = Button(stage, "Reintentar", self._start_analysis, "accent", "strong")
        self.session_btn = Button(stage, "Elegir una sesión", lambda: self._show_view("settings"))

        # Foot: destination, progress and the main button
        self.folder_link = Link(stage, "", self._open_folder, lit=True)
        self.change_link = Link(stage, "Cambiar", self._browse_folder)
        self.last_link = Link(stage, "", self._open_last, lit=True)
        self.reveal_link = Link(stage, "Ver en la carpeta", self._reveal_last)
        self.why_link = Link(stage, "Ver por qué", lambda: self._show_view("files"))
        self.empty_link = Link(stage, "Vaciar la cola", self._empty_queue)
        self.download_btn = Button(stage, "Descargar", self._start_download, "accent", "action")
        self.cancel_btn = Button(stage, "Cancelar", self._cancel_download, "danger")
        self.progress = ProgressTrack(stage)

        # Settings
        self.format_combo = Choice(
            stage, self.format_var, VIDEO_FORMATS, self._persist_settings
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
        self.playlist_check = Toggle(
            stage, "Listas completas", self.playlist_var, self._on_setting_changed
        )
        self.session_combo = Choice(
            stage, self.session_var, (SESSION_NONE, SESSION_FILE, SESSION_FIREFOX),
            self._on_session_selected,
        )
        self.output_entry = tk.Entry(
            stage, textvariable=self.output_dir_var, relief="flat", bd=0, highlightthickness=0,
        )
        self.browse_btn = Button(stage, "Examinar...", self._browse_folder)
        self.when_combo = Choice(
            stage, self.when_var, WHEN_DONE.values(), self._persist_settings
        )
        self.updates_check = Toggle(
            stage, "Autoactualizar", self.updates_var, self._persist_settings
        )
        self.look_btn = Button(stage, "", self._look_or_open)
        self.record_btn = Button(stage, "Ver registro", lambda: self._show_view("record"))
        self.changes_btn = Button(stage, "Ver cambios", self.open_changes)
        self.back_btn = Button(stage, "Listo", lambda: self._show_view("main"), "accent", "strong")

        self.files = FileList(stage, self._file_rows, self._act_on_file)
        self.log_text = tk.Text(
            stage, height=3, width=20, relief="flat", bd=0, highlightthickness=0,
            state="disabled", wrap="word",
        )
        self._movable: list[Any] = [  # everything that `_layout` puts in its place
            self.files_link, self.settings_link, self.clear_link, self.paste_btn,
            self.status, self.options, self.search, self.stop_link, *self.kind_btns.values(),
            self.again_btn, self.session_btn, self.format_combo, self.audio_combo,
            self.metadata_check, self.thumbnail_check, self.subtitles_check, self.playlist_check,
            self.session_combo, self.browse_btn, self.when_combo, self.updates_check, self.look_btn,
            self.record_btn, self.changes_btn, self.back_btn, self.files,
        ]
        self._foot: list[Any] = [
            self.folder_link, self.change_link, self.last_link, self.reveal_link, self.why_link,
            self.empty_link, self.download_btn, self.cancel_btn, self.progress,
        ]

        # Console edition
        self.navi = NaviPane(stage, self._navi_info)
        self.commands = ConsoleCommands(self)
        self.terminal = Terminal(
            stage, self.progress, SHORTCUTS, self.commands.run, self.commands.click,
            self.commands.names,
        )
        self.terminal.input.trace_add("write", self._on_console_typed)
        self.commands.welcome()

    def _draw(self, _width: int, height: int) -> None:
        theme = self._theme
        scene = self.stage.begin(theme)
        self._windows.clear()
        self._area = self._sheet = None
        if theme.console:
            self._draw_console(scene)
        else:
            self._draw_panel(scene, height)
        if hasattr(self, "notice"):
            self.notice.sync()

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
        """Background, title and editions; what changes with the moment is placed by `_layout`."""
        stage, theme, fonts = self.stage, self._theme, self.stage.fonts
        left, right = scene.data[0] + self.MARGIN, scene.data[1] - self.MARGIN
        if theme.side == "left":
            left += 14
        else:
            right -= 14
        title_width = fonts["title"].measure(NAME)
        title = None
        if theme.key == "rias":
            # The portraits take 60 pixels each at the end of the same line.
            limit = right - left - 60 * len(self.tabs) - 8
            title = art.title_image(NAME, theme, limit)
        if title:
            scene.paste(title, left - 10, 24 - title.height // 2)
        scene.paste(art.title_mark(theme.key, title_width, theme), left, 38)
        size, gap = EditionTab.SIZE, 8
        x, tabs = right - len(self.tabs) * (size + gap) + gap, []
        for control in self.tabs:
            tabs.append((control, (x, 12, x + size, 12 + size)))
            control.frame(tabs[-1][1])
            x += size + gap
        stage.show_scene()
        for level, colour in (
            ("info", theme.text), ("success", theme.success),
            ("warning", theme.warning), ("error", theme.error),
        ):
            self.log_text.tag_configure(level, foreground=colour)
        if not title:
            stage.write(left, 24, NAME, "title")
        self._edition_label = stage.write(left, 60, "", "edition", theme.link)
        self._name_edition(None)
        for control, box in tabs:
            control.place(box)
        self._area = (left, right, height)
        self._stand = self.options.prepare((left, 200, right, height - self.FOOT - 10))
        self._layout()
        stage.finish()

    # --- What the panel shows at each moment ------------------------------

    def _layout(self) -> None:
        """Put in its place what this moment needs and hide the rest.

        The background is already painted, so it is immediate and nothing blinks.
        """
        if self._area is None:
            return
        stage, (left, right, height) = self.stage, self._area
        stage.delete("now")
        self._now = []
        for control in self._movable:
            if control.box != NOWHERE:
                control.place(NOWHERE)
        seen = set(self._windows)
        x = right
        for link, view in ((self.settings_link, "settings"), (self.files_link, "files")):
            link.lit = self._view == view
            x = link.put(x, 87, end=True) - 22
        used = {"settings": self._layout_settings, "files": self._layout_files,
                "record": self._layout_record}.get(self._view, self._layout_main)(left, right, height)
        for widget in seen - set(used):
            stage.itemconfigure(self._windows[widget], state="hidden")
        self._layout_foot()
        if hasattr(self, "notice"):
            self.notice.sync()

    def _image(self, picture: Image.Image, x: int, y: int, tag: str = "now") -> None:
        self._now.append(ImageTk.PhotoImage(picture))
        self.stage.create_image(x, y, image=self._now[-1], anchor="nw", tags=tag)

    def _embed(self, widget: tk.Text | tk.Entry, box: tuple[int, int, int, int], font: str,
               end: int = 14, lines: int = 1) -> None:
        """Native text over a plate; it stays where it was if it was already in sight."""
        stage, theme, (x0, y0, x1, y1) = self.stage, self._theme, box
        self._image(art.plate(theme.key, x1 - x0, y1 - y0, theme.field, theme.line), x0, y0)
        widget.configure(bg=theme.field, fg=theme.text, insertbackground=theme.text,
                         selectbackground=theme.accent, selectforeground=theme.on_accent,
                         font=stage.fonts[font])
        line = stage.fonts[font].metrics("linespace")
        place, size = (x0 + 14, (y0 + y1) // 2), {
            "width": x1 - x0 - 14 - end, "height": lines * line + 4}
        if widget in self._windows:
            stage.coords(self._windows[widget], *place)
            stage.itemconfigure(self._windows[widget], state="normal", **size)
        else:
            self._windows[widget] = stage.create_window(*place, window=widget, anchor="w", **size)

    def _layout_main(self, left: int, right: int, height: int) -> list[tk.Widget]:
        stage, theme = self.stage, self._theme
        self._field_state = filled, lines, action = self._describe_field()
        links = (left, 108, right - 128, 156 + 17 * (lines - 1))
        self._embed(self.urls_text, links, "mono", 42 if filled else 14, lines)
        self.hint.configure(bg=theme.field, fg=theme.muted, font=stage.fonts["body"])
        if filled:
            self.hint.place_forget()
            self.clear_link.put(links[2] - 34, 132)
        else:
            self.hint.place(x=0, rely=0.5, anchor="w")
        self.paste_btn.text = action
        self.paste_btn.kind, self.paste_btn.font = (
            ("plain", "body") if action == "Pegar otro" else ("accent", "action"))
        self.paste_btn.place((right - 118, 108, right, 156))
        y = links[3] + 9
        self.status.place((left + 2, y, right - (180 if self._analyzing and self._rows else 0), y + 22))
        top, bottom = y + 36, height - self.FOOT - 12
        middle = (left + right) // 2
        if self._rows:
            if self._analyzing:
                self.search.place((right - 160, y, right, y + 17))
            self._layout_results(left, right, top, bottom)
        elif self._failed:
            self._layout_trouble(middle, (top + bottom) // 2, right - left - 90)
        else:
            self.options.place((left, top, right, bottom))
            if self._analyzing:
                self.search.place((middle - 130, self._stand + 16, middle + 130, self._stand + 36))
                self.stop_link.put(middle - self.stop_link.width // 2, self._stand + 60)
        return [self.urls_text]

    def _layout_results(self, left: int, right: int, top: int, bottom: int) -> None:
        """One link has its thumbnail and types of file; several are a list with their names."""
        stage, theme = self.stage, self._theme
        links = [analysis for analysis, choice in self._rows.values() if choice is None]
        if not self.options.headings:
            analysis = links[0]
            self._image(art.thumbnail(theme, self._thumbnail, (160, 90)), left, top)
            self._mark_length(analysis, left + 160, top + 90)
            x, room = left + 178, right - left - 178
            stage.write(x, top + 14, stage.fit(analysis.title or analysis.site, "action", room),
                        "action", tags="now")
            about = [analysis.site]
            if len(analysis.items) > 1:
                about.append(f"{analysis.count or len(analysis.items)} archivos")
            stage.write(x, top + 37, stage.fit("  ·  ".join(about), "body", room), "body",
                        theme.muted, tags="now")
            kinds = self._kinds(analysis)
            for kind, button in self.kind_btns.items() if len(kinds) > 1 else ():
                if kind in kinds:
                    chosen = kind == self.options.group
                    button.kind, button.font = ("accent", "strong") if chosen else ("plain", "body")
                    button.place((x, top + 58, x + 84, top + 88))
                    x += 92
            top += 104
        self.options.place((left, top, right, bottom))

    def _mark_length(self, analysis: MediaAnalysis, x: int, y: int) -> None:
        from engine.media import format_duration

        text = format_duration(analysis.items[0].duration) if len(analysis.items) == 1 else ""
        if text:
            width = self.stage.fonts["small"].measure(text) + 10
            self._image(Image.new("RGBA", (width, 18), (0, 0, 0, 185)), x - width - 5, y - 23)
            self.stage.write(x - width // 2 - 5, y - 15, text, "small", "#ffffff", "center", "now")

    def _layout_trouble(self, middle: int, y: int, room: int) -> None:
        """The only link failed: why, and what can be done."""
        stage, theme = self.stage, self._theme
        _url, error = self._failed[0]
        stage.create_text(middle, y - 34, text=error, fill=theme.error, width=room, tags="now",
                          justify="center", font=stage.fonts["body"], anchor="s")
        session = "sesi" in error.lower()
        x = middle - (60 if not session else 142)
        self.again_btn.place((x, y - 14, x + 120, y + 20))
        if session:
            self.session_btn.place((x + 134, y - 14, x + 284, y + 20))

    def _layout_foot(self) -> None:
        """Where it is saved or the progress, and the button of this moment."""
        if self._area is None:
            return
        stage, theme, (left, right, height) = self.stage, self._theme, self._area
        stage.delete("foot")
        for control in self._foot:
            if control.box != NOWHERE:
                control.place(NOWHERE)
        self._sheet = None
        if self._view != "main":
            return
        top = height - self.FOOT
        middle = top + 40
        self._image(art.divider(theme, right - left), left, top - 7, "foot")
        ready, x = self._ready, left
        if ready:
            self.download_btn.text = "Poner en cola" if self._task else "Descargar"
            self.download_btn.place((right - 170, middle - 23, right, middle + 23))
        if self._task:
            if not ready:
                self.cancel_btn.configure("disabled" if self._stopping else "normal")
                self.cancel_btn.place((right - 104, middle - 17, right, middle + 17))
            end = right - (188 if ready else 122)
            if self._queue:
                end_text = self.empty_link.put(end, middle - 15, end=True) - 12
            else:
                end_text = end
            self._sheet = stage.write(left, middle - 15, "", "strong", tags="foot")
            self._sheet_room = end_text - left
            self.progress.place((left, middle, end, middle + 20))
            self._show_progress_text()
        elif self._last and not ready:
            failed = bool(self._last.get("error"))
            text = "No se pudo descargar" if failed else "Listo:"
            stage.write(x, middle - 1, text, "body", theme.error if failed else theme.muted, tags="foot")
            x += stage.fonts["body"].measure(text) + 8
            if failed:
                self.why_link.put(x + 8, middle)
            else:
                self.last_link.text = stage.fit(self._last["title"], "strong", right - x - 160)
                self.reveal_link.put(self.last_link.put(x, middle) + 18, middle)
        else:
            stage.write(x, middle - 1, "Se guarda en", "body", theme.muted, tags="foot")
            x += stage.fonts["body"].measure("Se guarda en") + 7
            self.folder_link.text = self._folder().name or str(self._folder())
            self.change_link.put(self.folder_link.put(x, middle) + 16, middle)

    def _layout_settings(self, left: int, right: int, height: int) -> list[tk.Widget]:
        stage, theme, fonts = self.stage, self._theme, self.stage.fonts
        half = (left + right) // 2 + 12
        for y, title in ((126, "Al descargar"), (238, "Links"), (328, "Carpeta"), (462, "Programa")):
            start = left + fonts["section"].measure(title) + 12
            self._image(art.divider(theme, right - start), start, y - 7)
            stage.write(left, y, title, "section", theme.link, tags="now")

        def choose(x: int, y: int, text: str, control: Any, width: int) -> None:
            stage.write(x, y + 13, text, "body", tags="now")
            control.place((x + 118, y, x + 118 + width, y + 28))

        choose(left, 144, "Formato de video", self.format_combo, 90)
        choose(half, 144, "Calidad de audio", self.audio_combo, 140)
        x = left
        for toggle in (self.metadata_check, self.thumbnail_check, self.subtitles_check):
            toggle.place((x, 186, x + toggle.width, 214))
            x += toggle.width + 40
        self.playlist_check.place((left, 256, left + self.playlist_check.width, 284))
        choose(half, 256, "Sesión", self.session_combo, 140)
        stage.write(half + 118, 296, stage.fit(self.cookies_name_var.get(), "small", right - half - 118),
                    "small", theme.muted, tags="now")
        self._embed(self.output_entry, (left, 348, right - 110, 380), "body")
        self.browse_btn.place((right - 98, 349, right, 379))
        choose(left, 398, "Al terminar", self.when_combo, 150)
        about = self._found or f"Yoink {VERSION}  ·  yt-dlp {self.ytdlp_version}"
        stage.write(left, 493, stage.fit(about, "body", half - left - 12), "body", tags="now")
        self.updates_check.place((half, 479, half + self.updates_check.width, 507))
        self.look_btn.text = f"Novedades de la {self.news}" if self.news else "Buscar actualizaciones"
        self.look_btn.configure("disabled" if self._looking else "normal")
        self.look_btn.place((left, 520, left + 172, 550))
        self.record_btn.place((left + 182, 520, left + 290, 550))
        self.changes_btn.place((left + 300, 520, left + 412, 550))
        self.back_btn.place((right - 120, height - 58, right, height - 20))
        return [self.output_entry]

    def _layout_files(self, left: int, right: int, height: int) -> list[tk.Widget]:
        self.files.place((left, 112, right, height - 72))
        self.back_btn.place((right - 120, height - 58, right, height - 20))
        return []

    def _layout_record(self, left: int, right: int, height: int) -> list[tk.Widget]:
        line = self.stage.fonts["log"].metrics("linespace")
        self._embed(self.log_text, (left, 112, right, height - 72), "log",
                    lines=(height - 72 - 112 - 20) // line)
        self.stage.after_idle(self.log_text.see, "end")
        self.back_btn.place((right - 120, height - 58, right, height - 20))
        return [self.log_text]

    def _show_view(self, view: str) -> None:
        """Another view of the panel; the same link again goes back."""
        self._view = "main" if view == self._view else view
        self.stage.focus_set()
        self._layout()
        if self._view == "main" and self._outdated and self._get_urls() and not self._analyzing:
            self._start_analysis()  # the session or the lists changed

    def _on_escape(self, _event: Any) -> None:
        if not self._theme.console and self._view != "main":
            self._show_view("main")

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
            "estado": "trabajando" if self._worker_running else moods[self.status.mood],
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
        self._view = "main"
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
        self._tell(text if console is None else console, mood)

    def _tell(self, text: str, mood: str) -> None:
        """The same, only in the console."""
        if mood == "busy":
            self.terminal.work(text)
        elif self.terminal.live is not None:
            self.terminal.work(None)
            if text:
                role = {"happy": "success", "worried": "warning"}.get(mood, "text")
                self.terminal.print((text, role))

    # --- The link ---------------------------------------------------------

    def _describe_field(self) -> tuple[bool, int, str]:
        """Whether it has something, its lines and what its button does."""
        text = self.urls_text.get("1.0", "end-1c")
        filled = bool(text.strip())
        action = "Pegar otro"
        if not filled:
            action = "Pegar"
        elif self._analyzed is None or self._outdated:
            action = "Buscar"
        return filled, min(4, text.count("\n") + 1), action

    def _on_links_modified(self, _event: Any = None) -> None:
        if self.urls_text.edit_modified():
            self.urls_text.edit_modified(False)
            self._on_setting_changed(persist=False)
            if any("://" in url for url in self._get_urls()):
                self._prepare_engine()
            if self._view == "main" and self._describe_field() != self._field_state:
                self._layout()

    def _on_enter(self, _event: Any) -> str:
        self._start_analysis()
        return "break"

    def _leave_field(self, _event: Any) -> str:
        """The keyboard goes on to the buttons instead of writing a tab."""
        self.stage.focus_set()
        self.stage.event_generate("<Tab>")
        return "break"

    def _on_console_typed(self, *_args: str) -> None:
        if "://" in self.terminal.input.get():
            self._prepare_engine()

    def _on_paste_key(self, event: Any) -> None:
        """Ctrl+V works in the whole window; the fields have already pasted when it arrives here."""
        if self._theme.console:
            return
        if event.widget is self.urls_text:
            if self._links_in(self.urls_text.get("1.0", "end")):
                self._start_analysis()
        elif not isinstance(event.widget, (tk.Entry, tk.Text)):
            self._paste_url()

    def _paste_or_search(self) -> None:
        if self._describe_field()[2] == "Buscar":
            self._start_analysis()
        else:
            self._paste_url()

    @staticmethod
    def _links_in(text: str) -> list[str]:
        return [word for word in text.split() if "://" in word or ("." in word and "/" in word)]

    def _paste_url(self) -> None:
        try:
            links = self._links_in(self.root.clipboard_get())
        except tk.TclError:
            links = []
        if not links:
            self._say("No hay ningún link copiado.", "worried")
            return
        self._write_links(links)
        self._start_analysis()

    def _write_links(self, links: list[str]) -> None:
        self.urls_text.delete("1.0", "end")
        self.urls_text.insert("1.0", "\n".join(links))

    def _clear_urls(self) -> None:
        if self._analyzing:
            self._cancel_search()
        self.urls_text.delete("1.0", "end")
        self._clear_results()
        self._say(START, console="")
        self._layout()
        self.urls_text.focus_set()

    def _get_urls(self) -> list[str]:
        raw = self.urls_text.get("1.0", "end")
        return [line.strip() for line in raw.splitlines() if line.strip()]

    def _inputs(self) -> tuple[Any, ...]:
        return (tuple(self._get_urls()), bool(self.playlist_var.get()), self._cookie_source())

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
                "Cambiaron los links o la sesión: vuelve a buscar."
                if outdated
                else "Elige qué quieres bajar."
            )
            self._layout_foot()
        if hasattr(self, "notice"):
            self.notice.sync()

    def set_audio_quality(self, quality: str) -> None:
        self.audio_quality_var.set(AUDIO_QUALITY_LABELS[quality])
        self._persist_settings()

    def select_session(self, name: str) -> None:
        self.session_var.set(
            {"archivo": SESSION_FILE, "firefox": SESSION_FIREFOX}.get(name, SESSION_NONE))
        self._on_session_selected()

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
        self._layout()
        self._on_setting_changed(persist=False)

    def _cookie_source(self) -> CookieSource:
        selected = self.session_var.get()
        if selected == SESSION_FILE and self._cookies_path:
            return CookieSource("file", self._cookies_path)
        if selected == SESSION_FIREFOX:
            return CookieSource("firefox")
        return CookieSource()

    def _folder(self) -> Path:
        return Path(self.output_dir_var.get().strip() or _default_output_dir()).expanduser()

    def _browse_folder(self) -> None:
        from tkinter import filedialog

        selected = filedialog.askdirectory(
            initialdir=self.output_dir_var.get() or _default_output_dir(),
            title="Elegir carpeta destino",
        )
        if selected:
            self.output_dir_var.set(selected)
            self._persist_settings()
            self._layout()

    def _open_folder(self) -> None:
        target = self._folder()
        target.mkdir(parents=True, exist_ok=True)
        self._open(str(target))

    def _open(self, place: str) -> None:
        try:
            os.startfile(place)
        except OSError as exc:
            self._warn("Error", f"No se pudo abrir:\n{exc}", "showerror")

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

    # --- Work -------------------------------------------------------------

    def _post(self, callback: Any, *args: Any) -> None:
        """Run callback on the Tk thread; ignored once the window is closing."""

        def _run() -> None:
            if not self._closed:
                callback(*args)

        try:
            self.root.after(0, _run)
        except (RuntimeError, tk.TclError):
            pass

    @property
    def _worker_running(self) -> bool:
        return self._analyzing or self._task is not None

    @property
    def _ready(self) -> bool:
        """There is something chosen that is not in the queue yet."""
        return not (self._outdated or self._sent or self._analyzing) and bool(
            self._selected_downloads())

    def _prepare_engine(self) -> None:
        """Start the engine as soon as there is a link, so it is ready for the analysis."""
        if not self._engine.running:
            threading.Thread(target=self._engine.start, daemon=True).start()
        self._rest_engine()

    def _rest_engine(self) -> None:
        """End the engine after a while without work: it takes more memory than the window."""

        def end() -> None:
            self._engine_rest = None
            if not self._engine.busy:
                self._engine.close()

        if self._engine_rest:
            self.root.after_cancel(self._engine_rest)
        self._engine_rest = self.root.after(_ENGINE_REST_MS, end)

    def _work_ended(self) -> None:
        self._rest_engine()
        self._look_if_due()

    # --- Updates ----------------------------------------------------------

    def _look_if_due(self) -> None:
        """Once a day; an open window looks again when it ends some work."""
        if self.updates_var.get() and updates.due():
            self.look_for_updates(automatic=True)

    def look_for_updates(self, automatic: bool = False) -> None:
        if self._looking:
            return
        self._looking = True
        if not automatic:
            self._answer("Buscando actualizaciones…", "busy")

        def _worker() -> None:
            try:
                answer = updates.ask(automatic)
            except (OSError, ValueError, subprocess.SubprocessError):
                answer = {"error": "No se pudo buscar actualizaciones."}
            self._post(self._show_updates, answer, automatic)

        threading.Thread(target=_worker, daemon=True).start()

    def _show_updates(self, answer: dict[str, Any], automatic: bool) -> None:
        self._looking = False
        engine, news = answer.get("engine", {}), updates.news()
        if engine.get("changed"):
            self.ytdlp_version = engine["version"]
            if not self._engine.busy:
                self._engine.close()  # the next one starts with the new extractors
            self._append_log("success", f"Motor actualizado a yt-dlp {engine['version']}.")
        self.news = news
        self.notice.on_news(news)
        if not automatic:
            error = answer.get("error") or engine.get("error")
            if error:
                self._answer(error, "worried")
            elif news:
                self._answer(f"Ya está Yoink {news}.", "happy")
                self.terminal.print(("Repite actualizar para abrir su página.", "muted"))
            else:
                self._answer(f"Todo al día: Yoink {VERSION}, yt-dlp {self.ytdlp_version}.", "happy")
        elif self._view == "settings":
            self._layout()

    def _answer(self, text: str, mood: str) -> None:
        """Answer to a search for updates, where it was asked for: the settings or the console."""
        self._found = text
        self._tell(text, mood)
        if self._view == "settings":
            self._layout()

    def _look_or_open(self) -> None:
        if self.news:
            self.open_news()
        else:
            self.look_for_updates()

    def open_news(self) -> None:
        """The page of the new version, with what it brings."""
        self.notice.mark_notified(self.news)
        self._open(updates.PAGE)

    def open_changes(self) -> None:
        """The release page of the installed version."""
        self._open(updates.CHANGES)

    # --- Analysis ---------------------------------------------------------

    def _clear_results(self) -> None:
        self.options.clear()
        self.options.group = None
        self._rows.clear()
        self._failed.clear()
        self._thumbnail = None
        self.commands.reset()
        self._analyzed = None
        self._outdated = self._sent = False
        self.notice.sync()

    def _start_analysis(self) -> None:
        if self._analyzing:
            self._cancel_search()
        urls = self._get_urls()
        if not urls:
            self._say("Pega al menos un link.", "worried")
            return

        self._clear_results()
        self._last = None
        inputs = self._inputs()
        cookies = self._analyzed_cookies = inputs[2]
        allow_playlist = inputs[1]
        self._analyzed = inputs
        self._generation += 1
        generation = self._generation
        self._analyzing = True
        self._view = "main"
        self.options.headings = len(urls) > 1
        job = self._search_job = self._engine.job()
        self.search.set_indeterminate(True)
        if self._task is None:
            self.progress.set_indeterminate(True)  # the console only has this one
        self._say(self._searching(1, len(urls)), "busy")
        self._layout()
        self.notice.sync()

        def _on_log(level: str, msg: str) -> None:
            self._post(self._append_log, level, msg)

        def _worker() -> None:
            for position, url in enumerate(urls, start=1):
                if generation != self._generation:
                    return
                analysis, error = None, None
                try:
                    analysis = self._engine.analyze(job, url, cookies, allow_playlist, _on_log)
                except EngineError as exc:
                    error = str(exc)
                self._post(
                    self._add_result, generation, url, analysis, error, position, len(urls)
                )
            self._post(self._finish_analysis, generation)

        threading.Thread(target=_worker, daemon=True).start()

    @staticmethod
    def _searching(position: int, total: int) -> str:
        return "Buscando opciones…" if total == 1 else f"Buscando {position} de {total}…"

    def _choice_label(self, analysis: MediaAnalysis, choice: DownloadChoice) -> str:
        label = choice.label
        if choice.target == "mp4" and analysis.items[choice.items[0]].engine == "ytdl":
            label = label.replace("MP4", self.format_var.get().upper())
        return label

    def _short_label(self, analysis: MediaAnalysis, choice: DownloadChoice) -> str:
        """Name of an option when its type is already in sight: "1080p", not "Video MP4 · 1080p"."""
        label = self._choice_label(analysis, choice)
        if choice.kind.value == "video":
            label = label.split(" · ", 1)[-1]
        for start in ("Solo audio ", "Audio ", "Toda la lista en audio "):
            label = label.removeprefix(start) if choice.kind.value == "audio" else label
        return label[:1].upper() + label[1:]

    @staticmethod
    def _short_detail(choice: DownloadChoice) -> str:
        """Size or number of files: the resolution and the length are already in sight."""
        parts = choice.detail.split(" · ") if choice.detail else []
        if choice.kind.value in ("video", "audio"):
            parts = [part for part in parts if part.startswith("~") or " " in part.strip("~")]
        return "  ·  ".join([part.removeprefix("~") for part in parts]
                            + (["Recomendada"] if choice.recommended else []))

    @staticmethod
    def _kinds(analysis: MediaAnalysis) -> set[str]:
        return {choice.kind.value for choice in analysis.choices}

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
            self._failed.append((url, error or "No se pudo abrir el link."))
            self._append_log("error", f"{url}: {error}")
            if total > 1:
                self.options.insert("", error or "", url.split("://")[-1], "failed")
        else:
            parent = self.options.insert(
                "", f"{analysis.site} · {analysis.title}",
                f"{len(analysis.choices)} opciones", "link",
            )
            self._rows[parent] = (analysis, None)
            numbered = []
            for choice in analysis.choices:
                label = self._choice_label(analysis, choice)
                if total == 1:
                    text, detail = self._short_label(analysis, choice), self._short_detail(choice)
                else:
                    text = label
                    detail = " · ".join(filter(None, (
                        "Recomendada" if choice.recommended else "", choice.detail)))
                child = self.options.insert(parent, text, detail, group=choice.kind.value)
                self._rows[child] = (analysis, choice)
                numbered.append((child, label, choice))
                if choice.recommended:
                    self.options.select(child)
            if total == 1:
                self.options.group = analysis.recommended.kind.value
                self._load_thumbnail(analysis, generation)
            self.commands.show_result(analysis, numbered)
        if position < total:
            self._say(self._searching(position + 1, total), "busy")
            self._layout()

    def _load_thumbnail(self, analysis: MediaAnalysis, generation: int) -> None:
        """Ask for the picture of the link; the options do not wait for it."""
        from engine.media import cover

        where = cover(analysis)
        if not where or self._theme.console:
            return

        def _worker() -> None:
            import io

            from PIL import WebPImagePlugin  # noqa: F401  (without it, Pillow loads every format)

            try:
                picture = Image.open(io.BytesIO(self._engine.picture(*where)),
                                     formats=("JPEG", "PNG", "WEBP", "GIF"))
                picture.draft("RGB", (320, 180))  # only JPEG can be read already reduced
                if picture.width * picture.height > _LARGE_PICTURE:
                    return
                picture = picture.convert("RGBA")
                picture.thumbnail((320, 320))
            except Exception:  # without it there is a drawing in its place
                return
            self._post(self._set_thumbnail, picture, generation)

        threading.Thread(target=_worker, daemon=True).start()

    def _set_thumbnail(self, picture: Image.Image, generation: int) -> None:
        if generation == self._generation:
            self._thumbnail = picture
            if self._view == "main":
                self._layout()

    def _finish_analysis(self, generation: int) -> None:
        if generation != self._generation:
            return
        self._analyzing = False
        self.search.set_indeterminate(False)
        if self._task is None:
            self.progress.set_indeterminate(False)
        if self._rows:
            self._say("Elige qué quieres bajar.", "happy", self.commands.finished_text)
        else:
            self._say("No se encontró nada para bajar.", "worried")
        self._on_setting_changed(persist=False)
        self._layout()
        self._work_ended()
        self.commands.analysis_ready()

    def _cancel_search(self) -> None:
        self._generation += 1
        self._analyzing = False
        if self._task:
            self._engine.cancel(self._search_job)
        else:
            self._engine.close()  # it cannot be interrupted: leave that engine
            self.progress.set_indeterminate(False)
        self.search.set_indeterminate(False)
        self._clear_results()
        self._say("Búsqueda cancelada.")
        self._layout()
        self._work_ended()

    def _show_kind(self, kind: str) -> None:
        """Options of one type, with the best one already chosen."""
        rows = [(iid, choice) for iid, (_analysis, choice) in self._rows.items()
                if choice is not None and choice.kind.value == kind]
        self.options.group = kind
        self.options.choose([next((iid for iid, choice in rows if choice.recommended), rows[0][0])])
        self._layout()

    def _on_selection(self) -> None:
        self._sent = False
        self._layout_foot()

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
        """Put what is chosen in the queue, which starts by itself."""
        if self._outdated or self._analyzing:
            return
        downloads = self._selected_downloads()
        if not downloads:
            self._say("Elige al menos una opción de la lista.", "worried")
            return
        self._persist_settings()
        options = UniversalOptions(
            video_format=self.format_var.get(),
            audio_quality=self._audio_label_to_val.get(self.audio_quality_var.get(), "0"),
            embed_metadata=self.metadata_var.get(),
            embed_thumbnail=self.thumbnail_var.get(),
            download_subtitles=self.subtitles_var.get(),
            cookies=self._analyzed_cookies,
        )
        for analysis, choice in downloads:
            kind = {"video": self.format_var.get().upper() if choice.target == "mp4" else "Video",
                    "gif": "GIF"}.get(choice.kind.value, "")
            label = self._short_label(analysis, choice)
            self._queue.append(Task(
                analysis, choice, self._folder(), options, analysis.title or analysis.site,
                f"{kind} · {label}" if kind and kind not in label else label, self._engine.job()))
        self._sent, self._last = True, None
        if self._task is None:
            self._tally = [0, 0]
            self._next_task()
        else:
            self._layout_foot()

    def _next_task(self) -> None:
        if not self._queue:
            self._task = None
            self._finish_downloads()
            return
        task = self._task = self._queue.pop(0)
        self._stopping = False
        self.progress.set_indeterminate(False)
        self.progress.set(0.0)
        self._append_log("info", f"Descargando «{task.title}» en {task.folder}")
        self._report("empezando")
        self._layout_foot()

        def _on_log(level: str, msg: str) -> None:
            self._post(self._append_log, level, msg)

        def _on_progress(info: dict[str, Any]) -> None:
            self._post(self._handle_progress, task, info)

        def _worker() -> None:
            from engine.media import DownloadResult

            try:
                result = self._engine.download(task.job, task.analysis, task.choice, task.folder,
                                               task.options, _on_progress, _on_log)
            except EngineError as exc:
                result = DownloadResult(url=task.analysis.url, success=False, error=str(exc))
            self._post(self._end_task, task, result)

        threading.Thread(target=_worker, daemon=True).start()

    def _handle_progress(self, task: Task, info: dict[str, Any]) -> None:
        if task is not self._task or self._stopping:
            return
        if info.get("status") == "postprocessing":
            self.progress.set_indeterminate(True)
            self._report("convirtiendo")
            return
        percent = 100.0 if info.get("status") == "finished" else info.get("percent")
        if self.progress.indeterminate:
            self.progress.set_indeterminate(False)
        if percent is not None:
            self.progress.set(percent)
        parts = []
        if (info.get("total") or 1) > 1:
            parts.append(f"archivo {info.get('index', 1)} de {info['total']}")
        parts += [part for part in (_format_speed(info.get("speed")), _format_eta(info.get("eta")))
                  if part]
        self._report("  ·  ".join(parts))

    def _report(self, text: str) -> None:
        """How the download goes, in the foot of the panel and in the console."""
        self._progress_text = text
        self._show_progress_text()
        done, value = self._tally[0], self.progress
        share = "" if value.indeterminate else f"{value.value:.0f}%"
        console = " · ".join(part for part in (share, text.replace("  ·  ", " · ")) if part)
        self._tell(f"[{done + 1}/{done + 1 + len(self._queue)}] {console}", "busy")

    def _show_progress_text(self) -> None:
        if self._sheet and self._task:
            tail = f"  ·  {self._progress_text}" if self._progress_text else ""
            if self._queue:
                tail += f"  ·  {len(self._queue)} en cola"
            room = self._sheet_room - self.stage.fonts["strong"].measure(tail)
            self.stage.itemconfigure(
                self._sheet, text=self.stage.fit(self._task.title, "strong", max(60, room)) + tail)

    def _end_task(self, task: Task, result: DownloadResult) -> None:
        self._tally[0] += 1
        self._tally[1] += result.success
        if result.success or not self._stopping:
            files = [str(Path(file)) for file in result.filepaths or [result.filepath] if file]
            error = "" if result.success else result.error or "La descarga falló."
            self._last = self.history.add(result.title or task.title, task.label, task.analysis.url,
                                          files, task.choice.kind.value, error)
            if error:
                self._append_log("error", error)
        self._next_task()

    def _finish_downloads(self) -> None:
        total, good = self._tally
        self.progress.set_indeterminate(False)
        stopped, self._stopping = self._stopping, False
        if good == total:
            self.progress.set(100.0)
            self._tell(f"¡Completado! ({good}/{total})", "happy")
        elif stopped:
            self.progress.set(0.0)
            self._tell(f"Descarga cancelada ({good}/{total} completadas).", "calm")
        else:
            self._tell(f"Completadas {good} de {total}. Escribe de nuevo el link para reintentar.",
                       "worried")
        self._layout()
        self._work_ended()
        if good:
            self._when_done()

    def _when_done(self) -> None:
        if self.when_var.get() == WHEN_DONE["folder"]:
            self._open_folder()
        elif self.when_var.get() == WHEN_DONE["notify"]:
            look.flash(self.root)

    def _cancel_download(self) -> None:
        """Only the one in progress: the rest of the queue goes on."""
        if self._task and not self._stopping:
            self._stopping = True
            self._engine.cancel(self._task.job)
            self._report("cancelando")
            self._layout_foot()

    def _empty_queue(self) -> None:
        self._queue.clear()
        self._layout_foot()

    def _cancel_work(self) -> None:
        """Everything, from the console."""
        if self._analyzing:
            self._cancel_search()
        else:
            self._queue.clear()
            self._cancel_download()

    # --- What was downloaded ----------------------------------------------

    def _file_rows(self) -> list[dict[str, Any]]:
        rows = []
        for entry in self.history.entries():
            error = str(entry.get("error") or "")
            about = (str(entry.get("label", "")), moment(entry.get("when", 0)),
                     size(entry.get("files", [])))
            kind = entry.get("kind", "video")
            rows.append({"title": entry.get("title") or "Sin título", "error": error, "entry": entry,
                         "detail": error or "  ·  ".join(filter(None, about)),
                         "sign": "image" if kind == "gif" else kind})
        return rows

    def _act_on_file(self, what: str, row: dict[str, Any]) -> None:
        entry = row["entry"]
        if what == "remove":
            self.history.remove(entry)
            self._layout()
        elif what == "again":
            self._write_links([entry["url"]])
            self._start_analysis()
        elif what == "folder":
            self._reveal(entry)
        else:
            files = [file for file in entry["files"] if os.path.exists(file)]
            self._open(files[0] if len(files) == 1 else str(Path(files[0]).parent))

    def _reveal(self, entry: dict[str, Any]) -> None:
        file = next((file for file in entry["files"] if os.path.exists(file)), None)
        if file:
            subprocess.Popen(f'explorer /select,"{file}"')

    def _open_last(self) -> None:
        if self._last:
            self._act_on_file("open", {"entry": self._last})

    def _reveal_last(self) -> None:
        if self._last:
            self._reveal(self._last)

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
                "when_done": next(
                    key for key, name in WHEN_DONE.items() if name == self.when_var.get()),
                "theme": self._theme.key,
            }
        )
        _save_config(self._config)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._persist_settings()
        self._closed = True
        self.notice.close()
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
