"""Frames of the home screen widget, one with the texture of each series.

A frame is drawn on a board of 480x360 units: corners of 60 and sides made of tiles of 120. Every
side has the same depth where two tiles meet, so the app can repeat them to fit any widget.
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from desktop import art
from desktop import theme as look

W, H = 480, 360
CORNER, TILE = 60, 120
K = 2.5
SIDES = ("top", "bottom", "left", "right")
FONT = Path(__file__).resolve().parent.parent / "android/app/src/main/res/font/meslo.ttf"
Point = tuple[float, float]


def px(value: float) -> int:
    return round(value * K)


def at(side: str, along: float, depth: float) -> Point:
    """Position on the frame, measured along a side and inwards from its outer edge."""
    return {"top": (along, depth), "bottom": (along, H - depth),
            "left": (depth, along), "right": (W - depth, along)}[side]


def length(side: str) -> int:
    return W if side in ("top", "bottom") else H


def around(depth: Callable[[str, float], float], step: float = 2, start: float = 0) -> list[Point]:
    """Closed outline that follows the four sides; `start` skips the corners."""
    points: list[Point] = []
    for side, back in (("top", False), ("right", False), ("bottom", True), ("left", True)):
        end, along, line = length(side) - start, start, []
        while along <= end + 1e-6:
            line.append(at(side, along, depth(side, along)))
            along += step
        points += line[::-1] if back else line
    return points


def rounded(inset: float, radius: float) -> list[Point]:
    points: list[Point] = []
    for cx, cy, start in ((W - inset - radius, inset + radius, -90), (W - inset - radius, H - inset - radius, 0),
                          (inset + radius, H - inset - radius, 90), (inset + radius, inset + radius, 180)):
        points += [(cx + radius * math.cos(math.radians(a)), cy + radius * math.sin(math.radians(a)))
                   for a in range(start, start + 91, 6)]
    return points


def region(points: list[Point]) -> Image.Image:
    scale = 3
    mask = Image.new("L", (px(W) * scale, px(H) * scale))
    ImageDraw.Draw(mask).polygon([(x * K * scale, y * K * scale) for x, y in points], fill=255)
    return mask.resize((px(W), px(H)), Image.LANCZOS)


def ring(outer: list[Point], inner: list[Point]) -> Image.Image:
    return ImageChops.multiply(region(outer), ImageOps.invert(region(inner)))


def faded(mask: Image.Image, amount: float) -> Image.Image:
    return mask.point(lambda value: min(255, round(value * amount)))


def layer(colour: str | Image.Image, mask: Image.Image) -> Image.Image:
    picture = Image.new("RGBA", mask.size, colour) if isinstance(colour, str) else colour.convert("RGBA")
    picture.putalpha(mask)
    return picture


def grain(strength: float, stretch: tuple[float, float] = (1, 1)) -> Image.Image:
    """Grey noise; stretched it looks like brushed metal."""
    size = (px(W), px(H))
    noise = Image.effect_noise((round(size[0] / stretch[0]), round(size[1] / stretch[1])), strength)
    return noise.resize(size, Image.BICUBIC)


def textured(base: Image.Image, noise: Image.Image, amount: float) -> Image.Image:
    return Image.blend(base, ImageChops.overlay(base, noise.convert("RGB")), amount)


def pen() -> art.Pen:
    return art.Pen(W, H)


def frame(band: Image.Image, mask: Image.Image, outer: list[Point], depth: float = .55) -> Image.Image:
    """Texture cut with the shape of the frame, with volume and its shadow over the content."""
    image = Image.new("RGBA", mask.size)
    inside = region(outer)
    shadow = faded(mask.filter(ImageFilter.GaussianBlur(px(5))), depth)
    image.alpha_composite(layer("#000000", ImageChops.multiply(shadow, inside)))
    image.alpha_composite(layer(band, mask))
    # The band is darker near its edges, as if it were raised.
    core = mask.filter(ImageFilter.GaussianBlur(px(2.6)))
    image.alpha_composite(layer("#000000", ImageChops.multiply(faded(ImageOps.invert(core), .62), mask)))
    return image


# --- Series -----------------------------------------------------------------


def _plate(inset: float, radius: float) -> list[Point]:
    """Rectangle with concave corners, like the frame of an old mirror."""
    edge, points = 1.5, []
    reach = math.sqrt(max(0, radius ** 2 - (inset - edge) ** 2))
    turn = math.degrees(math.atan2(inset - edge, reach))
    for cx, cy, sx, sy in ((edge, edge, 1, 1), (W - edge, edge, -1, 1),
                           (W - edge, H - edge, -1, -1), (edge, H - edge, 1, -1)):
        arc = [math.radians(turn + (90 - 2 * turn) * step / 10) for step in range(11)]
        if sx * sy > 0:
            arc.reverse()
        points += [(cx + sx * radius * math.cos(a), cy + sy * radius * math.sin(a)) for a in arc]
    return points


def rias(theme: look.Theme) -> Image.Image:
    """Velvet of a mansion between golden mouldings, with rubies."""
    size = (px(W), px(H))
    velvet = Image.new("RGB", size, "#4a0d1d")
    tile = art.Pen(40, 40)
    tile.line([(0, 20), (20, 0), (40, 20), (20, 40), (0, 20)], "#ffffff", .8)
    for angle in range(0, 360, 90):
        a = math.radians(angle)
        for side in (-1, 1):
            b = a + side * .75
            tile.line(art.curve((20, 20), (20 + math.cos(b) * 8, 20 + math.sin(b) * 8),
                                (20 + math.cos(a) * 10, 20 + math.sin(a) * 10), 10), "#ffffff", .8)
    motif, cloth = tile.image().getchannel("A"), Image.new("L", size)
    for x in range(0, size[0], motif.width):
        for y in range(0, size[1], motif.height):
            cloth.paste(motif, (x, y))
    velvet.paste(theme.accent, (0, 0), faded(cloth, .5))
    velvet = textured(velvet, grain(46), .5)
    outer, inner = _plate(1.5, 15), _plate(14.5, 28)
    image = frame(velvet, ring(outer, inner), outer)

    gold = pen()
    for path, colour, width in ((outer, "#7a4038", 2.2), (outer, "#e7b3a2", 1.1), (_plate(4.4, 18), "#c98a83", .6),
                                (_plate(11.8, 25.2), "#c98a83", .6), (inner, "#7a4038", 2.2), (inner, "#e7b3a2", 1.1)):
        gold.line([*path, path[0], path[1]], colour, width)
    for side in SIDES:
        for middle in range(CORNER + TILE // 2, length(side) - CORNER, TILE):
            for way in (-1, 1):
                spot = lambda along, depth: at(side, middle + way * along, depth)  # noqa: B023, E731
                gold.line(art.curve(spot(7, 8), spot(18, 2.6), spot(27, 8)), "#e7b3a2", 1.1)
                gold.line(art.curve(spot(27, 8), spot(31, 11.5), spot(25, 11.2)), "#e7b3a2", 1)
                gold.line(art.curve(spot(10, 9.4), spot(17, 13), spot(22, 9)), "#c98a83", .8)
                for along, r in ((35, 1.5), (41, 1.2), (46, .9)):
                    x, y = spot(along, 8)
                    gold.oval(x - r, y - r, x + r, y + r, "#f3cfc2")
            art.ruby(gold, *at(side, middle, 8), 6)
    for cx, cy, sx, sy in ((0, 0, 1, 1), (W, 0, -1, 1), (W, H, -1, -1), (0, H, 1, -1)):
        spot = lambda x, y: (cx + sx * x, cy + sy * y)  # noqa: B023, E731
        for turned in (False, True):
            here = (lambda x, y: spot(y, x)) if turned else spot  # noqa: B023
            gold.line(art.curve(here(19, 15), here(30, 23), here(42, 17)), "#e7b3a2", 1.4)
            gold.line(art.curve(here(42, 17), here(49, 12.5), here(44, 9)), "#e7b3a2", 1.2)
            gold.line(art.curve(here(44, 9), here(39, 8), here(40, 12)), "#e7b3a2", 1)
            gold.line(art.curve(here(24, 18), here(30, 27), here(22, 29)), "#c98a83", 1)
        art.ruby(gold, *spot(16.5, 16.5), 10)
    metal = gold.image()
    image.alpha_composite(ImageChops.multiply(art._bloom(metal.getchannel("A"), "#ff2742", px(4), .55),
                                              layer("#ffffff", region(outer))))
    image.alpha_composite(metal)
    return image


def _torn(rng: random.Random, inset: float, reach: float) -> dict[str, list[tuple[float, float]]]:
    """Depth of a ripped edge along each side; it is always the same where two tiles meet."""
    sides = {}
    for side in SIDES:
        along, wave, line = 0.0, 0.0, []
        while along < length(side):
            knot = min(abs(along - k) for k in range(CORNER, length(side), TILE))
            wave = wave * .7 + rng.uniform(-reach, reach) * .6
            line.append((along, inset + (wave + rng.uniform(-reach, reach) * .45) * min(1, knot / 7)))
            along += rng.uniform(1.6, 5)
        line += [(k, inset) for k in range(CORNER, length(side), TILE)] + [(length(side), inset)]
        sides[side] = sorted(line)
    return sides


def _ripped(sides: dict[str, list[tuple[float, float]]], corner: float, extra: Callable[[], float] = lambda: 0) -> list[Point]:
    points: list[Point] = []
    for side, back in (("top", False), ("right", False), ("bottom", True), ("left", True)):
        line = [at(side, along, depth + extra()) for along, depth in sides[side] if corner <= along <= length(side) - corner]
        points += line[::-1] if back else line
    return points


def riyo(theme: look.Theme) -> Image.Image:
    """Ripped poster on a dirty wall, with spray paint, tape and stitches."""
    rng, size = random.Random(11), (px(W), px(H))
    outer = _ripped(_torn(rng, 3, 2), 7)
    edge = _torn(rng, 12.5, 3)
    inner, fibre = _ripped(edge, 15), _ripped(edge, 17, lambda: rng.uniform(1.6, 5))
    wall = textured(Image.new("RGB", size, "#43372e"), grain(60, (4, 4)), .55)
    wall = textured(wall, grain(40), .4)
    draw = ImageDraw.Draw(wall)
    for _ in range(420):  # scratches
        x, y, a = rng.uniform(0, size[0]), rng.uniform(0, size[1]), rng.uniform(-.5, .5)
        reach = rng.uniform(4, 34)
        draw.line((x, y, x + reach * math.cos(a), y + reach * math.sin(a)), fill=rng.choice(("#2a211b", "#6d5c4d", "#8a7a68")))
    spray = Image.new("L", size)
    dots = ImageDraw.Draw(spray)
    for side in SIDES:
        for start in range(CORNER, length(side) - CORNER, TILE):
            for _ in range(2):
                cx, cy = at(side, start + rng.uniform(26, TILE - 26), rng.uniform(2, 12))
                for _ in range(260):
                    a, r = rng.uniform(0, math.tau), abs(rng.gauss(0, 9))
                    x, y, s = (cx + math.cos(a) * r) * K, (cy + math.sin(a) * r) * K, rng.uniform(.5, 2.4)
                    dots.ellipse((x - s, y - s, x + s, y + s), fill=rng.randrange(120, 256))
    wall.paste(theme.accent, (0, 0), spray.filter(ImageFilter.GaussianBlur(.8)))
    paper = textured(Image.new("RGB", size, "#dccfb9"), grain(50), .5)
    image = Image.new("RGBA", size)
    image.alpha_composite(frame(paper, ring(outer, fibre), outer, .6))
    image.alpha_composite(layer(wall, ring(outer, inner)))

    ink = pen()
    chalk, green = "#e9dfcd", art.mix(theme.accent, "#ffffff", .25)
    for side in SIDES:
        for order, start in enumerate(range(CORNER, length(side) - CORNER, TILE)):
            spot = lambda along, depth: at(side, start + along, depth)  # noqa: B023, E731
            if (order + SIDES.index(side)) % 2:  # stitched crack
                crack = [spot(18 + n * 7, 7.4 + (1.6 if n % 2 else -1.2)) for n in range(13)]
                ink.line(crack, "#17110f", 1.8)
                for n in range(12):
                    a, b = spot(20 + n * 7, 3.6), spot(23.5 + n * 7, 11.2)
                    ink.line([a, b], "#17110f", 2.6)
                    ink.line([a, b], chalk, 1.3)
            else:  # tags painted by hand
                for along, colour in ((22, chalk), (36, chalk), (50, green)):
                    ink.line([spot(along, 3.6), spot(along + 7.5, 11)], colour, 1.7)
                    ink.line([spot(along + 8, 4), spot(along - .5, 10.6)], colour, 1.7)
                ink.line([spot(66, 9), spot(84, 6.6), spot(100, 7.6)], green, 1.9)
                ink.line([spot(93, 3.4), spot(101, 7.6), spot(92, 11.4)], green, 1.9)
    image.alpha_composite(ink.image())
    splash = art.stain(px(62), px(45), theme.accent)
    for picture, x, y in ((splash, W - 57, -7), (ImageOps.mirror(splash), -7, H - 41)):
        _over(image, picture, x, y, region(outer))
    for x, y, turn in ((3, 6, 42), (W - 45, H - 28, 42)):  # masking tape
        tape = textured(Image.new("RGB", (px(44), px(15)), "#d9c58f"), Image.effect_noise((px(44), px(15)), 40), .6)
        rough = Image.new("L", tape.size, 225)
        teeth = ImageDraw.Draw(rough)
        for row in range(0, tape.height, 5):
            teeth.polygon([(0, row), (5, row + 2), (0, row + 5)], fill=0)
            teeth.polygon([(tape.width, row), (tape.width - 5, row + 2), (tape.width, row + 5)], fill=0)
        strip = tape.convert("RGBA")
        strip.putalpha(rough)
        strip = strip.rotate(turn, Image.BICUBIC, expand=True)
        _over(image, layer("#000000", faded(strip.getchannel("A").filter(ImageFilter.GaussianBlur(4)), .5)), x + 1, y - 8, None)
        _over(image, strip, x, y - 10, None)
    return image


def _over(image: Image.Image, picture: Image.Image, x: float, y: float, limit: Image.Image | None) -> None:
    """Place a picture on the frame, inside `limit` when it is given."""
    sheet = Image.new("RGBA", image.size)
    sheet.paste(picture, (px(x), px(y)))
    if limit:
        sheet.putalpha(ImageChops.multiply(sheet.getchannel("A"), limit))
    image.alpha_composite(sheet)


def _cut(inset: float, corner: float) -> list[Point]:
    """Rectangle with two cut corners, as the interfaces of Night City."""
    small = 3
    return [(inset + corner, inset), (W - inset - small, inset), (W - inset, inset + small),
            (W - inset, H - inset - corner), (W - inset - corner, H - inset), (inset + small, H - inset),
            (inset, H - inset - small), (inset, inset + corner)]


def rebecca(theme: look.Theme) -> Image.Image:
    """Warning tape with chipped paint, shot through."""
    rng, size = random.Random(2077), (px(W), px(H))
    outer, inner = _cut(1.2, 20), _cut(14, 12.5)
    paint = Image.new("RGB", (size[0] * 2, size[1] * 2), theme.accent)
    draw, step = ImageDraw.Draw(paint), 12 * K * 2
    for index in range(-2, round((W + H) / 12) + 2, 2):
        x = index * step
        draw.polygon([(x, 0), (x + step, 0), (x + step - paint.height, paint.height), (x - paint.height, paint.height)], fill="#161513")
    paint = textured(paint.resize(size, Image.LANCZOS), grain(52, (2, 2)), .55)
    chips = ImageDraw.Draw(paint)
    for _ in range(3400):
        x, y, r = rng.uniform(0, size[0]), rng.uniform(0, size[1]), rng.uniform(.5, 3.4)
        chips.polygon([(x + r * rng.uniform(.4, 1.6) * math.cos(a), y + r * math.sin(a)) for a in (0, 1.1, 2.3, 3.4, 4.8)],
                      fill=rng.choice(("#3a3833", "#8d7d2a", "#1d1c1a", "#5b5444")))
    for _ in range(160):
        x, y, reach = rng.uniform(0, size[0]), rng.uniform(0, size[1]), rng.uniform(8, 46)
        chips.line((x, y, x + reach, y + rng.uniform(-6, 6)), fill=rng.choice(("#2a2824", "#cbbf8a")))
    image = frame(paint, ring(outer, inner), outer, .5)
    metal = pen()
    for path, width in ((outer, 3.4), (inner, 2.6)):
        metal.line([*path, path[0], path[1]], "#141414", width)
    metal.line([*_cut(2.6, 19.4)[:3]], "#5a574e", .7)
    for side in SIDES:  # black plates screwed to the tape
        for order, start in enumerate(range(CORNER, length(side) - CORNER, TILE)):
            if (order + SIDES.index(side)) % 2 == 0:
                continue
            spot = lambda along, depth: at(side, start + along, depth)  # noqa: B023, E731
            metal.shape([spot(30, 2.6), spot(96, 2.6), spot(90, 13), spot(24, 13)], "#1b1a18", "#3b3934", .8)
            for along in (32, 88):
                x, y = spot(along, 7.8)
                metal.oval(x - 1.7, y - 1.7, x + 1.7, y + 1.7, "#8b8778", "#0d0d0c", .6)
            for n in range(5):
                metal.shape([spot(43 + n * 7, 5), spot(47 + n * 7, 5), spot(44.6 + n * 7, 10.6), spot(40.6 + n * 7, 10.6)], theme.accent)
    image.alpha_composite(metal.image())
    for name, diameter, x, y in (("hole1", 33, W - 25, 24), ("hole3", 19, W - 50, 11), ("hole2", 26, 19, H - 24), ("hole3", 15, 44, H - 9)):
        hole = art.prop(name, px(diameter))
        cast = layer("#000000", faded(hole.getchannel("A").filter(ImageFilter.GaussianBlur(6)), .5))
        _over(image, cast, x - diameter / 2 + 1, y - diameter / 2 + 1.6, None)
        _over(image, hole, x - diameter / 2, y - diameter / 2, None)
    return image


def _skull(ink: art.Pen, x: float, y: float, k: float) -> None:
    """Mask of the academy: round eyes and three fangs."""
    p = lambda a, b: (x + (a - 11) * k, y + (b - 10) * k)  # noqa: E731
    ink.shape([*art.curve(p(1, 10), p(1, 0), p(11, 0), 14), *art.curve(p(11, 0), p(21, 0), p(21, 10), 14),
               p(20, 13.5), p(18.4, 20), p(14.8, 14.6), p(11, 22), p(7.2, 14.6), p(3.6, 20), p(2, 13.5)],
              "#f6f2e9", "#120d0c", 1.7 * k)
    for cx, cy, r in ((6.2, 8, 3.2), (15.8, 8, 3.2), (11, 12, 1.7)):
        ink.oval(*p(cx - r, cy - r), *p(cx + r, cy + r), "#120d0c")


def maka(theme: look.Theme) -> Image.Image:
    """Blade of the scythe: black and red steel divided by a zigzag."""
    size = (px(W), px(H))
    outer, inner = rounded(1.4, 9), rounded(15, 4)
    teeth = around(lambda _, along: 4.4 if round(along / 6) % 2 else 10.8, 6, 12)
    steel = grain(70, (26, 1))
    black = textured(Image.new("RGB", size, "#262329"), steel, .55)
    red = textured(Image.new("RGB", size, "#c4261d"), steel, .4)
    black.paste(red, (0, 0), region(teeth))
    image = frame(black, ring(outer, inner), outer, .6)
    ink = pen()
    ink.line([*teeth, teeth[0], teeth[1]], "#0d0a0b", 1.5)
    shine = around(lambda _, along: 5.6 if round(along / 6) % 2 else 12, 6, 12)
    ink.line([*shine, shine[0], shine[1]], "#ff7a63", .6)
    for path, colour, width in ((outer, "#0d0a0b", 2.6), (rounded(2.8, 7.6), "#77727c", .7), (inner, "#0d0a0b", 3.4), (inner, "#e8edf0", 1.8)):
        ink.line([*path, path[0], path[1]], colour, width)
    for x, y in ((W - 14, 14), (14, H - 14)):
        ink.oval(x - 8.5, y - 8.5, x + 8.5, y + 8.5, "#8f959c", "#0d0a0b", 1.6)
        ink.oval(x - 6, y - 6.4, x + 5.4, y + 5, "#d3d9de")
        ink.oval(x - 4.4, y - 4.4, x + 4.4, y + 4.4, "#5a6068", "#23262a", .8)
        ink.line([(x - 3, y + 2.4), (x + 3, y - 2.4)], "#1c1f22", 1.6)
    _skull(ink, 17, 16, 1.18)
    _skull(ink, W - 17, H - 17, 1.18)
    drawing = ink.image()
    image.alpha_composite(layer("#000000", faded(drawing.getchannel("A").filter(ImageFilter.GaussianBlur(5)), .35)))
    image.alpha_composite(drawing)
    return image


def schooldays(theme: look.Theme) -> Image.Image:
    """Border of an old photograph with blood running down."""
    rng, size = random.Random(5), (px(W), px(H))
    scallop = lambda _, along: 1.4 + 2.2 * abs(math.sin(along * math.pi / 10))  # noqa: E731
    outer, inner = around(scallop, 1, 4), rounded(14, 2.5)
    paper = textured(Image.new("RGB", size, "#f8eedd"), grain(38, (2, 2)), .6)
    aged = Image.new("L", size)
    draw = ImageDraw.Draw(aged)
    for _ in range(70):
        x, y, r = rng.uniform(0, size[0]), rng.uniform(0, size[1]), rng.uniform(8, 46)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=rng.randrange(30, 90))
    paper.paste("#c79a68", (0, 0), aged.filter(ImageFilter.GaussianBlur(14)))
    image = frame(paper, ring(outer, inner), outer, .6)
    ink = pen()
    for path, colour, width in ((inner, "#6f1420", 1.6), (rounded(11.2, 4), art.mix(theme.accent, "#f8eedd", .45), .7)):
        ink.line([*path, path[0], path[1]], colour, width)
    image.alpha_composite(ink.image())
    limit = region(outer)
    drips = art.prop("drips", px(36))
    for picture, x, y in ((drips, CORNER + 14, -1), (ImageOps.mirror(drips).resize((px(30), px(26))), CORNER + TILE * 2 + 58, -1),
                          (art.prop("drip", px(30)), CORNER + TILE + 70, -1), (art.prop("drip", px(20)), CORNER + TILE + 82, -1)):
        _over(image, picture, x, y, limit)
    stain = art.stain(px(66), px(48))
    for picture, x, y in ((stain, W - 58, H - 42), (ImageOps.mirror(stain).resize((px(54), px(39))), -4, -6)):
        _over(image, picture, x, y, limit)
    drops = pen()
    for side in SIDES:
        for start in range(CORNER, length(side) - CORNER, TILE):
            for _ in range(7):
                x, y = at(side, start + rng.uniform(10, TILE - 10), rng.uniform(3, 12))
                r = rng.choice((.5, .7, 1, 1.6, 2.2))
                drops.oval(x - r, y - r * rng.uniform(.8, 1.3), x + r, y + r, rng.choice(("#a50d16", "#7c0a10", "#c3202a")))
    image.alpha_composite(ImageChops.multiply(drops.image(), layer("#ffffff", limit)))
    return image


def lain(theme: look.Theme) -> Image.Image:
    """Border of a terminal that loses the signal."""
    rng, size = random.Random(13), (px(W), px(H))
    outer, inner = rounded(1.4, 4), rounded(14, 1.5)
    noise = ImageOps.colorize(grain(95, (2, 1.4)), "#000b10", "#2f97a0", "#00222b")
    draw = ImageDraw.Draw(noise)
    for y in range(0, size[1], 6):
        draw.rectangle((0, y, size[0], y + 1), fill="#000a0e")
    image = frame(noise, ring(outer, inner), outer, .5)
    ink = pen()
    for path, colour, width in ((outer, theme.accent, 1.3), (inner, theme.accent, 1.3), (rounded(4.2, 2.4), "#1b6b70", .6), (rounded(11.2, 2), "#1b6b70", .6)):
        ink.line([*path, path[0], path[1]], colour, width)
    image.alpha_composite(ink.image())
    font = ImageFont.truetype(str(FONT), px(8.4))
    letters = ImageDraw.Draw(image)
    for text, x, y, colour in (("[ lain@navi ]", CORNER + 8, 7.6, "#f4f1e4"), ("layer:07", CORNER + TILE + 34, 7.6, "#f2e800"),
                               ("[ wired ]", CORNER + TILE * 2 + 36, 7.6, theme.accent), ("protocol 7", CORNER + 30, H - 7.8, theme.accent),
                               ("close the world_", CORNER + TILE + 18, H - 7.8, "#f4f1e4"), ("0x7F 0xE1", CORNER + TILE * 2 + 30, H - 7.8, "#ff8a1f")):
        box = letters.textbbox((px(x), px(y)), text, font=font, anchor="lm")
        letters.rectangle((box[0] - 8, px(y - 5.6), box[2] + 8, px(y + 5.6)), fill="#001a21")
        letters.text((px(x), px(y)), text, font=font, fill=colour, anchor="lm")
    limit = region(outer)
    for _ in range(26):  # slices out of place, with the colours apart
        y, tall = rng.randrange(0, H - 8), rng.uniform(1.2, 5)
        if any(abs(y - k) < 7 or abs(y + tall - k) < 7 for k in range(CORNER, H, TILE)):
            continue
        area = (0, px(y), size[0], px(y + tall))
        piece, move = image.crop(area), px(rng.choice((-6, -4, -3, 3, 4, 6)))
        red, green, blue, alpha = ImageChops.offset(piece, move, 0).split()
        apart = px(1.6)
        split = Image.merge("RGBA", (ImageChops.offset(red, apart, 0), green, ImageChops.offset(blue, -apart, 0),
                                     ImageChops.lighter(alpha, ImageChops.offset(alpha, apart, 0))))
        image.paste((0, 0, 0, 0), area)
        image.paste(split, area[:2])
    image.putalpha(ImageChops.multiply(image.getchannel("A"), limit))
    return image


FRAMES = {"rias": rias, "riyo": riyo, "rebecca": rebecca, "maka": maka, "schooldays": schooldays, "lain": lain}
