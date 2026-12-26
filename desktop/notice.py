"""Pop-up windows for a newer version ("Novedades") and right after updating ("Versión X").

Self-contained so the same module can be dropped into newer versions of Yoink. Only the single
card shell and portrait face currently on screen are loaded, and they are freed as soon as the
window closes. While still, no timers run (0 % CPU).
"""

from __future__ import annotations

import ctypes
import math
import random
import tkinter as tk
from ctypes import wintypes
from typing import TYPE_CHECKING, Any, Callable, NamedTuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from PIL import WebPImagePlugin  # noqa: F401  (explicit import for PyInstaller)

from desktop import theme as look
from desktop.art import ASSETS
from engine import VERSION, number

if TYPE_CHECKING:
    from desktop.gui import YoinkApp

NOTICE_DIR = ASSETS / "notice"

# Body geometry and tight shadow margins matching the approved design.
BODY_W, BODY_H = 372, 156
MARGIN_L, MARGIN_R, MARGIN_T, MARGIN_B = 22, 22, 18, 26
CARD_W, CARD_H = BODY_W + MARGIN_L + MARGIN_R, BODY_H + MARGIN_T + MARGIN_B
PORTRAIT_X, PORTRAIT_Y, PORTRAIT_W, PORTRAIT_H = MARGIN_L + 9, MARGIN_T + 32, 142, 115
CLOSE_BOX = (MARGIN_L + BODY_W - 40, MARGIN_T + 6, 34, 30)

ENTRANCE_DELAY_MS = 300
SLIDE_IN_MS = 550
GLITCH_IN_MS = 600
SLIDE_OUT_MS = 220
SLIDE_OFFSET = 270
FRAME_TICK_MS = 16

BEFORE_TITLE = "Novedades"
BEFORE_BUTTON = "Actualizar"
AFTER_BUTTON = "Ver cambios"

BEFORE_SAY: dict[str, str] = {
    "rias": "¿Firmamos otro pacto?",
    "riyo": "Recién cortada",
    "rebecca": "Cromo nuevo, choom",
    "maka": "Un alma más a la colección",
    "schooldays": "No la dejes esperando",
    "lain": "open the nExt",
}

AFTER_SAY: dict[str, str] = {
    "rias": "Pacto firmado",
    "riyo": "Corte terminado",
    "rebecca": "Cromo instalado, choom",
    "maka": "Alma recolectada",
    "schooldays": "Te estaba esperando",
    "lain": "welcome to the wired",
}

BEFORE_FACE: dict[str, str] = {
    "rias": "3",
    "riyo": "1",
    "rebecca": "1",
    "maka": "3",
    "schooldays": "3",
    "lain": "7",
}

AFTER_FACES: dict[str, tuple[str, ...]] = {
    "rias": ("5", "1"),
    "riyo": ("2",),
    "rebecca": ("3",),
    "maka": ("4", "5", "6"),
    "schooldays": ("4", "5", "6"),
    "lain": ("6", "8", "9"),
}


class FaceSpec(NamedTuple):
    unique: int
    cols: int
    order: tuple[int, ...]
    ms: int
    rounds: int
    signal: bool = False


FACE_SPECS: dict[str, FaceSpec] = {
    "rias_3": FaceSpec(29, 6, (0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 25, 26, 27, 27, 28, 28), 80, 1),
    "rias_5": FaceSpec(18, 6, tuple(range(18)), 70, 1),
    "rias_1": FaceSpec(1, 1, (0,), 0, 1),
    "riyo_1": FaceSpec(25, 6, (0, 1, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 15, 15, 16, 16, 17, 17, 18, 18, 19, 19, 20, 20, 21, 21, 22, 23, 23, 24), 67, 1),
    "riyo_2": FaceSpec(9, 6, (0, 1, 2, 3, 4, 5, 6, 7, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8), 83, 1),
    "rebecca_1": FaceSpec(1, 1, (0,), 0, 1),
    "rebecca_3": FaceSpec(15, 6, (0, 1, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 0), 100, 1),
    "maka_3": FaceSpec(10, 6, (0, 0, 1, 2, 3, 3, 4, 5, 6, 7, 8, 9), 50, 4),
    "maka_4": FaceSpec(26, 6, tuple(range(26)), 100, 1),
    "maka_5": FaceSpec(19, 6, tuple(range(19)), 100, 1),
    "maka_6": FaceSpec(30, 6, tuple(range(30)), 100, 1),
    "schooldays_3": FaceSpec(20, 6, tuple(range(20)), 100, 1),
    "schooldays_4": FaceSpec(40, 6, tuple(range(40)), 66, 1),
    "schooldays_5": FaceSpec(8, 6, (0, 0, 1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 4, 5, 5, 6, 6, 6, 6, 6, 7, 7, 6), 100, 1),
    "schooldays_6": FaceSpec(3, 3, (0, 1, 2), 300, 1),
    "lain_7": FaceSpec(1, 1, (0,), 70, 1, True),
    "lain_6": FaceSpec(1, 1, (0,), 70, 1, True),
    "lain_8": FaceSpec(1, 1, (0,), 70, 1, True),
    "lain_9": FaceSpec(1, 1, (0,), 70, 1, True),
}

