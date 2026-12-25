"""Visual identity of the GUI: character editions, their colours and the window background."""

from __future__ import annotations

import ctypes
import io
import random
import re
import tkinter as tk
from typing import Any, Iterator, NamedTuple

from PIL import Image, ImageChops

from desktop import art
from desktop.art import ASSETS, mix
from desktop.screen import Picture, Surface


class Theme(NamedTuple):
    """One edition: a character, where it stands and the colours taken from its artwork."""

    key: str
    label: str
    series: str
    side: str  # where the character stands
    focus_x: float  # horizontal centre of the character in the artwork, 0..1
    sheet: str  # colour of the panel
    accent: str
    on_accent: str
    particles: tuple[str, ...]
    motion: str  # "rise" or "fall"; empty for none
    light: bool = False
    console: bool = False  # drawn as a terminal, see console.py

    @property
    def text(self) -> str:
        return "#241a1c" if self.light else "#eee8d5" if self.console else "#f1ecec"

    @property
    def muted(self) -> str:
        return "#6fb3bb" if self.console else mix(self.text, self.sheet, 0.36)

    @property
    def link(self) -> str:
        if self.console:
            return self.accent
        return mix(self.accent, self.text, 0.5 if self.light else 0.42)

    @property
    def line(self) -> str:
        return "#2c6670" if self.console else mix(self.sheet, self.text, 0.26)

    @property
    def button(self) -> str:
        return mix(self.sheet, self.text, 0.07 if self.light else 0.1)

    @property
    def field(self) -> str:
        return mix(self.sheet, "#ffffff", 0.75) if self.light else mix(self.sheet, "#000000", 0.4)

    @property
    def success(self) -> str:
        return "#1d7a4c" if self.light else "#78ffeb" if self.console else "#7fe0b0"

    @property
    def warning(self) -> str:
        return "#8a5a00" if self.light else "#f2e800" if self.console else "#f0d566"

    @property
    def error(self) -> str:
        return "#b3152c" if self.light else "#ff8a5c" if self.console else "#ff8d9b"


THEMES: dict[str, Theme] = {
    theme.key: theme
    for theme in (
        Theme("rias", "Rias", "High School DxD", "left", 0.3105, "#170a11", "#d3213a", "#ffffff",
              ("#ff5a6e", "#ffb3a0", "#b8152f"), "rise"),
        Theme("riyo", "Riyo", "Gachiakuta", "left", 0.445, "#211b17", "#a4cc3c", "#161c06",
              ("#c4e05a", "#e8734a", "#d9cdbd"), "fall"),
        Theme("rebecca", "Rebecca", "Cyberpunk: Edgerunners", "right", 0.51, "#f7f2dc", "#f4d012",
              "#17150a", ("#ffffff", "#1c8f96", "#fff0a0"), "rise", light=True),
        Theme("maka", "Maka", "Soul Eater", "right", 0.645, "#151d28", "#e07a3f", "#1f0e04",
              ("#cfe6f5", "#8fb9d4", "#ffffff"), "fall"),
        Theme("schooldays", "School Days", "", "right", 0.79, "#fffaf3", "#b8273a",
              "#ffffff", ("#ffffff", "#ffd9c9", "#e98a86"), "fall", light=True),
        Theme("lain", "Lain", "Serial Experiments Lain", "right", 0.5, "#002630", "#3cdcc8",
              "#00222b", (), "", console=True),
    )
}
DEFAULT_THEME = "rias"


# --- Window -----------------------------------------------------------------


def animations_enabled() -> bool:
    """Follow the Windows "show animations" accessibility setting."""
    try:
        enabled = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        return bool(enabled.value)
    except (AttributeError, OSError):
        return True


def _set_window(root: tk.Tk, attribute: int, value: int) -> None:
    """Change an attribute of the native window; versions of Windows without it ignore it."""
    try:
        window = ctypes.windll.user32.GetParent(root.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            window, attribute, ctypes.byref(ctypes.c_int(value)), 4)
    except (AttributeError, OSError):
        pass


def style_title_bar(root: tk.Tk, colour: str, light: bool) -> None:
    root.update_idletasks()
    red, green, blue = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    _set_window(root, 20, int(not light))
    _set_window(root, 35, blue << 16 | green << 8 | red)


def reveal(root: tk.Tk) -> None:
    """Show the window once it is painted: Windows puts a white one on the screen before."""
    _set_window(root, 13, 1)
    root.deiconify()
    root.update()
    _set_window(root, 13, 0)


class _Flash(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint), ("window", ctypes.c_void_p), ("flags", ctypes.c_uint),
                ("count", ctypes.c_uint), ("pause", ctypes.c_uint)]


