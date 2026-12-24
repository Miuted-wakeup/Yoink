"""Visual identity of the GUI: character editions, their colours and the window background."""

from __future__ import annotations

import ctypes
import random
import tkinter as tk
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from PIL import Image

from desktop import art
from desktop.art import ASSETS, mix


@dataclass(frozen=True)
class Theme:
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


def style_title_bar(root: tk.Tk, colour: str, light: bool) -> None:
    """Paint the native title bar (Windows 11; older versions ignore it)."""
    try:
        root.update_idletasks()
        window = ctypes.windll.user32.GetParent(root.winfo_id())
        red, green, blue = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
        for attribute, value in ((20, int(not light)), (35, blue << 16 | green << 8 | red)):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                window, attribute, ctypes.byref(ctypes.c_int(value)), 4
            )
    except (AttributeError, OSError):
        pass


# --- Sprites ----------------------------------------------------------------

# Frames of the portraits; file, frames and enlargement of the full-body sprites.
SPRITES = {"rias": 10, "riyo": 16, "rebecca": 12, "maka": 6, "schooldays": 16, "lain": 12}
FIGURES = {"rias": ("rias-full", 10, 2), "riyo": ("riyo-full", 16, 2), "rebecca": ("rebecca-full", 12, 2),
           "maka": ("maka-full", 6, 2), "schooldays": ("schooldays-full", 16, 2)}


def strip_frames(name: str, count: int) -> list[Image.Image]:
    with Image.open(ASSETS / name) as source:
        strip = source.convert("RGBA")
    width = strip.width // count
    return [strip.crop((i * width, 0, (i + 1) * width, strip.height)) for i in range(count)]


@lru_cache(maxsize=8)
def portrait(key: str) -> list[Image.Image]:
    """Animated 52x52 portrait used as the button of the edition."""
    return strip_frames(f"sprites/{key}.png", SPRITES[key])


@lru_cache(maxsize=8)
def figure(key: str) -> list[Image.Image]:
    name, count, scale = FIGURES[key]
    return [frame.resize((frame.width * scale, frame.height * scale), Image.NEAREST)
            for frame in strip_frames(f"sprites/{name}.png", count)]


# --- Scene ------------------------------------------------------------------


@lru_cache(maxsize=2)
def artwork(key: str) -> Image.Image:
    with Image.open(ASSETS / f"{key}.jpg") as picture:
        return picture.convert("RGB")


class Scene:
    """Artwork on one side and the panel of the edition on the other."""

    OVERLAP = 60  # the border of the panel is irregular, so the artwork continues below it

    def __init__(self, theme: Theme, width: int, height: int) -> None:
        self.theme, self.width, self.height = theme, width, height
        self.character = round(min(width * 0.42, height * 0.58))
        at_left = theme.side == "left"
        self.data = (self.character, width) if at_left else (0, width - self.character)
        self.open = (0, self.character) if at_left else (width - self.character, width)

        picture = artwork(theme.key)
        scale = max(height / picture.height, (self.character + self.OVERLAP) / picture.width)
        size = (round(picture.width * scale), round(picture.height * scale))
        centre = self.character / 2 if at_left else width - self.character / 2
        x = round(centre - theme.focus_x * size[0])
        x = min(x, 0) if at_left else max(x, width - size[0])
        self.image = Image.new("RGB", (width, height), theme.sheet)
        self.image.paste(picture.resize(size, Image.LANCZOS), (x, (height - size[1]) // 2))
        art.draw_panel(self)

    def paste(self, picture: Image.Image, x: int, y: int) -> None:
        self.image.paste(picture, (x, y), picture)

    def field(self, box: tuple[int, int, int, int]) -> str:
        """Input area; returns its colour for the native widget placed over it."""
        x0, y0, x1, y1 = box
        self.paste(art.plate(self.theme.key, x1 - x0, y1 - y0, self.theme.field, self.theme.line),
                   x0, y0)
        return self.theme.field


class Particles:
    """A few sparks or petals in front of the artwork."""

    COUNT = 14

    def __init__(self, canvas: tk.Canvas, scene: Scene) -> None:
        self.canvas, self.scene = canvas, scene
        self.fall = scene.theme.motion == "fall"
        self.items: list[list[Any]] = []
        for _ in range(self.COUNT):
            item = canvas.create_oval(0, 0, 0, 0, outline="",
                                      fill=random.choice(scene.theme.particles))
            self.items.append([item, self._column(), random.uniform(0, scene.height),
                               random.uniform(0.5, 1.0), random.uniform(-9, 9)])

    def _column(self) -> float:
        x0, x1 = self.scene.open
        return random.uniform(x0 + 34, x1 - 34)

    def step(self, elapsed: float) -> None:
        for particle in self.items:
            item, x, y, depth, drift = particle
            y += (46 if self.fall else -34) * depth * elapsed
            x += drift * elapsed
            if not (-30 < y < self.scene.height + 30
                    and self.scene.open[0] + 26 < x < self.scene.open[1] - 26):
                x, y = self._column(), -20 if self.fall else self.scene.height + 20
            particle[1], particle[2] = x, y
            size = 1.4 + 2.2 * depth
            self.canvas.coords(item, x, y, x + size, y + size)
