"""A file's or a folder's own icon, as the desktop and Explorer show it - as a PNG.

The user, 2026-12-10, a shortcut of the desktop dragged into a task's resources: "显示的不是和桌面图标一样的东西" - a page
shown for every file. Asked of the shell (IShellItemImageFactory, what Explorer draws with): a shortcut has its
program's icon, a program its own, a folder the one it was given; a picture is its own small picture, as on the desktop.
Read only - nothing is opened or run. Windows alone; elsewhere None, and the page shows its own sign."""

from __future__ import annotations

import io
import logging
import sys
import threading
from pathlib import Path
from typing import Dict, Optional, Tuple

log = logging.getLogger(__name__)

#: Shown as the small picture of itself, as the desktop does; everything else by its icon alone.
PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico")
#: How large (pixels): twice the largest a page draws it, for a screen scaled up.
ICON_PIXELS = 96
#: So many kept in memory, by the file as it was then.
KEPT_MOST = 200
_KEPT: Dict[Tuple[str, int, int], bytes] = {}
_LOCK = threading.Lock()
_IMAGE_FACTORY = "{bcc18b79-ba16-442f-80c4-8a59c30c463b}"


def icon_png(path: str, pixels: int = ICON_PIXELS) -> Optional[bytes]:
    """The icon of what is at `path`, `pixels` square, as a PNG; None when there is none to be had."""
    if sys.platform != "win32":
        return None
    try:
        key = (str(path).lower(), int(Path(path).stat().st_mtime), int(pixels))
    except OSError:
        return None
    with _LOCK:
        if key in _KEPT:
            return _KEPT[key]
    try:
        made = _asked_of_the_shell(str(path), int(pixels))
    except Exception:
        log.debug("a file's icon could not be read", exc_info=True)
        return None
    if made:
        with _LOCK:
            while len(_KEPT) >= KEPT_MOST:
                _KEPT.pop(next(iter(_KEPT)))
            _KEPT[key] = made
    return made


def _asked_of_the_shell(path: str, pixels: int) -> Optional[bytes]:
    import ctypes
    from ctypes import wintypes

    class Size(ctypes.Structure):
        _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

    # Libraries of its own: the types said here are not set on those the rest of the application shares.
    ole32, shell32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32")
    iid = (ctypes.c_byte * 16)()
    ole32.CLSIDFromString(ctypes.c_wchar_p(_IMAGE_FACTORY), ctypes.byref(iid))
    ole32.CoInitializeEx.restype = ctypes.c_long
    begun = ole32.CoInitializeEx(None, 2) >= 0                     # COINIT_APARTMENTTHREADED; begun otherwise: as it is
    factory = ctypes.c_void_p()
    try:
        shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
        shell32.SHCreateItemFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p,
                                                        ctypes.POINTER(ctypes.c_void_p)]
        if shell32.SHCreateItemFromParsingName(path, None, ctypes.byref(iid), ctypes.byref(factory)) < 0 or not factory:
            return None
        table = ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        try:
            get_image = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, Size, ctypes.c_int,
                                           ctypes.POINTER(ctypes.c_void_p))(table[3])
            bitmap = ctypes.c_void_p()
            flags = 0 if Path(path).suffix.lower() in PICTURES else 0x4       # SIIGBF_ICONONLY
            if get_image(factory, Size(pixels, pixels), flags, ctypes.byref(bitmap)) < 0 or not bitmap:
                return None
            try:
                return _bitmap_png(bitmap)
            finally:
                gdi32 = ctypes.WinDLL("gdi32")
                gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
                gdi32.DeleteObject(bitmap)
        finally:
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(factory)         # Release
    finally:
        if begun:
            ole32.CoUninitialize()


def _bitmap_png(bitmap) -> Optional[bytes]:
    """The shell's bitmap - 32 bits, its colours already multiplied by how clear they are - as a PNG."""
    import ctypes
    from ctypes import wintypes
    from PIL import Image

    class Header(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
                    ("masks", wintypes.DWORD * 4)]
    gdi32, user32 = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
    user32.GetDC.restype, user32.GetDC.argtypes = wintypes.HDC, [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi32.GetDIBits.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                                ctypes.c_void_p, wintypes.UINT]
    screen = user32.GetDC(None)
    try:
        head = Header()
        head.biSize = 40
        if not gdi32.GetDIBits(screen, bitmap, 0, 0, None, ctypes.byref(head), 0):
            return None
        wide, high = head.biWidth, abs(head.biHeight)
        if not (0 < wide <= 1024 and 0 < high <= 1024):
            return None
        head = Header()
        head.biSize, head.biWidth, head.biHeight, head.biPlanes, head.biBitCount = 40, wide, -high, 1, 32
        data = ctypes.create_string_buffer(wide * high * 4)
        if gdi32.GetDIBits(screen, bitmap, 0, high, data, ctypes.byref(head), 0) != high:
            return None
    finally:
        user32.ReleaseDC(None, screen)
    picture = Image.frombuffer("RGBa", (wide, high), data.raw, "raw", "BGRa", 0, 1)
    if picture.getextrema()[3] == (0, 0):                          # no clearness said at all: all of it seen
        picture = Image.frombuffer("RGB", (wide, high), data.raw, "raw", "BGRX", 0, 1)
    out = io.BytesIO()
    picture.convert("RGBA").save(out, "PNG")
    return out.getvalue()