def flash(root: tk.Tk) -> None:
    """Light its button on the taskbar until the user comes back; nothing if it is in front."""
    user32 = ctypes.windll.user32
    window = user32.GetParent(root.winfo_id())
    if user32.GetForegroundWindow() != window:
        call = _Flash(ctypes.sizeof(_Flash), window, 0x2 | 0xC, 3, 0)  # the taskbar, until it is seen
        user32.FlashWindowEx(ctypes.byref(call))


# --- Sprites ----------------------------------------------------------------

# Frames of the portraits; file, frames and enlargement of the full-body sprites.
SPRITES = {"rias": 10, "riyo": 16, "rebecca": 12, "maka": 6, "schooldays": 16, "lain": 12}
FIGURES = {"rias": ("rias-full", 10, 2), "riyo": ("riyo-full", 16, 2), "rebecca": ("rebecca-full", 12, 2),
           "maka": ("maka-full", 6, 2), "schooldays": ("schooldays-full", 16, 2)}


def strip_frames(name: str, count: int) -> list[Image.Image]:
    """Frames of a sprite in their own size."""
    with Image.open(ASSETS / "sprites" / f"{name}.png") as source:
        strip = source.convert("RGBA")
    width = strip.width // count
    return [strip.crop((x, 0, x + width, strip.height)) for x in range(0, strip.width, width)]


class Sprite:
    """Character of pixel art: its different frames, as many are repeated, and their order."""

    def __init__(self, name: str, count: int, zoom: float = 1) -> None:
        frames = strip_frames(name, count)
        pixels = [frame.tobytes() for frame in frames]
        order = [pixels.index(one) for one in pixels]
        different = sorted(set(order))
        self.order = [different.index(one) for one in order]
        self.frames = [frames[one] for one in different]
        self.size = (round(frames[0].width * zoom), round(frames[0].height * zoom))

    def draw(self, picture: Image.Image, number: int, x: int = 0, y: int = 0) -> None:
        """Paste one of the different frames on a picture."""
        frame = self.frames[number]
        if frame.size != self.size:
            frame = frame.resize(self.size, Image.NEAREST)
        picture.paste(frame, (x, y), frame)


class Film:
    """Portrait of Lain: JPEG pictures one after another, read and decoded one at a time."""

    def __init__(self) -> None:
        self._file = open(ASSETS / "lain-glitch.mjpeg", "rb")
        data = self._file.read()
        self._starts = [found.start() for found in re.finditer(b"\xff\xd8\xff\xe0", data)]
        self._starts.append(len(data))

    def __len__(self) -> int:
        return len(self._starts) - 1

    def frame(self, number: int) -> Image.Image:
        start, end = self._starts[number : number + 2]
        self._file.seek(start)
        return Image.open(io.BytesIO(self._file.read(end - start)))


# --- Scene ------------------------------------------------------------------


def artwork(key: str) -> Image.Image:
    with Image.open(ASSETS / f"{key}.jpg") as picture:
        return picture.convert("RGB")


Box = tuple[int, int, int, int]


class Scene:
    """Artwork on one side and the panel of the edition on the other."""

    OVERLAP = 60  # the border of the panel is irregular, so the artwork continues below it
    EDGE = 36  # part of the panel without controls, which is shown together with the artwork
    GAP = 8
    front: Box = (0, 0, 0, 0)  # what `Artwork` shows; the rest goes to the canvas
    bands: list[tuple[Box, str]]  # plain rectangles over the colour of the panel

    def __init__(self, theme: Theme, width: int, height: int) -> None:
        self.theme, self.width, self.height = theme, width, height
        self.character = round(min(width * 0.42, height * 0.58))
        at_left = theme.side == "left"
        self.data = (self.character, width) if at_left else (0, width - self.character)
        self.open = (0, self.character) if at_left else (width - self.character, width)
        edge = self.character + self.EDGE
        self.front = (0, 0, edge, height) if at_left else (width - edge, 0, width, height)
        self.bands = []

        picture = artwork(theme.key)
        scale = max(height / picture.height, (self.character + self.OVERLAP) / picture.width)
        size = (round(picture.width * scale), round(picture.height * scale))
        centre = self.character / 2 if at_left else width - self.character / 2
        x = round(centre - theme.focus_x * size[0])
        x = min(x, 0) if at_left else max(x, width - size[0])
        top = (size[1] - height + 1) // 2
        seen = ((0, self.open[1] + self.OVERLAP) if at_left  # the panel covers the rest
                else (self.open[0] - self.OVERLAP, width))
        self.image = Image.new("RGB", (width, height), theme.sheet)
        self.image.paste(art.enlarged(picture, size, (seen[0] - x, top, seen[1] - x, top + height),
                                      Image.LANCZOS), (seen[0], 0))
        del picture  # 9 MB
        art.draw_panel(self)

    def paste(self, picture: Image.Image, x: int, y: int) -> None:
        self.image.paste(picture, (x, y), picture)

    def field(self, box: tuple[int, int, int, int]) -> str:
        """Input area; returns its colour for the native widget placed over it."""
        x0, y0, x1, y1 = box
        self.paste(art.plate(self.theme.key, x1 - x0, y1 - y0, self.theme.field, self.theme.line),
                   x0, y0)
        return self.theme.field

    def patches(self) -> list[Box]:
        """Boxes with everything that is drawn on the panel.

        Most of it is a plain colour, which as a picture would take the same memory as the rest.
        """
        plain = Image.new("RGB", self.image.size, self.theme.sheet)
        for box, colour in self.bands:
            plain.paste(colour, box)
        drawn = ImageChops.difference(self.image, plain)
        drawn.paste("#000000", self.front)
        boxes = [(0, 0, *drawn.size)]
        for axis in (0, 1, 0, 1):  # columns, their rows, the columns of each row...
            boxes = [part for box in boxes for part in self._split(drawn, box, axis)]
        return boxes

    def _split(self, drawn: Image.Image, box: Box, axis: int) -> Iterator[Box]:
        """Cut a box along the empty stripes that cross it."""
        parts: list[Box] = []
        for start in range(box[axis], box[axis + 2], self.GAP):
            stripe = list(box)
            stripe[axis], stripe[axis + 2] = start, min(start + self.GAP, box[axis + 2])
            x, y = stripe[:2]
            found = drawn.crop(tuple(stripe)).getbbox()
            if found:
                seen = (x + found[0], y + found[1], x + found[2], y + found[3])
                if parts and seen[axis] - parts[-1][axis + 2] < self.GAP:
                    last = parts.pop()
                    seen = (min(last[0], seen[0]), min(last[1], seen[1]),
                            max(last[2], seen[2]), max(last[3], seen[3]))
                parts.append(seen)
        yield from parts


