"""Exports the art of the desktop editions for the Android app.

Usage: python tools/mobile_assets.py [edition ...]

Everything is measured in units of a 480-wide screen and drawn at K pixels per unit.
"""

from __future__ import annotations

import math
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps  # noqa: E402

import widget_frames  # noqa: E402
from desktop import art  # noqa: E402
from desktop import theme as look  # noqa: E402

RES = ROOT / "android/app/src/main/res"
OUT = ROOT / "android/app/src/main/assets/art"
K = 2.5
WIDTH = 480
RISE = 310  # room above the panel for the objects that leave it
PANEL = 800  # height of the panel itself
HERO = 460  # height of the artwork
# Zoom, top of the crop and horizontal centre of each artwork.
CROPS = {"rias": (1.75, 0, None), "riyo": (1, 0, None), "rebecca": (1.12, .06, None),
         "maka": (1.7, .02, .6), "schooldays": (1.04, 0, None)}
# What is exported of each panel (first and last row) and of each decoration of the lower edge (left,
# top, right and bottom), in units. The app paints the rest: a whole panel takes 13 MB of memory.
PANEL_ROWS = {"rias": (254, 482), "riyo": (278, 332), "rebecca": (258, 358), "maka": (18, 352),
              "schooldays": (102, 374)}
FOOT_AREA = {"rias": (0, 16, 280, 268), "riyo": (252, 98, 480, 268), "schooldays": (0, 180, 86, 268),
             "lain": (0, 274, 344, 640)}


def px(value: float) -> int:
    return round(value * K)


class HiPen(art.Pen):
    """Same strokes as the desktop, delivered at K pixels per unit."""

    SCALE = 6

    def image(self) -> Image.Image:
        return self.layer.resize((px(self.size[0]), px(self.size[1])), Image.LANCZOS)


art.Pen = HiPen


def prop(name: str, height: float, turn: float = 0) -> Image.Image:
    return art.prop(name, height * K, turn)


def dim(alpha: Image.Image, amount: float) -> Image.Image:
    return alpha.point(lambda value: min(255, round(value * amount)))


def cut(picture: Image.Image, left: float, top: float, right: float, bottom: float) -> Image.Image:
    return picture.crop((px(left), px(top), px(right), px(bottom)))


class Board:
    """Transparent picture where everything is placed in units."""

    def __init__(self, width: float, height: float) -> None:
        self.image = Image.new("RGBA", (px(width), px(height)))

    def put(self, picture: Image.Image, x: float, y: float, shadow: float = 0) -> None:
        for layer, dx, dy in (((self._cast(picture, shadow), 5 - 24, 8 - 24),) if shadow else ()) + (
                (picture.convert("RGBA"), 0, 0),):
            sheet = Image.new("RGBA", self.image.size)
            sheet.paste(layer, (px(x + dx), px(y + dy)))
            self.image.alpha_composite(sheet)

    @staticmethod
    def _cast(picture: Image.Image, strength: float) -> Image.Image:
        room = px(24)
        alpha = Image.new("L", (picture.width + room * 2, picture.height + room * 2))
        alpha.paste(picture.getchannel("A"), (room, room))
        cast = Image.new("RGBA", alpha.size, "#000000")
        cast.putalpha(dim(alpha.filter(ImageFilter.GaussianBlur(px(7))), strength))
        return cast

    def sheet(self, top: list[tuple[float, float]], fill: str | Image.Image,
              shadow: float = .6) -> None:
        """Panel that goes from an irregular border down to the bottom."""
        width, height = self.image.size
        mask = Image.new("L", (width * 2, height * 2))
        ImageDraw.Draw(mask).polygon([(0, height * 2), *[(x * K * 2, y * K * 2) for x, y in top],
                                      (width * 2, height * 2)], fill=255)
        mask = mask.resize((width, height), Image.LANCZOS)
        if shadow:
            dark = Image.new("RGBA", self.image.size, "#000000")
            dark.putalpha(dim(mask.filter(ImageFilter.GaussianBlur(px(12))), shadow))
            self.image.alpha_composite(dark)
        body = (fill if isinstance(fill, Image.Image) else Image.new("RGB", mask.size, fill)).copy()
        body.putalpha(mask)
        self.image.alpha_composite(body)


