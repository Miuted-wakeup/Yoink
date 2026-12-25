"""Controls drawn on a single canvas, with the shapes of each edition."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Any, Callable, Iterable

from PIL import Image, ImageTk

from desktop import art
from desktop import theme as look
from desktop.console import TITLE_BAR, ConsoleScene, scanlines
from desktop.screen import Picture, Surface
from desktop.theme import Box


class Stage(tk.Canvas):
    """Window-sized canvas with the background and the controls; what moves is in its `pictures`.

    It also has the only clock of the interface. Each mover (anything with `PACE`, `moves` and
    `step`) says whether it has something to move; without any, the clock stops and the program
    uses no processor until there is input or work.
    """

    FRAME = 0.07  # seconds of a frame; the pace of the movers is in frames
    REST = 11.0  # seconds without input after which the characters stay still

    def __init__(self, parent: tk.Misc, draw: Callable[[int, int], None]) -> None:
        super().__init__(parent, highlightthickness=0, bd=0, bg="#111111", takefocus=True)
        self._draw = draw
        self.theme = look.THEMES[look.DEFAULT_THEME]
        self.scene: look.Scene | None = None
        self.animated = look.animations_enabled()
        self.movers: list[Any] = []
        self.pictures: list[Picture] = []
        self.artwork = look.Artwork(self)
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
        self._console_fonts: dict[str, tkfont.Font] = {}
        self._images: list[ImageTk.PhotoImage] = []
        self._size = (0, 0)
        self._pending: str | None = None
        self._focus = -1
        self._timer: str | None = None
        self._beat, self._due, self._touched = 0, 0.0, 0.0
        self.bind("<Configure>", self._on_resize)
        self.bind("<Map>", lambda _event: self.wake())
        self.bind("<Tab>", lambda _event: self._move_focus(1))
        self.bind("<Shift-Tab>", lambda _event: self._move_focus(-1))
        self.bind("<Return>", self._activate_focus)
        self.bind("<space>", self._activate_focus)
        self.bind("<FocusOut>", lambda _event: self.delete("focus"))
        # Tcl takes note of the input by itself; Python is only called to end a rest.
        self.tk.eval("set stage_touched 0; set stage_resting 1")
        note = "+set stage_touched 1; if {$stage_resting} " + self.register(self.wake)
        for event in ("<Motion>", "<KeyRelease>", "<Button>", "<MouseWheel>"):
            self.tk.call("bind", self.winfo_toplevel(), event, note)

    @property
    def fonts(self) -> dict[str, tkfont.Font]:
        if not self.theme.console:
            return self._sheet_fonts
        if not self._console_fonts:
            family = "MesloLGL Nerd Font"
            if family not in tkfont.families(self):
                family = "Consolas"
            self._console_fonts = {
                name: tkfont.Font(self, family=family, size=size, weight=weight)
                for name, size, weight in (
                    ("body", 10, "normal"), ("strong", 10, "bold"), ("small", 9, "normal"))
            }
        return self._console_fonts

    # --- Rendering ---

    def open(self, width: int, height: int) -> None:
        """Draw before the window is shown, which then appears finished."""
        self._size = (width, height)
        self.redraw()

    def redraw(self) -> None:
        self._pending = None
        if min(self._size) > 200:
            self._draw(*self._size)
            self.wake()

    def begin(self, theme: look.Theme) -> look.Scene:
        # The slow part comes first: the previous drawing stays on the screen meanwhile.
        scene = (ConsoleScene if theme.console else look.Scene)(theme, *self._size)
        self.delete("!picture")
        self._images.clear()
        self.movers = []
        self._focus = -1
        for part in self.parts:  # an edition may leave controls out
            part.release()
        for picture in self.pictures:
            picture.used = False
        self.theme, self.scene = theme, scene
        return scene

    def show_scene(self) -> None:
        """Paint the finished background; everything created later goes on top."""
        scene = self.scene
        assert scene is not None
        self.configure(bg=self.theme.sheet)
        for (x0, y0, x1, y1), colour in scene.bands:
            self.create_rectangle(x0, y0, x1, y1, fill=colour, outline="")
        for box in scene.patches():
            self.create_image(*box[:2], image=self.photo(scene.image.crop(box)), anchor="nw")
        if self.theme.motion:
            self.artwork.show_scene(scene, self.animated)
            self.movers.append(self.artwork)

    def finish(self) -> None:
        """Last layer: the scanlines of the console, a picture repeated down the window."""
        if self.theme.console:
            lines = scanlines(self._size[0], 60)
            photo = self.photo(lines)
            for y in range(0, self._size[1], lines.height):
                self.create_image(0, y, image=photo, anchor="nw", state="disabled",
                                  tags="overlay")
        for picture in self.pictures:
            if not picture.used:
                picture.hide()
        self.scene = None  # everything is already on the canvas

    def sink(self, tag: str) -> None:
        """Put new items below the scanlines; raising these would repaint the whole window."""
        if self.find_withtag("overlay"):
            self.tag_lower(tag, "overlay")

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

    def wake(self) -> None:
        """There was input: everything moves for a while."""
        self._touched = time.perf_counter()
        self.move()

    def move(self) -> None:
        """Start the clock, or bring it forward if it was going slower."""
        if self._timer:
            self.after_cancel(self._timer)
        self._due = time.perf_counter()
        self._tick()

    def _tick(self) -> None:
        self._timer = None
        now = time.perf_counter()
        if self.tk.getboolean(self.tk.globalgetvar("stage_touched")):
            self._touched = now
        awake = now - self._touched < self.REST
        self.tk.eval(f"set stage_touched 0; set stage_resting {int(not awake)}")
        # Nothing is visible while the window is minimized.
        moving = [one for one in self.movers if one.moves(awake)] if self.winfo_viewable() else []
        for one in moving:
            if self._beat % one.PACE == 0:
                one.step(now)
        if moving:
            pace = min(one.PACE for one in moving)
            frames = pace - self._beat % pace
            self._beat += frames
            self._due = max(self._due + frames * self.FRAME, now)
            wait = self._due - time.perf_counter()
            self._timer = self.after(max(1, round(wait * 1000)), self._tick)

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
        self._photos: dict[Any, ImageTk.PhotoImage] = {}
        self._menu: tk.Menu | None = None
        stage.controls.append(self)
        stage.parts.append(self)
        stage.tag_bind(self.tag, "<Button-1>", self._on_click)
        stage.tag_bind(self.tag, "<Enter>", lambda _event: self._hover(True))
        stage.tag_bind(self.tag, "<Leave>", lambda _event: self._hover(False))

    def release(self) -> None:
        """Forget the place and the pictures."""
        self.box = (0, 0, 0, 0)
        self._photos = {}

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

    def open_menu(self, fill: Callable[[tk.Menu], None]) -> None:
        """Menu under the control, with the colours of the edition; `fill` adds its entries."""
        theme = self.stage.theme
        if self._menu:
            self._menu.destroy()
        self._menu = menu = tk.Menu(
            self.stage, tearoff=0, bg=theme.sheet, fg=theme.text, bd=0,
            activebackground=theme.accent, activeforeground=theme.on_accent,
            selectcolor=theme.accent, font=self.stage.fonts["body"])
        fill(menu)
        x = self.stage.winfo_rootx() + self.box[0]
        y = self.stage.winfo_rooty() + self.box[3]
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()


class Button(Control):
    def __init__(self, stage: Stage, text: str, command: Callable[[], None],
                 kind: str = "plain", font: str = "body") -> None:
        super().__init__(stage)
        self.text, self.command, self.kind, self.font = text, command, kind, font
        self._item = 0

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
        self._photos = {}
        self._item = self.stage.create_image(*self.box[:2], anchor="nw", tags=self.tag,
                                             image=self._surface(self.hovered and self.enabled))
        self.paint_text(self.colours(False)[2])

    def _surface(self, hovered: bool) -> ImageTk.PhotoImage:
        """Plate of the button; the one under the pointer is only drawn when it is needed."""
        if hovered not in self._photos:
            x0, y0, x1, y1 = self.box
            fill, border, _ink = self.colours(hovered)
            self._photos[hovered] = ImageTk.PhotoImage(
                art.plate(self.stage.theme.key, x1 - x0, y1 - y0, fill, border,
                          shaded=self.kind == "accent" and self.enabled))
        return self._photos[hovered]

    def paint_text(self, ink: str) -> None:
        x0, y0, x1, y1 = self.box
        self.stage.write((x0 + x1) // 2, (y0 + y1) // 2 - 1, self.text, self.font, ink,
                         "center", self.tag)

    def refresh(self) -> None:
        self.stage.itemconfigure(self._item, image=self._surface(self.hovered and self.enabled))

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
        def fill(menu: tk.Menu) -> None:
            for value in self.values:
                menu.add_radiobutton(label=value, value=value, variable=self.variable,
                                     command=self.command)

        self.open_menu(fill)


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
        self._photos[0] = ImageTk.PhotoImage(mark(theme, self.MARK, self.variable.get()))
        self.stage.create_image(x0, middle - self.MARK // 2 - 1, image=self._photos[0],
                                anchor="nw", tags=self.tag)
        self.stage.write(x0 + self.MARK + 7, middle - 1, self.text, "body",
                         theme.text if self.enabled else theme.muted, tags=self.tag)

    def activate(self) -> None:
        self.variable.set(not self.variable.get())
        self.command()


class Link(Control):
    """Text, sign or both that answer to a click without looking like a button; `lit` stands out."""

    SIGN = 18

    def __init__(self, stage: Stage, text: str, command: Callable[[], None], sign: str = "",
                 lit: bool = False) -> None:
        super().__init__(stage)
        self.text, self.command, self.sign, self.lit = text, command, sign, lit
        self._item = 0

    @property
    def _font(self) -> str:
        return "strong" if self.lit else "body"

    @property
    def width(self) -> int:
        text = self.stage.fonts[self._font].measure(self.text) if self.text else 0
        return text + (self.SIGN + (6 if text else 0) if self.sign else 0)

    def _colour(self) -> str:
        theme = self.stage.theme
        return theme.text if self.hovered else theme.link if self.lit else theme.muted

    def _picture(self) -> ImageTk.PhotoImage:
        colour = self._colour()
        if colour not in self._photos:
            self._photos[colour] = ImageTk.PhotoImage(art.glyph(self.sign, self.SIGN, colour))
        return self._photos[colour]

    def put(self, x: int, middle: int, end: bool = False) -> int:
        """Place it from `x`, or up to `x` if it is the end; returns where the other side is."""
        x0 = x - self.width if end else x
        self.place((x0, middle - 12, x0 + self.width, middle + 12))
        return x0 if end else x0 + self.width

    def paint(self) -> None:
        x0, y0, _x1, y1 = self.box
        self.stage.create_rectangle(*self.box, fill="", outline="", tags=self.tag)
        if self.sign:
            self._sign = self.stage.create_image(x0, (y0 + y1 - self.SIGN) // 2, anchor="nw",
                                                 image=self._picture(), tags=self.tag)
        self._item = self.stage.write(x0 + (self.SIGN + 6 if self.sign else 0), (y0 + y1) // 2 - 1,
                                      self.text, self._font, self._colour(), tags=self.tag)

    def refresh(self) -> None:
        self.stage.itemconfigure(self._item, fill=self._colour())
        if self.sign:
            self.stage.itemconfigure(self._sign, image=self._picture())

    def activate(self) -> None:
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
    MARGIN = 2  # border of the plate around the portrait
    PACE = 2

    def __init__(self, stage: Stage, theme: look.Theme, command: Callable[[str], None],
                 announce: Callable[[look.Theme | None], None]) -> None:
        super().__init__(stage)
        self.edition, self.command, self.announce = theme, command, announce
        self._frame = round(theme.focus_x * 21)  # so they do not move in step
        self._order: list[int] = []
        self._picture = Picture(stage, cursor="hand2")
        self._picture.bind("<Button-1>", self._on_click)
        self._picture.bind("<Enter>", lambda _event: self._hover(True))
        self._picture.bind("<Leave>", lambda _event: self._hover(False))

    @property
    def active(self) -> bool:
        return self.edition.key == self.stage.theme.key

    def frame(self, box: Box) -> None:
        """Paint the plate on the scene, before the scene goes to the canvas."""
        assert self.stage.scene is not None
        theme, scene, side = self.stage.theme, self.stage.scene, box[2] - box[0] + self.MARGIN * 2
        fill = look.mix(theme.sheet, self.edition.accent, 0.42 if self.active else 0.12)
        border = theme.accent if self.active else theme.line
        if theme.light and self.active:
            border = art.INK
        scene.paste(art.plate(theme.key, side, side, fill, border, 2.4 if self.active else 1.2),
                    box[0] - self.MARGIN, box[1] - self.MARGIN)

    def place(self, box: Box) -> None:
        super().place(box)
        self.stage.movers.append(self)

    def paint(self) -> None:
        """Prepare its frames in a row, already over what is behind them."""
        theme, (x0, y0, x1, y1) = self.stage.theme, self.box
        size, veil = x1 - x0, None
        if theme.console:
            behind = Image.new("RGB", (size, size), theme.sheet if self.active else TITLE_BAR)
            veil = scanlines(size, size, y0)
        else:
            behind = self.stage.scene.image.crop(self.box)
        sprite = look.Sprite(self.edition.key, look.SPRITES[self.edition.key], size / self.SIZE)
        self._order = sprite.order
        frames = Surface(size * len(sprite.frames), size)
        for number in range(len(sprite.frames)):
            picture = behind.copy()
            sprite.draw(picture, number)
            if veil:
                picture.paste(veil, (0, 0), veil)
            frames.load(picture, number * size)
        self._picture.show(frames, x0, y0, size)

    def moves(self, awake: bool) -> bool:
        return awake and self.stage.animated

    def step(self, _now: float) -> None:
        self._frame += 1
        left = self._order[self._frame % len(self._order)] * (self.box[2] - self.box[0])
        if left != self._picture.left:
            self._picture.left = left
            self._picture.paint()

    def refresh(self) -> None:
        self.announce(self.edition if self.hovered else None)

    def activate(self) -> None:
        self.command(self.edition.key)


class Waiting:
    """Shown while the list is empty: the character in front of the emblem of the series."""

    PACE = 2

    def __init__(self, stage: Stage) -> None:
        self.stage = stage
        self._picture = Picture(stage)
        self._frame = 0
        self.release()

    def release(self) -> None:
        self._surface: Surface | None = None
        self._behind: Image.Image | None = None
        self._circle: art.MagicCircle | None = None
        self._sprite: look.Sprite | None = None

    def place(self, middle: int, floor: int, size: int) -> None:
        """Prepare it while the background is available; `floor` is where the character stands."""
        theme = self.stage.theme
        name, count, zoom = look.FIGURES[theme.key]
        self._sprite = look.Sprite(name, count, zoom)
        width, height = self._sprite.size
        # The face of the moon stays in sight beside Maka.
        apart = 58 if theme.key == "maka" else 0
        figure = (middle + apart - width // 2, floor - height, middle + apart - width // 2 + width,
                  floor)
        emblem = None if theme.key == "rias" else art.backdrop(theme, size)
        wide, tall = emblem.size if emblem else (size, size)
        x = middle - apart - wide // 2
        y = floor + 8 - tall if theme.key == "rebecca" else floor - size // 2 + 10 - tall // 2
        self._at = left, top = min(x, figure[0]), min(y, figure[1])
        whole = self.stage.scene.image.crop(
            (left, top, max(x + wide, figure[2]), max(y + tall, figure[3])))
        if emblem:
            whole.paste(emblem, (x - left, y - top), emblem)
            self._part = (figure[0] - left, figure[1] - top)  # what changes
            self._behind = whole.crop((*self._part, figure[2] - left, figure[3] - top))
            self._feet = (0, 0)
        else:
            self._circle, self._part, self._behind = art.MagicCircle(theme, size), (0, 0), whole
            self._centre = (x - left, y - top)
            self._feet = (figure[0] - left, figure[1] - top)
        self._surface = Surface(*whole.size)
        self._surface.load(whole)

    def show(self) -> None:
        if self._surface:
            if self._sprite is None:
                self._sprite = look.Sprite(*look.FIGURES[self.stage.theme.key])
            self._surface.load(self._compose(), *self._part)
            self._picture.show(self._surface, *self._at)

    def hide(self) -> None:
        self._picture.hide()
        self._sprite = None

    def _compose(self) -> Image.Image:
        assert self._behind is not None and self._sprite is not None
        picture = self._behind.copy()
        if self._circle:  # it turns slowly
            self._circle.draw(picture, *self._centre, -self._frame * 1.5 % 360)
        order = self._sprite.order
        self._sprite.draw(picture, order[self._frame % len(order)], *self._feet)
        return picture

    def moves(self, awake: bool) -> bool:
        return awake and self.stage.animated and self._picture.used

    def step(self, _now: float) -> None:
        self._frame += 1
        order = self._sprite.order
        if self._circle or order[self._frame % len(order)] != order[(self._frame - 1) % len(order)]:
            self._picture.load(self._compose(), *self._part)


class OptionList:
    """Download options grouped by link; a filled mark means it will be downloaded."""

    ROW = 32

    def __init__(self, stage: Stage, on_select: Callable[[], None]) -> None:
        self.stage, self.on_select = stage, on_select
        self.box: Box = (0, 0, 0, 0)
        self._rows: dict[str, dict[str, Any]] = {}
        self._chosen: set[str] = set()
        self.group: Any = None  # only the options of this type; None for all
        self.headings = True  # the name of each link over its options
        self._floor = 0
        self._serial = 0
        self._offset = 0
        self._current: str | None = None
        stage.bind("<Button-1>", self._on_click, add="+")
        stage.bind("<B1-Motion>", self._on_drag, add="+")
        stage.bind("<MouseWheel>", self._on_wheel, add="+")
        stage.bind("<Up>", lambda _event: self._step(-1), add="+")
        stage.bind("<Down>", lambda _event: self._step(1), add="+")
        self._dragging = False
        self._pending = False
        self._photos: list[ImageTk.PhotoImage] = []
        self._waiting = Waiting(stage)
        stage.parts.append(self)

    def release(self) -> None:
        self.box, self._photos = (0, 0, 0, 0), []
        self._waiting.release()

    # --- Content ---

    def insert(self, parent: str, text: str, detail: str = "", kind: str = "choice",
               group: Any = None) -> str:
        self._serial += 1
        iid = f"row{self._serial}"
        self._rows[iid] = {"parent": parent, "text": text, "detail": detail, "kind": kind,
                           "group": group}
        self.refresh()
        return iid

    def clear(self) -> None:
        self._rows.clear()
        self._chosen.clear()
        self._offset, self._current = 0, None
        self.refresh()

    def set_text(self, iid: str, text: str) -> None:
        self._rows[iid]["text"] = text
        self.refresh()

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
        self.refresh()
        self.on_select()

    def choose(self, rows: Iterable[str]) -> None:
        """Replace the whole selection."""
        self._chosen = set(rows)
        self.refresh()
        self.on_select()

    # --- Drawing ---

    @property
    def _capacity(self) -> int:
        return max(1, (self.box[3] - self.box[1]) // self.ROW)

    def _seen(self) -> list[str]:
        """Rows of the type in sight."""
        return [iid for iid, row in self._rows.items()
                if (self.headings if row["kind"] == "link" else
                    row["kind"] == "failed" or self.group in (None, row["group"]))]

    def prepare(self, box: Box) -> int:
        """Get the character ready while the background can be read; returns where it stands."""
        x0, y0, x1, y1 = box
        size = max(110, min(176, y1 - y0 - 84))
        self._middle, self._floor = (x0 + x1) // 2, (y0 + y1) // 2 + size // 2 - 24
        self._waiting.place(self._middle, self._floor, size)
        self.stage.movers.append(self._waiting)
        return self._floor

    def place(self, box: Box) -> None:
        self.box = box
        self.draw()

    def refresh(self) -> None:
        """Draw soon; several changes in a row are drawn once."""
        if not self._pending:
            self._pending = True
            self.stage.after_idle(self.draw)

    def draw(self) -> None:
        self._pending = False
        stage, theme = self.stage, self.stage.theme
        stage.delete("list")
        x0, y0, x1, y1 = self.box
        if x1 <= x0:
            self._waiting.hide()
            return
        self._photos = []
        rows = self._seen()
        self._offset = max(0, min(self._offset, len(rows) - self._capacity))
        if not self._rows:
            self._waiting.show()
            return
        self._waiting.hide()

        marks = {name: self._keep(mark(theme, 16, name != "off", theme.error
                                       if name == "failed" else None))
                 for name in ("on", "off", "failed")}
        bar = None
        for index, iid in enumerate(rows[self._offset : self._offset + self._capacity]):
            row = self._rows[iid]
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

        if len(rows) > self._capacity:
            top, bottom = y0 + 4, y1 - 4
            length = max(24, (bottom - top) * self._capacity // len(rows))
            start = top + (bottom - top - length) * self._offset // (len(rows) - self._capacity)
            stage.create_line(x1 - 5, top, x1 - 5, bottom, fill=theme.line, width=2, tags="list")
            stage.create_line(x1 - 5, start, x1 - 5, start + length, fill=theme.accent, width=6,
                              tags="list")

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
        rows = self._seen()
        if event.x > self.box[2] - 17 and len(rows) > self._capacity:
            self._dragging = True
            self._on_drag(event)
            return
        index = (event.y - self.box[1]) // self.ROW + self._offset
        if not self._offset <= index < min(len(rows), self._offset + self._capacity):
            return
        iid = rows[index]
        if self._rows[iid]["kind"] == "choice":
            several = bool(event.state & 0x0004) or event.x < self.box[0] + 34
            self.select(iid, only=not several, toggle=several)

    def _on_drag(self, event: Any) -> None:
        if self._dragging:
            top = self.box[1]
            position = (event.y - top) / max(1, self.box[3] - top)
            self._offset = round(position * len(self._seen()) - self._capacity / 2)
            self.refresh()

    def _on_wheel(self, event: Any) -> None:
        if self._inside(event):
            self._offset += -3 if event.delta > 0 else 3
            self.refresh()

    def _step(self, step: int) -> None:
        rows = self._seen()
        choices = [iid for iid in rows if self._rows[iid]["kind"] == "choice"]
        if not choices or self.box[2] <= self.box[0]:
            return
        if self._current in choices:
            index = max(0, min(len(choices) - 1, choices.index(self._current) + step))
        else:
            index = 0
        row = rows.index(choices[index])
        self._offset = max(row - self._capacity + 1, min(self._offset, row))
        self.select(choices[index], only=True)


class FileList:
    """What was downloaded: a click opens a file, and at its end are its folder and its removal."""

    ROW = 50

    def __init__(self, stage: Stage, entries: Callable[[], list[dict[str, Any]]],
                 act: Callable[[str, dict[str, Any]], None]) -> None:
        self.stage, self.entries, self.act = stage, entries, act
        self.box: Box = (0, 0, 0, 0)
        self._offset, self._over = 0, (-1, "")
        self._photos: list[ImageTk.PhotoImage] = []
        stage.bind("<Button-1>", self._on_click, add="+")
        stage.bind("<Motion>", self._on_motion, add="+")
        stage.bind("<MouseWheel>", self._on_wheel, add="+")
        stage.parts.append(self)

    def release(self) -> None:
        self.box, self._photos = (0, 0, 0, 0), []

    @property
    def _capacity(self) -> int:
        return max(1, (self.box[3] - self.box[1]) // self.ROW)

    def place(self, box: Box) -> None:
        self.box, self._over = box, (-1, "")
        self._shown = self.entries() if box[2] > box[0] else []
        self.draw()

    def draw(self) -> None:
        stage, theme = self.stage, self.stage.theme
        stage.delete("files")
        self._photos = []
        x0, y0, x1, y1 = self.box
        if x1 <= x0:
            return
        if not self._shown:
            stage.write((x0 + x1) // 2, (y0 + y1) // 2, "Aquí sale lo que vayas bajando.", "body",
                        theme.muted, "center", "files")
            return
        self._offset = max(0, min(self._offset, len(self._shown) - self._capacity))
        for index, entry in enumerate(self._shown[self._offset : self._offset + self._capacity]):
            top = y0 + index * self.ROW
            failed, over = bool(entry.get("error")), self._over[0] == index
            if over:
                self._image(art.plate(theme.key, x1 - x0 - 14, self.ROW - 4,
                                      look.mix(theme.sheet, theme.text, 0.07)), x0, top + 1)
            colour = theme.error if failed else theme.link
            self._image(art.glyph("failed" if failed else entry.get("sign", "video"), 22, colour),
                        x0 + 12, top + (self.ROW - 24) // 2)
            room = x1 - x0 - 150
            stage.write(x0 + 48, top + 15, stage.fit(entry["title"], "strong", room), "strong",
                        tags="files")
            stage.write(x0 + 48, top + 34, stage.fit(entry["detail"], "small", room), "small",
                        colour if failed else theme.muted, tags="files")
            for place, sign, name in self._signs(entry):
                lit = over and self._over[1] == name
                self._image(art.glyph(sign, 18, theme.text if lit else theme.muted), place,
                            top + (self.ROW - 20) // 2)
        if len(self._shown) > self._capacity:
            length = max(24, (y1 - y0) * self._capacity // len(self._shown))
            start = y0 + (y1 - y0 - length) * self._offset // (len(self._shown) - self._capacity)
            stage.create_line(x1 - 5, start, x1 - 5, start + length, fill=theme.accent, width=6,
                              tags="files")

    def _signs(self, entry: dict[str, Any]) -> list[tuple[int, str, str]]:
        end = self.box[2] - 46
        return [(end, "close", "remove")] + ([] if entry.get("error") else [(end - 36, "folder", "folder")])

    def _image(self, image: Image.Image, x: int, y: int) -> None:
        self._photos.append(ImageTk.PhotoImage(image))
        self.stage.create_image(x, y, image=self._photos[-1], anchor="nw", tags="files")

    def _at(self, event: Any) -> tuple[int, str]:
        """Row under the pointer and what a click would do there."""
        x0, y0, x1, y1 = self.box
        index = (event.y - y0) // self.ROW if x0 <= event.x < x1 - 14 and y0 <= event.y < y1 else -1
        if not 0 <= index < min(self._capacity, len(self._shown) - self._offset):
            return -1, ""
        entry = self._shown[self._offset + index]
        for place, _sign, name in self._signs(entry):
            if place - 8 <= event.x < place + 28:
                return index, name
        return index, "again" if entry.get("error") else "open"

    def _on_motion(self, event: Any) -> None:
        if self.box[2] <= self.box[0]:
            return
        over = self._at(event)
        if over != self._over:
            self._over = over
            self.stage.configure(cursor="hand2" if over[1] else "")
            self.draw()

    def _on_click(self, event: Any) -> None:
        if self.box[2] <= self.box[0]:
            return
        index, name = self._at(event)
        if name:
            self.act(name, self._shown[self._offset + index])

    def _on_wheel(self, event: Any) -> None:
        if self.box[0] <= event.x < self.box[2] and self.box[1] <= event.y < self.box[3]:
            self._offset += -2 if event.delta > 0 else 2
            self.draw()


class ProgressTrack:
    """Progress bar with the percentage; a block goes back and forth while the total is unknown."""

    HEIGHT = 13
    PERCENT = 66
    BLOCK = 0.24  # part of the bar taken by the moving block
    PACE = 1

    def __init__(self, stage: Stage, figures: bool = True) -> None:
        self.stage = stage
        self.room = self.PERCENT if figures else 0  # for the percentage, after the bar
        self.tag = f"track{id(self)}"
        self.box: Box = (0, 0, 0, 0)
        self.value = 0.0
        self.indeterminate = False
        self._start = 0.0
        self._shown: tuple[int, int] | None = None
        stage.parts.append(self)

    def release(self) -> None:
        self.box = (0, 0, 0, 0)

    def set(self, value: float) -> None:
        self.value = max(0.0, min(100.0, value))
        self._update()

    def set_indeterminate(self, active: bool) -> None:
        self.indeterminate = active
        self._start = time.perf_counter()
        if not active:
            self.value = 0.0
        self._update()
        self.stage.move()

    def place(self, box: Box) -> None:
        self.box = box
        self.stage.delete(self.tag)
        x0, _y0, x1, y1 = box
        if x1 <= x0:
            return
        theme = self.stage.theme
        self._length = x1 - x0 - self.room
        track = art.plate(theme.key, self._length, self.HEIGHT, theme.field, theme.line)
        self._full = ImageTk.PhotoImage(
            art.plate(theme.key, self._length, self.HEIGHT, theme.accent,
                      art.INK if theme.key in ("rebecca", "maka") else None))
        self._track = ImageTk.PhotoImage(track)
        self.stage.create_image(x0, y1 - self.HEIGHT, image=self._track, anchor="nw", tags=self.tag)
        self._part = tk.PhotoImage(master=self.stage)  # the filled part
        self._fill = self.stage.create_image(x0, y1 - self.HEIGHT, anchor="nw", image=self._part,
                                             tags=self.tag)
        self._percent = self.stage.write(x1, y1 - self.HEIGHT // 2 - 2, "", "action",
                                         theme.link, "e", self.tag)
        self._shown = None
        if self not in self.stage.movers:
            self.stage.movers.append(self)
        self._update()

    def _update(self) -> None:
        if self.box[2] <= self.box[0]:
            return
        text = "" if not self.room else "···" if self.indeterminate else f"{self.value:.0f} %"
        self.stage.itemconfigure(self._percent, text=text)
        if self.indeterminate:
            block = round(self._length * self.BLOCK)
            reach = self._length - block
            lap = (time.perf_counter() - self._start) * 190 % (reach * 2)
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
        self.stage.tk.call(self._part, "copy", self._full, "-from", start, 0, end, self.HEIGHT,
                           "-to", 0, 0, "-shrink", "-compositingrule", "set")
        self.stage.itemconfigure(self._fill, state="normal")
        self.stage.coords(self._fill, self.box[0] + start, self.box[3] - self.HEIGHT)

    def moves(self, _awake: bool) -> bool:
        return self.indeterminate and self.stage.animated and self.box[2] > self.box[0]

    def step(self, _now: float) -> None:
        self._update()
        self.stage.update_idletasks()


class StatusLine:
    """Current status after the mark of the edition, which blinks while there is work."""

    MARK = 17
    PACE = 8

    def __init__(self, stage: Stage, text: str) -> None:
        self.stage, self.text, self.mood = stage, text, "calm"
        self.box: Box = (0, 0, 0, 0)
        self._dark = False
        self._label = self._light = 0
        stage.parts.append(self)

    def release(self) -> None:
        self.box = (0, 0, 0, 0)

    def say(self, text: str, mood: str = "calm") -> None:
        changed = mood != self.mood
        self.text, self.mood = text, mood
        self._show()
        if changed:
            self.stage.wake()

    def place(self, box: Box) -> None:
        stage, theme = self.stage, self.stage.theme
        self.box = box
        stage.delete("status")
        x0, y0, x1, y1 = box
        if x1 <= x0:
            return
        middle = (y0 + y1) // 2
        self._marks = {
            name: ImageTk.PhotoImage(mark(theme, self.MARK, name != "calm", colour))
            for name, colour in (("calm", None), ("busy", None), ("happy", "#35b56a"),
                                 ("worried", "#e0413f"))
        }
        self._light = stage.create_image(x0, middle - self.MARK // 2 - 1, anchor="nw", tags="status")
        self._label = stage.write(x0 + self.MARK + 9, middle - 1, "", "strong", tags="status")
        if self not in stage.movers:
            stage.movers.append(self)
        self._show()

    def _show(self) -> None:
        x0, _y0, x1, _y1 = self.box
        if x1 > x0:
            text = self.stage.fit(self.text, "strong", x1 - x0 - self.MARK - 9)
            self.stage.itemconfigure(self._label, text=text)
            self._paint_mark()

    def _paint_mark(self) -> None:
        self.stage.itemconfigure(self._light, image=self._marks["calm" if self._dark else self.mood])

    def moves(self, _awake: bool) -> bool:
        return self.box[2] > self.box[0] and self.stage.animated and (
            self.mood == "busy" or self._dark)

    def step(self, _now: float) -> None:
        self._dark = self.mood == "busy" and not self._dark
        self._paint_mark()
        # Each area on its own: Tk repaints the box that holds everything that changed.
        self.stage.update_idletasks()