class Particle:
    __slots__ = ("colour", "x", "y", "depth", "drift")

    def __init__(self, colour: int, x: float, y: float, depth: float, drift: float) -> None:
        self.colour, self.x, self.y, self.depth, self.drift = colour, x, y, depth, drift

    @property
    def box(self) -> Box:
        size = 1.4 + 2.2 * self.depth
        x, y = round(self.x), round(self.y)
        return (x, y, max(x + 1, round(self.x + size)) + 1, max(y + 1, round(self.y + size)) + 1)


class Artwork(Picture):
    """The character of the edition, with a few sparks or petals in front."""

    COUNT = 14
    PACE = 1

    def __init__(self, stage: Any) -> None:
        super().__init__(stage)
        self._patch = Surface(32, 32)  # each particle is drawn here with what is behind it
        self._particles: list[Particle] = []
        self._last = 0.0

    def show_scene(self, scene: Scene, moving: bool) -> None:
        x0, y0, x1, y1 = scene.front
        surface = Surface(x1 - x0, y1 - y0)
        surface.load(scene.image.crop(scene.front))
        self._fall = scene.theme.motion == "fall"
        self._open = (scene.open[0] - x0, scene.open[1] - x0)
        self._particles = [
            Particle(int(colour[5:7] + colour[3:5] + colour[1:3], 16), self._column(),
                     random.uniform(0, scene.height), random.uniform(0.5, 1.0),
                     random.uniform(-9, 9))
            for colour in random.choices(scene.theme.particles, k=self.COUNT)] if moving else []
        self.show(surface, x0, y0)

    def _column(self) -> float:
        return random.uniform(self._open[0] + 34, self._open[1] - 34)

    def moves(self, awake: bool) -> bool:
        return awake and self.used and bool(self._particles)

    def step(self, now: float) -> None:
        elapsed, self._last = min(now - self._last, 0.15), now
        context = self.open()
        for one in self._particles:
            before = one.box
            one.y += (46 if self._fall else -34) * one.depth * elapsed
            one.x += one.drift * elapsed
            if not (-30 < one.y < self.surface.height + 30
                    and self._open[0] + 26 < one.x < self._open[1] - 26):
                one.x, one.y = self._column(), -20 if self._fall else self.surface.height + 20
                self._draw_over(context, one, one.box)
                self.surface.copy(context, *before[:2], before[2] - before[0],
                                  before[3] - before[1], *before[:2])
            else:
                self._draw_over(context, one, before)
        self.close(context)

    def draw(self, context: int) -> None:
        super().draw(context)
        for one in self._particles:
            self._draw_over(context, one, one.box)

    def _draw_over(self, context: int, one: Particle, before: Box) -> None:
        """Draw a particle and erase it from where it was, at once so that it does not blink."""
        now = one.box
        x, y = min(before[0], now[0]), min(before[1], now[1])
        width, height = max(before[2], now[2]) - x, max(before[3], now[3]) - y
        self.surface.copy(self._patch.context, 0, 0, width, height, x, y)
        self._patch.dot(one.colour, now[0] - x, now[1] - y, now[2] - x, now[3] - y)
        self._patch.copy(context, x, y, width, height, 0, 0)
