"""Terminal look of the Lain edition, modelled on the owner's PowerShell and fastfetch setup."""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from PIL import Image, ImageChops

from desktop import theme as look

TITLE_BAR = "#2e2e2e"
TABS = 36  # height of the tab strip
DIVIDER = "#2f74c8"
BRIGHT = "#78ffeb"
TITLE = "#3cdcc8"
QUIET = "#468c96"
# Filled part of the bars: first half, up to 80 % and the rest.
BAR_COLOURS = ("#f2e800", "#f4f1e4", "#ff8a1f")


class ConsoleScene(look.Scene):
    """Terminal window split in two: the working pane and the NAVI pane."""

    def __init__(self, theme: look.Theme, width: int, height: int) -> None:
        self.theme, self.width, self.height = theme, width, height
        self.character = round(max(300, min(width * 0.28, 420)))
        self.data = (0, width - self.character)
        self.image = Image.new("RGB", (width, height), theme.sheet)
        # The artwork is a faint light in the lower left corner, as in the terminal.
        art = look.artwork(theme.key)
        scaled = art.resize((round(art.width * height / art.height), height), Image.LANCZOS)
        light = Image.new("RGB", (self.data[1], height))
        light.paste(scaled, (0, 0))
        light = Image.blend(Image.new("RGB", light.size), light, 0.3)
        area = (0, 0, *light.size)
        self.image.paste(ImageChops.add(self.image.crop(area), light), area)
        self.image.paste(TITLE_BAR, (0, 0, width, TABS))


def scanlines(width: int, height: int) -> Image.Image:
    """Dark lines of the retro terminal effect."""
    column = Image.new("L", (1, height))
    column.putdata([64 if y % 3 == 2 else 0 for y in range(height)])
    lines = Image.new("RGBA", (width, height), "#000000")
    lines.putalpha(column.resize((width, height), Image.NEAREST))
    return lines


def bar_segments(value: float, cells: int) -> list["Segment"]:
    """Bar made of characters: [■■■■■■-----]."""
    filled = round(cells * max(0.0, min(100.0, value)) / 100)
    half, high = cells // 2, cells * 8 // 10
    return [("[", "text"), ("■" * min(filled, half), "bar0"),
            ("■" * max(0, min(filled, high) - half), "bar1"),
            ("■" * max(0, filled - high), "bar2"), ("-" * (cells - filled), "muted"),
            ("]", "text")]


def sweep_segments(clock: float, cells: int, block: int = 5) -> list["Segment"]:
    """Block that goes back and forth while the total is unknown."""
    reach = max(1, cells - block)
    lap = int(clock * 24) % (reach * 2)
    start = lap if lap <= reach else reach * 2 - lap
    return [("[", "text"), ("-" * start, "muted"), ("■" * block, "bar0"),
            ("-" * (cells - block - start), "muted"), ("]", "text")]


Segment = tuple[str, str]  # text and role, see Terminal.colours


@dataclass
class Line:
    segments: list[Segment]
    tail: list[Segment] | None = None  # aligned to the right after a row of dots
    action: str = ""  # sent to `on_click` when the line is clicked


