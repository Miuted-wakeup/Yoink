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
    AUDIO_FORMATS,
    AUDIO_QUALITIES,
    VIDEO_FORMATS,
    VIDEO_QUALITIES,
    DownloadOptions,
    DownloadResult,
    detect_ffmpeg,
    download_media,
    get_available_qualities,
)

VIDEO_QUALITY_LABELS: dict[str, str] = {
    "best": "best (Máxima)",
    "2160": "2160p (4K)",
    "1440": "1440p (2K)",
    "1080": "1080p (Full HD)",
    "720": "720p (HD)",
    "480": "480p",
    "360": "360p",
    "240": "240p",
}

AUDIO_QUALITY_LABELS: dict[str, str] = {
    "0": "0 (Mejor VBR)",
    "320": "320 kbps",
    "256": "256 kbps",
    "192": "192 kbps",
    "128": "128 kbps",
    "96": "96 kbps",
}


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
        "media_type": "video",
        "video_format": "mp4",
        "audio_format": "mp3",
        "video_quality": "best",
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
        self.root.title("YT Downloader")
        self.root.geometry("760x720")
        self.root.minsize(640, 580)
        self.root.configure(bg=self.BG)

        self._config = _load_config()
        self._cancel_event: threading.Event | None = None
        self._worker_running = False
        self._progress_indeterminate = False

        self._video_label_to_val = {v: k for k, v in VIDEO_QUALITY_LABELS.items()}
        self._audio_label_to_val = {v: k for k, v in AUDIO_QUALITY_LABELS.items()}

        self.media_type_var = tk.StringVar(
            value="audio" if self._config.get("media_type") == "audio" else "video"
        )
        self.format_var = tk.StringVar()
        self.quality_var = tk.StringVar()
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
        self.status_var = tk.StringVar(value="Listo para descargar.")
        self.progress_var = tk.DoubleVar(value=0.0)

        self._last_video_format = str(self._config.get("video_format") or "mp4")
        if self._last_video_format not in VIDEO_FORMATS:
            self._last_video_format = "mp4"
        self._last_audio_format = str(self._config.get("audio_format") or "mp3")
        if self._last_audio_format not in AUDIO_FORMATS:
            self._last_audio_format = "mp3"
        self._last_video_quality = str(self._config.get("video_quality") or "best")
        if self._last_video_quality not in VIDEO_QUALITIES:
            self._last_video_quality = "best"
        self._last_audio_quality = str(self._config.get("audio_quality") or "0")
        if self._last_audio_quality not in AUDIO_QUALITIES:
            self._last_audio_quality = "0"

        self._configure_styles()
        self._build_ui()
        self._sync_mode_controls(initial=True)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        if not detect_ffmpeg():
            self._append_log(
                "warning",
                "Aviso: no se detectó 'ffmpeg' en PATH. Es necesario para convertir audio (MP3/M4A/WAV/FLAC/OPUS) o combinar video de alta calidad.",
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
            "Horizontal.TProgressbar",
            troughcolor=self.SURFACE_ALT,
            background=self.ACCENT,
            bordercolor=self.SURFACE,
            thickness=14,
        )

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=14)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(5, weight=1)

        # Header
        header = ttk.Frame(container)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(
            header,
            text="YT Downloader",
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left")
        ttk.Label(
            header,
            text="Video y Audio con yt-dlp + ffmpeg",
            style="Muted.TLabel",
        ).pack(side="right", pady=(4, 0))

        # URLs section
        urls_frame = ttk.Labelframe(
            container, text="Links de YouTube (uno por línea)", style="Card.TLabelframe", padding=10
        )
        urls_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        urls_frame.columnconfigure(0, weight=1)

        text_wrap = ttk.Frame(urls_frame, style="Card.TFrame")
        text_wrap.grid(row=0, column=0, sticky="ew")
        text_wrap.columnconfigure(0, weight=1)

        self.urls_text = tk.Text(
            text_wrap,
            height=4,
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
        urls_scroll = ttk.Scrollbar(text_wrap, orient="vertical", command=self.urls_text.yview)
        urls_scroll.grid(row=0, column=1, sticky="ns")
        self.urls_text.configure(yscrollcommand=urls_scroll.set)

        url_btns = ttk.Frame(urls_frame, style="Card.TFrame")
        url_btns.grid(row=0, column=1, sticky="ns", padx=(10, 0))
        self.paste_btn = ttk.Button(url_btns, text="Pegar", command=self._paste_url)
        self.paste_btn.pack(fill="x", pady=(0, 6))
        self.clear_btn = ttk.Button(url_btns, text="Limpiar", command=self._clear_urls)
        self.clear_btn.pack(fill="x")

        # Format & Quality section
        opts_frame = ttk.Labelframe(
            container, text="Formato y Calidad", style="Card.TLabelframe", padding=10
        )
        opts_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        opts_frame.columnconfigure(1, weight=1)
        opts_frame.columnconfigure(3, weight=1)

        ttk.Label(opts_frame, text="Tipo:", style="Card.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 8)
        )
        mode_box = ttk.Frame(opts_frame, style="Card.TFrame")
        mode_box.grid(row=0, column=1, sticky="w", pady=(0, 8))
        ttk.Radiobutton(
            mode_box,
            text="Video",
            value="video",
            variable=self.media_type_var,
            style="Card.TRadiobutton",
            command=self._on_mode_changed,
        ).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(
            mode_box,
            text="Audio",
            value="audio",
            variable=self.media_type_var,
            style="Card.TRadiobutton",
            command=self._on_mode_changed,
        ).pack(side="left")

        ttk.Label(opts_frame, text="Formato:", style="Card.TLabel").grid(
            row=0, column=2, sticky="e", padx=(16, 8), pady=(0, 8)
        )
        self.format_combo = ttk.Combobox(
            opts_frame,
            textvariable=self.format_var,
            state="readonly",
            width=14,
        )
        self.format_combo.grid(row=0, column=3, sticky="w", pady=(0, 8))
        self.format_combo.bind("<<ComboboxSelected>>", self._on_format_selected)

        self.quality_label = ttk.Label(opts_frame, text="Calidad:", style="Card.TLabel")
        self.quality_label.grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(0, 8))

        quality_row = ttk.Frame(opts_frame, style="Card.TFrame")
        quality_row.grid(row=1, column=1, columnspan=3, sticky="ew", pady=(0, 8))
        quality_row.columnconfigure(0, weight=1)

        self.quality_combo = ttk.Combobox(
            quality_row,
            textvariable=self.quality_var,
            state="readonly",
        )
        self.quality_combo.grid(row=0, column=0, sticky="ew")
        self.quality_combo.bind("<<ComboboxSelected>>", self._on_quality_selected)

        self.detect_btn = ttk.Button(
            quality_row,
            text="Detectar calidades",
            command=self._start_detect_qualities,
        )
        self.detect_btn.grid(row=0, column=1, padx=(8, 0))

        # Additional checkboxes
        checks_frame = ttk.Frame(opts_frame, style="Card.TFrame")
        checks_frame.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(2, 0))
        checks_frame.columnconfigure(0, weight=1)
        checks_frame.columnconfigure(1, weight=1)

        self.playlist_check = ttk.Checkbutton(
            checks_frame,
            text="Descargar playlist completa",
            variable=self.playlist_var,
            style="Card.TCheckbutton",
        )
        self.playlist_check.grid(row=0, column=0, sticky="w", pady=2)

        self.metadata_check = ttk.Checkbutton(
            checks_frame,
            text="Incrustar metadatos",
            variable=self.metadata_var,
            style="Card.TCheckbutton",
        )
        self.metadata_check.grid(row=0, column=1, sticky="w", pady=2)

        self.thumbnail_check = ttk.Checkbutton(
            checks_frame,
            text="Incrustar miniatura (portada)",
            variable=self.thumbnail_var,
            style="Card.TCheckbutton",
        )
        self.thumbnail_check.grid(row=1, column=0, sticky="w", pady=2)

        self.subtitles_check = ttk.Checkbutton(
            checks_frame,
            text="Descargar subtítulos (es, en)",
            variable=self.subtitles_var,
            style="Card.TCheckbutton",
        )
        self.subtitles_check.grid(row=1, column=1, sticky="w", pady=2)

        # Destination folder
        dest_frame = ttk.Labelframe(
            container, text="Carpeta de destino", style="Card.TLabelframe", padding=10
        )
        dest_frame.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        dest_frame.columnconfigure(0, weight=1)

        self.output_entry = ttk.Entry(dest_frame, textvariable=self.output_dir_var)
        self.output_entry.grid(row=0, column=0, sticky="ew")

        self.browse_btn = ttk.Button(
            dest_frame, text="Examinar...", command=self._browse_folder
        )
        self.browse_btn.grid(row=0, column=1, padx=(8, 6))

        self.open_dir_btn = ttk.Button(
            dest_frame, text="Abrir carpeta", command=self._open_folder
        )
        self.open_dir_btn.grid(row=0, column=2)

        # Action & Progress
        action_frame = ttk.Frame(container)
        action_frame.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        action_frame.columnconfigure(0, weight=1)

        btn_row = ttk.Frame(action_frame)
        btn_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self.download_btn = ttk.Button(
            btn_row,
            text="Descargar",
            style="Accent.TButton",
            command=self._start_download,
        )
        self.download_btn.pack(side="left")

        self.cancel_btn = ttk.Button(
            btn_row,
            text="Cancelar",
            style="Danger.TButton",
            state="disabled",
            command=self._cancel_download,
        )
        self.cancel_btn.pack(side="left", padx=(8, 0))

        self.status_label = ttk.Label(btn_row, textvariable=self.status_var, style="Muted.TLabel")
        self.status_label.pack(side="right")

        self.progress_bar = ttk.Progressbar(
            action_frame,
            variable=self.progress_var,
            maximum=100.0,
            mode="determinate",
        )
        self.progress_bar.grid(row=1, column=0, sticky="ew")

        # Log output
        log_frame = ttk.Labelframe(
            container, text="Registro", style="Card.TLabelframe", padding=10
        )
        log_frame.grid(row=5, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_frame,
            height=9,
            bg=self.SURFACE_ALT,
            fg=self.FG,
            relief="flat",
            font=("Consolas", 9),
            padx=8,
            pady=6,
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

    def _on_mode_changed(self) -> None:
        self._sync_mode_controls(initial=False)

    def _sync_mode_controls(self, *, initial: bool) -> None:
        mode = self.media_type_var.get()
        if mode == "audio":
            self.format_combo.configure(values=list(AUDIO_FORMATS))
            self.format_var.set(self._last_audio_format)
            self.quality_label.configure(text="Calidad audio:")
            audio_values = [AUDIO_QUALITY_LABELS[q] for q in AUDIO_QUALITIES]
            self.quality_combo.configure(values=audio_values)
            self.quality_var.set(
                AUDIO_QUALITY_LABELS.get(self._last_audio_quality, AUDIO_QUALITY_LABELS["0"])
            )
            self.detect_btn.configure(state="disabled")
            self.subtitles_check.configure(state="disabled")
        else:
            self.format_combo.configure(values=list(VIDEO_FORMATS))
            self.format_var.set(self._last_video_format)
            self.quality_label.configure(text="Calidad video:")
            video_values = [VIDEO_QUALITY_LABELS[q] for q in VIDEO_QUALITIES]
            self.quality_combo.configure(values=video_values)
            self.quality_var.set(
                VIDEO_QUALITY_LABELS.get(self._last_video_quality, VIDEO_QUALITY_LABELS["best"])
            )
            if not self._worker_running:
                self.detect_btn.configure(state="normal")
            self.subtitles_check.configure(state="normal")
        if not initial:
            self._persist_settings()

    def _on_format_selected(self, _event: Any = None) -> None:
        fmt = self.format_var.get()
        if self.media_type_var.get() == "audio":
            if fmt in AUDIO_FORMATS:
                self._last_audio_format = fmt
        else:
            if fmt in VIDEO_FORMATS:
                self._last_video_format = fmt
        self._persist_settings()

    def _on_quality_selected(self, _event: Any = None) -> None:
        label = self.quality_var.get()
        if self.media_type_var.get() == "audio":
            self._last_audio_quality = self._audio_label_to_val.get(label, "0")
        else:
            val = self._video_label_to_val.get(label)
            if val is None and label.endswith("p"):
                val = label[:-1]
            if val in VIDEO_QUALITIES:
                self._last_video_quality = val
        self._persist_settings()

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

    def _set_busy(self, busy: bool, *, cancellable: bool = True) -> None:
        self._worker_running = busy
        state = "disabled" if busy else "normal"
        self.download_btn.configure(state=state)
        self.paste_btn.configure(state=state)
        self.clear_btn.configure(state=state)
        self.browse_btn.configure(state=state)
        self.format_combo.configure(state="disabled" if busy else "readonly")
        self.quality_combo.configure(state="disabled" if busy else "readonly")
        self.playlist_check.configure(state=state)
        self.metadata_check.configure(state=state)
        self.thumbnail_check.configure(state=state)
        if self.media_type_var.get() == "audio":
            self.detect_btn.configure(state="disabled")
            self.subtitles_check.configure(state="disabled")
        else:
            self.detect_btn.configure(state=state)
            self.subtitles_check.configure(state=state)
        self.cancel_btn.configure(state="normal" if (busy and cancellable) else "disabled")

    def _set_indeterminate(self, active: bool) -> None:
        if active and not self._progress_indeterminate:
            self.progress_bar.configure(mode="indeterminate")
            self.progress_bar.start(12)
            self._progress_indeterminate = True
        elif not active and self._progress_indeterminate:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate")
            self._progress_indeterminate = False

    def _start_detect_qualities(self) -> None:
        if self._worker_running:
            return
        urls = self._get_urls()
        if not urls:
            messagebox.showwarning("Faltan links", "Pega al menos un link de YouTube primero.")
            return

        self._set_busy(True, cancellable=False)
        self._set_indeterminate(True)
        self.status_var.set("Detectando calidades disponibles...")
        self._append_log("info", f"Analizando calidades para {len(urls)} link(s)...")

        allow_playlist = self.playlist_var.get()

        def _worker() -> None:
            heights = get_available_qualities(urls, allow_playlist=allow_playlist)
            self.root.after(0, lambda: self._finish_detect_qualities(heights))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_detect_qualities(self, heights: list[int]) -> None:
        self._set_indeterminate(False)
        self.progress_var.set(0.0)
        self._set_busy(False)

        supported = [str(h) for h in heights if str(h) in VIDEO_QUALITIES]
        if supported:
            labels = [VIDEO_QUALITY_LABELS["best"]] + [
                VIDEO_QUALITY_LABELS.get(q, f"{q}p") for q in supported
            ]
            self.quality_combo.configure(values=labels)
            self.quality_var.set(labels[0])
            self._last_video_quality = "best"
            summary = ", ".join(f"{h}p" for h in heights)
            self.status_var.set(f"Calidades detectadas: {summary}")
            self._append_log("success", f"Calidades detectadas: {summary}")
        else:
            self.status_var.set("No se detectaron calidades; usando lista estándar.")
            self._append_log(
                "warning",
                "No se pudieron detectar resoluciones específicas; se mantiene la lista estándar.",
            )

    def _start_download(self) -> None:
        if self._worker_running:
            return
        urls = self._get_urls()
        if not urls:
            messagebox.showwarning("Faltan links", "Pega al menos un link de YouTube.")
            return

        out_str = self.output_dir_var.get().strip()
        if not out_str:
            messagebox.showwarning("Carpeta inválida", "Selecciona una carpeta de destino.")
            return

        output_dir = Path(out_str).expanduser()
        mode = self.media_type_var.get()
        media_format = self.format_var.get()

        if mode == "audio":
            video_quality = "best"
            audio_quality = self._audio_label_to_val.get(self.quality_var.get(), "0")
        else:
            q_label = self.quality_var.get()
            video_quality = self._video_label_to_val.get(q_label, "best")
            if video_quality == "best" and q_label.endswith("p"):
                candidate = q_label[:-1]
                if candidate in VIDEO_QUALITIES:
                    video_quality = candidate
            audio_quality = "0"

        self._persist_settings()

        options = DownloadOptions(
            urls=urls,
            output_dir=output_dir,
            media_format=media_format,
            video_quality=video_quality,
            audio_quality=audio_quality,
            allow_playlist=self.playlist_var.get(),
            embed_metadata=self.metadata_var.get(),
            embed_thumbnail=self.thumbnail_var.get(),
            download_subtitles=(False if mode == "audio" else self.subtitles_var.get()),
        )

        self._cancel_event = threading.Event()
        self._set_busy(True, cancellable=True)
        self._set_indeterminate(False)
        self.progress_var.set(0.0)
        self.status_var.set("Iniciando descarga...")
        self._append_log(
            "info",
            f"Iniciando descarga ({media_format}) hacia: {output_dir}",
        )

        def _on_progress(info: dict[str, Any]) -> None:
            self.root.after(0, lambda data=info: self._handle_progress(data))

        def _on_log(level: str, msg: str) -> None:
            self.root.after(0, lambda lv=level, text=msg: self._append_log(lv, text))

        def _worker() -> None:
            try:
                results = download_media(
                    options,
                    progress_cb=_on_progress,
                    log_cb=_on_log,
                    cancel_event=self._cancel_event,
                )
                self.root.after(0, lambda res=results: self._finish_download(res, None))
            except Exception as exc:
                self.root.after(0, lambda err=str(exc): self._finish_download([], err))

        threading.Thread(target=_worker, daemon=True).start()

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

    def _cancel_download(self) -> None:
        if self._cancel_event and not self._cancel_event.is_set():
            self._cancel_event.set()
            self.cancel_btn.configure(state="disabled")
            self.status_var.set("Cancelando descarga...")
            self._append_log("warning", "Solicitud de cancelación enviada...")

    def _finish_download(self, results: list[DownloadResult], fatal_error: str | None) -> None:
        self._set_indeterminate(False)
        self._set_busy(False)
        self._cancel_event = None

        if fatal_error:
            self.progress_var.set(0.0)
            self.status_var.set("Error en la descarga.")
            self._append_log("error", fatal_error)
            messagebox.showerror("Error", fatal_error)
            return

        ok_count = sum(1 for r in results if r.success)
        total = len(results)
        if ok_count == total and total > 0:
            self.progress_var.set(100.0)
            self.status_var.set(f"Completado ({ok_count}/{total}).")
        else:
            self.status_var.set(f"Finalizado: {ok_count}/{total} completado(s).")

    def _persist_settings(self) -> None:
        data = {
            "output_dir": self.output_dir_var.get().strip() or _default_output_dir(),
            "media_type": self.media_type_var.get(),
            "video_format": self._last_video_format,
            "audio_format": self._last_audio_format,
            "video_quality": self._last_video_quality,
            "audio_quality": self._last_audio_quality,
            "allow_playlist": self.playlist_var.get(),
            "embed_metadata": self.metadata_var.get(),
            "embed_thumbnail": self.thumbnail_var.get(),
            "download_subtitles": self.subtitles_var.get(),
        }
        _save_config(data)

    def _on_close(self) -> None:
        if self._worker_running and self._cancel_event:
            self._cancel_event.set()
        self._persist_settings()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    YTDownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
