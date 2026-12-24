"""Controls drawn on a single canvas, with the shapes of each edition."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Any, Callable, Iterable

from PIL import Image, ImageTk

from desktop import art
from desktop import theme as look
from desktop.console import ConsoleScene, scanlines

Box = tuple[int, int, int, int]


class Stage(tk.Canvas):
    """Window-sized canvas: background, particles and controls."""

    FRAME_MS = 66

    def __init__(self, parent: tk.Misc, draw: Callable[[int, int], None]) -> None:
        super().__init__(parent, highlightthickness=0, bd=0, bg="#111111", takefocus=True)
        self._draw = draw
        self.theme = look.THEMES[look.DEFAULT_THEME]
        self.scene: look.Scene | None = None
        self.animated = look.animations_enabled()
        self.steppers: list[Any] = []
        self.parts: list[Any] = []  # everything with a box, placed or not
        self.controls: list[Control] = []
        self._embedded: list[tuple[tk.Widget, Box, int]] = []
        self._sheet_fonts = {
            "title": tkfont.Font(self, family="Bahnschrift", size=19, weight="bold"),
            "edition": tkfont.Font(self, family="Bahnschrift", size=10, weight="bold"),
            "body": tkfont.Font(self, family="Segoe UI", size=10),
            "strong": tkfont.Font(self, family="Segoe UI Semibold", size=10),
            "small": tkfont.Font(self, family="Segoe UI", size=9),
            "section": tkfont.Font(self, family="Bahnschrift", size=10),
            "action": tkfont.Font(self, family="Segoe UI", size=12, weight="bold"),
            "mono": tkfont.Font(self, family="Consolas", size=10),
            "log": tkfont.Font(self, family="Consolas", size=9),
        }
        terminal = "MesloLGL Nerd Font"
        if terminal not in tkfont.families(self):
            terminal = "Consolas"
        self._console_fonts = {
            name: tkfont.Font(self, family=terminal, size=size, weight=weight)
            for name, size, weight in (
                ("body", 10, "normal"), ("strong", 10, "bold"), ("small", 9, "normal"))
        }
        self._images: list[ImageTk.PhotoImage] = []
        self._size = (0, 0)
        self._pending: str | None = None
        self._focus = -1
        self._last = time.monotonic()
        self.bind("<Configure>", self._on_resize)
        self.bind("<Tab>", lambda _event: self._move_focus(1))
        self.bind("<Shift-Tab>", lambda _event: self._move_focus(-1))
        self.bind("<Return>", self._activate_focus)
        self.bind("<space>", self._activate_focus)
        self.bind("<FocusOut>", lambda _event: self.delete("focus"))
        self._timer = self.after(self.FRAME_MS, self._tick)

    @property
    def fonts(self) -> dict[str, tkfont.Font]:
        return self._console_fonts if self.theme.console else self._sheet_fonts

    # --- Rendering ---

    def redraw(self) -> None:
        self._pending = None
        if min(self._size) > 200:
            self._draw(*self._size)

    def begin(self, theme: look.Theme) -> look.Scene:
        self.delete("all")
        self._images.clear()
        self.steppers = []
        self._focus = -1
        for part in self.parts:  # an edition may leave controls out
            part.box = (0, 0, 0, 0)
        self.theme = theme
        self.scene = (ConsoleScene if theme.console else look.Scene)(theme, *self._size)
        return self.scene

    def show_scene(self) -> None:
        """Paint the finished background; everything created later goes on top."""
        assert self.scene is not None
        self.create_image(0, 0, image=self.photo(self.scene.image), anchor="nw")
        if self.animated and self.theme.motion:
            self.steppers.append(look.Particles(self, self.scene))

    def finish(self) -> None:
        """Last layer: the scanlines of the console."""
        if self.theme.console:
            self.create_image(0, 0, image=self.photo(scanlines(*self._size)), anchor="nw",
                              state="disabled", tags="overlay")

    def photo(self, image: Image.Image) -> ImageTk.PhotoImage:
        photo = ImageTk.PhotoImage(image)
        self._images.append(photo)
        return photo

    def fit(self, text: str, font: str, width: int) -> str:
        measure = self.fonts[font].measure
        if measure(text) <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if measure(text[:middle].rstrip() + "…") <= width:
                low = middle
            else:
                high = middle - 1
        return text[:low].rstrip() + "…"

    def write(self, x: float, y: float, text: str, font: str = "body", fill: str | None = None,
              anchor: str = "w", tags: Any = (), glow: bool = False) -> int:
        if glow:  # halo of the old screens
            halo = look.mix(self.theme.sheet, fill or self.theme.text, 0.32)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                self.create_text(x + dx, y + dy, text=text, font=self.fonts[font], anchor=anchor,
                                 fill=halo, tags=tags)
        return self.create_text(x, y, text=text, font=self.fonts[font], anchor=anchor,
                                fill=fill or self.theme.text, tags=tags)

    def embed(self, widget: tk.Widget, box: Box, pad: int = 10) -> None:
        """Place a native text widget over a flat field painted on the scene."""
        assert self.scene is not None
        widget.configure(bg=self.scene.field(box), fg=self.theme.text,  # type: ignore[call-arg]
                         insertbackground=self.theme.text,
                         selectbackground=self.theme.accent,
                         selectforeground=self.theme.on_accent)
        self._embedded.append((widget, box, pad))

    def place_embedded(self) -> None:
        for widget, (x0, y0, x1, y1), pad in self._embedded:
            height = y1 - y0 - 8
            if isinstance(widget, tk.Text):  # whole lines only
                line = tkfont.Font(font=widget.cget("font")).metrics("linespace")
                height = max(1, height // line) * line + 2
            self.create_window(x0 + pad, (y0 + y1) // 2, window=widget, anchor="w",
                               width=x1 - x0 - pad * 2, height=height)
        self._embedded = []

    # --- Events ---

    def _on_resize(self, event: Any) -> None:
        if (event.width, event.height) == self._size:
            return
        self._size = (event.width, event.height)
        if self._pending:
            self.after_cancel(self._pending)
        self._pending = self.after(40, self.redraw)

    def _move_focus(self, step: int) -> str:
        reachable = [i for i, control in enumerate(self.controls) if control.enabled and control.box[2] > control.box[0]]
        if reachable:
            if self._focus in reachable:
                self._focus = reachable[(reachable.index(self._focus) + step) % len(reachable)]
            else:
                self._focus = reachable[0 if step > 0 else -1]
            x0, y0, x1, y1 = self.controls[self._focus].box
            self.delete("focus")
            self.create_rectangle(x0 - 2, y0 - 2, x1 + 1, y1 + 1, outline=self.theme.text,
                                  dash=(3, 2), tags="focus")
        return "break"

    def _activate_focus(self, _event: Any) -> str:
        if 0 <= self._focus < len(self.controls) and self.find_withtag("focus"):
            control = self.controls[self._focus]
            if control.enabled:
                control.activate()
        return "break"

    def _tick(self) -> None:
        now = time.monotonic()
        elapsed = min(now - self._last, 0.15)
        self._last = now
        visible = bool(self.winfo_viewable())  # false while the window is minimized
        if visible:
            for stepper in list(self.steppers):
                stepper.step(elapsed)
                # Repaint each area on its own; otherwise Tk redraws the box that holds them all.
                self.update_idletasks()
        self._timer = self.after(self.FRAME_MS if visible else 500, self._tick)

    def destroy(self) -> None:
        for timer in (self._timer, self._pending):
            if timer:
                self.after_cancel(timer)
        super().destroy()


class Control:
    """Base of the clickable controls; `configure(state=...)` mirrors the ttk API."""

    def __init__(self, stage: Stage) -> None:
        self.stage = stage
        self.enabled = True
        self.hovered = False
        self.box: Box = (0, 0, 0, 0)
        self.tag = f"control{id(self)}"
        stage.controls.append(self)
        stage.parts.append(self)
        stage.tag_bind(self.tag, "<Button-1>", self._on_click)
        stage.tag_bind(self.tag, "<Enter>", lambda _event: self._hover(True))
        stage.tag_bind(self.tag, "<Leave>", lambda _event: self._hover(False))

    def place(self, box: Box) -> None:
        self.box = box
        self.hovered = False
        self.draw()

    def draw(self) -> None:
        self.stage.delete(self.tag)
        if self.box[2] > self.box[0]:
            self.paint()

    def configure(self, state: str) -> None:
        enabled = state != "disabled"
        if enabled != self.enabled:
            self.enabled = enabled
            self.draw()

    def _hover(self, inside: bool) -> None:
        self.stage.configure(cursor="hand2" if inside and self.enabled else "")
        if inside != self.hovered:
            self.hovered = inside
            self.refresh()

    def _on_click(self, _event: Any) -> None:
        self.stage.focus_set()
        if self.enabled:
            self.activate()

    def paint(self) -> None:
        raise NotImplementedError

    def refresh(self) -> None:
        """Update the hover look without recreating the items under the pointer."""

    def activate(self) -> None:
        raise NotImplementedError


class Button(Control):
    def __init__(self, stage: Stage, text: str, command: Callable[[], None],
                 kind: str = "plain", font: str = "body") -> None:
        super().__init__(stage)
        self.text, self.command, self.kind, self.font = text, command, kind, font
        self._photos: list[ImageTk.PhotoImage] = []
        self._item = self._label = 0

    def colours(self, hovered: bool) -> tuple[str, str, str]:
        """Fill, border and text."""
        theme = self.stage.theme
        if not self.enabled:
            return (look.mix(theme.sheet, theme.text, 0.05), look.mix(theme.sheet, theme.text, 0.13),
                    look.mix(theme.text, theme.sheet, 0.58))
        if self.kind == "accent":
            fill = look.mix(theme.accent, "#ffffff", 0.2) if hovered else theme.accent
            border = art.INK if theme.key in ("rebecca", "maka") else look.mix(
                theme.accent, "#ffffff", 0.4)
            return fill, border, theme.on_accent
        ink = theme.error if self.kind == "danger" else theme.text
        if hovered:
            return look.mix(theme.button, ink if self.kind == "danger" else theme.accent, 0.24), \
                ink if self.kind == "danger" else theme.accent, ink
        return theme.button, theme.line, ink

    def paint(self) -> None:
        x0, y0, x1, y1 = self.box
        self._photos = []
        for hovered in (False, True):
            fill, border, _ink = self.colours(hovered)
            self._photos.append(ImageTk.PhotoImage(
                art.plate(self.stage.theme.key, x1 - x0, y1 - y0, fill, border,
                          shaded=self.kind == "accent" and self.enabled)))
        self._item = self.stage.create_image(x0, y0, anchor="nw", tags=self.tag,
                                             image=self._photos[self.hovered and self.enabled])
        self.paint_text(self.colours(False)[2])

    def paint_text(self, ink: str) -> None:
        x0, y0, x1, y1 = self.box
        self.stage.write((x0 + x1) // 2, (y0 + y1) // 2 - 1, self.text, self.font, ink,
                         "center", self.tag)

    def refresh(self) -> None:
        self.stage.itemconfigure(self._item, image=self._photos[self.hovered and self.enabled])

    def activate(self) -> None:
        self.command()


class Choice(Button):
    """Read-only selector that opens a menu."""

    def __init__(self, stage: Stage, variable: tk.StringVar, values: Iterable[str],
                 command: Callable[[], None]) -> None:
        super().__init__(stage, "", command)
        self.variable, self.values = variable, list(values)
        variable.trace_add("write", lambda *_args: self.draw())

    def paint_text(self, ink: str) -> None:
        x0, y0, x1, y1 = self.box
        middle = (y0 + y1) // 2 - 1
        text = self.stage.fit(self.variable.get(), "body", x1 - x0 - 36)
        self.stage.write(x0 + 13, middle, text, "body", ink, tags=self.tag)
        self.stage.create_polygon(x1 - 20, middle - 1, x1 - 11, middle - 1, x1 - 15.5, middle + 4,
                                  fill=ink, tags=self.tag)

    def activate(self) -> None:
        theme = self.stage.theme
        menu = tk.Menu(self.stage, tearoff=0, bg=theme.sheet, fg=theme.text, bd=0,
                       activebackground=theme.accent, activeforeground=theme.on_accent,
                       selectcolor=theme.accent, font=self.stage.fonts["body"])
        for value in self.values:
            menu.add_radiobutton(label=value, value=value, variable=self.variable,
                                 command=self.command)
        x = self.stage.winfo_rootx() + self.box[0]
        y = self.stage.winfo_rooty() + self.box[3]
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()


class Toggle(Control):
    """Check box drawn with the mark of the edition: filled means on."""

    MARK = 16

    def __init__(self, stage: Stage, text: str, variable: tk.BooleanVar,
                 command: Callable[[], None]) -> None:
        super().__init__(stage)
        self.text, self.variable, self.command = text, variable, command
        variable.trace_add("write", lambda *_args: self.draw())

    @property
    def width(self) -> int:
        return self.MARK + 7 + self.stage.fonts["body"].measure(self.text)

    def paint(self) -> None:
        x0, y0, _x1, y1 = self.box
        theme, middle = self.stage.theme, (y0 + y1) // 2
        self._photo = ImageTk.PhotoImage(mark(theme, self.MARK, self.variable.get()))
        self.stage.create_image(x0, middle - self.MARK // 2 - 1, image=self._photo, anchor="nw",
                                tags=self.tag)
        self.stage.write(x0 + self.MARK + 7, middle - 1, self.text, "body",
                         theme.text if self.enabled else theme.muted, tags=self.tag)

    def activate(self) -> None:
        self.variable.set(not self.variable.get())
        self.command()


def mark(theme: look.Theme, size: int, filled: bool, colour: str | None = None) -> Image.Image:
    """Icon of the edition, ready to be placed on the panel."""
    # On the crimson band the crown has to be lighter than the accent.
    colour = colour or ("#ffc2b8" if theme.key == "rias" else theme.accent)
    border = art.INK if theme.key == "rebecca" else look.mix(colour, theme.text, 0.3)
    return art.icon(theme.key, size, colour if filled else None,
                    border if filled else look.mix(theme.sheet, theme.text, 0.55))


class EditionTab(Control):
    """Edition selector: animated pixel art portrait of the character."""

    SIZE = 52
    FRAME_TIME = 0.14

    def __init__(self, stage: Stage, theme: look.Theme, command: Callable[[str], None],
                 announce: Callable[[look.Theme | None], None]) -> None:
        super().__init__(stage)
        self.edition, self.command, self.announce = theme, command, announce
        self._clock = theme.focus_x * 3  # so they do not move in step
        self._frames: list[ImageTk.PhotoImage] = []
        self._item = self._shown = 0

    @property
    def active(self) -> bool:
        return self.edition.key == self.stage.theme.key

    def place(self, box: Box) -> None:
        super().place(box)
        self.stage.steppers.append(self)

    def paint(self) -> None:
        x0, y0, x1, y1 = self.box
        theme, size = self.stage.theme, x1 - x0
        self._frames = []
        for frame in look.portrait(self.edition.key):
            if size != self.SIZE:
                frame = frame.resize((size, size), Image.NEAREST)
            self._frames.append(ImageTk.PhotoImage(frame))
        if not theme.console:
            fill = look.mix(theme.sheet, self.edition.accent, 0.42 if self.active else 0.12)
            border = theme.accent if self.active else theme.line
            if theme.light and self.active:
                border = art.INK
            self._plate = ImageTk.PhotoImage(art.plate(
                theme.key, size + 4, size + 4, fill, border, 2.4 if self.active else 1.2))
            self.stage.create_image(x0 - 2, y0 - 2, image=self._plate, anchor="nw", tags=self.tag)
        self._shown = 0
        self._item = self.stage.create_image(x0, y0, image=self._frames[0], anchor="nw",
                                             tags=self.tag)

    def step(self, elapsed: float) -> None:
        if not self.stage.animated or not self._item:
            return
        self._clock += elapsed
        index = int(self._clock / self.FRAME_TIME) % len(self._frames)
        if index != self._shown:
            self._shown = index
            self.stage.itemconfigure(self._item, image=self._frames[index])

    def refresh(self) -> None:
        self.announce(self.edition if self.hovered else None)

    def activate(self) -> None:
        self.command(self.edition.key)


class OptionList:
    """Download options grouped by link; a filled mark means it will be downloaded."""

    ROW = 26
    FRAME_TIME = 0.14

    def __init__(self, stage: Stage, on_select: Callable[[], None]) -> None:
        self.stage, self.on_select = stage, on_select
        self.box: Box = (0, 0, 0, 0)
        self._rows: dict[str, dict[str, Any]] = {}
        self._chosen: set[str] = set()
        self._serial = 0
        self._offset = 0
        self._current: str | None = None
        self._photos: list[ImageTk.PhotoImage] = []
        stage.bind("<Button-1>", self._on_click, add="+")
        stage.bind("<B1-Motion>", self._on_drag, add="+")
        stage.bind("<MouseWheel>", self._on_wheel, add="+")
        stage.bind("<Up>", lambda _event: self._step(-1), add="+")
        stage.bind("<Down>", lambda _event: self._step(1), add="+")
        self._dragging = False
        self._figure = self._shown = 0
        self._clock = 0.0
        stage.parts.append(self)

    # --- Content ---

    def insert(self, parent: str, text: str, detail: str = "", kind: str = "choice",
               recommended: bool = False) -> str:
        self._serial += 1
        iid = f"row{self._serial}"
        self._rows[iid] = {"parent": parent, "text": text, "detail": detail, "kind": kind,
                           "recommended": recommended}
        self.draw()
        return iid

    def clear(self) -> None:
        self._rows.clear()
        self._chosen.clear()
        self._offset, self._current = 0, None
        self.draw()

    def set_text(self, iid: str, text: str) -> None:
        self._rows[iid]["text"] = text
        self.draw()

    def selection(self) -> set[str]:
        return set(self._chosen)

    def select(self, iid: str, only: bool = False, toggle: bool = False) -> None:
        """Mark an option; `only` unmarks the other options of the same link."""
        if only:
            parent = self._rows[iid]["parent"]
            self._chosen -= {i for i in self._chosen if self._rows[i]["parent"] == parent}
        if toggle and iid in self._chosen:
            self._chosen.discard(iid)
        else:
            self._chosen.add(iid)
        self._current = iid
        self.draw()
        self.on_select()

    def choose(self, rows: Iterable[str]) -> None:
        """Replace the whole selection."""
        self._chosen = set(rows)
        self.draw()
        self.on_select()

    # --- Drawing ---

    @property
    def _capacity(self) -> int:
        return max(1, (self.box[3] - self.box[1]) // self.ROW)

    def place(self, box: Box) -> None:
        self.box = box
        self.draw()
        self.stage.steppers.append(self)

    def draw(self) -> None:
        stage, theme = self.stage, self.stage.theme
        stage.delete("list")
        x0, y0, x1, y1 = self.box
        if x1 <= x0:
            return
        self._photos, self._figure = [], 0
        self._offset = max(0, min(self._offset, len(self._rows) - self._capacity))
        if not self._rows:
            self._draw_empty()
            return

        marks = {name: self._keep(mark(theme, 16, name != "off", theme.error
                                       if name == "failed" else None))
                 for name in ("on", "off", "failed")}
        bar = None
        shown = list(self._rows.items())[self._offset : self._offset + self._capacity]
        for index, (iid, row) in enumerate(shown):
            top = y0 + index * self.ROW
            middle = top + self.ROW // 2
            heading, failed = row["kind"] != "choice", row["kind"] == "failed"
            chosen = iid in self._chosen
            if chosen:
                if bar is None:
                    bar = self._keep(art.highlight(theme, x1 - x0 - 16, self.ROW - 2))
                stage.create_image(x0, top + 1, image=bar, anchor="nw", tags="list")
            detail = stage.fit(row["detail"], "body", (x1 - x0) * 45 // 100)
            detail_width = stage.fonts["body"].measure(detail)
            left = x0 + (4 if heading else 38)
            if not heading or failed:
                stage.create_image(left if failed else left - 24, middle - 9, anchor="nw",
                                   tags="list",
                                   image=marks["failed" if failed else "on" if chosen else "off"])
            if failed:
                left += 22
            ink = theme.error if failed else theme.link if heading else theme.text
            font = "strong" if heading or chosen else "body"
            text = stage.fit(row["text"], font, x1 - 44 - detail_width - left)
            stage.write(left, middle - 1, text, font, ink, tags="list")
            stage.write(x1 - 28, middle - 1, detail, "body",
                        theme.text if chosen else theme.muted, "e", "list")

        if len(self._rows) > self._capacity:
            top, bottom = y0 + 4, y1 - 4
            length = max(24, (bottom - top) * self._capacity // len(self._rows))
            start = top + (bottom - top - length) * self._offset // (
                len(self._rows) - self._capacity)
            stage.create_line(x1 - 5, top, x1 - 5, bottom, fill=theme.line, width=2, tags="list")
            stage.create_line(x1 - 5, start, x1 - 5, start + length, fill=theme.accent, width=6,
                              tags="list")

    def _draw_empty(self) -> None:
        """The character waits in front of the emblem of the series."""
        stage, theme = self.stage, self.stage.theme
        x0, y0, x1, y1 = self.box
        size = max(110, min(176, y1 - y0 - 54))
        middle, floor = (x0 + x1) // 2, (y0 + y1) // 2 + size // 2 - 20
        self._emblem_size = size
        emblem = self._keep(art.backdrop(theme, size))
        # The face of the moon stays in sight beside Maka.
        apart = 58 if theme.key == "maka" else 0
        ground = theme.key == "rebecca"
        self._emblem = stage.create_image(
            middle - apart, floor + 8 if ground else floor - size // 2 + 10, image=emblem,
            anchor="s" if ground else "center", tags="list")
        self._frames = [self._keep(frame) for frame in look.figure(theme.key)]
        self._figure = stage.create_image(middle + apart, floor, image=self._frames[0], anchor="s",
                                          tags="list")
        stage.write(middle, floor + 24, "Pega un link: aquí salen sus opciones de descarga",
                    "body", theme.muted, "center", "list")

    def step(self, elapsed: float) -> None:
        if not self._figure or not self.stage.animated:
            return
        self._clock += elapsed
        index = int(self._clock / self.FRAME_TIME)
        if index != self._shown:
            self._shown = index
            self.stage.itemconfigure(self._figure, image=self._frames[index % len(self._frames)])
            if self.stage.theme.key == "rias":  # the magic circle turns slowly
                self._turned = ImageTk.PhotoImage(art.magic_circle(
                    self.stage.theme, self._emblem_size, -index * 1.5 % 360))
                self.stage.itemconfigure(self._emblem, image=self._turned)

    def _keep(self, image: Image.Image) -> ImageTk.PhotoImage:
        self._photos.append(ImageTk.PhotoImage(image))
        return self._photos[-1]

    # --- Events ---

    def _inside(self, event: Any) -> bool:
        return self.box[0] <= event.x < self.box[2] and self.box[1] <= event.y < self.box[3]

    def _on_click(self, event: Any) -> None:
        self._dragging = False
        if not self._inside(event):
            return
        self.stage.focus_set()
        if event.x > self.box[2] - 17 and len(self._rows) > self._capacity:
            self._dragging = True
            self._on_drag(event)
            return
        index = (event.y - self.box[1]) // self.ROW + self._offset
        if not self._offset <= index < min(len(self._rows), self._offset + self._capacity):
            return
        iid = list(self._rows)[index]
        if self._rows[iid]["kind"] == "choice":
            several = bool(event.state & 0x0004) or event.x < self.box[0] + 34
            self.select(iid, only=not several, toggle=several)

    def _on_drag(self, event: Any) -> None:
        if self._dragging:
            top = self.box[1]
            position = (event.y - top) / max(1, self.box[3] - top)
            self._offset = round(position * len(self._rows) - self._capacity / 2)
            self.draw()

    def _on_wheel(self, event: Any) -> None:
        if self._inside(event):
            self._offset += -3 if event.delta > 0 else 3
            self.draw()

    def _step(self, step: int) -> None:
        choices = [iid for iid, row in self._rows.items() if row["kind"] == "choice"]
        if not choices:
            return
        if self._current in choices:
            index = max(0, min(len(choices) - 1, choices.index(self._current) + step))
        else:
            index = 0
        row = list(self._rows).index(choices[index])
        self._offset = max(row - self._capacity + 1, min(self._offset, row))
        self.select(choices[index], only=True)


class ProgressTrack:
    """Progress bar with the percentage; a block goes back and forth while the total is unknown."""

    HEIGHT = 13
    PERCENT = 66
    BLOCK = 0.24  # part of the bar taken by the moving block

    def __init__(self, stage: Stage) -> None:
        self.stage = stage
        self.box: Box = (0, 0, 0, 0)
        self.value = 0.0
        self.busy = False
        self.indeterminate = False
        self._clock = 0.0
        self._shown: tuple[int, int] | None = None
        stage.parts.append(self)

    def set(self, value: float) -> None:
        self.value = max(0.0, min(100.0, value))
        self._update()

    def set_busy(self, busy: bool) -> None:
        self.busy = busy

    def set_indeterminate(self, active: bool) -> None:
        self.indeterminate = active
        self._clock = 0.0
        if not active:
            self.value = 0.0
        self._update()

    def place(self, box: Box) -> None:
        self.box = box
        x0, _y0, x1, y1 = box
        theme = self.stage.theme
        self._length = x1 - x0 - self.PERCENT
        track = art.plate(theme.key, self._length, self.HEIGHT, theme.field, theme.line)
        self._full = art.plate(theme.key, self._length, self.HEIGHT, theme.accent,
                               art.INK if theme.key in ("rebecca", "maka") else None)
        self.stage.create_image(x0, y1 - self.HEIGHT, image=self.stage.photo(track), anchor="nw")
        self._fill = self.stage.create_image(x0, y1 - self.HEIGHT, anchor="nw")
        self._percent = self.stage.write(x1, y1 - self.HEIGHT // 2 - 2, "", "action",
                                         theme.link, "e")
        self._shown = None
        self.stage.steppers.append(self)
        self._update()

    def _update(self) -> None:
        if self.box[2] <= self.box[0]:
            return
        text = "···" if self.indeterminate else f"{self.value:.0f} %"
        self.stage.itemconfigure(self._percent, text=text)
        if self.indeterminate:
            block = round(self._length * self.BLOCK)
            reach = self._length - block
            lap = (self._clock * 190) % (reach * 2)
            start = round(lap if lap <= reach else reach * 2 - lap)
            self._fill_between(start, start + block)
        else:
            self._fill_between(0, round(self._length * self.value / 100))

    def _fill_between(self, start: int, end: int) -> None:
        if (start, end) == self._shown:
            return
        self._shown = (start, end)
        if end - start < 4:
            self.stage.itemconfigure(self._fill, state="hidden")
            return
        self._fill_photo = ImageTk.PhotoImage(self._full.crop((start, 0, end, self.HEIGHT)))
        self.stage.itemconfigure(self._fill, image=self._fill_photo, state="normal")
        self.stage.coords(self._fill, self.box[0] + start, self.box[3] - self.HEIGHT)

    def step(self, elapsed: float) -> None:
        if self.indeterminate and self.stage.animated:
            self._clock += elapsed
            self._update()


class StatusLine:
    """Current status after the mark of the edition, which blinks while there is work."""

    MARK = 17

    def __init__(self, stage: Stage, text: str) -> None:
        self.stage, self.text, self.mood = stage, text, "calm"
        self.box: Box = (0, 0, 0, 0)
        self._clock = 0.0
        self._label = self._light = 0
        stage.parts.append(self)

    def say(self, text: str, mood: str = "calm") -> None:
        self.text, self.mood = text, mood
        self._show()

    def place(self, box: Box) -> None:
        stage, theme = self.stage, self.stage.theme
        self.box = box
        x0, y0, _x1, y1 = box
        middle = (y0 + y1) // 2
        self._marks = {
            name: stage.photo(mark(theme, self.MARK, name != "calm", colour))
            for name, colour in (("calm", None), ("busy", None), ("happy", "#35b56a"),
                                 ("worried", "#e0413f"))
        }
        self._light = stage.create_image(x0, middle - self.MARK // 2 - 1, anchor="nw")
        self._label = stage.write(x0 + self.MARK + 9, middle - 1, "", "strong")
        stage.steppers.append(self)
        self._show()

    def _show(self) -> None:
        x0, _y0, x1, _y1 = self.box
        if x1 > x0:
            text = self.stage.fit(self.text, "strong", x1 - x0 - self.MARK - 9)
            self.stage.itemconfigure(self._label, text=text)
            self.stage.itemconfigure(self._light, image=self._marks[self.mood])

    def step(self, elapsed: float) -> None:
        before, self._clock = int(self._clock / 0.53) % 2, self._clock + elapsed
        after = int(self._clock / 0.53) % 2
        if before != after and self.stage.animated:
            dark = after and self.mood == "busy"
            self.stage.itemconfigure(self._light, image=self._marks["calm" if dark else self.mood])
