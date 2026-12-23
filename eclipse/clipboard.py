import ctypes
import hashlib
import io
import struct
import threading
import time
from datetime import datetime
from ctypes import wintypes

import pyperclip
from PIL import Image, ImageGrab

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = (ctypes.c_void_p,)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = (ctypes.c_void_p,)
kernel32.GlobalFree.argtypes = (ctypes.c_void_p,)
kernel32.GlobalFree.restype = ctypes.c_void_p
user32.SetClipboardData.argtypes = (wintypes.UINT, ctypes.c_void_p)
user32.SetClipboardData.restype = ctypes.c_void_p
user32.RegisterClipboardFormatW.argtypes = (wintypes.LPCWSTR,)
user32.RegisterClipboardFormatW.restype = wintypes.UINT

CF_DIB = 8
GMEM_MOVEABLE = 0x0002
PNG_FORMAT = user32.RegisterClipboardFormatW("PNG")


def copy_text(text):
    pyperclip.copy(text)


def _dib_bytes(img):
    """CF_DIB payload: 32-bit BGRA with alpha for transparent images, else 24-bit."""
    rgba = img.convert("RGBA")
    has_alpha = rgba.getchannel("A").getextrema()[0] < 255
    if has_alpha:
        w, h = rgba.size
        header = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
        pixels = rgba.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes("raw", "BGRA")
        return header + pixels, True
    buf = io.BytesIO()
    rgba.convert("RGB").save(buf, "BMP")
    return buf.getvalue()[14:], False  # drop BITMAPFILEHEADER


def _alloc_handle(data):
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise MemoryError("GlobalAlloc failed")
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        raise MemoryError("GlobalLock failed")
    ctypes.memmove(ptr, data, len(data))
    kernel32.GlobalUnlock(handle)
    return handle


def copy_image(img):
    """Put a PIL image on the Windows clipboard as CF_DIB, plus PNG when it has alpha."""
    dib, has_alpha = _dib_bytes(img)
    png = None
    if has_alpha:
        buf = io.BytesIO()
        img.convert("RGBA").save(buf, "PNG")
        png = buf.getvalue()
    if not user32.OpenClipboard(None):
        raise OSError("Clipboard is busy")
    try:
        user32.EmptyClipboard()
        pending = []
        try:
            if png is not None:
                handle = _alloc_handle(png)
                pending.append(handle)
                if not user32.SetClipboardData(PNG_FORMAT, handle):
                    raise OSError("SetClipboardData failed")
                pending.remove(handle)
            handle = _alloc_handle(dib)
            pending.append(handle)
            if not user32.SetClipboardData(CF_DIB, handle):
                raise OSError("SetClipboardData failed")
            pending.remove(handle)
        finally:
            for handle in pending:
                kernel32.GlobalFree(handle)
    finally:
        user32.CloseClipboard()


def _image_key(img):
    return hashlib.md5(img.convert("RGB").resize((32, 32)).tobytes()).hexdigest()


class Watcher(threading.Thread):
    """Polls the clipboard and reports new text/images through on_entry."""

    def __init__(self, on_entry, interval=0.7):
        super().__init__(daemon=True)
        self.on_entry = on_entry
        self.interval = interval
        self._last = None

    def seed(self, items):
        """Remember the newest persisted entry so the startup clipboard is not duplicated."""
        if not items:
            return
        first = items[0]
        if first["kind"] == "text":
            self._last = ("text", first["text"])
        elif "key" in first:
            self._last = ("image", first["key"])

    def run(self):
        while True:
            time.sleep(self.interval)
            try:
                self._poll()
            except Exception:
                pass  # clipboard can be locked by another app for a moment

    def _poll(self):
        img = ImageGrab.grabclipboard()
        if isinstance(img, Image.Image):
            key = ("image", _image_key(img))
            if key == self._last:
                return
            self._last = key
            thumb = img.copy()
            thumb.thumbnail((96, 96))
            kept = img.copy()
            kept.thumbnail((512, 512))  # shortcut: thumbnails only, full-res would eat memory
            self.on_entry(
                {
                    "kind": "image",
                    "image": kept,
                    "thumb": thumb,
                    "size": img.size,
                    "time": datetime.now(),
                    "key": key[1],
                }
            )
            return

        text = pyperclip.paste()
        if not isinstance(text, str) or not text.strip():
            return
        key = ("text", text)
        if key == self._last:
            return
        self._last = key
        self.on_entry(
            {"kind": "text", "text": text[:20000], "time": datetime.now()}
        )