# Glitch entrance keyframes matching the approved preview: (progress, alpha, dx, skew_deg).
_GLITCH_KEYS: tuple[tuple[float, float, float, float], ...] = (
    (0.00, 0.00, 0.0, 0.0),
    (0.12, 1.00, -20.0, 14.0),
    (0.26, 0.15, 0.0, 0.0),
    (0.38, 1.00, 12.0, -9.0),
    (0.54, 0.50, 0.0, 0.0),
    (0.68, 1.00, -6.0, 0.0),
    (0.82, 1.00, 0.0, 0.0),
)


# --- Win32 layered surface --------------------------------------------------


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_byte),
        ("BlendFlags", ctypes.c_byte),
        ("SourceConstantAlpha", ctypes.c_byte),
        ("AlphaFormat", ctypes.c_byte),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


_user32 = ctypes.windll.user32
_gdi32 = ctypes.windll.gdi32
_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_ULW_ALPHA = 2


class _LayeredFrame(tk.Frame):
    """Child widget backed by a 32-bit premultiplied DIB pushed with UpdateLayeredWindow."""

    def __init__(self, parent: tk.Misc, width: int, height: int) -> None:
        super().__init__(parent, width=width, height=height, bg="", bd=0, highlightthickness=0)
        self.width = width
        self.height = height
        self._hwnd = self.winfo_id()
        style = _user32.GetWindowLongW(self._hwnd, _GWL_EXSTYLE)
        _user32.SetWindowLongW(self._hwnd, _GWL_EXSTYLE, style | _WS_EX_LAYERED)
        self._hdc_screen = _user32.GetDC(None)
        self._hdc_mem = _gdi32.CreateCompatibleDC(self._hdc_screen)
        self._bits = ctypes.c_void_p()
        bmi = _BITMAPINFOHEADER(40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        self._hbmp = _gdi32.CreateDIBSection(
            self._hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(self._bits), None, 0
        )
        self._old_bmp = _gdi32.SelectObject(self._hdc_mem, self._hbmp)
        self._buf_len = width * height * 4
        self._dead = False

    def push(self, image: Image.Image, x: int, y: int, alpha: int = 255, clip_h: int | None = None) -> None:
        if self._dead:
            return
        w, h = self.width, self.height
        raw = image.convert("RGBa").tobytes("raw", "BGRa")
        ctypes.memmove(self._bits, raw, min(len(raw), self._buf_len))
        draw_h = h if clip_h is None else max(1, min(h, clip_h))
        pt_dst = _POINT(int(x), int(y))
        size = _SIZE(w, draw_h)
        pt_src = _POINT(0, 0)
        blend = _BLENDFUNCTION(0, 0, max(0, min(255, alpha)), 1)
        _user32.UpdateLayeredWindow(
            self._hwnd,
            self._hdc_screen,
            ctypes.byref(pt_dst),
            ctypes.byref(size),
            self._hdc_mem,
            ctypes.byref(pt_src),
            0,
            ctypes.byref(blend),
            _ULW_ALPHA,
        )

    def release(self) -> None:
        if self._dead:
            return
        self._dead = True
        try:
            _gdi32.SelectObject(self._hdc_mem, self._old_bmp)
            _gdi32.DeleteObject(self._hbmp)
            _gdi32.DeleteDC(self._hdc_mem)
            _user32.ReleaseDC(None, self._hdc_screen)
        except OSError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass


# --- Motion curves & Lain signal --------------------------------------------


def _cubic_bezier_y(t: float, x1: float, y1: float, x2: float, y2: float) -> float:
    """Evaluate cubic-bezier(x1, y1, x2, y2) at normalized time t in [0, 1]."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    lo, hi = 0.0, 1.0
    u = t
    for _ in range(12):
        u = 0.5 * (lo + hi)
        inv = 1.0 - u
        x = 3.0 * inv * inv * u * x1 + 3.0 * inv * u * u * x2 + u * u * u
        if x < t:
            lo = u
        else:
            hi = u
    inv = 1.0 - u
    return 3.0 * inv * inv * u * y1 + 3.0 * inv * u * u * y2 + u * u * u


_SEA_LUT = tuple((round(2 + 62 * ((v / 255.0) ** 0.9)),
                  round(22 + 218 * ((v / 255.0) ** 0.9)),
                  round(32 + 196 * ((v / 255.0) ** 0.9))) for v in range(256))


class _SignalPlayer:
    """Pure Python/Pillow port of Lain's bad-signal tune-in animation (no numpy)."""

    COUNT = 26

    def __init__(self, clean: Image.Image) -> None:
        self.clean = clean.convert("RGB")
        self.w, self.h = self.clean.size
        src = self.clean.tobytes()
        sea = bytearray(len(src))
        for i in range(0, len(src), 3):
            lum = int(0.30 * src[i] + 0.59 * src[i + 1] + 0.11 * src[i + 2])
            if lum > 255:
                lum = 255
            sr, sg, sb = _SEA_LUT[lum]
            sea[i], sea[i + 1], sea[i + 2] = sr, sg, sb
        self._src_rows = [src[y * self.w * 3 : (y + 1) * self.w * 3] for y in range(self.h)]
        self._sea_rows = [bytes(sea[y * self.w * 3 : (y + 1) * self.w * 3]) for y in range(self.h)]
        self._rng = random.Random(11)

    def frame(self, index: int) -> Image.Image:
        if index >= self.COUNT - 1:
            return self.clean
        w, h = self.w, self.h
        sx, sy = w / 284.0, h / 230.0
        stride = w * 3
        k = index / (self.COUNT - 1)
        bad = max(0.0, 1.0 - k / 0.72) ** 1.3 + (0.34 if index in (self.COUNT - 7, self.COUNT - 6) else 0.0)
        line = (k - 0.16) / 0.42 * h
        shifts = [0] * h
        rh_min = max(1, round(4 * sy))
        rh_max = max(rh_min + 1, round(30 * sy))
        max_shift = max(1, round(46 * sx))
        for _ in range(round(9 * bad)):
            ry = self._rng.randrange(0, h)
            rh = self._rng.randrange(rh_min, rh_max)
            val = round(self._rng.randint(-max_shift, max_shift) * bad)
            for yy in range(ry, min(h, ry + rh)):
                shifts[yy] = val
        roll = round(70 * sy * max(0.0, 0.30 - k) * (1 if index % 2 else -0.6))
        melt_y = round(h * (0.42 + 0.07 * index)) if index < 7 else h
        melt_div = (9 - index) if index < 7 else 1

        out = bytearray(stride * h)
        # Pre-compute horizontal split shifts per channel (-1, 0, +1).
        ch_shift = (round(-9 * sx * bad), 0, round(9 * sx * bad))
        noise_w = min(1.0, 0.30 * bad)
        inv_noise = 1.0 - noise_w
        rng = self._rng
        hw, hh = w // 2, h // 2
        glow_active = 0.0 < line < h
        sigma = max(1.0, 5.0 * sy)

        for r in range(h):
            src_y = (r + roll) % h
            if r > melt_y:
                src_y = (melt_y + (r - melt_y) // melt_div + roll) % h
            row_bytes = self._src_rows[src_y] if src_y < line else self._sea_rows[src_y]
            dx_base = shifts[r]
            sr_off = (dx_base + ch_shift[0]) % w
            sg_off = (dx_base + ch_shift[1]) % w
            db_off = (dx_base + ch_shift[2]) % w
            dst_off = r * stride
            if glow_active:
                q = math.exp(-((r - line) / sigma) ** 2) * 0.6
                inv_q = 1.0 - q
            else:
                q = 0.0
                inv_q = 1.0
            noise_row = [rng.randrange(0, 256) * noise_w for _ in range(hw)] if noise_w > 0.01 else None
            for x in range(w):
                cr = row_bytes[((x + sr_off) % w) * 3]
                cg = row_bytes[((x + sg_off) % w) * 3 + 1]
                cb = row_bytes[((x + db_off) % w) * 3 + 2]
                if noise_row is not None:
                    nv = noise_row[x // 2 if x // 2 < hw else hw - 1]
                    cr = cr * inv_noise + nv
                    cg = cg * inv_noise + nv
                    cb = cb * inv_noise + nv
                if q > 0.0:
                    cr = cr * inv_q + 143.0 * q
                    cg = cg * inv_q + 246.0 * q
                    cb = cb * inv_q + 255.0 * q
                p = dst_off + x * 3
                out[p] = 255 if cr > 255 else (0 if cr < 0 else int(cr))
                out[p + 1] = 255 if cg > 255 else (0 if cg < 0 else int(cg))
                out[p + 2] = 255 if cb > 255 else (0 if cb < 0 else int(cb))
        return Image.frombytes("RGB", (w, h), bytes(out))

    def release(self) -> None:
        self._src_rows = []
        self._sea_rows = []


# --- Typography rendering ---------------------------------------------------


def _load_font(name: str, size: float, weight: str | None = None) -> ImageFont.FreeTypeFont:
    candidates = {
        "palab": ("palab.ttf", "georgiab.ttf", "timesbd.ttf"),
        "palai": ("palai.ttf", "georgiai.ttf", "timesi.ttf"),
        "impact": ("impact.ttf", "ariblk.ttf", "arialbd.ttf"),
        "bahnschrift": ("bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf"),
        "consolab": ("consolab.ttf", "courbd.ttf"),
        "consola": ("consola.ttf", "cour.ttf"),
        "segoeui": ("segoeui.ttf", "arial.ttf"),
    }.get(name, (f"{name}.ttf", "arial.ttf"))
    px = max(8, round(size))
    for fname in candidates:
        try:
            font = ImageFont.truetype(fname, px)
            if weight and fname == "bahnschrift.ttf":
                try:
                    font.set_variation_by_name(weight)
                except OSError:
                    pass
            return font
        except OSError:
            continue
    return ImageFont.load_default(px)


def _render_text_layer(key: str, title: str, say: str, button: str) -> Image.Image:
    """Render the three text strings at 2x and downscale to 1x to match the approved design."""
    t = look.THEMES[key]
    k = 2
    layer = Image.new("RGBA", (BODY_W * k, BODY_H * k), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x = 164 + (4 if key == "rebecca" else 0)
    y = 32
    if key == "rias":
        tf, sf, bf = _load_font("palab", 26 * k), _load_font("palai", 14 * k), _load_font("palab", 15 * k)
    elif key == "lain":
        tf, sf, bf = _load_font("consolab", 24 * k), _load_font("consola", 12 * k), _load_font("consolab", 13 * k)
    elif key in ("riyo", "rebecca"):
        tf, sf, bf = _load_font("impact", 27 * k), _load_font("segoeui", 13 * k), _load_font("bahnschrift", 15 * k, "Bold")
    else:
        tf, sf, bf = _load_font("bahnschrift", 25 * k, "Bold"), _load_font("segoeui", 13 * k), _load_font("bahnschrift", 15 * k, "Bold")

    shown_title = title.upper() if key == "rebecca" else title
    if key == "rias":
        glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow).text((x * k, (y + 27) * k), shown_title, font=tf, fill="#ff4d66", anchor="lm")
        layer.alpha_composite(glow.filter(ImageFilter.GaussianBlur(4 * k)))
        draw = ImageDraw.Draw(layer)
    draw.text((x * k, (y + 27) * k), shown_title, font=tf, fill=t.text, anchor="lm")
    draw.text((x * k, (y + 51) * k), say, font=sf, fill=look.mix(t.text, t.sheet, 0.22), anchor="lm")
    draw.text(
        ((x + 63) * k, (y + 66 + 15 - (1 if key == "lain" else 0)) * k),
        button, font=bf, fill=t.on_accent, anchor="mm",
    )
    return layer.resize((BODY_W, BODY_H), Image.LANCZOS)


# --- Controller -------------------------------------------------------------


def _action_box(key: str) -> tuple[int, int, int, int]:
    return (MARGIN_L + (168 if key == "rebecca" else 164), MARGIN_T + 98, 126, 30)


def _inside(box: tuple[int, int, int, int], x: int, y: int) -> bool:
    bx, by, bw, bh = box
    return bx <= x < bx + bw and by <= y < by + bh


def _skew_image(image: Image.Image, deg: float) -> Image.Image:
    if abs(deg) < 0.01:
        return image
    k = math.tan(math.radians(deg))
    cy = image.height / 2.0
    # Affine transform mapping output (x, y) to input (x + k*(y - cy), y)
    return image.transform(
        image.size, Image.AFFINE, (1.0, k, -k * cy, 0.0, 1.0, 0.0), resample=Image.BILINEAR
    )


class Notice:
    """Manages eligibility, persistence, rendering, and animation of the two update windows."""

    def __init__(self, app: YoinkApp, on_save: Callable[[], None] | None = None) -> None:
        self.app = app
        self._on_save = on_save
        self._pending_mode: str = ""  # "after" or "before"
        self._pending_version: str = ""
        self._suppress_before = False
        self._started = False

        # Active UI state (all freed on hide/close).
        self._widget: _LayeredFrame | None = None
        self._active_mode: str = ""
        self._active_version: str = ""
        self._active_key: str = ""
        self._active_face_id: str = ""
        self._card: Image.Image | None = None
        self._text: Image.Image | None = None
        self._face_sheet: Image.Image | None = None
        self._face_spec: FaceSpec | None = None
        self._signal: _SignalPlayer | None = None
        self._cur_face: Image.Image | None = None
        self._hover_action = False
        self._entering = False
        self._exiting = False
        self._playing = False
        self._timer: str | None = None
        self._anim_timer: str | None = None
        self._delay_timer: str | None = None
        self._target_pos: tuple[int, int] = (0, 0)
        self._stage_h = 0

    # --- Eligibility & persistence -----------------------------------------

    def _save(self) -> None:
        if self._on_save is not None:
            self._on_save()
        else:
            self.app._persist_settings()

    def decide_start(self, had_config: bool, news: str) -> str:
        """Pure state decision on app startup. Returns '', 'after', or 'before'."""
        cfg = self.app._config
        seen = str(cfg.get("seen_version") or "")
        if not seen:
            if had_config:
                self._pending_mode, self._pending_version = "after", VERSION
                self._suppress_before = True
                return "after"
            cfg["seen_version"] = VERSION
            self._save()
        elif number(VERSION) > number(seen):
            self._pending_mode, self._pending_version = "after", VERSION
            self._suppress_before = True
            return "after"
        elif seen != VERSION:
            cfg["seen_version"] = VERSION
            self._save()

        noticed = str(cfg.get("noticed_version") or "")
        if news and number(news) > number(noticed):
            self._pending_mode, self._pending_version = "before", news
            return "before"
        return ""

    def on_start(self, had_config: bool) -> None:
        self._started = True
        self.decide_start(had_config, self.app.news)
        self.sync()

    def on_news(self, version: str) -> None:
        if self._suppress_before or self._active_mode == "after" or self._pending_mode == "after":
            return
        noticed = str(self.app._config.get("noticed_version") or "")
        if version and number(version) > number(noticed):
            self._pending_mode, self._pending_version = "before", version
            if self._started:
                self.sync()

    def mark_notified(self, version: str) -> None:
        if not version:
            return
        cfg = self.app._config
        if number(version) >= number(str(cfg.get("noticed_version") or "")):
            cfg["noticed_version"] = version
            self._save()
        if self._pending_mode == "before" and self._pending_version == version:
            self._pending_mode, self._pending_version = "", ""
        if self._active_mode == "before" and self._active_version == version:
            self._dismiss(run_exit=False)

    def pick_after_face(self, key: str) -> str:
        pool = AFTER_FACES[key]
        if len(pool) == 1:
            return pool[0]
        cfg = self.app._config
        last_map = cfg.get("after_faces")
        if not isinstance(last_map, dict):
            last_map = {}
            cfg["after_faces"] = last_map
        previous = str(last_map.get(key) or "")
        choices = [fid for fid in pool if fid != previous] or list(pool)
        picked = random.choice(choices)
        last_map[key] = picked
        self._save()
        return picked

    def _can_show(self) -> bool:
        app = self.app
        return (
            not app._closed
            and app._view == "main"
            and not app._analyzing
            and not app._rows
            and not app._failed
            and app.stage.winfo_width() > 200
            and app.stage.winfo_height() > 200
        )

    def sync(self) -> None:
        """Show, reposition, or hide the notice depending on the current app state."""
        if not self._started or self.app._closed:
            return
        if not self._can_show():
            if not self._pending_mode and (
                self._delay_timer is not None or self._active_mode == "before"
            ):
                # Preserve a queued notice or an undismissed "before" notice while away from main.
                self._pending_mode = self._active_mode
                self._pending_version = self._active_version
            if self._widget is not None or self._delay_timer is not None:
                self._destroy_ui()
            return
        key = self.app._theme.key
        if self._widget is not None:
            if self._active_key != key:
                # Rebuild for the new edition without losing an active notice.
                mode, ver = self._active_mode, self._active_version
                self._destroy_ui()
                self._open(mode, ver, key, delay_ms=0)
            else:
                self._update_position()
                if not self._entering and not self._exiting:
                    self._render()
            return
        if self._pending_mode:
            mode, ver = self._pending_mode, self._pending_version
            self._pending_mode, self._pending_version = "", ""
            self._open(mode, ver, key, delay_ms=ENTRANCE_DELAY_MS)

    def close(self) -> None:
        self._destroy_ui()

    # --- Lifecycle & rendering ---------------------------------------------

    def _compute_pos(self, key: str) -> tuple[int, int]:
        sw = self.app.stage.winfo_width()
        sh = self.app.stage.winfo_height()
        self._stage_h = sh
        theme = look.THEMES[key]
        x = 14 - MARGIN_L if theme.side == "left" else sw - 14 - BODY_W - MARGIN_L
        bottom_gap = 38 if key == "lain" else 12
        y = sh - bottom_gap - BODY_H - MARGIN_T
        return x, y

    def _update_position(self) -> None:
        if self._widget is None:
            return
        self._target_pos = self._compute_pos(self._active_key)
        self._widget.place(x=self._target_pos[0], y=self._target_pos[1])
        self._widget.tkraise()

    def _open(self, mode: str, version: str, key: str, delay_ms: int) -> None:
        self._active_mode = mode
        self._active_version = version
        self._active_key = key
        self._active_face_id = BEFORE_FACE[key] if mode == "before" else self.pick_after_face(key)
        self._hover_action = False
        self._entering = False
        self._exiting = False
        self._playing = False

        if delay_ms > 0:
            self._delay_timer = self.app.root.after(delay_ms, self._mount)
        else:
            self._mount()

    def _load_assets(self) -> bool:
        key = self._active_key
        fid = self._active_face_id
        spec = FACE_SPECS.get(f"{key}_{fid}")
        if spec is None:
            return False
        try:
            with Image.open(NOTICE_DIR / f"card_{key}.webp") as im:
                self._card = im.convert("RGBA")
            with Image.open(NOTICE_DIR / f"face_{key}_{fid}.webp") as im:
                self._face_sheet = im.convert("RGB")
        except OSError:
            return False
        self._face_spec = spec
        if spec.signal:
            self._signal = _SignalPlayer(self._face_sheet)
        if self._active_mode == "before":
            title, say, button = BEFORE_TITLE, BEFORE_SAY[key], BEFORE_BUTTON
        else:
            title, say, button = f"Versión {self._active_version}", AFTER_SAY[key], AFTER_BUTTON
        self._text = _render_text_layer(key, title, say, button)
        animated = self.app.stage.animated
        start_step = 0 if (animated and (spec.signal or len(spec.order) > 1)) else -1
        self._cur_face = self._get_face(start_step)
        return True

    def _get_face(self, step: int) -> Image.Image:
        spec = self._face_spec
        sheet = self._face_sheet
        assert spec is not None and sheet is not None
        if spec.signal:
            assert self._signal is not None
            idx = _SignalPlayer.COUNT - 1 if step < 0 else min(step, _SignalPlayer.COUNT - 1)
            return self._signal.frame(idx)
        n = len(spec.order)
        frame_idx = spec.order[-1] if step < 0 else spec.order[step % n]
        rows = -(-spec.unique // spec.cols)
        fw = sheet.width // spec.cols
        fh = sheet.height // rows
        col, row = frame_idx % spec.cols, frame_idx // spec.cols
        return sheet.crop((col * fw, row * fh, (col + 1) * fw, (row + 1) * fh))

    def _compose(self) -> Image.Image:
        assert self._card is not None and self._text is not None and self._cur_face is not None
        buf = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
        buf.paste(self._cur_face, (PORTRAIT_X, PORTRAIT_Y))
        buf.alpha_composite(self._card)
        buf.alpha_composite(self._text, (MARGIN_L, MARGIN_T))
        if self._hover_action:
            bx, by, bw, bh = _action_box(self._active_key)
            tint = Image.new("RGBA", (bw, bh), (255, 255, 255, 38))
            buf.alpha_composite(tint, (bx, by))
        return buf

    def _render(self, dx: float = 0.0, dy: float = 0.0, alpha: int = 255, skew_deg: float = 0.0) -> None:
        widget = self._widget
        if widget is None or self._card is None:
            return
        frame = self._compose()
        if abs(skew_deg) >= 0.01:
            frame = _skew_image(frame, skew_deg)
        tx, ty = self._target_pos
        px = round(tx + dx)
        py = round(ty + dy)
        clip_h = None
        if py + CARD_H > self._stage_h:
            clip_h = self._stage_h - py
        widget.place(x=px, y=py)
        widget.push(frame, px, py, alpha=alpha, clip_h=clip_h)

    def _mount(self) -> None:
        self._delay_timer = None
        if not self._can_show():
            if not self._pending_mode:
                self._pending_mode = self._active_mode
                self._pending_version = self._active_version
            self._destroy_ui()
            return
        if not self._load_assets():
            self._destroy_ui()
            return
        if self._active_mode == "after":
            # Mark as seen once actually mounted so killing the app never repeats it.
            self.app._config["seen_version"] = VERSION
            self._save()
            self._suppress_before = True
        self._target_pos = self._compute_pos(self._active_key)
        widget = _LayeredFrame(self.app.stage, CARD_W, CARD_H)
        widget.bind("<Enter>", self._on_enter)
        widget.bind("<Motion>", self._on_motion)
        widget.bind("<Leave>", self._on_leave)
        widget.bind("<Button-1>", self._on_click)
        widget.tkraise()
        self._widget = widget
        if self.app.stage.animated:
            self._start_entrance()
        else:
            self._cur_face = self._get_face(-1)
            self._render()

    def _start_entrance(self) -> None:
        import time

        self._entering = True
        is_lain = self._active_key == "lain"
        duration = (GLITCH_IN_MS if is_lain else SLIDE_IN_MS) / 1000.0
        t0 = time.perf_counter()

        def step() -> None:
            self._anim_timer = None
            if self._widget is None or self._exiting:
                return
            t = min(1.0, (time.perf_counter() - t0) / duration)
            if is_lain:
                alpha_f, dx, skew = 1.0, 0.0, 0.0
                for kt, ka, kdx, ksk in _GLITCH_KEYS:
                    if t >= kt:
                        alpha_f, dx, skew = ka, kdx, ksk
                self._render(dx=dx, alpha=round(255 * alpha_f), skew_deg=skew)
            else:
                eased = _cubic_bezier_y(t, 0.2, 1.35, 0.45, 1.0)
                dy = (1.0 - eased) * SLIDE_OFFSET
                self._render(dy=dy)
            if t < 1.0:
                self._anim_timer = self.app.root.after(FRAME_TICK_MS, step)
            else:
                self._entering = False
                self._render()
                self._start_face_play()

        step()

    def _start_face_play(self) -> None:
        spec = self._face_spec
        if self._widget is None or spec is None or not self.app.stage.animated:
            return
        if self._playing:
            return
        total = _SignalPlayer.COUNT if spec.signal else len(spec.order) * spec.rounds
        if total < 2 or spec.ms <= 0:
            return
        self._playing = True
        index = 0

        def step() -> None:
            nonlocal index
            self._timer = None
            if self._widget is None or self._exiting or not self._playing:
                return
            self._cur_face = self._get_face(index)
            self._render()
            index += 1
            if index < total:
                self._timer = self.app.root.after(spec.ms, step)
            else:
                self._playing = False
                if self._signal is not None:
                    self._signal.release()
                    self._signal = None

        step()

    def _dismiss(self, run_exit: bool = True, then: Callable[[], None] | None = None) -> None:
        if self._widget is None:
            if then:
                then()
            return
        if self._exiting:
            return
        if self._active_mode == "before":
            self.app._config["noticed_version"] = self._active_version
            self._save()
        if not run_exit or not self.app.stage.animated:
            self._destroy_ui()
            if then:
                then()
            return
        import time

        self._cancel_timers()
        self._playing = False
        self._entering = False
        self._exiting = True
        duration = SLIDE_OUT_MS / 1000.0
        t0 = time.perf_counter()

        def step() -> None:
            self._anim_timer = None
            if self._widget is None:
                if then:
                    then()
                return
            t = min(1.0, (time.perf_counter() - t0) / duration)
            dy = (t * t) * SLIDE_OFFSET
            self._render(dy=dy)
            if t < 1.0:
                self._anim_timer = self.app.root.after(FRAME_TICK_MS, step)
            else:
                self._destroy_ui()
                if then:
                    then()

        step()

    # --- Pointer events ----------------------------------------------------

    def _on_enter(self, _event: tk.Event) -> None:
        if self._entering or self._exiting or self._playing:
            return
        spec = self._face_spec
        if spec is None or not self.app.stage.animated:
            return
        if spec.signal and self._signal is None and self._face_sheet is not None:
            self._signal = _SignalPlayer(self._face_sheet)
        if spec.signal or len(spec.order) > 1:
            self._start_face_play()

    def _on_motion(self, event: tk.Event) -> None:
        if self._widget is None:
            return
        over_action = _inside(_action_box(self._active_key), event.x, event.y)
        over_close = _inside(CLOSE_BOX, event.x, event.y)
        self._widget.configure(cursor="hand2" if (over_action or over_close) else "")
        if over_action != self._hover_action:
            self._hover_action = over_action
            if not self._entering and not self._exiting:
                self._render()

    def _on_leave(self, _event: tk.Event) -> None:
        if self._hover_action:
            self._hover_action = False
            if not self._entering and not self._exiting:
                self._render()

    def _on_click(self, event: tk.Event) -> None:
        if self._exiting:
            return
        if _inside(CLOSE_BOX, event.x, event.y):
            self._dismiss(run_exit=True)
        elif _inside(_action_box(self._active_key), event.x, event.y):
            mode = self._active_mode
            action = self.app.open_news if mode == "before" else self.app.open_changes
            self._dismiss(run_exit=True, then=action)

    # --- Cleanup -----------------------------------------------------------

    def _cancel_timers(self) -> None:
        for attr in ("_timer", "_anim_timer", "_delay_timer"):
            tid = getattr(self, attr)
            if tid is not None:
                try:
                    self.app.root.after_cancel(tid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _destroy_ui(self) -> None:
        self._cancel_timers()
        widget, self._widget = self._widget, None
        if widget is not None:
            widget.release()
        if self._signal is not None:
            self._signal.release()
            self._signal = None
        self._card = None
        self._text = None
        self._face_sheet = None
        self._face_spec = None
        self._cur_face = None
        self._hover_action = False
        self._entering = False
        self._exiting = False
        self._playing = False
        self._active_mode = ""
        self._active_version = ""
        self._active_key = ""
        self._active_face_id = ""
