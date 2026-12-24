"""Pictures that paint themselves, for the artwork and for everything that moves.

Tk keeps 11 bytes for each pixel of a picture, and to move one it rebuilds that area of the
canvas. These are small windows over the canvas with their pixels in a native bitmap, which takes
3 bytes for each one and reaches the screen with a single copy.
"""

from __future__ import annotations

import ctypes
import struct
import tkinter as tk
from typing import Any

from PIL import Image

_HANDLE, _INT, _UINT = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint


def _native(library: str, name: str, result: Any, *arguments: Any) -> Any:
    function = getattr(ctypes.WinDLL(library), name)
    function.restype, function.argtypes = result, arguments
    return function


_open_window = _native("user32", "GetDC", _HANDLE, _HANDLE)
_close_window = _native("user32", "ReleaseDC", _INT, _HANDLE, _HANDLE)
_create_context = _native("gdi32", "CreateCompatibleDC", _HANDLE, _HANDLE)
_delete_context = _native("gdi32", "DeleteDC", _INT, _HANDLE)
_create_bitmap = _native("gdi32", "CreateDIBSection", _HANDLE, _HANDLE, ctypes.c_char_p, _UINT,
                         ctypes.POINTER(_HANDLE), _HANDLE, _UINT)
_delete_object = _native("gdi32", "DeleteObject", _INT, _HANDLE)
_select = _native("gdi32", "SelectObject", _HANDLE, _HANDLE, _HANDLE)
_stock = _native("gdi32", "GetStockObject", _HANDLE, _INT)
_set_pixels = _native("gdi32", "SetDIBitsToDevice", _INT, _HANDLE, _INT, _INT, _UINT, _UINT,
                      _INT, _INT, _UINT, _UINT, ctypes.c_char_p, ctypes.c_char_p, _UINT)
_copy = _native("gdi32", "BitBlt", _INT, _HANDLE, _INT, _INT, _INT, _INT, _HANDLE, _INT, _INT,
                _UINT)
_set_brush = _native("gdi32", "SetDCBrushColor", _UINT, _HANDLE, _UINT)
_set_pen = _native("gdi32", "SetDCPenColor", _UINT, _HANDLE, _UINT)
_ellipse = _native("gdi32", "Ellipse", _INT, _HANDLE, _INT, _INT, _INT, _INT)
_COPY_PIXELS, _DC_BRUSH, _DC_PEN = 0x00CC0020, 18, 19


def _header(width: int, height: int) -> bytes:
    """BITMAPINFOHEADER of a bitmap of 24 bits that starts at the top."""
    return struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 24, 0, 0, 0, 0, 0, 0)


class Surface:
    """Native bitmap and the context that draws on it."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self.context = _create_context(None)
        self._bitmap = _create_bitmap(self.context, _header(width, height), 0,
                                      ctypes.byref(_HANDLE()), None, 0)
        for tool in (self._bitmap, _stock(_DC_BRUSH), _stock(_DC_PEN)):
            _select(self.context, tool)

    def __del__(self) -> None:
        _delete_context(self.context)
        _delete_object(self._bitmap)

    def load(self, image: Image.Image, x: int = 0, y: int = 0) -> None:
        width, height = image.size
        _set_pixels(self.context, x, y, width, height, 0, 0, 0, height,
                    image.tobytes("raw", "BGR", (width * 3 + 3) & ~3), _header(width, height), 0)

    def copy(self, target: int, x: int, y: int, width: int, height: int, left: int,
             top: int) -> None:
        """Copy the part that starts at (left, top) to the point (x, y) of another context."""
        _copy(target, x, y, width, height, self.context, left, top, _COPY_PIXELS)

    def dot(self, colour: int, x0: int, y0: int, x1: int, y1: int) -> None:
        _set_brush(self.context, colour)
        _set_pen(self.context, colour)
        _ellipse(self.context, x0, y0, x1, y1)


class Picture(tk.Frame):
    """Window over the canvas that shows a surface, or a part of it at a time."""

    def __init__(self, stage: Any, cursor: str = "") -> None:
        super().__init__(stage, background="", cursor=cursor)  # without a colour Tk paints nothing
        self.stage = stage
        self.surface: Surface | None = None
        self.left = 0  # start of the part that is seen
        self.used = False
        self._window = self.winfo_id()
        # The same item stays when the canvas is drawn again, so the picture does not blink.
        self._item = stage.create_window(0, 0, window=self, anchor="nw", state="hidden",
                                         tags="picture")
        self.bind("<Expose>", lambda _event: self.paint())
        stage.pictures.append(self)

    def show(self, surface: Surface, x: int, y: int, width: int | None = None) -> None:
        """Put it on the canvas; `width` is for a surface with several frames in a row."""
        self.surface, self.left, self.used = surface, 0, True
        self.stage.coords(self._item, x, y)
        self.stage.itemconfigure(self._item, width=width or surface.width, height=surface.height,
                                 state="normal")
        self.paint()

    def hide(self) -> None:
        self.stage.itemconfigure(self._item, state="hidden")
        self.surface, self.used = None, False

    def load(self, image: Image.Image, x: int = 0, y: int = 0) -> None:
        """Change a part of the surface and of the screen."""
        if self.surface:
            self.surface.load(image, x, y)
            context = self.open()
            self.surface.copy(context, x, y, *image.size, x, y)
            self.close(context)

    def open(self) -> int:
        """Context to draw on the screen; it has to be closed at once."""
        return _open_window(self._window)

    def close(self, context: int) -> None:
        _close_window(self._window, context)

    def paint(self) -> None:
        if self.surface:
            context = self.open()
            self.draw(context)
            self.close(context)

    def draw(self, context: int) -> None:
        """Copy it whole; what is outside the window is left out by the system."""
        assert self.surface is not None
        self.surface.copy(context, 0, 0, self.surface.width, self.surface.height, self.left, 0)