# --- Panels -----------------------------------------------------------------


def damask_tile() -> Image.Image:
    size, c = 46, 23
    pen = HiPen(size, size)
    pen.line([(0, c), (c, 0), (size, c), (c, size), (0, c)], "#ffffff", .7)
    for angle in range(0, 360, 90):
        a = math.radians(angle)
        tip = (c + math.cos(a) * 11, c + math.sin(a) * 11)
        for side in (-1, 1):
            b = a + side * .75
            pen.line(art.curve((c, c), (c + math.cos(b) * 9, c + math.sin(b) * 9), tip, 10),
                     "#ffffff", .7)
    return pen.image().getchannel("A")


def damask(width: int, height: int) -> Image.Image:
    tile, cloth = damask_tile(), Image.new("L", (width, height))
    for x in range(0, width, tile.width):
        for y in range(0, height, tile.height):
            cloth.paste(tile, (x, y))
    return cloth


def rias(board: Board, theme: look.Theme) -> None:
    y, size = RISE, board.image.size
    waist = art.curve((26, 0), (-26, WIDTH / 2), (26, WIDTH), 80)  # depth, position
    velvet = Image.composite(Image.new("RGB", size, "#0b0407"), Image.new("RGB", size, "#2f0b17"),
                             Image.linear_gradient("L").resize(size))
    velvet.paste(theme.accent, (0, 0), dim(damask(*size), .1))
    reach = size[0]
    light = ImageOps.invert(Image.radial_gradient("L")).resize((reach * 2, reach))
    velvet.paste(theme.accent, (-reach // 2, px(y) - reach // 2),
                 light.point(lambda value: max(0, value - 74) * 62 // 181))
    board.sheet([(along, y + depth) for depth, along in waist], velvet, .8)

    pen, middle = HiPen(230, WIDTH), 115
    local = [(depth + middle, along) for depth, along in waist]
    swell = [3.4 * math.sin(math.pi * index / 80) + .7 for index in range(81)]
    pen.shape([(a - w * .5, b) for (a, b), w in zip(local, swell)]
              + [(a + w * .5, b) for (a, b), w in zip(local[::-1], swell[::-1])], theme.accent)
    pen.line([(a + 8, b) for a, b in local], "#c98a83", .9)
    pen.line([(a + 11, b) for a, b in local], "#5d2029", .8)
    cx, cy = local[40]
    for up in (-1, 1):
        for side in (-1, 1):  # the wings are smaller towards the title
            art._wing(pen, cx, cy - up * 7, .62 if side > 0 else 1, up, side)
    for index in (9, 24, 56, 71):
        a, b = local[index]
        way = 1 if index > 40 else -1
        for side in (-1, 1):
            pen.line(art.curve((a, b), (a + side * 15, b + way * 6), (a + side * 14, b + way * 21))
                     + art.curve((a + side * 14, b + way * 21), (a + side * 9, b + way * 29),
                                 (a + side * 6, b + way * 20)), "#e07680", 1.1)
        art.ruby(pen, a, b, 6)
    art.ruby(pen, cx, cy, 15)
    border = pen.image()
    bloom = art._bloom(border.getchannel("A"), "#ff2742", px(9), .75)
    for picture in (bloom, border):
        board.put(picture.rotate(-90, expand=True), 0, y - middle)


def riyo(board: Board, theme: look.Theme) -> None:
    rng, x, wave = random.Random(7), 0.0, 0.0
    torn, fibre = [], []
    while x < WIDTH + 10:
        wave = wave * .72 + rng.uniform(-7, 7)
        jag, y = rng.uniform(-3, 3), RISE + 8 + wave
        torn.append((x, y + jag))
        fibre.append((x + rng.uniform(-2, 2), y + jag - rng.uniform(3, 10)))
        x += rng.uniform(3, 9)
    fibre[0], torn[0] = (0, fibre[0][1]), (0, torn[0][1])
    board.sheet(fibre, "#d8cdb9")
    board.sheet(torn, theme.sheet, 0)


def rebecca(board: Board, theme: look.Theme) -> None:
    y = RISE
    border = [(0, y - 26), (66, y - 26), (92, y), (330, y), (344, y + 14), (WIDTH, y + 14)]
    board.sheet(border, theme.sheet)
    pen = HiPen(WIDTH, 60)
    pen.line([(a, b - y + 36) for a, b in border], "#141414", 7)
    board.put(pen.image(), 0, y - 36)
    board.put(art._hazard(170, 12, theme.accent, 11), 118, y - 5)
    for name, size, x, dy in (("hole1", 42, 380, 10), ("hole2", 30, 425, -14), ("hole3", 34, 343, -8)):
        board.put(prop(name, size), x, y - size / 2 + dy, .35)


def maka(board: Board, theme: look.Theme) -> None:
    y, scale = RISE, .752
    board.sheet([(0, y), (WIDTH, y)], theme.sheet)
    picture = prop("scythe", 190 * scale)
    shaft = picture.crop((0, picture.height - 2, px(80 * scale), picture.height - 1))
    whole = Image.new("RGBA", (picture.width, px(WIDTH)))
    whole.paste(shaft.resize((shaft.width, whole.height), Image.NEAREST), (0, 0))
    whole.paste((0, 0, 0, 0), (0, 0, picture.width, picture.height))
    whole.paste(picture, (0, 0))
    board.put(whole.rotate(90, expand=True), 0, y + 40 * scale - whole.width / K, .65)


def schooldays(board: Board, theme: look.Theme) -> None:
    y = RISE
    board.sheet([(0, y), (WIDTH, y)], theme.sheet, .5)
    draw = ImageDraw.Draw(board.image)
    rule, margin = art.mix(theme.sheet, "#9db3d6", .24), art.mix(theme.sheet, theme.accent, .4)
    for line in range(y + 34, y + PANEL, 27):  # ruled notebook page
        draw.rectangle((0, px(line), board.image.width, px(line) + 1), fill=rule)
    draw.rectangle((px(WIDTH - 13), px(y), px(WIDTH - 13) + 1, board.image.height), fill=margin)
    knife = prop("knife", 236, -20)
    tip = Image.new("L", knife.size, 255)  # the end of the blade is inside the page
    ImageDraw.Draw(tip).rectangle((0, knife.height - px(30), *knife.size), fill=0)
    knife.putalpha(ImageChops.multiply(knife.getchannel("A"), tip))
    board.put(knife, 26, y - knife.height / K + 30, .47)
    board.put(prop("drips", 26), 34, y - 1)


PANELS = {"rias": rias, "riyo": riyo, "rebecca": rebecca, "maka": maka, "schooldays": schooldays}


# --- Pieces -----------------------------------------------------------------


def hero(key: str) -> Image.Image:
    zoom, top, focus = CROPS[key]
    picture, height = look.artwork(key), px(HERO * zoom)
    picture = picture.resize((round(picture.width * height / picture.height), height), Image.LANCZOS)
    left = round((focus or look.THEMES[key].focus_x) * picture.width - px(WIDTH) / 2)
    left = max(0, min(left, picture.width - px(WIDTH)))
    return picture.crop((left, round(height * top), left + px(WIDTH), round(height * top) + px(HERO)))


def circle(size: float) -> Image.Image:
    """Gremory magic circle lit from inside."""
    shape = art.emblem(px(size))
    image = art._bloom(shape, "#d3213a", px(5), .8)
    image.alpha_composite(art._bloom(shape, "#ff5868", .3, .95))
    return image


def foot(key: str, theme: look.Theme) -> Image.Image | None:
    """Decoration of the lower edge of the screen."""
    board = Board(WIDTH, 268)
    if key == "rias":
        shape = art.emblem(px(460))
        for colour, alpha in (("#ff3148", dim(shape.filter(ImageFilter.GaussianBlur(px(6))), .16)),
                              ("#ff5e6c", dim(shape, .18))):
            layer = Image.new("RGBA", shape.size, colour)
            layer.putalpha(alpha)
            board.put(layer, -168, 0)
    elif key == "riyo":
        board.put(art.stain(px(300), px(217), art.mix(theme.sheet, theme.accent, .2)), 250, 98)
    elif key == "schooldays":
        board.put(art.stain(px(170), px(123), flip=True), -70, 180)
    elif key == "lain":
        board = Board(WIDTH, 640)
        picture = look.artwork("lain")
        picture = picture.resize((round(picture.width * px(640) / picture.height), px(640)),
                                 Image.LANCZOS)
        light = Image.new("RGB", board.image.size)
        light.paste(picture, (px(-70), 0))
        light = Image.blend(Image.new("RGB", light.size), light, .28)
        board.image = ImageChops.add(Image.new("RGB", light.size, theme.sheet), light)
        fade = Image.new("L", light.size, 255)
        fade.paste(Image.linear_gradient("L").resize((light.width, px(60))), (0, 0))
        board.image.putalpha(fade)
    else:
        return None
    return cut(board.image, *FOOT_AREA[key])


def title(key: str, theme: look.Theme) -> Image.Image:
    text, board = "Descargador universal", Board(340, 60)
    if key == "rias":
        font = ImageFont.truetype("palab.ttf", px(28) * 2)
        room, box = px(15) * 2, font.getbbox(text)
        shape = Image.new("L", (round(box[2] - box[0]) + room * 2, round(box[3] - box[1]) + room * 2))
        ImageDraw.Draw(shape).text((room - box[0], room - box[1]), text, font=font, fill=255)
        shape = shape.resize((shape.width // 2, shape.height // 2), Image.LANCZOS)
        face = Image.composite(Image.new("RGB", shape.size, "#ff5263"),
                               Image.new("RGB", shape.size, "#fff3ee"),
                               Image.linear_gradient("L").resize(shape.size))
        face.putalpha(shape)
        glow = art._bloom(shape, theme.accent, px(4), 1.3)
        glow.alpha_composite(face)
        board.put(glow, 0, 0)
        return board.image
    font = ImageFont.truetype("bahnschrift.ttf", px(25))
    font.set_variation_by_name("Bold")
    ImageDraw.Draw(board.image).text((px(15), px(22)), text, font=font, fill=theme.text, anchor="lm")
    width = round(font.getlength(text) / K)
    if key == "schooldays":
        mark = Image.new("RGBA", (px(width + 8), px(34)))
        ImageDraw.Draw(mark).rectangle((0, px(2), px(width + 1), px(3.4)), fill="#7c0a10")
        mark.alpha_composite(prop("drips", 30).resize((px(112), px(30)), Image.LANCZOS),
                             (px(width - 110), px(2)))
    else:
        mark = art.title_mark(key, width, theme)
    board.put(mark, 15, 36)
    return board.image


def divider(key: str, theme: look.Theme) -> Image.Image:
    if key != "rias":
        return art.divider(theme, 300)
    pen = HiPen(300, 14)
    pen.shape(art.curve((13, 7), (21, 1.5), (32, 7)) + art.curve((32, 7), (21, 12.5), (13, 7)),
              art.mix(theme.sheet, theme.accent, .3), "#c98a83", .9)
    art.ruby(pen, 7, 7, 6)
    image = pen.image()
    thread = Image.new("RGBA", (px(268), 3), "#ff6a76")
    thread.putalpha(ImageOps.invert(Image.linear_gradient("L").rotate(90)).resize(thread.size))
    image.alpha_composite(thread, (px(32), px(7) - 1))
    return image


def mark(key: str, fill: str | None, line: str) -> Image.Image:
    """Icon of an option; the chosen one is lit from above, as on the desktop."""
    pen = HiPen(19, 19)
    art.ICONS[key](pen, 19, fill, line)
    image = pen.image().resize((76, 76), Image.LANCZOS)
    if fill and key in ("rias", "maka", "schooldays"):
        shade = ImageOps.invert(Image.linear_gradient("L").resize(image.size)).convert("RGB")
        lit = Image.blend(image.convert("RGB"), shade, .2)
        lit.putalpha(image.getchannel("A"))
        return lit
    return image


def backdrop(key: str, theme: look.Theme) -> Image.Image:
    size = 176
    if key == "maka":
        return prop("moon", size)
    if key == "rias":
        return circle(size)
    if key == "rebecca":
        board = Board(size * 1.7, size)
        board.put(art._hazard(round(size * 1.7), 35, theme.accent, 17), 0, size - 35)
        code = art._barcode(88, 25, "#141414").resize((px(88), px(25)), Image.NEAREST)
        board.put(code, 0, size - 65)
        return cut(board.image, 0, 110, size * 1.7, size)
    return art.stain(px(size * 1.38), px(size), theme.accent if key == "riyo" else None)


def splash(key: str, theme: look.Theme) -> Image.Image:
    """Object of the series for the loading screen."""
    board = Board(400, 400)
    centre = lambda picture, dy=0, shadow=0.0: board.put(  # noqa: E731
        picture, 200 - picture.width / K / 2, 200 - picture.height / K / 2 + dy, shadow)
    if key == "rias":
        centre(circle(330))
    elif key == "riyo":
        centre(art.stain(px(390), px(282), theme.accent))
        centre(prop("ripper", 330, -14), 0, .5)
    elif key == "rebecca":
        board.put(art._hazard(400, 44, theme.accent, 21), 0, 178)
        for name, size, x, y in (("hole1", 150, 120, 125), ("hole2", 84, 40, 70), ("hole3", 100, 270, 215),
                                 ("hole2", 60, 300, 100)):
            board.put(prop(name, size), x, y, .4)
    elif key == "maka":
        centre(prop("moon", 320))
    elif key == "schooldays":
        centre(art.stain(px(380), px(275)))
        centre(prop("knife", 380, 38), 0, .45)
    else:
        frame = look.Film().frame(0)
        centre(frame.resize((px(300) * frame.width // frame.height, px(300)), Image.LANCZOS))
    return board.image


# --- Launcher icons ---------------------------------------------------------

# Centre and width of the face in the artwork, as fractions of its width and height.
FACES: dict[str, tuple[float, float, float]] = {
    "rias": (.313, .27, .30), "riyo": (.445, .47, .74), "rebecca": (.47, .45, .50),
    "maka": (.645, .32, .30), "schooldays": (.80, .33, .44), "lain": (.5, .5, 1),
}


def launcher(key: str, theme: look.Theme) -> Image.Image:
    """Full square of an adaptive icon: the launcher shows its central two thirds."""
    size = 432
    if key == "lain":
        picture = look.Film().frame(0)
        x, y, side = .54, .5, picture.height
    else:
        picture = look.artwork(key)
        x, y, share = FACES[key]
        side = picture.height * share
    outer = side * 1.5 if key != "lain" else side * 1.12
    left, top = x * picture.width - outer / 2, y * picture.height - outer / 2
    square = picture.transform((size, size), Image.EXTENT,
                               (left, top, left + outer, top + outer), Image.BICUBIC)
    image = square.convert("RGBA")
    # A band with the colour of the edition and a white arrow: it downloads.
    pen = art.Pen.__mro__[1](size, size)
    low = 268
    pen.shape([(0, low + 44), (size, low), (size, size), (0, size)], theme.accent)
    pen.line([(0, low + 44), (size, low)], art.mix(theme.accent, "#ffffff", .55), 5)
    ink = theme.on_accent
    pen.shape([(206, 306), (226, 306), (226, 326), (243, 326), (216, 353), (189, 326), (206, 326)], ink)
    image.alpha_composite(pen.image())
    return image


def save(picture: Image.Image, name: str, quality: int = 90) -> None:
    picture.save(OUT / f"{name}.webp", quality=quality, method=4)


def animation(key: str) -> None:
    """Character of the widget. A launcher only animates lists of drawables inside a progress bar."""
    if key == "lain":
        film, count, period = look.Film(), 12, 260
        frames = [film.frame(number).resize((162, 175), Image.LANCZOS)
                  for number in range(0, len(film), len(film) // count)]
    else:
        name, count, _ = look.FIGURES[key]
        frames, period = look.strip_frames(name, count), 140
    kind = "webp" if key == "lain" else "png"
    for number, frame in enumerate(frames):
        frame.save(RES / "drawable-nodpi" / f"figure_{key}_{number}.{kind}", quality=86, optimize=True)
    smooth = str(key == "lain").lower()
    items = "\n".join(
        f'    <item android:duration="{period}"><bitmap android:src="@drawable/figure_{key}_{number}" '
        f'android:filter="{smooth}" android:gravity="fill" /></item>' for number in range(count))
    space = 'xmlns:android="http://schemas.android.com/apk/res/android"'
    (RES / "drawable").mkdir(exist_ok=True)
    (RES / "layout").mkdir(exist_ok=True)
    (RES / "drawable" / f"figure_{key}.xml").write_text(
        f'<animation-list {space} android:oneshot="false">\n{items}\n</animation-list>\n', "utf-8", newline="\n")
    (RES / "layout" / f"figure_{key}.xml").write_text(
        f'<ProgressBar {space}\n    android:layout_width="match_parent" android:layout_height="match_parent"\n'
        f'    android:indeterminateDrawable="@drawable/figure_{key}" android:indeterminateOnly="true" />\n',
        "utf-8", newline="\n")


def glitch() -> Image.Image:
    """Half of the frames of Lain, in rows of six: some graphics chips do not take very wide pictures."""
    film = look.Film()
    width, height = film.frame(0).size
    sheet = Image.new("RGB", (width * 6, height * 4))
    for place in range(24):
        sheet.paste(film.frame(place * 2), (place % 6 * width, place // 6 * height))
    return sheet


def export(key: str) -> None:
    theme = look.THEMES[key]
    if key in PANELS:
        board = Board(WIDTH, RISE + PANEL)
        PANELS[key](board, theme)
        save(cut(board.image, 0, PANEL_ROWS[key][0], WIDTH, PANEL_ROWS[key][1]), f"panel_{key}")
        if key == "rias":
            tile = damask_tile()
            pattern = Image.new("RGBA", tile.size, theme.accent)
            pattern.putalpha(dim(tile, .1))
            pattern.save(OUT / "damask.webp", lossless=True, exact=True)
        save(hero(key), f"hero_{key}", 88)
        save(title(key, theme), f"title_{key}")
        save(divider(key, theme), f"divider_{key}")
        save(backdrop(key, theme), f"backdrop_{key}")
        colour = "#ffc2b8" if key == "rias" else theme.accent
        edge = art.INK if key == "rebecca" else art.mix(colour, theme.text, .3)
        save(mark(key, colour, edge), f"mark_{key}_on", 95)
        save(mark(key, None, art.mix(theme.sheet, theme.text, .55)), f"mark_{key}_off", 95)
        name = look.FIGURES[key][0]
        shutil.copyfile(art.ASSETS / "sprites" / f"{name}.png", OUT / f"figure_{key}.png")
    else:
        save(glitch(), "glitch_lain")
    picture = foot(key, theme)
    if picture:
        save(picture, f"foot_{key}")
    save(splash(key, theme), f"splash_{key}")
    save(widget_frames.FRAMES[key](theme), f"frame_{key}")
    animation(key)
    shutil.copyfile(art.ASSETS / "sprites" / f"{key}.png", OUT / f"sprite_{key}.png")
    launcher(key, theme).convert("RGB").save(RES / "drawable-nodpi" / f"face_{key}.webp", quality=92)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (RES / "drawable-nodpi").mkdir(parents=True, exist_ok=True)
    for edition in sys.argv[1:] or look.THEMES:
        export(edition)
        print(edition)