class Terminal:
    """Literal console: output that scrolls, a prompt and a row of function keys."""

    ROW = 21
    PAD = 12
    LIMIT = 800

    def __init__(self, stage: Any, progress: Any, shortcuts: Iterable[tuple[str, str]],
                 on_command: Callable[[str], None], on_click: Callable[[str], None],
                 names: Iterable[str]) -> None:
        self.stage, self.progress = stage, progress
        self.shortcuts = list(shortcuts)  # key and command
        self.on_command, self.on_click, self.names = on_command, on_click, tuple(names)
        self.box = (0, 0, 0, 0)
        self.lines: list[Line] = []
        self.live: str | None = None  # text beside the bar while there is work
        self.history: list[str] = []
        self._recall = 0
        self._scroll = 0  # rows hidden below
        self._clock = 0.0
        self._pending = False
        self._actions: dict[int, str] = {}
        self._cursor = 0
        # The keyboard belongs to a one-pixel native entry, which gives the prompt the usual
        # editing keys, accents and paste; the canvas shows its content.
        self.input = tk.StringVar()
        self.entry = tk.Entry(stage, textvariable=self.input, bd=0, highlightthickness=0,
                              relief="flat", bg=stage.theme.sheet, fg=stage.theme.sheet)
        self.input.trace_add("write", lambda *_args: self.refresh(bottom=True))
        for keys, command in (("<Return>", self._submit), ("<Up>", lambda: self._browse(-1)),
                              ("<Down>", lambda: self._browse(1)), ("<Tab>", self._complete)):
            self.entry.bind(keys, lambda _event, run=command: (run(), "break")[1])
        for key, name in self.shortcuts:
            self.entry.bind("<Escape>" if key == "Esc" else f"<{key}>",
                            lambda _event, name=name: (self.on_command(name), "break")[1])
        self.entry.bind("<Control-c>", lambda _event: (self.on_command("cancelar"), "break")[1])
        self.entry.bind("<Control-l>", lambda _event: (self.clear(), "break")[1])
        self.entry.bind("<KeyRelease>", lambda _event: self.refresh())
        self.entry.bind("<Button-1>", lambda _event: "break")
        self.entry.bind("<FocusIn>", lambda _event: self.refresh())
        stage.bind("<MouseWheel>", self._on_wheel, add="+")
        stage.bind("<Button-1>", self._on_click, add="+")
        stage.bind("<Button-3>", self._on_paste, add="+")
        stage.tag_bind("term-link", "<Enter>", lambda _event: stage.configure(cursor="hand2"))
        stage.tag_bind("term-link", "<Leave>", lambda _event: stage.configure(cursor=""))
        stage.parts.append(self)

    @property
    def active(self) -> bool:
        return self.box[2] > self.box[0]

    # --- Output ---

    def print(self, *segments: Segment | str, tail: list[Segment] | None = None,
              action: str = "") -> None:
        parts = [part if isinstance(part, tuple) else (part, "text") for part in segments]
        self.lines.append(Line(parts, tail, action))
        del self.lines[: -self.LIMIT]
        self.refresh(bottom=True)

    def echo(self, command: str) -> None:
        """Leave the command in the output, as if it had been typed."""
        self.print((self.prompt, "text"), *self._coloured(command))

    def clear(self) -> None:
        self.lines.clear()
        self.refresh(bottom=True)

    def work(self, text: str | None) -> None:
        self.live = text
        self.refresh(bottom=True)

    @property
    def prompt(self) -> str:
        return f"PS {Path.home()}> "

    def type(self, text: str) -> None:
        self.input.set(text)
        self.entry.icursor("end")
        self.entry.focus_set()

    # --- Drawing ---

    def place(self, box: tuple[int, int, int, int]) -> None:
        self.box = box
        stage, theme = self.stage, self.stage.theme
        x0, _y0, x1, y1 = box
        self.colours = {
            "text": theme.text, "muted": theme.muted, "accent": theme.accent, "title": TITLE,
            "bright": BRIGHT, "quiet": QUIET, "line": theme.line, "command": "#f2e800",
            "success": theme.success, "warning": theme.warning, "error": theme.error,
            "bar0": BAR_COLOURS[0], "bar1": BAR_COLOURS[1], "bar2": BAR_COLOURS[2],
        }
        self._cell = stage.fonts["body"].measure("0")
        self.entry.configure(font=stage.fonts["small"], insertwidth=0)
        stage.create_window(0, stage.winfo_height() - 1, window=self.entry, width=1, height=1,
                            anchor="nw")
        self.entry.focus_set()

        # Function keys, as in the classic console programs.
        x, top = x0, y1 - self.ROW - 3
        room = (x1 - x0) // self._cell
        used = sum(len(key) + len(name) + 2 for key, name in self.shortcuts)
        gap = min(2, max(0, (room - used - 1) // max(1, len(self.shortcuts) - 1)))
        x += self._cell
        for index, (key, name) in enumerate(self.shortcuts):
            tag = f"shortcut{index}"
            stage.write(x, top + 11, key, "body", theme.text, tags=("term-link", tag))
            x += self._cell * len(key)
            width = self._cell * (len(name) + 2)
            chip = stage.create_rectangle(x, top + 1, x + width, top + self.ROW + 1, outline="",
                                          fill=theme.accent, tags=("term-link", tag))
            stage.write(x + width // 2, top + 11, name, "body", theme.on_accent, "center",
                        ("term-link", tag))
            stage.tag_bind(tag, "<Enter>", lambda _event, item=chip: stage.itemconfigure(
                item, fill=BRIGHT))
            stage.tag_bind(tag, "<Leave>", lambda _event, item=chip: stage.itemconfigure(
                item, fill=theme.accent))
            stage.tag_bind(tag, "<Button-1>", lambda _event, name=name: self.on_command(name))
            x += width + self._cell * gap
        stage.steppers.append(self)
        self._draw()

    def refresh(self, bottom: bool = False) -> None:
        """Draw soon; several changes in a row are drawn once."""
        if bottom:
            self._scroll = 0
        if self.active and not self._pending:
            self._pending = True
            self.stage.after_idle(self._draw)

    def _coloured(self, command: str) -> list[Segment]:
        """Command in yellow and links in the colour of the edition, as PSReadLine does."""
        parts: list[Segment] = []
        for index, word in enumerate(command.split(" ")):
            known = index == 0 and (word.lower() in self.names or word.isdigit())
            role = "command" if known else "accent" if "://" in word else "text"
            parts.append((" " * bool(index) + word, role))
        return parts

    def _rows(self, line: Line, columns: int) -> list[list[Segment]]:
        """Split a line where the console ends."""
        segments = list(line.segments)
        if line.tail:
            used = sum(len(text) for text, _role in segments)
            tail = sum(len(text) for text, _role in line.tail)
            dots = columns - used - tail - 2
            if dots > 1:
                segments += [(" " + "." * dots + " ", "line"), *line.tail]
            else:
                segments += [("  ", "text"), *line.tail]
        rows: list[list[Segment]] = [[]]
        room = columns
        for text, role in segments:
            while len(text) > room:
                rows[-1].append((text[:room], role))
                text, room = text[room:], columns
                rows.append([])
            if text:
                rows[-1].append((text, role))
                room -= len(text)
        return rows

    def _draw(self) -> None:
        self._pending = False
        if not self.active:
            return
        stage = self.stage
        stage.delete("term")
        x0, y0, x1, y1 = self.box
        left, columns = x0 + self.PAD, (x1 - x0 - self.PAD * 2) // self._cell
        capacity = (y1 - self.ROW - 12 - y0) // self.ROW
        rows = [(row, line.action) for line in self.lines for row in self._rows(line, columns)]
        typed = self.input.get().replace("\n", " ")
        cursor = None
        if self.live is None:
            start = len(rows)
            prompt = Line([(self.prompt, "text"), *self._coloured(typed)])
            rows += [(row, "") for row in self._rows(prompt, columns)]
            cursor = divmod(len(self.prompt) + self.entry.index("insert"), columns)
            cursor = (start + cursor[0], cursor[1])
        else:
            rows.append(([], ""))
        self._scroll = max(0, min(self._scroll, len(rows) - capacity))
        first = max(0, len(rows) - capacity - self._scroll)
        self._actions = {}
        self._first_y = y0 + self.ROW // 2
        measure = stage.fonts["body"].measure
        for index, (row, action) in enumerate(rows[first : first + capacity]):
            x, y = left, self._first_y + index * self.ROW
            if action:
                self._actions[index] = action
            tags = ("term", "term-link") if action else ("term",)
            for text, role in row:
                stage.write(x, y, text, "body", self.colours[role], tags=tags,
                            glow=role in ("title", "bright"))
                x += measure(text)
        self._live_at = None
        if self.live is not None and self._scroll == 0:
            self._live_at = (left, self._first_y + (len(rows) - 1 - first) * self.ROW, columns)
            self._draw_live()
        self._cursor = 0
        if cursor and first <= cursor[0] < first + capacity:
            x = left + cursor[1] * self._cell
            y = self._first_y + (cursor[0] - first) * self.ROW + 8
            self._cursor = stage.create_line(x, y, x + self._cell, y, width=2, tags="term",
                                             fill=self.colours["text"])
        stage.tag_raise("overlay")

    def _draw_live(self) -> None:
        stage = self.stage
        stage.delete("term-live")
        x, y, columns = self._live_at
        cells = min(40, columns // 3)
        bar = (sweep_segments(self._clock, cells) if self.progress.indeterminate
               else bar_segments(self.progress.value, cells))
        room = (columns - cells - 4) * self._cell
        for text, role in [*bar, (" " + stage.fit(self.live, "body", room), "text")]:
            stage.write(x, y, text, "body", self.colours[role], tags=("term", "term-live"))
            x += stage.fonts["body"].measure(text)

    def step(self, elapsed: float) -> None:
        before, self._clock = self._clock, self._clock + elapsed
        if self.live is not None:
            if self._live_at and int(before * 8) != int(self._clock * 8):
                self._draw_live()
                self.stage.tag_raise("overlay")
        elif self._cursor and self.stage.animated:
            self.stage.itemconfigure(
                self._cursor, state="hidden" if int(self._clock / 0.53) % 2 else "normal")

    # --- Input ---

    def _submit(self) -> None:
        text = self.input.get().strip()
        self.input.set("")
        if text and (not self.history or self.history[-1] != text):
            self.history.append(text)
        self._recall = len(self.history)
        self.on_command(text)

    def _browse(self, step: int) -> None:
        if self.history:
            self._recall = max(0, min(len(self.history), self._recall + step))
            self.type(self.history[self._recall] if self._recall < len(self.history) else "")

    def _complete(self) -> None:
        typed = self.input.get()
        names = [name for name in self.names if typed and name.startswith(typed.lower())]
        if names:
            self.type(names[0] + " ")

    def _inside(self, event: Any) -> bool:
        return (self.active and self.box[0] <= event.x < self.box[2]
                and self.box[1] <= event.y < self.box[3])

    def _on_wheel(self, event: Any) -> None:
        if self._inside(event):
            self._scroll += 3 if event.delta > 0 else -3
            self.refresh()

    def _on_click(self, event: Any) -> None:
        if not self.active:
            return
        self.entry.focus_set()
        row = (event.y - self.box[1]) // self.ROW
        over_link = "term-link" in self.stage.gettags("current")
        if self._inside(event) and over_link and row in self._actions:
            self.on_click(self._actions[row])

    def _on_paste(self, event: Any) -> None:
        """Right click pastes, as in Windows Terminal."""
        if self._inside(event):
            self.entry.focus_set()
            self.entry.event_generate("<<Paste>>")


class NaviPane:
    """Right pane: Lain's portrait and live data about the work in progress."""

    FRAMES = 48
    FRAME_TIME = 0.12
    CLEAR_FRAME = 12  # shown when Windows animations are off
    ROW = 21

    def __init__(self, stage: Any, info: Callable[[], dict[str, Any]]) -> None:
        self.stage, self.info = stage, info
        self._frames: list[Image.Image] = []
        self._clock = self._refresh = 0.0

    def place(self, box: tuple[int, int, int, int]) -> None:
        stage, theme = self.stage, self.stage.theme
        x0, y0, x1, y1 = box
        stage.create_line(x0, y0, x0, y1, fill=DIVIDER, width=2)
        if not self._frames:
            self._frames = look.strip_frames("lain-glitch.jpg", self.FRAMES)

        source = self._frames[0]
        width = min(round((x1 - x0) * 0.62), 264)
        height = round(source.height * width / source.width)
        self._photos = [stage.photo(frame.resize((width, height), Image.BILINEAR))
                        for frame in self._frames]
        left, top = (x0 + x1 - width) // 2, y0 + 16
        self._portrait = stage.create_image(left, top, anchor="nw")
        self._index = -1
        self._draw_corners(left - 4, top - 4, left + width + 3, top + height + 3)

        y = top + height + 22
        margin, end = x0 + 16, x1 - 14
        stage.write((x0 + x1) // 2, y, "present day", fill=QUIET, anchor="center")
        y = self._rule(margin, end, y + 16)
        stage.write(margin, y, "// navi status", "strong", TITLE, glow=True)
        self._values: dict[str, int] = {}
        self._shown: dict[str, Any] = {}
        column = margin + stage.fonts["body"].measure("0" * 10)
        for key in ("estado", "links", "opciones", "elegidas", "sesión", "disco"):
            y = self._row(key, margin, column, y)
        self._disk_at = (column, y)
        y += self.ROW
        self._values["espacio"] = stage.write(column, y, "")
        y = self._rule(margin, end, y + 16)
        stage.write(margin, y, "NAVI", "strong", BRIGHT, glow=True)
        for key in ("uptime", "yt-dlp", "ffmpeg"):
            y = self._row(key, margin, column, y)
        if y + self.ROW < y1 - 8:
            stage.write(margin, y + self.ROW, "protocol 7 // wired", fill=QUIET)
        self._width = end - column
        self._refresh = 0.0
        stage.steppers.append(self)
        self.step(0.0)

    def _rule(self, x0: int, x1: int, y: int) -> int:
        self.stage.create_line(x0, y, x1, y, fill=self.stage.theme.line)
        return y + 18

    def _row(self, key: str, x: int, column: int, y: int) -> int:
        y += self.ROW
        self.stage.write(x, y, key, fill=self.stage.theme.muted)
        self._values[key] = self.stage.write(column, y, "")
        return y

    def _draw_disk(self, value: float) -> None:
        stage, theme = self.stage, self.stage.theme
        x, y = self._disk_at
        colours = {"text": theme.text, "muted": theme.muted,
                   **{f"bar{index}": colour for index, colour in enumerate(BAR_COLOURS)}}
        stage.delete("navi-disk")
        for text, role in bar_segments(value, 10):
            stage.write(x, y, text, fill=colours[role], tags="navi-disk")
            x += stage.fonts["body"].measure(text)
        stage.tag_raise("overlay")

    def _draw_corners(self, x0: int, y0: int, x1: int, y1: int) -> None:
        self.stage.create_rectangle(x0, y0, x1, y1, outline="#1f7f86")
        for x, y, dx, dy in ((x0, y0, 14, 14), (x1, y0, -14, 14), (x0, y1, 14, -14),
                             (x1, y1, -14, -14)):
            self.stage.create_line(x + dx, y, x, y, x, y + dy, fill="#8ff6ff", width=2)

    def step(self, elapsed: float) -> None:
        self._clock += elapsed
        index = (int(self._clock / self.FRAME_TIME) % self.FRAMES if self.stage.animated
                 else self.CLEAR_FRAME)
        if index != self._index:
            self._index = index
            self.stage.itemconfigure(self._portrait, image=self._photos[index])
        self._refresh -= elapsed
        if self._refresh <= 0:
            self._refresh = 0.5
            for key, value in self.info().items():
                if self._shown.get(key) != value:
                    self._shown[key] = value
                    if key == "disco":
                        self._draw_disk(value)
                    else:
                        self.stage.itemconfigure(
                            self._values[key], text=self.stage.fit(value, "body", self._width))
