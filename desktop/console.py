"""Terminal look of the Lain edition, modelled on the owner's PowerShell and fastfetch setup."""

from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from typing import Any, Callable, Iterable, NamedTuple

from PIL import Image, ImageChops

from desktop import theme as look
from desktop.screen import Picture, Surface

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
        self.bands = [((0, 0, width, TABS), TITLE_BAR)]
        self.image.paste(TITLE_BAR, self.bands[0][0])


def scanlines(width: int, height: int, top: int = 0) -> Image.Image:
    """Dark lines of the retro terminal effect, from the row `top` of the window."""
    column = Image.new("L", (1, height))
    column.putdata([64 if y % 3 == 2 else 0 for y in range(top, top + height)])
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


class Line(NamedTuple):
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
        self._pending = False
        self._actions: dict[int, str] = {}
        self._cursor = 0
        self._lit = True  # the cursor
        self._typed: tuple[str, int] | None = None  # text and cursor shown in the prompt
        self._prompt_at: tuple[int, int] | None = None  # its first row on screen and its rows
        self._live_at: tuple[int, int, int] | None = None  # place and columns of the bar
        self._chips: list[int] = []
        # The keyboard belongs to a one-pixel native entry, which gives the prompt the usual
        # editing keys, accents and paste; the canvas shows its content.
        self.input = tk.StringVar()
        self.entry = tk.Entry(stage, textvariable=self.input, bd=0, highlightthickness=0,
                              relief="flat", bg=stage.theme.sheet, fg=stage.theme.sheet)
        self.input.trace_add("write", lambda *_args: self._on_typed())
        for keys, command in (("<Return>", self._submit), ("<Up>", lambda: self._browse(-1)),
                              ("<Down>", lambda: self._browse(1)), ("<Tab>", self._complete)):
            self.entry.bind(keys, lambda _event, run=command: (run(), "break")[1])
        for key, name in self.shortcuts:
            self.entry.bind("<Escape>" if key == "Esc" else f"<{key}>",
                            lambda _event, name=name: (self.on_command(name), "break")[1])
        self.entry.bind("<Control-c>", lambda _event: (self.on_command("cancelar"), "break")[1])
        self.entry.bind("<Control-l>", lambda _event: (self.clear(), "break")[1])
        self.entry.bind("<KeyRelease>", lambda _event: self._on_typed())
        self.entry.bind("<Button-1>", lambda _event: "break")
        stage.bind("<MouseWheel>", self._on_wheel, add="+")
        stage.bind("<Button-1>", self._on_click, add="+")
        stage.bind("<Button-3>", self._on_paste, add="+")
        stage.tag_bind("term-link", "<Enter>", lambda _event: stage.configure(cursor="hand2"))
        stage.tag_bind("term-link", "<Leave>", lambda _event: stage.configure(cursor=""))
        for index, (_key, name) in enumerate(self.shortcuts):
            tag = f"shortcut{index}"
            stage.tag_bind(tag, "<Enter>", lambda _event, index=index: stage.itemconfigure(
                self._chips[index], fill=BRIGHT))
            stage.tag_bind(tag, "<Leave>", lambda _event, index=index: stage.itemconfigure(
                self._chips[index], fill=stage.theme.accent))
            stage.tag_bind(tag, "<Button-1>", lambda _event, name=name: self.on_command(name))
        stage.parts.append(self)

    @property
    def active(self) -> bool:
        return self.box[2] > self.box[0]

    # --- Output ---

    def release(self) -> None:
        self.box = (0, 0, 0, 0)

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
        """Show the bar with a text beside it; None when the work ends."""
        running = self.live is not None and text is not None and self._live_at is not None
        self.live = text
        if running and self.active and not self._pending:
            self._draw_live()
        else:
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
        stage.create_window(0, stage.scene.height - 1, window=self.entry, width=1, height=1,
                            anchor="nw")
        self.entry.focus_set()

        # Function keys, as in the classic console programs.
        x, top = x0, y1 - self.ROW - 3
        room = (x1 - x0) // self._cell
        used = sum(len(key) + len(name) + 2 for key, name in self.shortcuts)
        gap = min(2, max(0, (room - used - 1) // max(1, len(self.shortcuts) - 1)))
        x += self._cell
        self._chips = []
        for index, (key, name) in enumerate(self.shortcuts):
            tag = f"shortcut{index}"
            stage.write(x, top + 11, key, "body", theme.text, tags=("term-link", tag))
            x += self._cell * len(key)
            width = self._cell * (len(name) + 2)
            chip = stage.create_rectangle(x, top + 1, x + width, top + self.ROW + 1, outline="",
                                          fill=theme.accent, tags=("term-link", tag))
            stage.write(x + width // 2, top + 11, name, "body", theme.on_accent, "center",
                        ("term-link", tag))
            self._chips.append(chip)
            x += width + self._cell * gap
        stage.movers.append(self)
        self._draw()

    def refresh(self, bottom: bool = False) -> None:
        """Draw soon; several changes in a row are drawn once."""
        if bottom:
            self._scroll = 0
        if self.active and not self._pending:
            self._pending = True
            self.stage.after_idle(self._draw)

    def _on_typed(self) -> None:
        """Only the prompt changes while typing, unless it needs another row."""
        typed = (self.input.get().replace("\n", " "), self.entry.index("insert"))
        if typed == self._typed or not self.active or self._pending or self.live is not None:
            return
        rows = self._prompt_rows(typed[0])
        if self._scroll == 0 and self._prompt_at and self._prompt_at[1] == len(rows):
            self.stage.delete("term-prompt")
            self._draw_prompt(rows, typed)
            self.stage.sink("term-prompt")
        else:
            self.refresh(bottom=True)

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

    @property
    def _columns(self) -> int:
        return (self.box[2] - self.box[0] - self.PAD * 2) // self._cell

    def _prompt_rows(self, typed: str) -> list[list[Segment]]:
        return self._rows(Line([(self.prompt, "text"), *self._coloured(typed)]), self._columns)

    def _draw(self) -> None:
        self._pending = False
        if not self.active:
            return
        stage = self.stage
        stage.delete("term")
        x0, y0, _x1, y1 = self.box
        columns = self._columns
        capacity = (y1 - self.ROW - 12 - y0) // self.ROW
        rows = [(row, line.action) for line in self.lines for row in self._rows(line, columns)]
        output, typed = len(rows), self.input.get().replace("\n", " ")
        below = [[]] if self.live is not None else self._prompt_rows(typed)
        total = output + len(below)
        self._scroll = max(0, min(self._scroll, total - capacity))
        first = max(0, total - capacity - self._scroll)
        self._actions = {}
        self._first_y = y0 + self.ROW // 2
        for index, (row, action) in enumerate(rows[first : first + capacity]):
            if action:
                self._actions[index] = action
            self._draw_row(row, index, ("term", "term-link") if action else ("term",))
        self._live_at = self._prompt_at = None
        self._cursor = 0
        if self.live is not None and self._scroll == 0:
            self._live_at = (x0 + self.PAD, self._first_y + (output - first) * self.ROW, columns)
            self._draw_live()
        elif self.live is None:
            self._prompt_at = (output - first, len(below))
            self._draw_prompt(below, (typed, self.entry.index("insert")), capacity)
        stage.sink("term")

    def _draw_row(self, row: list[Segment], index: int, tags: tuple[str, ...]) -> None:
        stage, x = self.stage, self.box[0] + self.PAD
        for text, role in row:
            stage.write(x, self._first_y + index * self.ROW, text, "body", self.colours[role],
                        tags=tags, glow=role in ("title", "bright"))
            x += stage.fonts["body"].measure(text)

    def _draw_prompt(self, rows: list[list[Segment]], typed: tuple[str, int],
                     capacity: int | None = None) -> None:
        """Prompt with what is typed in it and the cursor, from the row in `_prompt_at`."""
        self._typed, start = typed, self._prompt_at[0]
        tags = ("term", "term-prompt")
        for index, row in enumerate(rows, start):
            if capacity is None or 0 <= index < capacity:
                self._draw_row(row, index, tags)
        row, column = divmod(len(self.prompt) + typed[1], self._columns)
        self._cursor, self._lit = 0, True
        if capacity is None or 0 <= start + row < capacity:
            x = self.box[0] + self.PAD + column * self._cell
            y = self._first_y + (start + row) * self.ROW + 8
            self._cursor = self.stage.create_line(x, y, x + self._cell, y, width=2, tags=tags,
                                                  fill=self.colours["text"])

    def _draw_live(self) -> None:
        stage = self.stage
        stage.delete("term-live")
        x, y, columns = self._live_at
        cells = min(40, columns // 3)
        bar = (sweep_segments(time.perf_counter(), cells) if self.progress.indeterminate
               else bar_segments(self.progress.value, cells))
        room = (columns - cells - 4) * self._cell
        for text, role in [*bar, (" " + stage.fit(self.live, "body", room), "text")]:
            stage.write(x, y, text, "body", self.colours[role], tags=("term", "term-live"))
            x += stage.fonts["body"].measure(text)
        stage.sink("term-live")

    @property
    def PACE(self) -> int:  # noqa: N802  (a constant in the other movers)
        return 8 if self.live is None else 2

    def moves(self, awake: bool) -> bool:
        if self.live is not None:
            return self._live_at is not None and self.progress.indeterminate
        # It rests with the cursor lit.
        return self._cursor != 0 and (awake and self.stage.animated or not self._lit)

    def step(self, _now: float) -> None:
        if self.live is not None:
            self._draw_live()
        else:
            self._lit = not self._lit
            self.stage.itemconfigure(self._cursor, state="normal" if self._lit else "hidden")
        self.stage.update_idletasks()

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

    FRAME_TIME = 0.12
    CLEAR_FRAME = 12  # shown when Windows animations are off
    ROW = 21
    PACE = 2
    MINUTE = 60_000

    def __init__(self, stage: Any, info: Callable[[], dict[str, Any]]) -> None:
        self.stage, self.info = stage, info
        self._picture = Picture(stage)
        self._film: look.Film | None = None
        self._steps = 0
        self._timer: str | None = None

    def place(self, box: tuple[int, int, int, int]) -> None:
        stage, theme = self.stage, self.stage.theme
        x0, y0, x1, y1 = box
        stage.create_line(x0, y0, x0, y1, fill=DIVIDER, width=2)
        self._film = self._film or look.Film()
        first = self._film.frame(self.CLEAR_FRAME)
        width = min(round((x1 - x0) * 0.62), 264)
        height = round(first.height * width / first.width)
        left, top = (x0 + x1 - width) // 2, y0 + 16
        self._veil = scanlines(width, height, top)
        portrait = Surface(width, height)
        portrait.load(self._seen(first))
        self._picture.show(portrait, left, top)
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
        stage.movers.append(self)
        self.refresh()

    def _seen(self, frame: Image.Image) -> Image.Image:
        """A frame in its final size, behind the lines of the screen."""
        frame = frame.resize(self._veil.size, Image.BILINEAR)
        frame.paste(self._veil, (0, 0), self._veil)
        return frame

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
        stage.sink("navi-disk")

    def _draw_corners(self, x0: int, y0: int, x1: int, y1: int) -> None:
        self.stage.create_rectangle(x0, y0, x1, y1, outline="#1f7f86")
        for x, y, dx, dy in ((x0, y0, 14, 14), (x1, y0, -14, 14), (x0, y1, 14, -14),
                             (x1, y1, -14, -14)):
            self.stage.create_line(x + dx, y, x, y, x, y + dy, fill="#8ff6ff", width=2)

    def moves(self, awake: bool) -> bool:
        return awake

    def step(self, now: float) -> None:
        if self.stage.animated:
            number = int(now / self.FRAME_TIME) % len(self._film)
            self._picture.load(self._seen(self._film.frame(number)))
        self._steps += 1
        if self._steps % 4 == 0:
            self.refresh()
            self.stage.update_idletasks()

    def refresh(self) -> None:
        """Show the data that changed; while the characters rest, once a minute."""
        if self._timer:
            self.stage.after_cancel(self._timer)
        self._timer = self.stage.after(self.MINUTE, self._on_minute)
        for key, value in self.info().items():
            if self._shown.get(key) != value:
                self._shown[key] = value
                if key == "disco":
                    self._draw_disk(value)
                else:
                    self.stage.itemconfigure(
                        self._values[key], text=self.stage.fit(value, "body", self._width))

    def _on_minute(self) -> None:
        self._timer = None
        if self.stage.theme.console:
            self.refresh()
