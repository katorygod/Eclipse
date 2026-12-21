import ctypes
import hashlib
import io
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
user32.SetClipboardData.argtypes = (wintypes.UINT, ctypes.c_void_p)
user32.SetClipboardData.restype = ctypes.c_void_p

CF_DIB = 8
GMEM_MOVEABLE = 0x0002


def copy_text(text):
    pyperclip.copy(text)


def copy_image(img):
    """Put a PIL image on the Windows clipboard as CF_DIB."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    dib = buf.getvalue()[14:]  # drop BITMAPFILEHEADER
    if not user32.OpenClipboard(None):
        raise OSError("Clipboard is busy")
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(dib))
        if not handle:
            raise MemoryError("GlobalAlloc failed")
        ptr = kernel32.GlobalLock(handle)
        ctypes.memmove(ptr, dib, len(dib))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_DIB, handle):
            raise OSError("SetClipboardData failed")
    finally:
        user32.CloseClipboard()


def _image_key(img):
    return hashlib.md5(img.resize((32, 32)).tobytes()).hexdigest()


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
