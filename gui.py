from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

# PyInstaller --windowed sets sys.stdout / sys.stderr to None; guard early.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from core import (
    AUDIO_QUALITIES,
    VIDEO_FORMATS,
    DownloadResult,
    detect_ffmpeg,
)
from media import AnalysisError, DownloadChoice, MediaAnalysis, clean_message
from universal import CookieSource, UniversalOptions, analyze_url, download_choice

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
_CLOSE_WAIT_MS = 10_000


def _get_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / "YTDownloader" / "config.json"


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
    }
    cfg_path = _get_config_path()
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


class YTDownloaderApp:
    BG = "#141820"
    SURFACE = "#1e2430"
    SURFACE_ALT = "#262e3d"
    FG = "#eef2f7"
    MUTED = "#9aa6b8"
    ACCENT = "#3b82f6"
    ACCENT_HOVER = "#2563eb"
    DANGER = "#ef4444"
    SUCCESS = "#22c55e"
    WARNING = "#f59e0b"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Descargador universal")
        # Taller screens get more room for the options list.
        height = max(720, min(900, self.root.winfo_screenheight() - 120))
        self.root.geometry(f"760x{height}")
        self.root.minsize(640, 660)
        self.root.configure(bg=self.BG)

        self._config = _load_config()
        self._cancel_event: threading.Event | None = None
        self._worker: threading.Thread | None = None
        self._worker_running = False
        self._analyzing = False
        self._generation = 0
        self._closed = False
        self._progress_indeterminate = False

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
        self.status_var = tk.StringVar(value="Pega un link y pulsa Analizar.")
        self.progress_var = tk.DoubleVar(value=0.0)

        self._configure_styles()
        self._build_ui()
        self._refresh_controls()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        if not detect_ffmpeg():
            self._append_log(
                "warning",
                "Aviso: no se detectó 'ffmpeg' en PATH. Es necesario para convertir audio, imágenes o GIF y para combinar video de alta calidad.",
            )

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")

        style.configure(".", background=self.BG, foreground=self.FG, font=("Segoe UI", 10))
        style.configure("TFrame", background=self.BG)
        style.configure(
            "Card.TLabelframe",
            background=self.SURFACE,
            foreground=self.FG,
            bordercolor="#2f394b",
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "Card.TLabelframe.Label",
            background=self.SURFACE,
            foreground=self.FG,
            font=("Segoe UI", 10, "bold"),
        )
        style.configure("Card.TFrame", background=self.SURFACE)
        style.configure("Card.TLabel", background=self.SURFACE, foreground=self.FG)
        style.configure("Muted.TLabel", background=self.BG, foreground=self.MUTED)
        style.configure("CardMuted.TLabel", background=self.SURFACE, foreground=self.MUTED)

        style.configure(
            "Card.TRadiobutton",
            background=self.SURFACE,
            foreground=self.FG,
            focuscolor=self.ACCENT,
        )
        style.map(
            "Card.TRadiobutton",
            background=[("active", self.SURFACE)],
            foreground=[("disabled", self.MUTED)],
        )

        style.configure(
            "Card.TCheckbutton",
            background=self.SURFACE,
            foreground=self.FG,
            focuscolor=self.ACCENT,
        )
        style.map(
            "Card.TCheckbutton",
            background=[("active", self.SURFACE)],
            foreground=[("disabled", self.MUTED)],
        )

        style.configure(
            "TEntry",
            fieldbackground=self.SURFACE_ALT,
            foreground=self.FG,
            insertcolor=self.FG,
            bordercolor="#3b475d",
            padding=5,
        )
        style.configure(
            "TCombobox",
            fieldbackground=self.SURFACE_ALT,
            background=self.SURFACE_ALT,
            foreground=self.FG,
            arrowcolor=self.FG,
            bordercolor="#3b475d",
            padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", self.SURFACE_ALT)],
            selectbackground=[("readonly", self.ACCENT)],
            selectforeground=[("readonly", "#ffffff")],
        )

        style.configure(
            "TButton",
            background=self.SURFACE_ALT,
            foreground=self.FG,
            bordercolor="#3b475d",
            padding=(10, 6),
        )
        style.map(
            "TButton",
            background=[("active", "#323d52"), ("disabled", "#1a202b")],
            foreground=[("disabled", self.MUTED)],
        )

        style.configure(
            "Accent.TButton",
            background=self.ACCENT,
            foreground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            padding=(16, 8),
        )
        style.map(
            "Accent.TButton",
            background=[("active", self.ACCENT_HOVER), ("disabled", "#25344f")],
            foreground=[("disabled", self.MUTED)],
        )

        style.configure(
            "Danger.TButton",
            background="#7f1d1d",
            foreground="#ffffff",
            padding=(12, 8),
        )
        style.map(
            "Danger.TButton",
            background=[("active", self.DANGER), ("disabled", "#2b1d22")],
            foreground=[("disabled", self.MUTED)],
        )

        style.configure(
            "Treeview",
            background=self.SURFACE_ALT,
            fieldbackground=self.SURFACE_ALT,
            foreground=self.FG,
            bordercolor="#3b475d",
            rowheight=24,
        )
        style.map(
            "Treeview",
            background=[("selected", self.ACCENT)],
            foreground=[("selected", "#ffffff")],
        )
        style.configure(
            "Treeview.Heading",
            background=self.SURFACE,
            foreground=self.MUTED,
            bordercolor="#3b475d",
        )
        style.map("Treeview.Heading", background=[("active", self.SURFACE)])
        self.root.option_add("*TCombobox*Listbox.background", self.SURFACE_ALT)
        self.root.option_add("*TCombobox*Listbox.foreground", self.FG)

        style.configure(
            "Horizontal.TProgressbar",
            troughcolor=self.SURFACE_ALT,
            background=self.ACCENT,
            bordercolor=self.SURFACE,
            thickness=14,
        )

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        # Only the options list and the log shrink on small windows.
        container.rowconfigure(2, weight=3, minsize=110)
        container.rowconfigure(6, weight=1, minsize=70)

        # Header
        header = ttk.Frame(container)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(header, text="Descargador universal", font=("Segoe UI", 15, "bold")).pack(
            side="left"
        )
        ttk.Label(header, text="Video, audio, imágenes y GIF", style="Muted.TLabel").pack(
            side="right", pady=(4, 0)
        )

        # Links
        urls_frame = ttk.Labelframe(
            container, text="Links (uno por línea)", style="Card.TLabelframe", padding=8
        )
        urls_frame.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        urls_frame.columnconfigure(0, weight=1)

        text_wrap = ttk.Frame(urls_frame, style="Card.TFrame")
        text_wrap.grid(row=0, column=0, sticky="ew")
        text_wrap.columnconfigure(0, weight=1)

        self.urls_text = tk.Text(
            text_wrap,
            height=3,
            width=20,
            bg=self.SURFACE_ALT,
            fg=self.FG,
            insertbackground=self.FG,
            relief="flat",
            font=("Consolas", 10),
            padx=8,
            pady=6,
            wrap="none",
        )
        self.urls_text.grid(row=0, column=0, sticky="ew")
        self.urls_text.bind("<<Modified>>", self._on_links_modified)
        urls_scroll = ttk.Scrollbar(text_wrap, orient="vertical", command=self.urls_text.yview)
        urls_scroll.grid(row=0, column=1, sticky="ns")
        self.urls_text.configure(yscrollcommand=urls_scroll.set)

        url_btns = ttk.Frame(urls_frame, style="Card.TFrame")
        url_btns.grid(row=0, column=1, sticky="ns", padx=(8, 0))
        self.paste_btn = ttk.Button(url_btns, text="Pegar", command=self._paste_url)
        self.paste_btn.pack(fill="x", pady=(0, 4))
        self.clear_btn = ttk.Button(url_btns, text="Limpiar", command=self._clear_urls)
        self.clear_btn.pack(fill="x")

        analyze_row = ttk.Frame(urls_frame, style="Card.TFrame")
        analyze_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.analyze_btn = ttk.Button(
            analyze_row, text="Analizar", style="Accent.TButton", command=self._start_analysis
        )
        self.analyze_btn.pack(side="left")
        ttk.Label(analyze_row, text="Sesión:", style="Card.TLabel").pack(side="left", padx=(14, 6))
        self.session_combo = ttk.Combobox(
            analyze_row,
            textvariable=self.session_var,
            values=[SESSION_NONE, SESSION_FILE, SESSION_FIREFOX],
            state="readonly",
            width=21,
        )
        self.session_combo.pack(side="left")
        self.session_combo.bind("<<ComboboxSelected>>", self._on_session_selected)
        self.playlist_check = ttk.Checkbutton(
            analyze_row,
            text="Playlist completa",
            variable=self.playlist_var,
            style="Card.TCheckbutton",
            command=self._on_setting_changed,
        )
        self.playlist_check.pack(side="right")
        ttk.Label(
            analyze_row, textvariable=self.cookies_name_var, style="CardMuted.TLabel", width=1
        ).pack(side="left", fill="x", expand=True, padx=6)

        # Download options
        tree_frame = ttk.Labelframe(
            container, text="Opciones de descarga", style="Card.TLabelframe", padding=8
        )
        tree_frame.grid(row=2, column=0, sticky="nsew", pady=(0, 8))
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_frame, columns=("detail",), selectmode="extended", height=5
        )
        self.tree.heading("#0", text="Opción", anchor="w")
        self.tree.heading("detail", text="Detalle", anchor="w")
        self.tree.column("#0", width=360, stretch=True)
        self.tree.column("detail", width=240, stretch=True)
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.tag_configure("link", font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("failed", foreground=self.DANGER)
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self._refresh_controls())

        # Settings
        settings = ttk.Labelframe(
            container, text="Ajustes de video y audio", style="Card.TLabelframe", padding=8
        )
        settings.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        combos = ttk.Frame(settings, style="Card.TFrame")
        combos.pack(fill="x")
        ttk.Label(combos, text="Contenedor de video:", style="Card.TLabel").pack(side="left")
        self.format_combo = ttk.Combobox(
            combos,
            textvariable=self.format_var,
            values=list(VIDEO_FORMATS),
            state="readonly",
            width=8,
        )
        self.format_combo.pack(side="left", padx=(6, 18))
        self.format_combo.bind("<<ComboboxSelected>>", self._on_container_selected)
        ttk.Label(combos, text="Calidad de audio:", style="Card.TLabel").pack(side="left")
        self.audio_combo = ttk.Combobox(
            combos,
            textvariable=self.audio_quality_var,
            values=[AUDIO_QUALITY_LABELS[q] for q in AUDIO_QUALITIES],
            state="readonly",
            width=16,
        )
        self.audio_combo.pack(side="left", padx=(6, 0))
        self.audio_combo.bind("<<ComboboxSelected>>", lambda _event: self._persist_settings())

        checks = ttk.Frame(settings, style="Card.TFrame")
        checks.pack(fill="x", pady=(6, 0))
        self.metadata_check, self.thumbnail_check, self.subtitles_check = (
            ttk.Checkbutton(
                checks,
                text=text,
                variable=variable,
                style="Card.TCheckbutton",
                command=self._persist_settings,
            )
            for text, variable in (
                ("Incrustar metadatos", self.metadata_var),
                ("Incrustar miniatura (portada)", self.thumbnail_var),
                ("Subtítulos (es, en)", self.subtitles_var),
            )
        )
        for check in (self.metadata_check, self.thumbnail_check, self.subtitles_check):
            check.pack(side="left", padx=(0, 14))

        # Destination folder
        dest_frame = ttk.Frame(container)
        dest_frame.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        dest_frame.columnconfigure(1, weight=1)
        ttk.Label(dest_frame, text="Destino:").grid(row=0, column=0, padx=(0, 8))
        self.output_entry = ttk.Entry(dest_frame, textvariable=self.output_dir_var)
        self.output_entry.grid(row=0, column=1, sticky="ew")
        self.browse_btn = ttk.Button(dest_frame, text="Examinar...", command=self._browse_folder)
        self.browse_btn.grid(row=0, column=2, padx=(8, 6))
        self.open_dir_btn = ttk.Button(dest_frame, text="Abrir carpeta", command=self._open_folder)
        self.open_dir_btn.grid(row=0, column=3)

        # Action & Progress
        action_frame = ttk.Frame(container)
        action_frame.grid(row=5, column=0, sticky="ew", pady=(0, 8))
        action_frame.columnconfigure(2, weight=1)
        self.download_btn = ttk.Button(
            action_frame, text="Descargar", style="Accent.TButton", command=self._start_download
        )
        self.download_btn.grid(row=0, column=0)
        self.cancel_btn = ttk.Button(
            action_frame,
            text="Cancelar",
            style="Danger.TButton",
            state="disabled",
            command=self._cancel_work,
        )
        self.cancel_btn.grid(row=0, column=1, padx=(8, 12))
        # width=1 lets a long status be clipped instead of widening the window.
        ttk.Label(
            action_frame, textvariable=self.status_var, style="Muted.TLabel", width=1
        ).grid(row=0, column=2, sticky="ew")
        self.progress_bar = ttk.Progressbar(
            action_frame, variable=self.progress_var, maximum=100.0, mode="determinate"
        )
        self.progress_bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 0))

        # Log output
        log_frame = ttk.Labelframe(
            container, text="Registro", style="Card.TLabelframe", padding=8
        )
        log_frame.grid(row=6, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_frame,
            height=4,
            width=20,
            bg=self.SURFACE_ALT,
            fg=self.FG,
            relief="flat",
            font=("Consolas", 9),
            padx=8,
            pady=4,
            state="disabled",
            wrap="word",
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=log_scroll.set)

        self.log_text.tag_configure("info", foreground=self.FG)
        self.log_text.tag_configure("success", foreground=self.SUCCESS)
        self.log_text.tag_configure("warning", foreground=self.WARNING)
        self.log_text.tag_configure("error", foreground=self.DANGER)

    def _on_links_modified(self, _event: Any = None) -> None:
        if self.urls_text.edit_modified():
            self.urls_text.edit_modified(False)
            self._on_setting_changed(persist=False)

    def _on_setting_changed(self, persist: bool = True) -> None:
        """Links, playlist mode and session define the analysis; changing them outdates it."""
        if persist:
            self._persist_settings()
        if self._analyzed is None or self._analyzing:
            return
        outdated = self._analyzed != self._inputs()
        if outdated != self._outdated:
            self._outdated = outdated
            self.status_var.set(
                "Cambiaron los links o la sesión: vuelve a analizar."
                if outdated
                else "Análisis vigente."
            )
        self._refresh_controls()

    def _on_container_selected(self, _event: Any = None) -> None:
        for iid, (analysis, choice) in self._rows.items():
            if choice is not None:
                self.tree.item(iid, text=self._choice_label(analysis, choice))
        self._persist_settings()

    def _on_session_selected(self, _event: Any = None) -> None:
        selected = self.session_var.get()
        if selected == SESSION_FILE:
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
            messagebox.showerror("Error", f"No se pudo abrir la carpeta:\n{exc}")

    def _append_log(self, level: str, message: str) -> None:
        tag = level if level in {"info", "success", "warning", "error"} else "info"
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n", tag)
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
            combo.configure(state="disabled" if busy else "readonly")
        ready = not busy and not self._outdated and bool(self._rows) and bool(
            self._selected_downloads()
        )
        self.download_btn.configure(state="normal" if ready else "disabled")
        self.cancel_btn.configure(state="normal" if busy else "disabled")

    def _set_busy(self, busy: bool) -> None:
        self._worker_running = busy
        self._refresh_controls()

    def _set_indeterminate(self, active: bool) -> None:
        if active and not self._progress_indeterminate:
            self.progress_bar.configure(mode="indeterminate")
            self.progress_bar.start(12)
            self._progress_indeterminate = True
        elif not active and self._progress_indeterminate:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate")
            # The animation moves the shared variable; do not leave a stale value.
            self.progress_var.set(0.0)
            self._progress_indeterminate = False

    # --- Analysis ---------------------------------------------------------

    def _clear_results(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self._rows.clear()
        self._analyzed = None
        self._outdated = False

    def _start_analysis(self) -> None:
        if self._worker_running:
            return
        urls = self._get_urls()
        if not urls:
            messagebox.showwarning("Faltan links", "Pega al menos un link.")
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
        self.progress_var.set(0.0)
        self._set_indeterminate(True)
        self.status_var.set(f"Analizando 1 de {len(urls)}...")

        def _on_log(level: str, msg: str) -> None:
            self._post(self._append_log, level, msg)

        def _worker() -> None:
            for position, url in enumerate(urls, start=1):
                if cancel.is_set():
                    return
                analysis, error = None, None
                try:
                    analysis = analyze_url(
                        url, cookies=cookies, allow_playlist=allow_playlist, log_cb=_on_log
                    )
                except AnalysisError as exc:
                    error = str(exc)
                except Exception as exc:
                    error = f"No se pudo analizar el link: {clean_message(str(exc))}"
                self._post(
                    self._add_result, generation, url, analysis, error, position, len(urls)
                )
            self._post(self._finish_analysis, generation)

        self._worker = threading.Thread(target=_worker, daemon=True)
        self._worker.start()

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
            self.tree.insert(
                "", "end", text=f"✗ {url}", values=(error,), tags=("link", "failed")
            )
            self._append_log("error", f"{url}: {error}")
        else:
            parent = self.tree.insert(
                "",
                "end",
                text=f"{analysis.site} · {analysis.title}",
                values=(f"{len(analysis.choices)} opciones",),
                open=True,
                tags=("link",),
            )
            self._rows[parent] = (analysis, None)
            for choice in analysis.choices:
                detail = choice.detail
                if choice.recommended:
                    detail = f"Recomendada · {detail}" if detail else "Recomendada"
                child = self.tree.insert(
                    parent, "end", text=self._choice_label(analysis, choice), values=(detail,)
                )
                self._rows[child] = (analysis, choice)
                if choice.recommended:
                    self.tree.selection_add(child)
        if position < total:
            self.status_var.set(f"Analizando {position + 1} de {total}...")

    def _finish_analysis(self, generation: int) -> None:
        if generation != self._generation:
            return
        self._analyzing = False
        self._cancel_event = None
        self._set_indeterminate(False)
        found = sum(1 for _, choice in self._rows.values() if choice is None)
        if found:
            self.status_var.set("Elige las opciones y pulsa Descargar.")
        else:
            self.status_var.set("No se encontraron opciones de descarga.")
        self._set_busy(False)
        self._on_setting_changed(persist=False)

    # --- Download ---------------------------------------------------------

    def _selected_downloads(self) -> list[tuple[MediaAnalysis, DownloadChoice]]:
        """Selected options in tree order; a selected link means its recommended option."""
        selected = set(self.tree.selection())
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
            messagebox.showwarning("Sin selección", "Elige al menos una opción de la lista.")
            return
        out_str = self.output_dir_var.get().strip()
        if not out_str:
            messagebox.showwarning("Carpeta inválida", "Selecciona una carpeta de destino.")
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
        self.progress_var.set(0.0)
        self.status_var.set("Iniciando descarga...")
        self._append_log("info", f"Iniciando descarga hacia: {output_dir}")

        def _on_log(level: str, msg: str) -> None:
            self._post(self._append_log, level, msg)

        def _worker() -> None:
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
                    result = download_choice(
                        analysis, choice, output_dir, options,
                        progress_cb=_on_progress, log_cb=_on_log, cancel_event=cancel,
                    )
                except Exception as exc:
                    error = clean_message(str(exc))
                    _on_log("error", error)
                    result = DownloadResult(url=analysis.url, success=False, error=error)
                results.append(result)
            self._post(self._finish_download, results, total)

        self._worker = threading.Thread(target=_worker, daemon=True)
        self._worker.start()

    def _handle_progress(self, info: dict[str, Any]) -> None:
        idx = info.get("index", 1)
        total = info.get("total", 1)
        status = info.get("status", "")
        percent = info.get("percent")

        if status == "postprocessing":
            self._set_indeterminate(True)
            self.status_var.set(f"[{idx}/{total}] Procesando con ffmpeg...")
            return

        self._set_indeterminate(False)
        if percent is not None:
            self.progress_var.set(percent)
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
            self.progress_var.set(100.0)
            parts = [f"[{idx}/{total}] 100% · Descargado"]

        self.status_var.set(" · ".join(parts))

    def _cancel_work(self) -> None:
        if not self._cancel_event or self._cancel_event.is_set():
            return
        self._cancel_event.set()
        if self._analyzing:
            # A running probe cannot be interrupted: discard whatever it returns later.
            self._generation += 1
            self._analyzing = False
            self._clear_results()
            self._set_indeterminate(False)
            self.status_var.set("Análisis cancelado.")
            self._append_log("warning", "Análisis cancelado.")
            self._set_busy(False)
        else:
            self.cancel_btn.configure(state="disabled")
            self.status_var.set("Cancelando descarga...")
            self._append_log("warning", "Solicitud de cancelación enviada...")

    def _finish_download(self, results: list[DownloadResult], total: int) -> None:
        cancelled = bool(self._cancel_event and self._cancel_event.is_set())
        self._cancel_event = None
        self._set_indeterminate(False)
        self._set_busy(False)

        ok_count = sum(1 for r in results if r.success)
        if cancelled:
            self.progress_var.set(0.0)
            self.status_var.set(f"Descarga cancelada ({ok_count}/{total} completado(s)).")
        elif ok_count == total:
            self.progress_var.set(100.0)
            self.status_var.set(f"Completado ({ok_count}/{total}).")
        else:
            self.status_var.set(f"Finalizado: {ok_count}/{total} completado(s).")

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
            }
        )
        _save_config(self._config)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._persist_settings()
        self._closed = True
        self._set_indeterminate(False)
        downloading = self._worker_running and not self._analyzing
        if self._cancel_event:
            self._cancel_event.set()
        if downloading:
            # Give the download a moment to stop and remove its staging folder.
            self.root.withdraw()
            self._await_worker(_CLOSE_WAIT_MS)
        else:
            self.root.destroy()

    def _await_worker(self, remaining_ms: int) -> None:
        if remaining_ms > 0 and self._worker and self._worker.is_alive():
            self.root.after(100, self._await_worker, remaining_ms - 100)
        else:
            self.root.destroy()


def main() -> None:
    root = tk.Tk()
    YTDownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
