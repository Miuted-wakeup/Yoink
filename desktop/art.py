"""Drawings that give each edition its own panel: borders, props and small icons."""

from __future__ import annotations

import math
import random
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets"
Point = tuple[float, float]
BLOOD = "#a50d16"
INK = "#17110f"


def mix(first: str, second: str, amount: float) -> str:
    """Blend two #rrggbb colours."""
    a, b = (tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) for c in (first, second))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def curve(start: Point, control: Point, end: Point, steps: int = 28) -> list[Point]:
    """Quadratic Bezier curve."""
    points = []
    for step in range(steps + 1):
        t = step / steps
        points.append(tuple((1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * c
                            for a, b, c in zip(start, control, end)))
    return points  # type: ignore[return-value]


class Pen:
    """Antialiased drawing on a transparent layer, in final pixel coordinates."""

    SCALE = 3

    def __init__(self, width: int, height: int) -> None:
        self.size = (width, height)
        self.layer = Image.new("RGBA", (width * self.SCALE, height * self.SCALE))
        self._draw = ImageDraw.Draw(self.layer)

    def _scaled(self, points: list[Point]) -> list[Point]:
        return [(x * self.SCALE, y * self.SCALE) for x, y in points]

    def shape(self, points: list[Point], fill: str | None, outline: str | None = None,
              width: float = 1.6) -> None:
        scaled = self._scaled(points)
        if fill:
            self._draw.polygon(scaled, fill=fill)
        if outline:
            self._draw.line([*scaled, scaled[0], scaled[1]], fill=outline, joint="curve",
                            width=round(width * self.SCALE))

    def line(self, points: list[Point], fill: str, width: float = 1.0) -> None:
        self._draw.line(self._scaled(points), fill=fill, width=max(1, round(width * self.SCALE)),
                        joint="curve")

    def oval(self, x0: float, y0: float, x1: float, y1: float, fill: str | None,
             outline: str | None = None, width: float = 1.6) -> None:
        self._draw.ellipse(self._scaled([(x0, y0), (x1, y1)]), fill=fill, outline=outline,
                           width=round(width * self.SCALE))

    def image(self) -> Image.Image:
        return self.layer.resize(self.size, Image.LANCZOS)


# --- Icons ------------------------------------------------------------------


def _drop(pen: Pen, n: float, fill: str | None, line: str) -> None:
    pen.shape(curve((n * .5, n * .04), (n * .56, n * .3), (n * .8, n * .56))
              + curve((n * .8, n * .56), (n * .9, n * .96), (n * .5, n * .96))
              + curve((n * .5, n * .96), (n * .1, n * .96), (n * .2, n * .56))
              + curve((n * .2, n * .56), (n * .44, n * .3), (n * .5, n * .04)), fill, line)


def _queen(pen: Pen, n: float, fill: str | None, line: str) -> None:
    """Crown of the queen of the Evil Pieces."""
    pen.shape([(n * x, n * y) for x, y in (
        (.05, .22), (.29, .52), (.5, .08), (.71, .52), (.95, .22), (.83, .9), (.17, .9))],
        fill, line, 1.2)


def _soul(pen: Pen, n: float, fill: str | None, line: str) -> None:
    pen.shape(curve((n * .8, n * .03), (n * .62, n * .2), (n * .82, n * .36))
              + curve((n * .82, n * .36), (n * 1.1, n * .97), (n * .48, n * .96))
              + curve((n * .48, n * .96), (n * -.06, n * .94), (n * .12, n * .5))
              + curve((n * .12, n * .5), (n * .3, n * .1), (n * .8, n * .03)), fill, line)


def _chip(pen: Pen, n: float, fill: str | None, line: str) -> None:
    """Box with cut corners; crossed out when it is chosen."""
    pen.shape([(n * p[0], n * p[1]) for p in (
        (.32, .08), (.92, .08), (.92, .68), (.68, .92), (.08, .92), (.08, .32))], fill, line)
    if fill:
        pen.line([(n * .31, n * .31), (n * .69, n * .69)], INK, 2)
        pen.line([(n * .69, n * .31), (n * .31, n * .69)], INK, 2)


def _spray(pen: Pen, n: float, fill: str | None, line: str) -> None:
    """Circle painted by hand; crossed out with two strokes when it is chosen."""
    for reach, start in ((.41, 20), (.44, 205)):
        arc = [(n * (.5 + reach * math.cos(math.radians(a))),
                n * (.5 + reach * .94 * math.sin(math.radians(a))))
               for a in range(start, start + 215, 12)]
        pen.line(arc, line, 1.3)
    if fill:
        pen.shape([(n * x, n * y) for x, y in ((.16, .1), (.32, .12), (.92, .82), (.8, .95))], fill)
        pen.shape([(n * x, n * y) for x, y in ((.9, .06), (.78, .02), (.06, .88), (.24, .96))], fill)


ICONS: dict[str, Callable[[Pen, float, str | None, str], None]] = {
    "rias": _queen, "riyo": _spray, "rebecca": _chip, "maka": _soul, "schooldays": _drop,
}


@lru_cache(maxsize=96)
def icon(key: str, size: int, fill: str | None, line: str) -> Image.Image:
    """Mark of the edition: filled when the option is chosen."""
    pen = Pen(size, size)
    ICONS[key](pen, size, fill, line)
    image = pen.image()
    if fill and key in ("rias", "maka", "schooldays"):  # light from above
        light = Image.linear_gradient("L").resize((size, size))
        shade = Image.composite(Image.new("RGB", image.size, "#000000"),
                                Image.new("RGB", image.size, "#ffffff"), light)
        lit = Image.blend(image.convert("RGB"), shade, .2)
        lit.putalpha(image.getchannel("A"))
        return lit
    return image


# --- Buttons, fields and dividers --------------------------------------------


def _notched(w: float, h: float) -> list[Point]:
    """Rectangle with concave corners, like the frame of an old plate."""
    r = min(7.0, h / 4)
    points: list[Point] = []
    for cx, cy, start in ((0, 0, 90), (w, 0, 180), (w, h, 270), (0, h, 0)):
        for step in range(7):
            angle = math.radians(start - step * 15)
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return points


def _rough(w: float, h: float) -> list[Point]:
    """Rectangle cut by hand."""
    rng = random.Random(round(w * 7 + h))
    top, bottom, x = [], [], 0.0
    while x < w:
        top.append((max(1.0, x), rng.uniform(.4, 2.6)))
        bottom.append((max(1.0, x), h - rng.uniform(.4, 2.6)))
        x += rng.uniform(9, 26)
    return [*top, (w - 1, 1.5), (w - 2.5, h * .5), (w - 1, h - 1.5), *bottom[::-1], (2.5, h * .5)]


def _shape(key: str, w: float, h: float) -> list[Point]:
    if key == "rias":
        return _notched(w, h)
    if key == "riyo":
        return _rough(w, h)
    if key == "rebecca":
        cut = min(10.0, h * .32)
        return [(cut, 0), (w, 0), (w, h - cut), (w - cut, h), (0, h), (0, cut)]
    if key == "maka":
        lean = min(7.0, h * .2)
        return [(lean, 0), (w, 0), (w - lean, h), (0, h)]
    r = min(7.0, h / 2)
    return [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
            for cx, cy, start in ((w - r, r, 270), (w - r, h - r, 0), (r, h - r, 90), (r, r, 180))
            for a in range(start, start + 91, 15)]


def plate(key: str, width: int, height: int, fill: str, line: str | None = None,
          weight: float = 1.3, shaded: bool = False) -> Image.Image:
    """Surface with the silhouette of the edition; `shaded` darkens it towards the bottom."""
    pen = Pen(max(4, width), max(4, height))
    points = [(x + 1, y + 1) for x, y in _shape(key, width - 2, height - 2)]
    pen.shape(points, fill, line, weight)
    if key == "rias" and shaded:
        inner = [(x + 4, y + 4) for x, y in _shape(key, width - 8, height - 8)]
        pen.shape(inner, None, mix(fill, "#ffffff", .34), .8)
    image = pen.image()
    if shaded:
        dark = Image.linear_gradient("L").resize(image.size).point(lambda value: value * 88 // 255)
        body = image.convert("RGB")
        body.paste(mix(fill, "#000000", .75), (0, 0), dark)
        body.putalpha(image.getchannel("A"))
        return body
    return image


def highlight(theme: Any, width: int, height: int) -> Image.Image:
    """Band behind a chosen option."""
    strong = .6 if theme.key == "rebecca" else .3
    if theme.key != "rias":
        return plate(theme.key, width, height, mix(theme.sheet, theme.accent, strong),
                     mix(theme.sheet, theme.accent, .75))
    band = Image.new("RGBA", (width, height), theme.accent)
    fade = ImageOps.invert(Image.linear_gradient("L").rotate(90, expand=True))
    fade = fade.resize((width, height)).point(lambda value: 20 + value * 150 // 255)
    band.putalpha(fade)
    edge = Image.new("RGBA", (width, 1), "#ff8f94")
    edge.putalpha(fade.crop((0, 0, width, 1)))
    band.paste(edge, (0, 0))
    band.paste(edge, (0, height - 1))
    band.paste("#ff5a68", (0, 0, 3, height))
    return band


def glyph(kind: str, size: int, colour: str) -> Image.Image:
    """Small signs of the links and of the list of files, drawn on a grid of 24."""
    pen = Pen(size, size)
    n, c = size / 24, size / 2

    def at(*points: float) -> list[Point]:
        return [(c + x * n, c + y * n) for x, y in zip(points[::2], points[1::2])]

    if kind == "gear":
        for step in range(8):
            turn = step * math.pi / 4
            x, y = math.cos(turn), math.sin(turn)
            pen.line(at(x * 5.5, y * 5.5, x * 9.6, y * 9.6), colour, 3.8 * n)
        ring = [(math.cos(a / 24 * math.pi) * 5.4, math.sin(a / 24 * math.pi) * 5.4) for a in range(49)]
        pen.line(at(*(value for point in ring for value in point)), colour, 3.6 * n)
    elif kind == "folder":
        pen.line(at(-9, 7, -9, -7, -3, -7, -.5, -4.4, 9, -4.4, 9, 7, -9, 7, -9, 5), colour, 2 * n)
    elif kind == "close":
        for y in (1, -1):
            pen.line(at(-5, -5 * y, 5, 5 * y), colour, 1.9 * n)
    elif kind == "video":
        pen.shape(at(-5, -7.5, 8, 0, -5, 7.5), colour)
    elif kind == "audio":
        pen.shape(at(-7, 3.4, -2, 2.4, -2, 7, -7, 8), colour)
        pen.shape(at(3, 1.4, 8, .4, 8, 5, 3, 6), colour)
        pen.line(at(-2.8, 4, -2.8, -7, 7.2, -9, 7.2, 2), colour, 1.8 * n)
    elif kind == "image":
        pen.line(at(-9, -7, 9, -7, 9, 7, -9, 7, -9, -8), colour, 1.8 * n)
        pen.shape(at(-7, 5.4, -2, -1.4, 1.4, 2.6, 3.8, .2, 7.2, 5.4), colour)
    else:  # something failed
        pen.line(at(0, -8, 0, 2), colour, 3 * n)
        pen.line(at(0, 6.4, 0, 8), colour, 3.2 * n)
    return pen.image()


def thumbnail(theme: Any, picture: Image.Image | None, size: tuple[int, int]) -> Image.Image:
    """Picture of a link (RGBA), whole, over the colour of the fields; a sign if there is none."""
    base = Image.new("RGB", size, theme.field)
    if picture:
        small = ImageOps.contain(picture, size, Image.LANCZOS)
        base.paste(small, ((size[0] - small.width) // 2, (size[1] - small.height) // 2), small)
    else:
        sign = glyph("image", 34, theme.muted)
        base.paste(sign, ((size[0] - 34) // 2, (size[1] - 34) // 2), sign)
    ImageDraw.Draw(base).rectangle((0, 0, size[0] - 1, size[1] - 1), outline=theme.line)
    return base


def divider(theme: Any, width: int) -> Image.Image:
    """Line between two sections, 14 pixels high."""
    pen, w = Pen(max(40, width), 14), max(40, width)
    faint = mix(theme.sheet, theme.accent, .55)
    if theme.key == "riyo":  # dry brush
        rng = random.Random(w)
        for y in (5.5, 7, 8.5):
            x = rng.uniform(0, 8)
            while x < w - 12:
                end = min(w - rng.uniform(0, 20), x + rng.uniform(90, 260))
                pen.line([(x, y + rng.uniform(-.6, .6)), (end, y + rng.uniform(-.6, .6))], faint, 1.1)
                x = end + rng.uniform(3, 14)
    elif theme.key == "rebecca":
        pen.line([(0, 7), (w - 62, 7)], INK, 2)
        for index in range(5):
            x = w - 56 + index * 11
            pen.shape([(x + 4, 3), (x + 10, 3), (x + 5, 11), (x - 1, 11)], INK)
    elif theme.key == "maka":  # stitches
        pen.line([(0, 7), (w, 7)], faint, 1.3)
        for x in range(8, w - 4, 15):
            pen.line([(x - 2, 3), (x + 2, 11)], faint, 1.5)
    elif theme.key == "schooldays":
        pen.line(curve((0, 5), (w * .5, 7), (w, 5), 40), faint, 1.4)
        for x, r in ((w * .81, 2.2), (w * .835, 3.1), (w * .93, 1.8)):
            pen.line([(x, 5), (x, 8)], BLOOD, r * .7)
            pen.oval(x - r, 9.6 - r, x + r, 9.6 + r, BLOOD)
    else:
        pen.shape(curve((13, 7), (21, 1.5), (32, 7)) + curve((32, 7), (21, 12.5), (13, 7)),
                  mix(theme.sheet, theme.accent, .3), "#c98a83", .9)
        ruby(pen, 7, 7, 6)
        image = pen.image()
        thread = Image.new("RGBA", (w - 32, 1), "#ff6a76")
        fade = ImageOps.invert(Image.linear_gradient("L").rotate(90, expand=True))
        thread.putalpha(fade.resize(thread.size))
        image.alpha_composite(thread, (32, 7))
        return image
    return pen.image()


def ruby(pen: Pen, x: float, y: float, r: float) -> None:
    """Cut gem: each facet has its own light."""
    top, right, bottom, left = (x, y - r), (x + r * .8, y), (x, y + r), (x - r * .8, y)
    for corner, colour in ((left, "#ff6b76"), (right, "#c01830")):
        pen.shape([top, corner, (x, y)], colour)
    for corner, colour in ((left, "#a11027"), (right, "#5e0716")):
        pen.shape([bottom, corner, (x, y)], colour)
    pen.shape([(x, y - r * .5), (x + r * .36, y), (x, y + r * .5), (x - r * .36, y)], "#ec3a4e")
    pen.shape([top, right, bottom, left], None, "#ffc4bd", .8)


# --- Props ------------------------------------------------------------------


def enlarged(picture: Image.Image, size: tuple[int, int], area: tuple[int, int, int, int],
             resample: int = Image.BICUBIC) -> Image.Image:
    """The part `area` of the picture resized to `size`, without working on the rest."""
    x, y = picture.width / size[0], picture.height / size[1]
    x0, y0, x1, y1 = area
    return picture.resize((x1 - x0, y1 - y0), resample, (x0 * x, y0 * y, x1 * x, y1 * y))


def _source(name: str) -> Image.Image:
    with Image.open(ASSETS / "props" / f"{name}.png") as picture:
        return picture.convert("RGBA")


def prop(name: str, height: float, turn: float = 0) -> Image.Image:
    """Object of a series at the given height, turned counterclockwise."""
    picture = _source(name)
    size = (max(1, round(picture.width * height / picture.height)), max(1, round(height)))
    picture = picture.resize(size, Image.LANCZOS)
    return picture.rotate(turn, Image.BICUBIC, expand=True) if turn else picture


def stain(width: int, height: int, colour: str | None = None, flip: bool = False) -> Image.Image:
    """Splash of blood, or of paint when a colour is given."""
    picture = _source("blood").resize((width, height), Image.LANCZOS)
    if flip:
        picture = ImageOps.mirror(picture)
    if colour:
        grey = ImageOps.autocontrast(ImageOps.grayscale(picture.convert("RGB")))
        paint = ImageOps.colorize(grey, mix(colour, "#000000", .45), mix(colour, "#ffffff", .12))
        paint.putalpha(picture.getchannel("A"))
        return paint
    return picture


def _hazard(width: int, height: int, colour: str, step: int = 13) -> Image.Image:
    """Warning stripes with chipped paint."""
    pen, rng = Pen(width, height), random.Random(width + height)
    pen.shape([(0, 0), (width, 0), (width, height), (0, height)], "#141414")
    for x in range(-height, width + height, step * 2):
        pen.shape([(x, height), (x + height, 0), (x + height + step, 0), (x + step, height)], colour)
    for _ in range(width * height // 70):
        x, y, r = rng.uniform(0, width), rng.uniform(0, height), rng.uniform(.3, 1.5)
        pen.shape([(x + r * rng.uniform(.4, 1.5) * math.cos(a), y + r * math.sin(a))
                   for a in (0, 1.1, 2.3, 3.4, 4.8)], rng.choice(("#3a3833", "#8d7d2a", "#1d1c1a")))
    return pen.image()


def _barcode(width: int, height: int, ink: str) -> Image.Image:
    rng, image = random.Random(2077), Image.new("RGBA", (width, height))
    draw, x = ImageDraw.Draw(image), 0
    while x < width - 3:
        bar = rng.choice((1, 1, 2, 3))
        draw.rectangle((x, 0, x + bar - 1, height), fill=ink)
        x += bar + rng.choice((1, 2, 2, 3))
    return image


def _bloom(shape: Image.Image, colour: str, radius: float, strength: float) -> Image.Image:
    """Light around a shape, given as an alpha mask."""
    light = Image.new("RGBA", shape.size, colour)
    light.putalpha(_bloom_mask(shape, radius, strength))
    return light


def _bloom_mask(shape: Image.Image, radius: float, strength: float) -> Image.Image:
    return shape.filter(ImageFilter.GaussianBlur(radius)).point(
        lambda value: min(255, round(value * strength)))


# --- Borders between the panel and the character -----------------------------


def _paste(scene: Any, picture: Image.Image, x: float, y: float, shadow: int = 0) -> None:
    place = (round(x), round(y))
    if shadow:
        room = 24
        cast = Image.new("L", (picture.width + room * 2, picture.height + room * 2))
        cast.paste(picture.getchannel("A"), (room, room))
        cast = cast.filter(ImageFilter.GaussianBlur(7)).point(lambda value: value * shadow // 255)
        scene.image.paste("#000000", (place[0] - room + 5, place[1] - room + 8), cast)
    scene.image.paste(picture, place, picture)


def _sheet(scene: Any, outline: list[Point], shadow: int = 170) -> tuple[Image.Image, int]:
    """Fill the data side up to an irregular border; `outline` is that border, top to bottom.

    Returns the mask of the border and its position; the data side continues beyond it.
    """
    width, height, scale = scene.width, scene.height, 2
    room = 42  # reach of the shadow
    left = max(0, math.floor(min(x for x, _y in outline)) - room)
    right = min(width, math.ceil(max(x for x, _y in outline)) + room)
    at_right = scene.data[0] > 0
    outer = (right - left + 1) * scale if at_right else -scale
    points = [((x - left) * scale, y * scale) for x, y in outline]
    mask = Image.new("L", ((right - left) * scale, height * scale), 0)
    ImageDraw.Draw(mask).polygon([(outer, 0), *points, (outer, height * scale)], fill=255)
    mask = mask.resize((right - left, height), Image.LANCZOS)
    dark = mask.filter(ImageFilter.GaussianBlur(13)).point(lambda value: value * shadow // 255)
    scene.image.paste("#000000", (left, 0), dark)
    scene.image.paste(scene.theme.sheet, (left, 0), mask)
    scene.image.paste(scene.theme.sheet, (right, 0, width, height) if at_right
                      else (0, 0, left, height))
    return mask, left


def _damask(width: int, height: int, start: int = 0) -> Image.Image:
    """Alpha mask of the wallpaper of the Rias panel: rhombuses with a small flower."""
    size = 46
    pen = Pen(size, size)
    c = size / 2
    pen.line([(0, c), (c, 0), (size, c), (c, size), (0, c)], "#ffffff", .7)
    for angle in range(0, 360, 90):
        a = math.radians(angle)
        tip = (c + math.cos(a) * 11, c + math.sin(a) * 11)
        for side in (-1, 1):
            b = a + side * .75
            pen.line(curve((c, c), (c + math.cos(b) * 9, c + math.sin(b) * 9), tip, 10), "#ffffff", .7)
    tile = pen.image().getchannel("A")
    cloth = Image.new("L", (width, height))
    for x in range(-start % size - size, width, size):
        for y in range(0, height, size):
            cloth.paste(tile, (x, y))
    return cloth


def _wing(pen: Pen, x: float, y: float, k: float, up: int, side: int) -> None:
    """Devil wing that opens from the gem: an arm and three fingers with the membrane."""
    at = lambda px, py: (x + px * k * side, y - py * k * up)  # noqa: E731
    wrist, tips = at(13, 66), (at(40, 50), at(35, 31), at(25, 15))
    arm = curve(at(2, 4), at(1, 42), wrist, 16)
    edge = curve(wrist, at(29, 72), tips[0], 12)
    pen.shape([*arm, *edge, *curve(tips[0], at(28, 47), tips[1], 10),
               *curve(tips[1], at(22, 31), tips[2], 10), *curve(tips[2], at(14, 18), at(4, 0), 10)],
              "#25060f", "#b23047", 1)
    pen.shape([*curve(wrist, at(26, 64), at(34, 50), 10), *curve(at(34, 50), at(22, 44), at(8, 30), 10)],
              "#3f0b19")
    for tip in tips[1:]:
        pen.line(curve(wrist, at(24, 46), tip, 12), "#8f2438", .9)
    pen.line([*arm, *edge], "#ff8d93", 1.3)
    pen.shape([wrist, at(9, 78), at(17, 68)], "#ff8d93")


def _rias(scene: Any) -> None:
    x, height, accent = scene.data[0], scene.height, scene.theme.accent
    waist = curve((x + 26, 0), (x - 26, height * .5), (x + 26, height), 80)
    mask, start = _sheet(scene, waist, 210)
    # Velvet: lighter above, with the pattern and a red light that comes from the character.
    width = scene.width - start
    ramp = Image.linear_gradient("L").resize((width, height))
    velvet = Image.composite(Image.new("RGB", (width, height), "#0b0407"),
                             Image.new("RGB", (width, height), "#2b0a15"), ramp)
    velvet.paste(accent, (0, 0),
                 _damask(width, height, start).point(lambda value: value * 26 // 255))
    reach = round(height * .95)
    left, top = start - x + reach // 2, reach - height // 2  # part of the light that is seen
    light = enlarged(ImageOps.invert(Image.radial_gradient("L")), (reach, reach * 2),
                     (left, top, reach, min(reach * 2, top + height)))
    velvet.paste(accent, (0, 0), light.point(lambda value: max(0, value - 74) * 62 // 181))
    circle = emblem(460)
    place = (width - 268, height - 292)
    velvet.paste("#ff3148", place, circle.filter(ImageFilter.GaussianBlur(7)).point(
        lambda value: value * 40 // 255))
    velvet.paste("#ff5e6c", place, circle.point(lambda value: value * 46 // 255))
    scene.image.paste(velvet.crop((0, 0, *mask.size)), (start, 0), mask)
    scene.image.paste(velvet.crop((mask.width, 0, width, height)), (start + mask.width, 0))

    pen, middle = Pen(150, height), 75
    local = [(px - x + middle, py) for px, py in waist]
    swell = [3.4 * math.sin(math.pi * index / 80) + .7 for index in range(81)]
    pen.shape([(px - w * .5, py) for (px, py), w in zip(local, swell)]
              + [(px + w * .5, py) for (px, py), w in zip(local[::-1], swell[::-1])], accent)
    pen.line([(px + 8, py) for px, py in local], "#c98a83", .9)
    pen.line([(px + 11, py) for px, py in local], "#5d2029", .8)
    px, py = local[40]
    for up, k in ((-1, .7), (1, .92)):
        for side in (-1, 1):
            _wing(pen, px, py - up * 7, k, up, side)
    for index in (9, 24, 56, 71):  # curls that leave the border
        cx, cy = local[index]
        way = 1 if index > 40 else -1
        for side in (-1, 1):
            pen.line(curve((cx, cy), (cx + side * 15, cy + way * 6), (cx + side * 14, cy + way * 21))
                     + curve((cx + side * 14, cy + way * 21), (cx + side * 9, cy + way * 29),
                             (cx + side * 6, cy + way * 20)), "#e07680", 1.1)
        ruby(pen, cx, cy, 6)
    ruby(pen, px, py, 15)
    border = pen.image()
    alpha = border.getchannel("A")
    _paste(scene, _bloom(alpha, "#ff2742", 9, .75), x - middle, 0)
    _paste(scene, border, x - middle, 0)


def _riyo(scene: Any) -> None:
    x, height, rng = scene.data[0], scene.height, random.Random(7)
    y, wave, torn, fibre = 0.0, 0.0, [], []
    while y < height + 8:
        wave = wave * .72 + rng.uniform(-7, 7)
        jag = rng.uniform(-3, 3)
        torn.append((x + 10 + wave + jag, y))
        fibre.append((x + 10 + wave + jag - rng.uniform(3, 10), y + rng.uniform(-2, 2)))
        y += rng.uniform(3, 9)
    sheet = scene.theme.sheet
    pen = Pen(70, height)
    _sheet(scene, fibre)
    pen.shape([(px - x + 35, py) for px, py in fibre] + [(70, height), (70, 0)], "#d8cdb9")
    pen.shape([(px - x + 35, py) for px, py in torn] + [(70, height), (70, 0)], sheet)
    _paste(scene, pen.image(), x - 35, 0)
    _paste(scene, stain(260, 188, mix(sheet, scene.theme.accent, .2)), scene.width - 226,
           height - 140)
    tool = prop("ripper", min(290, height * .37), -14)
    _paste(scene, tool, x - tool.width + 24, height - tool.height + 30, 150)


def _rebecca(scene: Any) -> None:
    x, height, accent = scene.data[1], scene.height, scene.theme.accent
    low = height - 168
    border = [(x - 26, 0), (x - 26, 60), (x, 86), (x, low), (x - 14, low + 14),
              (x - 14, height - 26), (x - 40, height)]
    _sheet(scene, border, 150)
    pen = Pen(60, height)
    pen.line([(px - x + 44, py) for px, py in border], "#141414", 7)
    _paste(scene, pen.image(), x - 44, 0)
    stripes = _hazard(12, 170, accent, 11)
    _paste(scene, stripes, x - 5, 210)
    for name, size, dx, dy in (("hole1", 40, -7, 446), ("hole2", 29, -29, 498), ("hole3", 34, 9, 520)):
        if dy < low - 40:
            _paste(scene, prop(name, size), x + dx - size / 2, dy, 90)


def _maka(scene: Any) -> None:
    x, height = scene.data[1], scene.height
    _sheet(scene, [(x, 0), (x, height)])
    # The shaft of the scythe is the border; its size follows the character's.
    scale = scene.character / 452
    picture = prop("scythe", 190 * scale)
    shaft = picture.crop((0, picture.height - 2, round(80 * scale), picture.height - 1))
    whole = Image.new("RGBA", (picture.width, height))
    whole.paste(shaft.resize((shaft.width, height), Image.NEAREST), (0, 0))
    whole.paste((0, 0, 0, 0), (0, 0, picture.width, picture.height))
    whole.paste(picture, (0, 0))
    _paste(scene, whole, x - 40 * scale, 0, 170)


def _schooldays(scene: Any) -> None:
    x, height, theme = scene.data[1], scene.height, scene.theme
    _sheet(scene, [(x, 0), (x, height)], 120)
    scene.bands = [((0, y, x, y + 1), mix(theme.sheet, "#9db3d6", .24))
                   for y in range(74 + 27, height, 27)]  # ruled notebook page
    scene.bands.append(((x - 9, 0, x - 8, height), mix(theme.sheet, theme.accent, .4)))
    for box, colour in scene.bands:
        scene.image.paste(colour, box)
    cut = 214
    _paste(scene, prop("drip", 158), x - 37, cut - 6)
    knife = prop("knife", 246, -36)
    # The end of the blade is inside the page.
    tip = Image.new("L", knife.size, 255)
    ImageDraw.Draw(tip).rectangle((0, 0, 30, knife.height), fill=0)
    knife.putalpha(ImageChops.multiply(knife.getchannel("A"), tip))
    _paste(scene, knife, x - 38, cut - knife.height + 30, 120)
    _paste(scene, stain(158, 114), x - 78, height - 74)


BORDERS: dict[str, Callable[[Any], None]] = {
    "rias": _rias, "riyo": _riyo, "rebecca": _rebecca, "maka": _maka, "schooldays": _schooldays,
}


def draw_panel(scene: Any) -> None:
    BORDERS[scene.theme.key](scene)


# --- Titles and empty state --------------------------------------------------


def title_image(text: str, theme: Any, limit: int) -> Image.Image | None:
    """Engraved title of the Rias edition, at most `limit` wide; None without its font."""
    try:
        font = ImageFont.truetype("palab.ttf", 28 * 3)
    except OSError:
        return None
    wide = font.getlength(text)
    if wide > limit * 3:
        font = font.font_variant(size=int(font.size * limit * 3 / wide))
    x0, y0, x1, y1 = font.getbbox(text)
    room = 30
    shape = Image.new("L", (round(x1 - x0) + room * 2, round(y1 - y0) + room * 2))
    ImageDraw.Draw(shape).text((room - x0, room - y0), text, font=font, fill=255)
    shape = shape.resize((shape.width // 3, shape.height // 3), Image.LANCZOS)
    ramp = Image.linear_gradient("L").resize(shape.size)
    face = Image.composite(Image.new("RGB", shape.size, "#ff5263"),
                           Image.new("RGB", shape.size, "#fff3ee"), ramp)
    title = _bloom(shape, theme.accent, 4, 1.3)
    face.putalpha(shape)
    title.alpha_composite(face)
    return title


def title_mark(key: str, width: int, theme: Any) -> Image.Image:
    """Stroke under the window title."""
    pen, colour, w = Pen(width + 40, 16), theme.accent, width
    if key == "riyo":  # dry brush
        rng = random.Random(3)
        for index in range(7):
            y = 4 + index * 1.1
            pen.line([(rng.uniform(0, 9), y), (w * .5, y - 1.4), (w + rng.uniform(-26, 26), y)],
                     colour, 1.3)
    elif key == "rebecca":
        pen.shape([(0, 4), (w * .62, 4), (w * .62 + 7, 11), (0, 11)], "#141414")
        for index in range(5):
            x = w * .62 + 12 + index * 11
            pen.shape([(x, 4), (x + 6, 4), (x + 13, 11), (x + 7, 11)], "#141414")
    elif key == "maka":
        teeth = [(x, 4 if x // 8 % 2 else 12) for x in range(0, w, 8)]
        pen.line(teeth, colour, 2.4)
    elif key == "schooldays":
        image = Image.new("RGBA", (w + 8, 34))
        ImageDraw.Draw(image).rectangle((0, 2, w + 1, 3), fill="#7c0a10")
        image.alpha_composite(_source("drips").resize((112, 30), Image.LANCZOS), (w - 110, 2))
        return image
    return pen.image()


def emblem(size: int) -> Image.Image:
    """Alpha mask of the Gremory magic circle."""
    with Image.open(ASSETS / "gremory.png") as source:
        return source.convert("L").resize((size, size), Image.LANCZOS)


def backdrop(theme: Any, size: int) -> Image.Image:
    """Emblem behind the sprite of the empty list."""
    if theme.key == "maka":
        return prop("moon", size)
    if theme.key == "rebecca":
        image = Image.new("RGBA", (round(size * 1.7), size))
        stripes = _hazard(image.width, size // 5, theme.accent, 17)
        image.paste(stripes, (0, size - stripes.height), stripes)
        code = _barcode(size // 2, size // 7, "#141414")
        image.paste(code, (0, size - stripes.height - code.height - 5), code)
        return image
    return stain(round(size * 1.38), size, theme.accent if theme.key == "riyo" else None)


class MagicCircle:
    """Gremory circle lit from inside, which turns.

    The glow turns at a quarter of its size and the lines, without smoothing, at twice theirs: it
    looks the same as turning both in their size and costs a fifth.
    """

    def __init__(self, theme: Any, size: int) -> None:
        self._size, self._colour = (size, size), theme.accent
        self._glow = _bloom_mask(emblem(size), 5, .8).resize((size // 4, size // 4), Image.BOX)
        self._lines = _bloom_mask(emblem(size * 2), .6, .95)

    def draw(self, picture: Image.Image, x: int, y: int, angle: float) -> None:
        glow = self._glow.rotate(angle, Image.BICUBIC).resize(self._size, Image.BICUBIC)
        picture.paste(self._colour, (x, y), glow)
        picture.paste("#ff5868", (x, y), self._lines.rotate(angle).reduce(2))
