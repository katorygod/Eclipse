import copy
import ctypes
import math
import os
import tempfile
import time
import tkinter as tk
from collections import Counter
from ctypes import wintypes
from functools import lru_cache

import pyperclip
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageGrab, ImageTk

from . import config, dnd, theme

TOOLS = config.PANEL_TOOLS
TOOL_KEYS = {key for key, _label in TOOLS}

PANEL_ICONS = {
    "select": "↖",
    "arrow": "↗",
    "rect": "▭",
    "brush": "✎",
    "highlighter": "▰",
    "text": "T",
    "blur": "▦",
    "gaussian": "◌",
    "ellipse": "◯",
    "lasso": "∿",
    "spotlight": "◐",
    "stamp": "①",
    "sticker": "★",
    "ruler": "↔",
    "picker": "⊙",
    "wrap": "▣",
    "grain": "░",
    "undo": "↶",
    "trim": "✂",
    "copy": "⧉",
    "save": "⤓",
    "pin": "⌖",
    "dnd": "⇗",
    "collapse": "−",
}

PANEL_HOTKEYS = {
    "select": "V",
    "wrap": "W",
    "grain": "G",
    "undo": "Ctrl+Z",
    "copy": "Ctrl+C",
    "save": "Ctrl+S",
    "collapse": "H",
}

PANEL_BUTTON_LABELS = {
    "wrap": "Обёртка (W)",
    "grain": "Шум (G)",
    "undo": "Отменить",
    "trim": "Обрезка",
    "copy": "Копировать",
    "save": "Сохранить",
    "pin": "Закрепить",
    "dnd": "DnD",
    "collapse": "−",
}

PANEL_ICON_FONT = ("Segoe UI Symbol", 11)

STICKERS = (
    ("check", "✓"),
    ("cross", "✕"),
    ("alert", "!"),
    ("cursor", "↖"),
)

WRAP_GRADIENTS = (
    ("Graphite", ((40, 40, 50), (30, 30, 40), (24, 24, 32), (12, 12, 16))),
    ("Ocean", ((56, 189, 248), (37, 99, 235), (30, 64, 175), (15, 23, 42))),
    ("Sunset", ((253, 186, 116), (244, 114, 182), (147, 51, 234), (49, 46, 129))),
    ("Forest", ((134, 239, 172), (52, 211, 153), (5, 150, 105), (6, 78, 59))),
    ("Amber", ((254, 240, 138), (251, 191, 36), (217, 119, 6), (120, 53, 15))),
    ("Midnight", ((99, 102, 241), (67, 56, 202), (30, 27, 75), (2, 6, 23))),
)

WRAP_FRAMES = ("none", "mac", "win")
WRAP_FRAME_LABELS = (("none", "Без рамки"), ("mac", "macOS"), ("win", "Windows 11"))
MAG_PIXELS = 10
MAG_CELL = 10
MAG_SIZE = MAG_PIXELS * MAG_CELL
MAG_BAR = 24

THICKNESSES = (
    ("thin", "Тонкая"),
    ("medium", "Средняя"),
    ("thick", "Толстая"),
)

COLORS = (
    ("Синий", theme.ACCENT),
    ("Красный", "#FF453A"),
    ("Зелёный", "#32D74B"),
    ("Жёлтый", "#FFD60A"),
    ("Белый", "#FFFFFF"),
    ("Чёрный", "#1C1C1E"),
)

GA_ROOT = 2
GW_HWNDNEXT = 2
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
PANEL_ALPHA = 0.85
HIGHLIGHT_ALPHA = 0.35
OBJECT_HANDLE_RADIUS = 4
OBJECT_CURSORS = {
    "nw": "size_nw_se",
    "ne": "size_ne_sw",
    "se": "size_nw_se",
    "sw": "size_ne_sw",
}
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
MIN_SELECTION = 10
HANDLE_RADIUS = 4
RESIZE_CURSORS = {
    "nw": "size_nw_se",
    "se": "size_nw_se",
    "ne": "size_ne_sw",
    "sw": "size_ne_sw",
    "n": "size_ns",
    "s": "size_ns",
    "e": "size_we",
    "w": "size_we",
}

try:
    _user32 = ctypes.windll.user32
    _dwmapi = ctypes.windll.dwmapi
    _user32.WindowFromPoint.argtypes = (wintypes.POINT,)
    _user32.WindowFromPoint.restype = wintypes.HWND
    _user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    _user32.GetAncestor.restype = wintypes.HWND
    _user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    _user32.GetWindow.restype = wintypes.HWND
    _user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    _user32.GetWindowRect.restype = wintypes.BOOL
    _user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.GetWindowThreadProcessId.argtypes = (
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    )
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.SetWindowPos.argtypes = (
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    )
    _user32.SetWindowPos.restype = wintypes.BOOL
    _dwmapi.DwmGetWindowAttribute.argtypes = (
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    _dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
except Exception:
    _user32 = _dwmapi = None


def _round_panel_region(panel, radius=24):
    """Clip the borderless overlay panel to a rounded capsule on Windows."""
    if _user32 is None:
        return
    try:
        hwnd = _user32.GetAncestor(panel.winfo_id(), GA_ROOT) or panel.winfo_id()
        rect = wintypes.RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            return
        try:
            dpi = ctypes.windll.user32.GetDpiForWindow(hwnd) or 96
        except Exception:
            dpi = 96
        r = max(2, min(int(radius * dpi / 96), height // 2))
        gdi32 = ctypes.windll.gdi32
        gdi32.CreateRoundRectRgn.argtypes = (ctypes.c_int,) * 6
        gdi32.CreateRoundRectRgn.restype = ctypes.c_void_p
        gdi32.DeleteObject.argtypes = (ctypes.c_void_p,)
        _user32.SetWindowRgn.argtypes = (ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL)
        _user32.SetWindowRgn.restype = ctypes.c_int
        rgn = gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, r * 2, r * 2)
        if rgn and not _user32.SetWindowRgn(hwnd, rgn, True):
            gdi32.DeleteObject(rgn)
    except Exception:
        pass


def _window_bounds(hwnd):
    """Visible frame of a window (DWM extended bounds exclude Win11 shadows)."""
    rect = wintypes.RECT()
    ok = False
    if _dwmapi is not None:
        ok = (
            _dwmapi.DwmGetWindowAttribute(
                hwnd,
                DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(rect),
                ctypes.sizeof(rect),
            )
            == 0
        )
    if not ok and _user32 is not None:
        ok = bool(_user32.GetWindowRect(hwnd, ctypes.byref(rect)))
    if not ok or rect.right <= rect.left or rect.bottom <= rect.top:
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def window_at(x, y, skip_hwnd=0, own_pid=0):
    """Screen-space bounds of the top-level app window under (x, y), or None.

    WindowFromPoint hits our own full-screen overlay, so when it lands on the
    overlay (or another window of this process) we scan z-order below it.
    """
    if _user32 is None:
        return None

    def usable(hwnd):
        if not hwnd or hwnd == skip_hwnd:
            return False
        if own_pid:
            pid = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == own_pid:
                return False
        if not _user32.IsWindowVisible(hwnd):
            return False
        name = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, name, 64)
        if name.value in ("Progman", "WorkerW"):
            return False
        if _dwmapi is not None:
            cloaked = ctypes.c_int(0)
            if (
                _dwmapi.DwmGetWindowAttribute(
                    hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
                )
                == 0
                and cloaked.value
            ):
                return False
        box = _window_bounds(hwnd)
        return bool(box and box[0] <= x < box[2] and box[1] <= y < box[3])

    hwnd = _user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    root = _user32.GetAncestor(hwnd, GA_ROOT) if hwnd else None
    if usable(root):
        return _window_bounds(root)
    start = skip_hwnd or root
    if not start:
        return None
    current = _user32.GetWindow(start, GW_HWNDNEXT)
    while current:
        if usable(current):
            return _window_bounds(current)
        current = _user32.GetWindow(current, GW_HWNDNEXT)
    return None


def wrap_image(image, padding=36, radius=16, gradient=0, frame="none"):
    """Screenshot on a gradient card with rounded corners, shadow and optional window chrome."""
    src = image.convert("RGBA")
    w, h = src.size
    try:
        idx = int(gradient)
    except (TypeError, ValueError):
        idx = 0
    c00, c10, c01, c11 = WRAP_GRADIENTS[idx % len(WRAP_GRADIENTS)][1]
    frame = frame if frame in ("mac", "win") else "none"
    bar = 30 if frame == "mac" else 34 if frame == "win" else 0
    width, height = w + padding * 2, h + padding * 2 + bar
    corners = Image.new("RGB", (2, 2))
    corners.putpixel((0, 0), c00)
    corners.putpixel((1, 0), c10)
    corners.putpixel((0, 1), c01)
    corners.putpixel((1, 1), c11)
    out = corners.resize((width, height), Image.BICUBIC).convert("RGBA")

    box = (padding, padding, padding + w - 1, padding + h + bar - 1)
    shadow_alpha = Image.new("L", (width, height), 0)
    ImageDraw.Draw(shadow_alpha).rounded_rectangle(box, radius, fill=190)
    shadow_alpha = shadow_alpha.filter(ImageFilter.GaussianBlur(14))
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow.putalpha(shadow_alpha)
    out.alpha_composite(shadow, (0, 8))

    if bar:
        chrome = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(chrome).rounded_rectangle(box, radius, fill=(28, 28, 32, 255))
        out.alpha_composite(chrome)
        d = ImageDraw.Draw(out)
        if frame == "mac":
            cy = padding + bar / 2
            for i, color in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
                cx = padding + 16 + i * 16
                d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=color)
        else:
            cy = padding + bar / 2
            glyph = (225, 225, 230)
            close_x = padding + w - 22
            min_x = close_x - 46
            max_x = close_x - 24
            d.line((min_x - 5, cy, min_x + 5, cy), fill=glyph, width=2)
            d.rectangle((max_x - 4, cy - 4, max_x + 4, cy + 4), outline=glyph, width=1)
            d.line((close_x - 4, cy - 4, close_x + 4, cy + 4), fill=glyph, width=2)
            d.line((close_x - 4, cy + 4, close_x + 4, cy - 4), fill=glyph, width=2)
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, -bar, w - 1, h - 1), radius, fill=255)
        fg = src.copy()
        fg.putalpha(ImageChops.multiply(mask, src.getchannel("A")))
        out.alpha_composite(fg, (padding, padding + bar))
    else:
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
        fg = src.copy()
        fg.putalpha(ImageChops.multiply(mask, src.getchannel("A")))
        out.alpha_composite(fg, (padding, padding))
    ImageDraw.Draw(out).rounded_rectangle(box, radius, outline=(255, 255, 255, 36), width=1)
    return out.convert("RGB")


def spotlight_multi(image, boxes, opacity=0.6):
    """Dim everything outside the union of several accent boxes at once."""
    base = image.convert("RGBA")
    l, t, r, b = 0, 0, base.width, base.height
    layer = Image.new("RGBA", base.size, (0, 0, 0, int(255 * opacity)))
    draw = ImageDraw.Draw(layer)
    for box in boxes:
        x1, y1, x2, y2 = _clamp_box(box, base.width, base.height)
        x1, y1 = max(l, x1), max(t, y1)
        x2, y2 = min(r, x2), min(b, y2)
        if x2 - x1 >= 1 and y2 - y1 >= 1:
            draw.rectangle((x1, y1, x2 - 1, y2 - 1), fill=(0, 0, 0, 0))
    return Image.alpha_composite(base, layer).convert("RGB")


def spotlight(image, box, opacity=0.6):
    """Dim everything outside box except the selected accent area."""
    return spotlight_multi(image, [box], opacity=opacity)


def selection_outline_coords(box):
    """Inset a 2px Tk rectangle so its stroke stays inside the cropped box."""
    x1, y1, x2, y2 = box
    return (x1 + 1, y1 + 1, x2 - 1, y2 - 1)


def resize_box(box, direction, dx, dy, vw, vh, min_size=MIN_SELECTION):
    """Move the dragged edge/corner of box, clamped to the screen and min size."""
    x1, y1, x2, y2 = box
    left, top, right, bottom = x1, y1, x2, y2
    if "w" in direction:
        left = min(max(x1 + dx, 0), x2 - min_size)
    if "e" in direction:
        right = max(min(x2 + dx, vw), x1 + min_size)
    if "n" in direction:
        top = min(max(y1 + dy, 0), y2 - min_size)
    if "s" in direction:
        bottom = max(min(y2 + dy, vh), y1 + min_size)
    return (left, top, right, bottom)


def panel_position(anchor_x, box, pw, ph, vx, vy, vw, vh, gap=8, center=None):
    x1, y1, x2, y2 = box
    if center is None:
        center = pw / 2
    x = min(max(round(anchor_x - center), vx), max(vx, vx + vw - pw))
    y = vy + y2 + gap
    if y + ph > vy + vh:
        y = vy + y1 - ph - gap
    y = min(max(y, vy), max(vy, vy + vh - ph))
    return x, y


def compact_panel_position(box, pw, ph, vx, vy, vw, vh, gap=8, margin=8):
    """Vertical capsule at the selection's right, or inside its right edge."""
    x1, y1, x2, y2 = box
    max_x = max(vx + margin, vx + vw - pw - margin)
    right_x = vx + x2 + gap
    if right_x <= vx + vw - margin - pw:
        x = right_x
    else:
        x = vx + x2 - gap - pw
    x = min(max(x, vx + margin), max_x)
    max_y = max(vy + margin, vy + vh - ph - margin)
    y = vy + (y1 + y2 - ph) // 2
    y = min(max(y, vy + margin), max_y)
    return x, y


@lru_cache(maxsize=32)
def _stamp_font(size):
    for name in ("SegUIVar.ttf", "segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


@lru_cache(maxsize=32)
def _text_font(size):
    for name in ("SegUIVar.ttf", "segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def wrap_text(text, font, max_width):
    """Word-wrap text to max_width pixels; long words break by character."""
    max_width = max(1, max_width)
    lines = []
    for paragraph in (text or "").split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = ""
        for word in words:
            trial = f"{current} {word}".strip()
            if font.getlength(trial) <= max_width:
                current = trial
                continue
            if current:
                lines.append(current)
                current = ""
            if font.getlength(word) <= max_width:
                current = word
                continue
            for ch in word:
                if current and font.getlength(current + ch) > max_width:
                    lines.append(current)
                    current = ch
                else:
                    current += ch
            # The leftover piece continues as the current line.
        lines.append(current)
    return lines or [""]


def contrast_color(hex_color):
    """Readable foreground (dark/white) for a given background color."""
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    return "#1C1C1E" if luminance > 0.65 else "#FFFFFF"


def draw_stamp(image, x, y, number, radius=16, color=None):
    """Place a colored badge with a contrasting number centered at (x, y)."""
    base = image.convert("RGBA")
    cx = min(max(int(x), 0), base.width - 1)
    cy = min(max(int(y), 0), base.height - 1)
    fill = color or theme.ACCENT
    accent = tuple(int(fill[i : i + 2], 16) for i in (1, 3, 5))
    fg = contrast_color(fill)
    draw = ImageDraw.Draw(base)
    text = str(number)
    size = int(radius * 1.2)
    font = _stamp_font(size)
    while size > 8:
        l, t, r, b = draw.textbbox((0, 0), text, font=font)
        if r - l <= radius * 1.5 and b - t <= radius * 1.4:
            break
        size -= 1
        font = _stamp_font(size)
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    draw.ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        fill=accent,
        outline=fg,
        width=2,
    )
    draw.text((cx - (l + r) / 2, cy - (t + b) / 2), text, font=font, fill=fg)
    return base.convert("RGB")


def virtual_screen():
    user32 = ctypes.windll.user32
    return (
        user32.GetSystemMetrics(76),  # SM_XVIRTUALSCREEN
        user32.GetSystemMetrics(77),  # SM_YVIRTUALSCREEN
        user32.GetSystemMetrics(78),  # SM_CXVIRTUALSCREEN
        user32.GetSystemMetrics(79),  # SM_CYVIRTUALSCREEN
    )


def arrow_head(x1, y1, x2, y2, length=14, spread=0.5):
    """Polygon points (tip first) for an arrow head ending at (x2, y2)."""
    angle = math.atan2(y2 - y1, x2 - x1)
    return [
        (x2, y2),
        (x2 - length * math.cos(angle - spread), y2 - length * math.sin(angle - spread)),
        (x2 - length * math.cos(angle + spread), y2 - length * math.sin(angle + spread)),
    ]


def pixelate(img, box, strength=12):
    region = img.crop(box)
    w, h = region.size
    small = region.resize(
        (max(1, w // strength), max(1, h // strength)), Image.NEAREST
    )
    return small.resize((w, h), Image.NEAREST)


def blur_region(img, box, radius=12):
    return img.crop(box).filter(ImageFilter.GaussianBlur(radius))


def smart_trim_box(image, padding=16, tolerance=16):
    """Crop box that trims a uniform edge background and keeps symmetric padding."""
    img = image.convert("RGB")
    w, h = img.size
    if w < 2 or h < 2:
        return (0, 0, w, h)
    px = img.load()
    border = []
    for x in range(w):
        border.append(px[x, 0])
        border.append(px[x, h - 1])
    for y in range(1, h - 1):
        border.append(px[0, y])
        border.append(px[w - 1, y])
    bg = Counter(border).most_common(1)[0][0]
    diff = ImageChops.difference(img, Image.new("RGB", (w, h), bg))
    r, g, b = diff.split()
    mask = ImageChops.lighter(ImageChops.lighter(r, g), b).point(
        lambda v: 255 if v > tolerance else 0
    )
    bbox = mask.getbbox()
    if not bbox:
        return (0, 0, w, h)
    left, top, right, bottom = bbox
    return (
        max(0, left - padding),
        max(0, top - padding),
        min(w, right + padding),
        min(h, bottom + padding),
    )


def measure_extent(image, x, y, tolerance=32):
    """Bounds of the contiguous similar-color element around (x, y), inclusive."""
    img = image.convert("RGB")
    w, h = img.size
    x = min(max(int(x), 0), w - 1)
    y = min(max(int(y), 0), h - 1)
    target = img.getpixel((x, y))

    def same(px):
        return (
            abs(px[0] - target[0]) <= tolerance
            and abs(px[1] - target[1]) <= tolerance
            and abs(px[2] - target[2]) <= tolerance
        )

    left = x
    while left > 0 and same(img.getpixel((left - 1, y))):
        left -= 1
    right = x
    while right < w - 1 and same(img.getpixel((right + 1, y))):
        right += 1
    top = y
    while top > 0 and same(img.getpixel((x, top - 1))):
        top -= 1
    bottom = y
    while bottom < h - 1 and same(img.getpixel((x, bottom + 1))):
        bottom += 1
    return left, top, right, bottom


def image_hex(image, x, y):
    w, h = image.size
    px = image.getpixel(
        (min(max(int(x), 0), w - 1), min(max(int(y), 0), h - 1))
    )
    return "#{:02X}{:02X}{:02X}".format(*px[:3])


_MAG_OVERLAY = None


def _magnifier_overlay():
    global _MAG_OVERLAY
    if _MAG_OVERLAY is not None:
        return _MAG_OVERLAY
    grid = Image.new("RGBA", (MAG_SIZE, MAG_SIZE), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for k in range(1, MAG_PIXELS):
        gd.line((k * MAG_CELL, 0, k * MAG_CELL, MAG_SIZE), fill=(255, 255, 255, 70))
        gd.line((0, k * MAG_CELL, MAG_SIZE, k * MAG_CELL), fill=(255, 255, 255, 70))
    center = MAG_SIZE // 2
    gd.line((center + 1, 0, center + 1, MAG_SIZE), fill=(0, 0, 0, 200))
    gd.line((0, center + 1, MAG_SIZE, center + 1), fill=(0, 0, 0, 200))
    gd.line((center, 0, center, MAG_SIZE), fill=(255, 255, 255, 255))
    gd.line((0, center, MAG_SIZE, center), fill=(255, 255, 255, 255))
    _MAG_OVERLAY = grid
    return grid


def magnifier_image(source, cx, cy, copied=False):
    """10x10 px pixel zoom with grid, crosshair and HEX readout."""
    img = source if source.mode == "RGB" else source.convert("RGB")
    w, h = img.size
    cx = min(max(int(cx), 0), w - 1)
    cy = min(max(int(cy), 0), h - 1)
    half = MAG_PIXELS // 2
    zoom = Image.new("RGB", (MAG_PIXELS, MAG_PIXELS))
    for j in range(MAG_PIXELS):
        for i in range(MAG_PIXELS):
            px = min(max(cx - half + i, 0), w - 1)
            py = min(max(cy - half + j, 0), h - 1)
            zoom.putpixel((i, j), img.getpixel((px, py))[:3])
    zoom = zoom.resize((MAG_SIZE, MAG_SIZE), Image.NEAREST).convert("RGBA")
    zoom = Image.alpha_composite(zoom, _magnifier_overlay())

    color = image_hex(img, cx, cy)
    canvas = Image.new("RGB", (MAG_SIZE, MAG_SIZE + MAG_BAR), (10, 10, 10))
    canvas.paste(zoom.convert("RGB"), (0, 0))
    d = ImageDraw.Draw(canvas)
    rgb = tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))
    d.rectangle((6, MAG_SIZE + 6, 17, MAG_SIZE + 17), fill=rgb, outline=(255, 255, 255))
    label = f"{color} OK" if copied else color
    d.text((24, MAG_SIZE + 5), label, fill=(255, 255, 255), font=_text_font(11))
    d.rectangle((0, 0, MAG_SIZE - 1, MAG_SIZE + MAG_BAR - 1), outline=(60, 60, 64))
    return canvas


def draw_sticker(image, obj):
    """Draw a minimal vector sticker (check/cross/alert/cursor) with supersampling."""
    size = max(12, int(obj.get("size", 48)))
    icon = obj.get("icon", "check")
    color = obj.get("color", theme.ACCENT)
    x, y = obj.get("center", (0, 0))
    scale = 4
    s = size * scale
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def p(u, v):
        return (u * s, v * s)

    def stroke(points, width=0.16):
        w = max(2, int(round(s * width)))
        coords = [(int(round(px)), int(round(py))) for px, py in points]
        d.line(coords, fill=color, width=w, joint="curve")
        r = w / 2
        for px, py in coords:
            d.ellipse((px - r, py - r, px + r, py + r), fill=color)

    if icon == "check":
        stroke([p(0.18, 0.52), p(0.40, 0.74), p(0.84, 0.26)], 0.16)
    elif icon == "cross":
        stroke([p(0.22, 0.22), p(0.78, 0.78)], 0.16)
        stroke([p(0.78, 0.22), p(0.22, 0.78)], 0.16)
    elif icon == "alert":
        stroke([p(0.5, 0.15), p(0.5, 0.58)], 0.17)
        r = s * 0.10
        cx, cy = p(0.5, 0.85)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
    elif icon == "cursor":
        d.polygon(
            [
                p(0.16, 0.08),
                p(0.16, 0.80),
                p(0.36, 0.62),
                p(0.52, 0.92),
                p(0.66, 0.85),
                p(0.50, 0.56),
                p(0.80, 0.54),
            ],
            fill=color,
        )
    layer = layer.resize((size, size), Image.LANCZOS)
    image.paste(layer, (int(round(x - size / 2)), int(round(y - size / 2))), layer)
    return image


def _clamp_box(box, width, height):
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    left, right = sorted((max(0, min(x1, width)), max(0, min(x2, width))))
    top, bottom = sorted((max(0, min(y1, height)), max(0, min(y2, height))))
    return (left, top, right, bottom)


def _text_layout(obj):
    """Font, wrapped lines, spacing and pixel box for a text object."""
    text = str(obj.get("text", ""))
    size = max(8, int(obj.get("size", 22)))
    font = _text_font(size)
    width = obj.get("width")
    if width:
        lines = wrap_text(text, font, max(20, int(width) - 2))
    else:
        lines = text.split("\n") if text else [""]
    spacing = max(2, int(round(size * 0.25)))
    line_h = max(1, int(round(size * 1.3)))
    box_w = max(1, int(math.ceil(max(font.getlength(line) for line in lines))))
    box_h = max(1, len(lines) * line_h + spacing * max(0, len(lines) - 1))
    return font, lines, spacing, box_w, box_h


def object_bbox(obj):
    """Bounding box (image coordinates) used for hit-testing and handles."""
    kind = obj.get("kind")
    if kind == "arrow":
        (x1, y1), (x2, y2) = obj["start"], obj["end"]
        margin = max(6, int(obj.get("width", 3)) * 2)
        return (
            min(x1, x2) - margin,
            min(y1, y2) - margin,
            max(x1, x2) + margin,
            max(y1, y2) + margin,
        )
    if kind in ("rect", "blur", "gaussian", "spotlight", "cutout_ellipse"):
        x1, y1, x2, y2 = obj["box"]
        margin = max(2, int(obj.get("width", 3)))
        return (
            min(x1, x2) - margin,
            min(y1, y2) - margin,
            max(x1, x2) + margin,
            max(y1, y2) + margin,
        )
    if kind in ("brush", "highlighter", "cutout_lasso"):
        points = obj.get("points") or [(0, 0)]
        margin = max(2, int(obj.get("width", 3)) // 2 + 1)
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)
    if kind == "text":
        x, y = obj.get("pos", (0, 0))
        _, _, _, w, h = _text_layout(obj)
        return (x, y, x + w, y + h)
    if kind == "stamp":
        x, y = obj.get("center", (0, 0))
        radius = max(8, int(obj.get("radius", 16)))
        return (x - radius, y - radius, x + radius, y + radius)
    if kind == "sticker":
        x, y = obj.get("center", (0, 0))
        half = max(8, int(obj.get("size", 48))) / 2
        return (x - half, y - half, x + half, y + half)
    return (0, 0, 0, 0)


def move_object(obj, dx, dy):
    """Translate an object in place."""
    kind = obj.get("kind")
    if kind == "arrow":
        obj["start"] = (obj["start"][0] + dx, obj["start"][1] + dy)
        obj["end"] = (obj["end"][0] + dx, obj["end"][1] + dy)
    elif kind in ("rect", "blur", "gaussian", "spotlight", "cutout_ellipse"):
        x1, y1, x2, y2 = obj["box"]
        obj["box"] = (x1 + dx, y1 + dy, x2 + dx, y2 + dy)
    elif kind in ("brush", "highlighter", "cutout_lasso"):
        obj["points"] = [(x + dx, y + dy) for x, y in obj.get("points", [])]
    elif kind == "text":
        x, y = obj.get("pos", (0, 0))
        obj["pos"] = (x + dx, y + dy)
    elif kind in ("stamp", "sticker"):
        x, y = obj.get("center", (0, 0))
        obj["center"] = (x + dx, y + dy)
    return obj


def scale_object(obj, anchor, sx, sy):
    """Scale an object in place around anchor; text grows its font/width."""
    ax, ay = anchor

    def point(x, y):
        return (ax + (x - ax) * sx, ay + (y - ay) * sy)

    kind = obj.get("kind")
    if kind == "arrow":
        obj["start"] = point(*obj["start"])
        obj["end"] = point(*obj["end"])
    elif kind in ("rect", "blur", "gaussian", "spotlight", "cutout_ellipse"):
        x1, y1, x2, y2 = obj["box"]
        nx1, ny1 = point(x1, y1)
        nx2, ny2 = point(x2, y2)
        obj["box"] = (nx1, ny1, nx2, ny2)
    elif kind in ("brush", "highlighter", "cutout_lasso"):
        obj["points"] = [point(x, y) for x, y in obj.get("points", [])]
    elif kind == "text":
        obj["pos"] = point(*obj.get("pos", (0, 0)))
        factor = (sx + sy) / 2
        obj["size"] = max(8, min(96, int(round(obj.get("size", 22) * factor))))
        if obj.get("width"):
            obj["width"] = max(40, int(round(obj["width"] * sx)))
    elif kind == "stamp":
        obj["center"] = point(*obj.get("center", (0, 0)))
        factor = min(sx, sy)
        obj["radius"] = max(8, min(96, int(round(obj.get("radius", 16) * factor))))
    elif kind == "sticker":
        obj["center"] = point(*obj.get("center", (0, 0)))
        factor = (sx + sy) / 2
        obj["size"] = max(12, min(256, int(round(obj.get("size", 48) * factor))))
    return obj


def _render_stroke(img, obj):
    points = [(int(round(x)), int(round(y))) for x, y in obj.get("points") or []]
    if not points:
        return img
    width = max(1, int(obj.get("width", 3)))
    color = obj.get("color", theme.ACCENT)
    r = width / 2
    if obj.get("kind") == "highlighter":
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        rgb = tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))
        fill = rgb + (int(round(255 * HIGHLIGHT_ALPHA)),)
        if len(points) == 1:
            x, y = points[0]
            draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)
        else:
            draw.line(points, fill=fill, width=width, joint="curve")
            for x, y in (points[0], points[-1]):
                draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)
        return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)
    if len(points) == 1:
        x, y = points[0]
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)
    else:
        draw.line(points, fill=color, width=width, joint="curve")
        for x, y in (points[0], points[-1]):
            draw.ellipse((x - r, y - r, x + r, y + r), fill=color)
    return img


def render_objects(base, objects):
    """Draw every vector object over a copy of the base screenshot."""
    img = base.convert("RGB").copy()
    width, height = img.size
    spot_boxes = []
    for obj in objects:
        if obj.get("kind") == "spotlight":
            box = _clamp_box(obj["box"], width, height)
            if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
                spot_boxes.append(box)
    spot_applied = False
    cutouts = []
    for obj in objects:
        kind = obj.get("kind")
        if kind == "arrow":
            w = max(1, int(obj.get("width", 3)))
            x1, y1 = obj["start"]
            x2, y2 = obj["end"]
            draw = ImageDraw.Draw(img)
            draw.line((x1, y1, x2, y2), fill=obj["color"], width=w)
            draw.polygon(
                arrow_head(x1, y1, x2, y2, length=max(14, w * 3)),
                fill=obj["color"],
            )
        elif kind == "rect":
            x1, y1, x2, y2 = obj["box"]
            ImageDraw.Draw(img).rectangle(
                (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                outline=obj["color"],
                width=max(1, int(obj.get("width", 3))),
            )
        elif kind in ("brush", "highlighter"):
            img = _render_stroke(img, obj)
        elif kind == "text":
            font, lines, spacing, _, _ = _text_layout(obj)
            ImageDraw.Draw(img).multiline_text(
                tuple(obj.get("pos", (0, 0))),
                "\n".join(lines),
                fill=obj.get("color", theme.ACCENT),
                font=font,
                spacing=spacing,
            )
        elif kind == "stamp":
            x, y = obj.get("center", (0, 0))
            img = draw_stamp(
                img,
                x,
                y,
                obj.get("number", 1),
                radius=max(8, int(obj.get("radius", 16))),
                color=obj.get("color"),
            )
        elif kind == "sticker":
            img = draw_sticker(img, obj)
        elif kind == "blur":
            box = _clamp_box(obj["box"], width, height)
            if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
                img.paste(pixelate(img, box), (box[0], box[1]))
        elif kind == "gaussian":
            box = _clamp_box(obj["box"], width, height)
            if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
                img.paste(blur_region(img, box), (box[0], box[1]))
        elif kind == "spotlight":
            if not spot_applied and spot_boxes:
                img = spotlight_multi(img, spot_boxes)
                spot_applied = True
        elif kind in ("cutout_ellipse", "cutout_lasso"):
            cutouts.append(obj)
    if cutouts:
        mask = Image.new("L", (width, height), 0)
        md = ImageDraw.Draw(mask)
        for obj in cutouts:
            if obj["kind"] == "cutout_ellipse":
                box = _clamp_box(obj["box"], width, height)
                if box[2] > box[0] and box[3] > box[1]:
                    md.ellipse((box[0], box[1], box[2] - 1, box[3] - 1), fill=255)
            else:
                pts = [
                    (int(round(x)), int(round(y)))
                    for x, y in obj.get("points", [])
                ]
                if len(pts) >= 3:
                    md.polygon(pts, fill=255)
        rgba = img.convert("RGBA")
        rgba.putalpha(mask)
        img = rgba
    return img


CHECKER_CELL = 8
CHECKER_DARK = "#181B20"
CHECKER_LIGHT = "#232730"


def _has_alpha(image):
    return image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    )


def checkerboard_preview(image, cell=CHECKER_CELL):
    """Composite RGBA work onto a dark checkerboard so cutout transparency is visible."""
    if not _has_alpha(image):
        return image
    rgba = image.convert("RGBA")
    w, h = rgba.size
    tile = Image.new("RGB", (cell * 2, cell * 2), CHECKER_DARK)
    td = ImageDraw.Draw(tile)
    td.rectangle((0, 0, cell - 1, cell - 1), fill=CHECKER_LIGHT)
    td.rectangle((cell, cell, cell * 2 - 1, cell * 2 - 1), fill=CHECKER_LIGHT)
    board = Image.new("RGB", (w, h), CHECKER_DARK)
    for y in range(0, h, cell * 2):
        for x in range(0, w, cell * 2):
            board.paste(tile, (x, y))
    board.paste(rgba, (0, 0), rgba.getchannel("A"))
    return board


def crop_to_content(image):
    """Trim a cutout RGBA snapshot to its alpha bounding box, keeping alpha=0 outside."""
    if not _has_alpha(image):
        return image
    rgba = image.convert("RGBA")
    bbox = rgba.getchannel("A").getbbox()
    if bbox and bbox != (0, 0, rgba.width, rgba.height):
        return rgba.crop(bbox)
    return rgba


def add_grain(image, strength):
    """Add subtle monochrome film grain; strength is a 0..100 percentage."""
    try:
        strength = max(0, min(100, int(strength)))
    except (TypeError, ValueError):
        strength = 0
    if strength <= 0:
        return image.copy()
    has_alpha = image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info
    )
    result = image.convert("RGB")
    noise = Image.effect_noise(result.size, max(1, strength)).convert("L")
    grain = Image.merge("RGB", (noise, noise, noise))
    noisy = ImageChops.add(result, grain, scale=1.0, offset=-128)
    if has_alpha:
        rgba = noisy.convert("RGBA")
        rgba.putalpha(image.convert("RGBA").getchannel("A"))
        return rgba
    return noisy


class Overlay:
    """Dimmed full-screen shot, drag selection, annotation tools and action bar."""

    def __init__(self, master, on_action, on_region=None):
        self.master = master
        self.on_action = on_action
        self.on_region = on_region
        self.win = None
        self.panel = None
        self.shot = None
        self.work = None
        self.tool = None
        self.box = None
        self.start = None
        self.drawing = None
        self.undo_stack = []
        self.tool_buttons = {}
        self.panel_buttons = {}
        self.panel_style = "expanded"
        self.panel_items = config.active_panel_items({})
        self.panel_layout = config.active_panel_rows({})
        self.panel_main_bar = None
        self.panel_rows = []
        self.panel_copy_button = None
        self.tooltip = None
        self.tooltip_label = None
        self.tooltip_text = None
        self.photo = None
        self.work_item = None
        self.pick_bg = self.pick_swatch = self.pick_text = None
        self.wrap = False
        self.stamp_count = 0
        self.hover_box = None
        self.press_box = None
        self.preview = None
        self.overlay_hwnd = 0
        self.wrap_button = None
        self.collapsed = False
        self.panel_frame = None
        self.panel_body = None
        self.panel_pill = None
        self.panel_size = (0, 0)
        self.panel_full_size = (0, 0)
        self.panel_copy_center = 0
        self.panel_size_label = None
        self.handles = {}
        self.resizing = None
        self.color = theme.ACCENT
        self.color_buttons = {}
        self.thickness = "medium"
        self.thickness_buttons = {}
        self.text_edit = None
        self.text_drag = None
        self.quick_action = None
        self.panel_anchor = None
        self.wrap_default = False
        self.wrap_padding = 36
        self.wrap_radius = 16
        self.default_color = theme.ACCENT
        self.base = None
        self.objects = []
        self.selected = None
        self.obj_drag = None
        self.obj_frame = None
        self.obj_handles = {}
        self.grain = False
        self.grain_strength = 9
        self.grain_button = None
        self.wrap_preset = 0
        self.wrap_frame = "none"
        self.sticker = "check"
        self.magnifier_photo = None
        self.magnifier_item = None
        self.magnifier_hex = None
        self.magnifier_args = None
        self._magnifier_key = None
        self._hover_key = None
        self.photo_size = None
        self.ruler_items = []
        self.wrap_row = None
        self.wrap_preset_buttons = {}
        self.frame_button = None
        self.frame_buttons = {}
        self.wrap_preset_label = None
        self.sticker_buttons = {}

    def apply_config(self, cfg):
        self.wrap_default = bool(cfg.get("wrap_default", False))
        try:
            self.wrap_padding = max(0, min(200, int(cfg.get("wrap_padding", 36))))
        except (TypeError, ValueError):
            self.wrap_padding = 36
        try:
            self.wrap_radius = max(0, min(100, int(cfg.get("wrap_radius", 16))))
        except (TypeError, ValueError):
            self.wrap_radius = 16
        try:
            self.grain_strength = max(0, min(100, int(cfg.get("grain_strength", 9))))
        except (TypeError, ValueError):
            self.grain_strength = 9
        try:
            self.wrap_preset = max(
                0, min(len(WRAP_GRADIENTS) - 1, int(cfg.get("wrap_preset", 0)))
            )
        except (TypeError, ValueError):
            self.wrap_preset = 0
        frame = cfg.get("wrap_frame", "none")
        self.wrap_frame = frame if frame in WRAP_FRAMES else "none"
        color = cfg.get("accent_color", theme.ACCENT)
        if isinstance(color, str) and len(color) == 7 and color.startswith("#"):
            self.default_color = color
        else:
            self.default_color = theme.ACCENT
        self.panel_style = config.panel_style(cfg)
        self.panel_items = config.active_panel_items(cfg)
        self.panel_layout = config.active_panel_rows(cfg)
        if self.win:
            self.wrap = self.wrap_default
            self.color = self.default_color

    # --- lifecycle -----------------------------------------------------

    def show(self, action=None, edit=None):
        if self.win:
            return
        self.vx, self.vy, self.vw, self.vh = virtual_screen()
        self.shot = ImageGrab.grab(
            bbox=(self.vx, self.vy, self.vx + self.vw, self.vy + self.vh),
            all_screens=True,
        )
        self.dim = ImageTk.PhotoImage(ImageEnhance.Brightness(self.shot).enhance(0.45))

        win = tk.Toplevel(self.master)
        self.win = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        # "+-1920+0" is Tk's absolute negative virtual-screen coordinate form.
        win.geometry(f"{self.vw}x{self.vh}+{self.vx}+{self.vy}")
        win.configure(bg="black")

        canvas = tk.Canvas(win, bg="black", highlightthickness=0, cursor="crosshair")
        canvas.pack(fill="both", expand=True)
        canvas.create_image(0, 0, anchor="nw", image=self.dim)
        self.hint = canvas.create_text(
            self.vw // 2,
            24,
            text="Выделите область   ·   Esc — отмена",
            fill=theme.TEXT,
            font=theme.FONT_SMALL,
        )
        canvas.bind("<Button-1>", self._down)
        canvas.bind("<B1-Motion>", self._move)
        canvas.bind("<Motion>", self._motion)
        canvas.bind("<ButtonRelease-1>", self._up)
        canvas.bind("<Button-3>", lambda _e: self.close())
        win.bind_all("<Escape>", lambda _e: self.close())
        win.bind_all("<Control-KeyPress>", self._ctrl_key)
        win.bind("<KeyPress>", self._key_press)
        win.bind("<FocusIn>", lambda _e: win.after_idle(self._raise_panel))
        win.bind_all("<Left>", lambda e: self._arrow_key(e, -1, 0))
        win.bind_all("<Right>", lambda e: self._arrow_key(e, 1, 0))
        win.bind_all("<Up>", lambda e: self._arrow_key(e, 0, -1))
        win.bind_all("<Down>", lambda e: self._arrow_key(e, 0, 1))
        win.bind_all("<Delete>", self._key_delete)
        win.bind_all("<BackSpace>", self._key_delete)
        canvas.bind("<Double-Button-1>", self._double_click)

        self.canvas = canvas
        self.panel = None
        self.work = None
        self.box = None
        self.tool = None
        self.start = None
        self.drawing = None
        self.undo_stack = []
        self.tool_buttons = {}
        self.panel_buttons = {}
        self.panel_main_bar = None
        self.panel_rows = []
        self.panel_copy_button = None
        self.tooltip = None
        self.tooltip_label = None
        self.tooltip_text = None
        self.photo = None
        self.work_item = None
        self.rect = None
        self.size_label = None
        self.outline = None
        self.pick_bg = self.pick_swatch = self.pick_text = None
        self.wrap = self.wrap_default
        self.stamp_count = 0
        self.hover_box = None
        self.press_box = None
        self.preview = None
        self.wrap_button = None
        self.color = self.default_color
        self.color_buttons = {}
        self.thickness = "medium"
        self.thickness_buttons = {}
        self.text_edit = None
        self.text_drag = None
        self.quick_action = action
        self.panel_anchor = None
        self.collapsed = False
        self.base = None
        self.objects = []
        self.selected = None
        self.obj_drag = None
        self.obj_frame = None
        self.obj_handles = {}
        self.grain = False
        self.grain_button = None
        self.magnifier_photo = None
        self.magnifier_item = None
        self.magnifier_hex = None
        self.magnifier_args = None
        self._magnifier_key = None
        self._hover_key = None
        self.photo_size = None
        self.ruler_items = []
        self.wrap_row = None
        self.wrap_preset_buttons = {}
        self.frame_button = None
        self.frame_buttons = {}
        self.wrap_preset_label = None
        self.sticker_buttons = {}
        self.panel_frame = None
        self.panel_body = None
        self.panel_pill = None
        self.panel_size = (0, 0)
        self.panel_full_size = (0, 0)
        self.panel_copy_center = 0
        self.panel_size_label = None
        self.handles = {}
        self.resizing = None
        try:
            self.overlay_hwnd = (
                _user32.GetAncestor(win.winfo_id(), GA_ROOT) or win.winfo_id()
            )
        except Exception:
            self.overlay_hwnd = 0
        win.focus_force()
        if edit is not None:
            self._start_edit(edit)

    def _start_edit(self, edit):
        base = edit.get("base")
        if base is None:
            return
        base = base.copy()
        self.wrap = bool(edit.get("wrap", self.wrap_default))
        try:
            self.wrap_padding = max(0, min(200, int(edit.get("wrap_padding", self.wrap_padding))))
            self.wrap_radius = max(0, min(100, int(edit.get("wrap_radius", self.wrap_radius))))
            self.wrap_preset = max(
                0,
                min(
                    len(WRAP_GRADIENTS) - 1,
                    int(edit.get("wrap_preset", self.wrap_preset)),
                ),
            )
            self.grain_strength = max(
                0, min(100, int(edit.get("grain_strength", self.grain_strength)))
            )
        except (TypeError, ValueError):
            pass
        frame = edit.get("wrap_frame", self.wrap_frame)
        self.wrap_frame = frame if frame in WRAP_FRAMES else self.wrap_frame
        self.grain = bool(edit.get("grain", False))
        w, h = base.size
        region = edit.get("region")
        if region and len(region) == 4:
            x = int(region[0]) - self.vx
            y = int(region[1]) - self.vy
        else:
            x = (self.vw - w) // 2
            y = (self.vh - h) // 2
        x = max(0, min(x, max(0, self.vw - w)))
        y = max(0, min(y, max(0, self.vh - h)))
        box = (x, y, x + w, y + h)
        self._complete_selection(box, (x + w, y + h))
        self.base = base
        self.objects = copy.deepcopy(edit.get("objects") or [])
        self.stamp_count = max(
            [int(o.get("number", 0)) for o in self.objects if o.get("kind") == "stamp"]
            or [0]
        )
        self.undo_stack = []
        self.work = render_objects(self.base, self.objects)
        self._render()

    def _edit_meta(self):
        if self.base is None or self.box is None:
            return None
        return {
            "base": self.base.copy(),
            "objects": copy.deepcopy(self.objects),
            "wrap": bool(self.wrap),
            "wrap_padding": self.wrap_padding,
            "wrap_radius": self.wrap_radius,
            "wrap_preset": self.wrap_preset,
            "wrap_frame": self.wrap_frame,
            "grain": bool(self.grain),
            "grain_strength": self.grain_strength,
            "region": [
                self.vx + self.box[0],
                self.vy + self.box[1],
                self.vx + self.box[2],
                self.vy + self.box[3],
            ],
        }

    def close(self):
        if not self.win:
            return
        self._cancel_resize_job()
        self.resizing = None
        self._hide_tooltip()
        self.master.unbind_all("<Escape>")
        self.master.unbind_all("<Control-KeyPress>")
        self.master.unbind_all("<Delete>")
        self.master.unbind_all("<BackSpace>")
        for key in ("<Left>", "<Right>", "<Up>", "<Down>"):
            self.master.unbind_all(key)
        self._destroy_text()
        for widget in (self.panel, self.win):
            if widget is not None:
                try:
                    widget.destroy()
                except Exception:
                    pass
        self.panel = None
        self.win = None
        self.work = None
        self.shot = None
        self.box = None
        self.start = None
        self.drawing = None
        self.undo_stack = []
        self.tool_buttons = {}
        self.panel_buttons = {}
        self.panel_main_bar = None
        self.panel_rows = []
        self.panel_copy_button = None
        self.tooltip = None
        self.tooltip_label = None
        self.tooltip_text = None
        self.photo = None
        self.work_item = None
        self.pick_bg = self.pick_swatch = self.pick_text = None
        self.wrap = self.wrap_default
        self.stamp_count = 0
        self.hover_box = None
        self.press_box = None
        self.preview = None
        self.wrap_button = None
        self.color = self.default_color
        self.color_buttons = {}
        self.thickness = "medium"
        self.thickness_buttons = {}
        self.text_edit = None
        self.text_drag = None
        self.quick_action = None
        self.panel_anchor = None
        self.collapsed = False
        self.base = None
        self.objects = []
        self.selected = None
        self.obj_drag = None
        self.obj_frame = None
        self.obj_handles = {}
        self.grain = False
        self.grain_button = None
        self.magnifier_photo = None
        self.magnifier_item = None
        self.magnifier_hex = None
        self.magnifier_args = None
        self._magnifier_key = None
        self._hover_key = None
        self.photo_size = None
        self.ruler_items = []
        self.wrap_row = None
        self.wrap_preset_buttons = {}
        self.frame_button = None
        self.frame_buttons = {}
        self.wrap_preset_label = None
        self.sticker_buttons = {}
        self.panel_frame = None
        self.panel_body = None
        self.panel_pill = None
        self.panel_size = (0, 0)
        self.panel_full_size = (0, 0)
        self.panel_copy_center = 0
        self.panel_size_label = None
        self.handles = {}
        self.resizing = None
        self.overlay_hwnd = 0

    # --- selection -----------------------------------------------------

    def _down(self, event):
        if self.panel is not None:
            self._raise_panel()
            if self.win is not None:
                self.win.after_idle(self._raise_panel)
            if (
                self.work is not None
                and not self.text_edit
                and self._inside(event.x, event.y)
                and getattr(event, "state", 0) & (0x0008 | 0x20000)
            ):
                self._start_dnd()
                return
            if self.tool is None and not self.text_edit:
                if self._object_handle_at(event.x, event.y):
                    self._begin_object_drag(event.x, event.y)
                    return
                handle = self._handle_at(event.x, event.y)
                if handle:
                    self._begin_resize(handle, event.x, event.y)
                    return
                if self._object_at(event.x, event.y):
                    self._begin_object_drag(event.x, event.y)
                    return
            if self.tool == "picker":
                self._pick(event.x, event.y)
            elif self.tool == "ruler" and self._inside(event.x, event.y):
                self._show_ruler(event.x, event.y)
            elif self.tool == "select" and self._inside(event.x, event.y):
                self._begin_object_drag(event.x, event.y)
            elif self.tool == "stamp" and self._inside(event.x, event.y):
                self._place_stamp(event.x, event.y)
            elif self.tool == "sticker" and self._inside(event.x, event.y):
                self._place_sticker(event.x, event.y)
            elif self.tool == "text" and self._inside(event.x, event.y):
                self._begin_text_drag(event.x, event.y)
            elif self.tool and self._inside(event.x, event.y):
                sx, sy = self._rel(event.x, event.y)
                self.drawing = {"start": (sx, sy), "end": (sx, sy), "items": []}
                if self.tool in ("brush", "highlighter", "lasso"):
                    self.drawing["points"] = [(sx, sy)]
                self._draw_temp()
            elif not self._inside(event.x, event.y):
                self.close()
            return
        self._update_hover(event.x, event.y)
        self.press_box = self.hover_box
        self._clear_preview()
        self.start = (event.x, event.y)
        self._clear_selection_items()
        self.rect = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline=theme.ACCENT, width=2
        )
        self.size_label = self.canvas.create_text(
            event.x + 8, event.y + 8, anchor="nw", fill=theme.TEXT, font=theme.MONO, text=""
        )

    def _move(self, event):
        if self.obj_drag:
            self._drag_object(event.x, event.y)
            return
        if self.resizing:
            self._resize_selection(event.x, event.y)
            return
        if self.text_drag:
            sx, sy = self.text_drag["start"]
            self.canvas.coords(self.text_drag["rect"], sx, sy, event.x, event.y)
            self.text_drag["end"] = (event.x, event.y)
            return
        if self.drawing:
            end = self._stroke_end(event)
            self.drawing["end"] = end
            if self.tool in ("brush", "highlighter", "lasso") and end != self.drawing["points"][-1]:
                self.drawing["points"].append(end)
            self._draw_temp()
            return
        if not self.start:
            return
        self._clear_preview()
        x1, y1 = self.start
        self.canvas.coords(self.rect, x1, y1, event.x, event.y)
        self.canvas.coords(self.size_label, min(x1, event.x) + 8, min(y1, event.y) + 8)
        self.canvas.itemconfigure(
            self.size_label, text=f"{abs(event.x - x1)} × {abs(event.y - y1)}"
        )
        self._show_magnifier(self.shot, event.x, event.y)

    def _up(self, event):
        if self.panel is not None:
            self._raise_panel()
        if self.obj_drag:
            drag, self.obj_drag = self.obj_drag, None
            if drag["moved"]:
                self.undo_stack.append(drag["snapshot"])
            self._update_cursor(event.x, event.y)
            return
        if self.resizing:
            self._cancel_resize_job()
            self._flush_resize()
            self.resizing = None
            self.undo_stack = []
            self._update_cursor(event.x, event.y)
            return
        if self.text_drag:
            sx, sy = self.text_drag["start"]
            self.canvas.delete(self.text_drag["rect"])
            self.text_drag = None
            ex, ey = event.x, event.y
            if abs(ex - sx) < 8:
                self._start_text(sx, sy)
            else:
                x1, y1, x2, y2 = self.box
                left = min(max(min(sx, ex), x1), x2)
                right = min(max(max(sx, ex), left), x2)
                top = min(max(min(sy, ey), y1), y2)
                self._start_text(left, top, width=right - left)
            return
        if self.drawing:
            end = self._stroke_end(event)
            self.drawing["end"] = end
            if self.tool in ("brush", "highlighter", "lasso") and end != self.drawing["points"][-1]:
                self.drawing["points"].append(end)
            self._apply_drawing()
            return
        if not self.start:
            return
        x1, y1 = self.start
        self.start = None
        x2, y2 = event.x, event.y
        if abs(x2 - x1) < 8 and abs(y2 - y1) < 8:
            box, self.press_box = self.press_box, None
            self._clear_selection_items()
            if box:
                self._complete_selection(box, (event.x, event.y))
            else:
                self._hide_magnifier()
            return
        self.press_box = None
        self._complete_selection(
            (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), (event.x, event.y)
        )

    def _clear_preview(self):
        if self.preview is not None:
            self.canvas.delete(self.preview)
            self.preview = None

    def _update_hover(self, x, y):
        if self.panel is not None or self.start:
            return
        key = (x, y)
        if key == self._hover_key:
            return
        self._hover_key = key
        try:
            self.overlay_hwnd = (
                _user32.GetAncestor(self.win.winfo_id(), GA_ROOT) or self.win.winfo_id()
            )
        except Exception:
            pass
        self._show_magnifier(self.shot, x, y)
        screen_x, screen_y = self.vx + x, self.vy + y
        found = window_at(
            screen_x,
            screen_y,
            skip_hwnd=self.overlay_hwnd,
            own_pid=ctypes.windll.kernel32.GetCurrentProcessId(),
        )
        box = None
        if found:
            left, top, right, bottom = found
            box = (
                max(0, left - self.vx),
                max(0, top - self.vy),
                min(self.vw, right - self.vx),
                min(self.vh, bottom - self.vy),
            )
            if box[2] - box[0] < 16 or box[3] - box[1] < 16:
                box = None
        self.hover_box = box
        if box is None:
            self._clear_preview()
            return
        if self.preview is None:
            self.preview = self.canvas.create_rectangle(
                *box,
                outline=theme.ACCENT,
                width=2,
                fill="",
            )
            self.canvas.tag_raise(self.hint)
        else:
            self.canvas.coords(self.preview, *box)

    def _clear_selection_items(self):
        for item in (self.rect, self.size_label, self.outline):
            if item:
                self.canvas.delete(item)
        self._delete_handles()
        self.rect = self.size_label = self.outline = None

    def _arrow_key(self, event, dx, dy):
        if self.panel is None or self.drawing or self.text_edit or self.resizing:
            return
        step = 10 if event.state & 0x0001 else 1
        self._nudge_selection(dx * step, dy * step)
        return "break"

    def _nudge_selection(self, dx, dy):
        if self.panel is None or not self.box:
            return
        x1, y1, x2, y2 = self.box
        w, h = x2 - x1, y2 - y1
        nx1 = min(max(x1 + dx, 0), self.vw - w)
        ny1 = min(max(y1 + dy, 0), self.vh - h)
        dx, dy = nx1 - x1, ny1 - y1
        if not dx and not dy:
            return
        self.box = (nx1, ny1, nx1 + w, ny1 + h)
        self.canvas.move(self.work_item, dx, dy)
        self.canvas.move(self.outline, dx, dy)
        self._update_handles()
        self._place_panel()
        if self.on_region:
            self.on_region(
                (self.vx + nx1, self.vy + ny1, self.vx + nx1 + w, self.vy + ny1 + h)
            )

    def _complete_selection(self, box, anchor=None):
        x1, y1, x2, y2 = box
        ax, ay = anchor if anchor else ((x1 + x2) / 2, y2)
        self.panel_anchor = (self.vx + ax, self.vy + ay)
        self._clear_preview()
        self._hide_magnifier()
        self.hover_box = self.press_box = None
        self.box = box
        self.base = self.shot.crop(box)
        self.objects = []
        self.selected = None
        self.obj_drag = None
        self.work = self.base.copy()
        self.undo_stack = []
        self.stamp_count = 0
        self.tool = None
        self._hover_key = None
        for item in (self.rect, self.size_label):
            if item:
                self.canvas.delete(item)
        self.rect = self.size_label = None
        if self.on_region:
            self.on_region(
                (self.vx + x1, self.vy + y1, self.vx + x2, self.vy + y2)
            )
        if self.quick_action:
            action = "save" if self.quick_action == "quick_save" else "copy"
            self.quick_action = None
            self._act(action)
            return
        self._set_work_photo(self.work)
        self.work_item = self.canvas.create_image(x1, y1, anchor="nw", image=self.photo)
        self.outline = self.canvas.create_rectangle(
            *selection_outline_coords(box), outline=theme.ACCENT, width=2
        )
        self._draw_handles()
        self.canvas.itemconfigure(
            self.hint,
            text="Рисуйте по выделению   ·   V — выбор   ·   Ctrl+Z — отменить   ·   W — обёртка   ·   G — шум   ·   H — свернуть   ·   Esc — закрыть",
        )
        self._show_panel(*box)

    def _inside(self, x, y):
        x1, y1, x2, y2 = self.box
        return x1 <= x <= x2 and y1 <= y <= y2

    def _rel(self, x, y):
        x1, y1, x2, y2 = self.box
        return min(max(x, x1), x2) - x1, min(max(y, y1), y2) - y1

    # --- selection handles ---------------------------------------------

    def _handle_points(self):
        x1, y1, x2, y2 = self.box
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        return {
            "nw": (x1, y1),
            "n": (cx, y1),
            "ne": (x2, y1),
            "e": (x2, cy),
            "se": (x2, y2),
            "s": (cx, y2),
            "sw": (x1, y2),
            "w": (x1, cy),
        }

    def _handle_at(self, x, y, tol=7):
        if not self.box:
            return None
        for name, (px, py) in self._handle_points().items():
            if abs(x - px) <= tol and abs(y - py) <= tol:
                return name
        return None

    def _draw_handles(self):
        self._delete_handles()
        self.handles = {}
        if not self.box:
            return
        for name, (px, py) in self._handle_points().items():
            self.handles[name] = self.canvas.create_rectangle(
                px - HANDLE_RADIUS,
                py - HANDLE_RADIUS,
                px + HANDLE_RADIUS,
                py + HANDLE_RADIUS,
                fill="#FFFFFF",
                outline=theme.ACCENT,
                width=1,
            )

    def _delete_handles(self):
        for item in getattr(self, "handles", {}).values():
            try:
                if item:
                    self.canvas.delete(item)
            except Exception:
                pass
        self.handles = {}

    def _update_handles(self):
        if not self.handles or not self.box:
            return
        for name, (px, py) in self._handle_points().items():
            item = self.handles.get(name)
            if item:
                self.canvas.coords(
                    item,
                    px - HANDLE_RADIUS,
                    py - HANDLE_RADIUS,
                    px + HANDLE_RADIUS,
                    py + HANDLE_RADIUS,
                )

    def _begin_resize(self, direction, x, y):
        if self.text_edit:
            self._commit_text()
        self._hide_picker()
        self.resizing = {
            "dir": direction,
            "origin": (x, y),
            "box": self.box,
            "rendered_box": self.box,
            "last": 0.0,
            "job": None,
            "work": self.work,
        }
        self._set_canvas_cursor(RESIZE_CURSORS.get(direction, "arrow"))

    def _resize_selection(self, x, y):
        r = self.resizing
        ox, oy = r["origin"]
        old = r["box"]
        new = resize_box(
            old, r["dir"], x - ox, y - oy, self.vw, self.vh, MIN_SELECTION
        )
        if new == self.box:
            return
        self.box = new
        self.canvas.coords(self.outline, *selection_outline_coords(new))
        self._update_handles()
        now = time.perf_counter()
        if now - r["last"] >= 0.033:
            self._apply_resize_preview()
        elif r["job"] is None and self.win is not None:
            # Throttle expensive crop/Tk image updates; the outline still tracks every event.
            try:
                r["job"] = self.win.after(33, self._flush_resize)
            except Exception:
                self._apply_resize_preview()

    def _flush_resize(self):
        r = self.resizing
        if not r:
            return
        r["job"] = None
        if self.box != r["rendered_box"]:
            self._apply_resize_preview()

    def _apply_resize_preview(self):
        r = self.resizing
        if not r:
            return
        new = self.box
        prev = r["rendered_box"]
        if new == prev:
            return
        dx, dy = prev[0] - new[0], prev[1] - new[1]
        self.base = self.shot.crop(new)
        for obj in self.objects:
            move_object(obj, dx, dy)
        self.work = (
            render_objects(self.base, self.objects) if self.objects else self.base.copy()
        )
        self._set_work_photo(self.work)
        self.canvas.itemconfigure(self.work_item, image=self.photo)
        self.canvas.coords(self.work_item, new[0], new[1])
        r["rendered_box"] = new
        r["last"] = time.perf_counter()
        nx1, ny1, nx2, ny2 = new
        if self.panel_size_label is not None:
            self.panel_size_label.configure(text=f"{nx2 - nx1} × {ny2 - ny1}")
        if self.on_region:
            self.on_region(
                (self.vx + nx1, self.vy + ny1, self.vx + nx2, self.vy + ny2)
            )
        self._place_panel()

    def _cancel_resize_job(self):
        r = self.resizing
        if r and r.get("job") is not None and self.win is not None:
            try:
                self.win.after_cancel(r["job"])
            except Exception:
                pass
            r["job"] = None

    def _set_canvas_cursor(self, cursor):
        try:
            self.canvas.configure(cursor=cursor)
        except Exception:
            pass

    def _update_cursor(self, x, y):
        if self.tool is not None:
            self._set_canvas_cursor("arrow" if self.tool == "select" else "crosshair")
            return
        if self._object_handle_at(x, y):
            self._set_canvas_cursor("fleur")
            return
        handle = self._handle_at(x, y)
        self._set_canvas_cursor(RESIZE_CURSORS.get(handle, "arrow") if handle else "arrow")

    # --- vector objects ------------------------------------------------

    def _snapshot(self):
        return (self.work, self.stamp_count, copy.deepcopy(self.objects), self.base)

    def _add_object(self, obj):
        if self.base is None:
            self.base = self.work.copy()
        self.undo_stack.append(self._snapshot())
        self.objects.append(obj)
        self.work = render_objects(self.base, self.objects)
        self._render()

    def _object_at(self, x, y):
        if not self.objects:
            return None
        sx, sy = self._rel(x, y)
        for obj in reversed(self.objects):
            x1, y1, x2, y2 = object_bbox(obj)
            if x1 <= sx <= x2 and y1 <= sy <= y2:
                return obj
        return None

    def _object_corners(self, obj):
        x1, y1, x2, y2 = object_bbox(obj)
        bx, by = self.box[0], self.box[1]
        return {
            "nw": (bx + x1, by + y1),
            "ne": (bx + x2, by + y1),
            "se": (bx + x2, by + y2),
            "sw": (bx + x1, by + y2),
        }

    def _object_handle_at(self, x, y, tol=7):
        if self.selected is None or self.box is None:
            return None
        for name, (px, py) in self._object_corners(self.selected).items():
            if abs(x - px) <= tol and abs(y - py) <= tol:
                return name
        return None

    def _select_object(self, obj):
        self.selected = obj
        self._draw_object_frame()

    def _draw_object_frame(self):
        self._clear_object_frame()
        obj = self.selected
        if obj is None or self.box is None:
            return
        corners = self._object_corners(obj)
        (x1, y1), (x2, y2) = corners["nw"], corners["se"]
        self.obj_frame = self.canvas.create_rectangle(
            x1, y1, x2, y2, outline=theme.ACCENT, width=1, dash=(3, 2)
        )
        for px, py in corners.values():
            self.obj_handles[(px, py)] = self.canvas.create_rectangle(
                px - OBJECT_HANDLE_RADIUS,
                py - OBJECT_HANDLE_RADIUS,
                px + OBJECT_HANDLE_RADIUS,
                py + OBJECT_HANDLE_RADIUS,
                fill="#FFFFFF",
                outline=theme.ACCENT,
                width=1,
            )

    def _clear_object_frame(self):
        items = [self.obj_frame, *self.obj_handles.values()]
        for item in items:
            if item:
                try:
                    self.canvas.delete(item)
                except Exception:
                    pass
        self.obj_frame = None
        self.obj_handles = {}

    def _begin_object_drag(self, x, y):
        obj = self._object_at(x, y)
        handle = self._object_handle_at(x, y)
        if handle:
            obj = self.selected
        elif obj is None:
            self._select_object(None)
            return
        self._select_object(obj)
        bbox = object_bbox(obj)
        anchors = {
            "nw": (bbox[2], bbox[3]),
            "ne": (bbox[0], bbox[3]),
            "se": (bbox[0], bbox[1]),
            "sw": (bbox[2], bbox[1]),
        }
        sx, sy = self._rel(x, y)
        self.obj_drag = {
            "obj": obj,
            "orig": copy.deepcopy(obj),
            "bbox": bbox,
            "mode": "scale" if handle else "move",
            "anchor": anchors.get(handle),
            "start": (sx, sy),
            "snapshot": self._snapshot(),
            "moved": False,
        }
        self._set_canvas_cursor(OBJECT_CURSORS.get(handle, "fleur"))

    def _drag_object(self, x, y):
        drag = self.obj_drag
        sx, sy = self._rel(x, y)
        obj = copy.deepcopy(drag["orig"])
        if drag["mode"] == "scale":
            bx1, by1, bx2, by2 = drag["bbox"]
            ax, ay = drag["anchor"]
            fx = max(0.05, abs(sx - ax) / max(1.0, bx2 - bx1))
            fy = max(0.05, abs(sy - ay) / max(1.0, by2 - by1))
            scale_object(obj, (ax, ay), fx, fy)
        else:
            dx = sx - drag["start"][0]
            dy = sy - drag["start"][1]
            if not dx and not dy:
                return
            move_object(obj, dx, dy)
        index = self.objects.index(drag["obj"])
        self.objects[index] = obj
        drag["obj"] = obj
        drag["moved"] = True
        self.selected = obj
        self.work = render_objects(self.base, self.objects)
        self._render()
        self._draw_object_frame()

    def _key_select(self, event):
        if self.panel is None or self.text_edit or event.state & 0x0004:
            return
        if self.tool != "select":
            self._select_tool("select")
        return "break"

    def _key_delete(self, event):
        if self.panel is None or self.text_edit or self.drawing or self.obj_drag:
            return
        if self.selected is None:
            return
        self.undo_stack.append(self._snapshot())
        self.objects.remove(self.selected)
        self._select_object(None)
        self.work = render_objects(self.base, self.objects)
        self._render()
        return "break"

    def _double_click(self, event):
        if self.panel is None or self.text_edit or not self._inside(event.x, event.y):
            return
        obj = self._object_at(event.x, event.y)
        if obj and obj.get("kind") == "text":
            self._edit_text(obj)

    def _edit_text(self, obj):
        self.obj_drag = None
        self.objects.remove(obj)
        self._select_object(None)
        self.work = render_objects(self.base, self.objects)
        self._render()
        x1, y1 = self.box[0], self.box[1]
        self._start_text(
            x1 + obj["pos"][0],
            y1 + obj["pos"][1],
            width=obj.get("width"),
            text=obj.get("text", ""),
            size=obj.get("size"),
            color=obj.get("color"),
            target=obj,
        )

    # --- annotation tools ----------------------------------------------

    def _shape_width(self):
        return {"thin": 2, "medium": 3, "thick": 6}.get(self.thickness, 3)

    def _brush_width(self):
        return {"thin": 2, "medium": 4, "thick": 8}.get(self.thickness, 4)

    def _highlight_width(self):
        return {"thin": 10, "medium": 16, "thick": 26}.get(self.thickness, 16)

    def _text_size(self):
        return {"thin": 16, "medium": 22, "thick": 32}.get(self.thickness, 22)

    def _begin_text_drag(self, x, y):
        self._commit_text()
        rect = self.canvas.create_rectangle(
            x, y, x, y, outline=self.color, width=2, dash=(4, 3)
        )
        self.text_drag = {"start": (x, y), "end": (x, y), "rect": rect}

    def _start_text(self, x, y, width=None, text="", size=None, color=None, target=None):
        self._commit_text()
        if not self._inside(x, y):
            return
        sx, sy = self._rel(x, y)
        x1, y1, x2, y2 = self.box
        max_width = max(40, x2 - x1 - sx)
        if width is None:
            width = min(240, max(80, max_width))
        width = int(min(max(40, width), max_width))
        size = size or self._text_size()
        color = color or self.color
        entry = tk.Text(
            self.canvas,
            wrap="word",
            width=1,
            height=1,
            bg=theme.CARD,
            fg=color,
            insertbackground=color,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.ACCENT,
            font=(theme.FONT_FAMILY, -size),
            padx=1,
            pady=1,
        )
        item = self.canvas.create_window(x, y, anchor="nw", window=entry, width=width)
        handle = self.canvas.create_rectangle(
            x + width - 2,
            y + 2,
            x + width + 2,
            y + 24,
            fill=theme.ACCENT,
            outline=theme.ACCENT,
        )
        self.canvas.tag_bind(
            handle,
            "<Enter>",
            lambda _e: self.canvas.configure(cursor="sb_h_double_arrow"),
        )
        self.canvas.tag_bind(
            handle,
            "<Leave>",
            lambda _e: self.canvas.configure(
                cursor="crosshair" if self.tool else "arrow"
            ),
        )
        entry.bind("<Return>", self._commit_text)
        entry.bind("<Shift-Return>", self._text_newline)
        entry.bind("<Escape>", self._cancel_text)
        entry.bind("<KeyRelease>", self._text_changed)
        self.canvas.tag_bind(
            handle, "<Button-1>", lambda _e, w=entry: (w.focus_set(), "break")[1]
        )
        self.canvas.tag_bind(handle, "<B1-Motion>", self._resize_text)
        self.canvas.tag_bind(handle, "<ButtonRelease-1>", lambda _e: "break")
        entry.focus_set()
        if text:
            entry.insert("1.0", text)
        self.text_edit = {
            "entry": entry,
            "item": item,
            "pos": (sx, sy),
            "width": width,
            "x": x,
            "y": y,
            "size": size,
            "color": color,
            "target": target,
            "handle": handle,
        }
        self._update_text_layout()

    def _text_newline(self, _event=None):
        edit = self.text_edit
        if edit:
            edit["entry"].insert("insert", "\n")
            self._update_text_layout()
        return "break"

    def _text_changed(self, _event=None):
        self._update_text_layout()

    def _update_text_layout(self):
        edit = self.text_edit
        if not edit or "width" not in edit:
            return
        try:
            text = edit["entry"].get("1.0", "end-1c")
        except Exception:
            text = ""
        width = edit["width"]
        lines = wrap_text(text, _text_font(edit["size"]), max(20, width - 2))
        count = max(1, len(lines))
        edit["entry"].configure(height=count)
        self.canvas.itemconfigure(edit["item"], width=width)
        handle = edit.get("handle")
        if handle:
            x, y = edit["x"], edit["y"]
            height = count * int(round(edit["size"] * 1.3)) + 4
            try:
                self.canvas.update_idletasks()
                bbox = self.canvas.bbox(edit["item"])
                if bbox:
                    height = max(20, bbox[3] - bbox[1])
            except Exception:
                pass
            self.canvas.coords(handle, x + width - 2, y + 2, x + width + 2, y + height)

    def _resize_text(self, event):
        edit = self.text_edit
        if not edit or "x" not in edit:
            return "break"
        x1, y1, x2, y2 = self.box
        max_width = max(40, x2 - edit["x"])
        edit["width"] = int(min(max(40, event.x - edit["x"]), max_width))
        self._update_text_layout()
        return "break"

    def _commit_text(self, _event=None):
        edit = self.text_edit
        if not edit:
            return "break"
        text = edit["entry"].get("1.0", "end-1c")
        self._destroy_text()
        if not text.strip():
            return "break"
        sx, sy = edit["pos"]
        self._add_object(
            {
                "kind": "text",
                "pos": (sx, sy),
                "text": text,
                "size": edit.get("size", self._text_size()),
                "width": edit.get("width"),
                "color": edit.get("color", self.color),
            }
        )
        return "break"

    def _cancel_text(self, _event=None):
        edit = self.text_edit
        self._destroy_text()
        if edit and edit.get("target"):
            self.objects.append(edit["target"])
            self.work = render_objects(self.base, self.objects)
            self._render()
        return "break"

    def _destroy_text(self):
        edit = self.text_edit
        if not edit:
            return
        self.text_edit = None
        try:
            edit["entry"].destroy()
            self.canvas.delete(edit["item"])
            if edit.get("handle"):
                self.canvas.delete(edit["handle"])
        except Exception:
            pass

    def _draw_temp(self):
        d = self.drawing
        for item in d["items"]:
            self.canvas.delete(item)
        (x1, y1), (x2, y2) = d["start"], d["end"]
        bx, by = self.box[0], self.box[1]
        items = []
        if self.tool == "arrow":
            width = self._shape_width()
            items.append(
                self.canvas.create_line(
                    bx + x1, by + y1, bx + x2, by + y2, fill=self.color, width=width
                )
            )
            pts = [
                c
                for px, py in arrow_head(x1, y1, x2, y2, length=max(14, width * 3))
                for c in (bx + px, by + py)
            ]
            items.append(self.canvas.create_polygon(*pts, fill=self.color, outline=self.color))
        elif self.tool == "rect":
            items.append(
                self.canvas.create_rectangle(
                    bx + x1, by + y1, bx + x2, by + y2,
                    outline=self.color, width=self._shape_width(),
                )
            )
        elif self.tool in ("brush", "highlighter"):
            points = d.get("points", [])
            width = self._brush_width() if self.tool == "brush" else self._highlight_width()
            stipple = "" if self.tool == "brush" else "gray50"
            if len(points) == 1:
                x, y = points[0]
                r = width / 2
                items.append(
                    self.canvas.create_oval(
                        bx + x - r, by + y - r, bx + x + r, by + y + r,
                        fill=self.color, outline=self.color, stipple=stipple,
                    )
                )
            elif points:
                coords = [c for px, py in points for c in (bx + px, by + py)]
                items.append(
                    self.canvas.create_line(
                        *coords, fill=self.color, width=width,
                        capstyle=tk.ROUND, joinstyle=tk.ROUND, smooth=True,
                        stipple=stipple,
                    )
                )
        elif self.tool in ("blur", "gaussian"):
            fill = theme.MUTED if self.tool == "blur" else "#FFFFFF"
            stipple = "gray50" if self.tool == "blur" else "gray12"
            items.append(
                self.canvas.create_rectangle(
                    bx + x1, by + y1, bx + x2, by + y2,
                    outline=theme.ACCENT, width=2, dash=(4, 3), fill=fill, stipple=stipple,
                )
            )
        elif self.tool == "ellipse":
            items.append(
                self.canvas.create_oval(
                    bx + x1, by + y1, bx + x2, by + y2,
                    outline=self.color, width=self._shape_width(), dash=(4, 3),
                )
            )
        elif self.tool == "lasso":
            points = d.get("points", [])
            if len(points) >= 2:
                coords = [c for px, py in points for c in (bx + px, by + py)]
                if len(points) >= 3:
                    coords += [bx + points[0][0], by + points[0][1]]
                items.append(
                    self.canvas.create_line(
                        *coords, fill=self.color, width=self._shape_width(), dash=(4, 3)
                    )
                )
        elif self.tool == "spotlight":
            left, top = min(x1, x2), min(y1, y2)
            right, bottom = max(x1, x2), max(y1, y2)
            w, h = self.work.size
            for rx1, ry1, rx2, ry2 in (
                (0, 0, w, top), (0, bottom, w, h),
                (0, top, left, bottom), (right, top, w, bottom),
            ):
                if rx2 > rx1 and ry2 > ry1:
                    items.append(
                        self.canvas.create_rectangle(
                            bx + rx1, by + ry1, bx + rx2, by + ry2,
                            fill="black", stipple="gray50", outline="",
                        )
                    )
            items.append(
                self.canvas.create_rectangle(
                    bx + left, by + top, bx + right, by + bottom,
                    outline=self.color, width=2, dash=(4, 3),
                )
            )
        d["items"] = items

    def _apply_drawing(self):
        d = self.drawing
        self.drawing = None
        for item in d["items"]:
            self.canvas.delete(item)
        (x1, y1), (x2, y2) = d["start"], d["end"]
        obj = None
        if self.tool == "arrow":
            if math.hypot(x2 - x1, y2 - y1) < 5:
                return
            obj = {
                "kind": "arrow",
                "start": (x1, y1),
                "end": (x2, y2),
                "color": self.color,
                "width": self._shape_width(),
            }
        elif self.tool == "rect":
            if abs(x2 - x1) < 3 or abs(y2 - y1) < 3:
                return
            obj = {
                "kind": "rect",
                "box": (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                "color": self.color,
                "width": self._shape_width(),
            }
        elif self.tool in ("brush", "highlighter"):
            points = d.get("points", [])
            if not points:
                return
            width = self._brush_width() if self.tool == "brush" else self._highlight_width()
            obj = {
                "kind": self.tool,
                "points": list(points),
                "color": self.color,
                "width": width,
            }
        elif self.tool in ("blur", "gaussian", "spotlight"):
            left, top = min(x1, x2), min(y1, y2)
            right, bottom = max(x1, x2), max(y1, y2)
            if right - left < 4 or bottom - top < 4:
                return
            obj = {"kind": self.tool, "box": (left, top, right, bottom)}
        elif self.tool == "ellipse":
            left, top = min(x1, x2), min(y1, y2)
            right, bottom = max(x1, x2), max(y1, y2)
            if right - left < 4 or bottom - top < 4:
                return
            obj = {"kind": "cutout_ellipse", "box": (left, top, right, bottom)}
        elif self.tool == "lasso":
            points = list(d.get("points", []))
            if len(points) < 3:
                return
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            if max(xs) - min(xs) < 4 or max(ys) - min(ys) < 4:
                return
            obj = {"kind": "cutout_lasso", "points": points}
        if obj is None:
            return
        self._add_object(obj)

    def _place_sticker(self, x, y):
        sx, sy = self._rel(x, y)
        size = {"thin": 32, "medium": 48, "thick": 64}.get(self.thickness, 48)
        self._add_object(
            {
                "kind": "sticker",
                "icon": self.sticker,
                "center": (sx, sy),
                "size": size,
                "color": self.color,
            }
        )

    def _place_stamp(self, x, y):
        sx, sy = self._rel(x, y)
        self.stamp_count += 1
        self._add_object(
            {
                "kind": "stamp",
                "center": (sx, sy),
                "number": self.stamp_count,
                "radius": 16,
                "color": self.color,
            }
        )

    def _set_work_photo(self, image):
        """Reuse the Tk preview instead of rebuilding it on each drag."""
        preview = checkerboard_preview(image)
        if self.photo is not None:
            try:
                if self.photo_size != preview.size:
                    self.photo._PhotoImage__photo.configure(
                        width=preview.width, height=preview.height
                    )
                    self.photo._PhotoImage__size = preview.size
                    self.photo_size = preview.size
                self.photo.paste(preview)
                return
            except Exception:
                pass
        self.photo = ImageTk.PhotoImage(preview)
        self.photo_size = preview.size

    def _render(self):
        image = add_grain(self.work, self.grain_strength) if self.grain else self.work
        self._set_work_photo(image)
        self.canvas.itemconfigure(self.work_item, image=self.photo)

    def _undo(self):
        if self.drawing or self.text_edit or self.obj_drag or not self.undo_stack:
            return
        snapshot = self.undo_stack.pop()
        if len(snapshot) == 4:
            self.work, self.stamp_count, self.objects, self.base = snapshot
            self._select_object(None)
        else:
            self.work, self.stamp_count = snapshot
        self._render()

    def _ctrl_key(self, event):
        # Physical and injected Ctrl shortcuts; match virtual keys, not keysyms.
        if self.text_edit or self._typing_focus():
            return
        keycode = getattr(event, "keycode", 0)
        if keycode == 0x5A:
            self._undo()
            return "break"
        if self.panel is not None and self.work is not None:
            if keycode == 0x43:
                self._act("copy")
                return "break"
            if keycode == 0x53:
                self._act("save")
                return "break"

    def _typing_focus(self):
        try:
            focus = self.win.focus_get() if self.win is not None else None
        except Exception:
            focus = None
        if focus is None:
            return False
        try:
            return focus.winfo_class() in (
                "Entry",
                "TEntry",
                "Text",
                "Spinbox",
                "TSpinbox",
                "TCombobox",
            )
        except Exception:
            return False

    def _key_press(self, event):
        # Physical keycodes keep hotkeys working on Russian layout too.
        if self.text_edit or self._typing_focus():
            return
        state = getattr(event, "state", 0)
        if state & (0x0004 | 0x0008 | 0x20000):  # Ctrl / Alt
            return
        keycode = getattr(event, "keycode", 0)
        if keycode == 67:
            if self.magnifier_args and not self.drawing:
                if self._copy_magnifier_hex():
                    return "break"
        elif keycode == 87:
            if self.panel is not None:
                self._toggle_wrap()
                return "break"
        elif keycode == 71:
            if self.panel is not None and not self.drawing:
                self._toggle_grain()
                return "break"
        elif keycode == 72:
            if self.panel is not None:
                self._toggle_collapsed()
                return "break"
        elif keycode == 86:
            if self.panel is not None:
                if self.tool != "select":
                    self._select_tool("select")
                return "break"

    def _stroke_end(self, event):
        end = self._rel(event.x, event.y)
        d = self.drawing
        if (
            d
            and self.tool in ("brush", "highlighter")
            and getattr(event, "state", 0) & 0x0001
            and d.get("points")
        ):
            sx, sy = d["points"][0]
            if abs(end[0] - sx) >= abs(end[1] - sy):
                end = (end[0], sy)
            else:
                end = (sx, end[1])
        return end

    def _key_wrap(self, event):
        if event.state & 0x0004:  # Ctrl+W is reserved, only plain W toggles the frame
            return
        if self.panel is not None:
            self._toggle_wrap()
            return "break"

    def _toggle_wrap(self):
        self.wrap = not self.wrap
        self._set_panel_button_active(self.wrap_button, self.wrap)
        if self.wrap_row is not None:
            if self.wrap:
                self.wrap_row.pack(fill="x", padx=10, pady=(0, 5))
            else:
                self.wrap_row.pack_forget()
            if self.panel is not None and not self.collapsed:
                self._measure_panel()
                self.panel_full_size = self.panel_size
                self._place_panel()
                self._raise_panel()

    def _select_wrap_preset(self, index):
        if not (0 <= index < len(WRAP_GRADIENTS)):
            return
        self.wrap_preset = index
        for i, (holder, ring) in self.wrap_preset_buttons.items():
            holder.itemconfigure(
                ring, outline=theme.ACCENT if i == index else theme.BORDER, width=2 if i == index else 1
            )
        if self.wrap_preset_label is not None:
            self.wrap_preset_label.configure(text=WRAP_GRADIENTS[index][0])

    def _select_wrap_frame(self, frame):
        if frame not in WRAP_FRAMES:
            return
        self.wrap_frame = frame
        for key, button in self.frame_buttons.items():
            self._set_panel_button_active(button, key == frame)

    def _select_sticker(self, icon):
        if icon not in dict(STICKERS):
            return
        self.sticker = icon
        for key, button in self.sticker_buttons.items():
            self._set_panel_button_active(button, key == icon)
        if self.tool != "sticker" and self.panel is not None and "sticker" in self.tool_buttons:
            self._select_tool("sticker")

    def _smart_trim(self):
        if self.panel is None or not self.box or self.work is None:
            return
        source = self.base if self.base is not None else self.work
        w, h = source.size
        trim = smart_trim_box(source, padding=16)
        if trim == (0, 0, w, h):
            return
        tx1, ty1, tx2, ty2 = trim
        x1, y1, x2, y2 = self.box
        new_box = (x1 + tx1, y1 + ty1, x1 + tx2, y1 + ty2)
        self.box = new_box
        if self.shot is not None:
            self.base = self.shot.crop(new_box).copy()
        elif self.base is not None:
            self.base = self.base.crop(trim)
        for obj in self.objects:
            move_object(obj, -tx1, -ty1)
        self.work = render_objects(self.base, self.objects) if self.base is not None else self.work.crop(trim)
        self.undo_stack = []
        self._clear_ruler()
        self._select_object(None)
        self._render()
        self.canvas.coords(self.work_item, new_box[0], new_box[1])
        self.canvas.coords(self.outline, *selection_outline_coords(new_box))
        self._update_handles()
        if self.panel_size_label is not None:
            self.panel_size_label.configure(text=f"{tx2 - tx1} × {ty2 - ty1}")
        if self.on_region:
            self.on_region(
                (self.vx + new_box[0], self.vy + new_box[1], self.vx + new_box[2], self.vy + new_box[3])
            )
        self._measure_panel()
        self._place_panel()

    def _select_color(self, color):
        if self.text_edit:
            self._commit_text()
        self.color = color
        for value, (swatch, ring) in self.color_buttons.items():
            swatch.itemconfigure(
                ring, outline=theme.TEXT if value == color else theme.CARD, width=2
            )

    def _select_thickness(self, key):
        if self.text_edit:
            self._commit_text()
        self.thickness = key
        for name, button in self.thickness_buttons.items():
            self._set_panel_button_active(button, name == key)

    def _select_tool(self, key):
        if self.text_edit:
            self._commit_text()
        self.tool = None if self.tool == key else key
        for name, button in self.tool_buttons.items():
            self._set_panel_button_active(button, name == self.tool)
        self.canvas.configure(
            cursor="crosshair" if self.tool and self.tool != "select" else "arrow"
        )
        self._hide_picker()
        self._hide_magnifier()
        if self.tool != "ruler":
            self._clear_ruler()
        if self.tool != "select":
            self._select_object(None)
        if self.panel is not None:
            text = "Рисуйте по выделению   ·   V — выбор   ·   Ctrl+Z — отменить   ·   W — обёртка   ·   G — шум   ·   Esc — закрыть"
            if self.tool == "picker":
                text = "Пипетка: клик — скопировать HEX   ·   C — скопировать HEX под курсором   ·   Esc — закрыть"
            elif self.tool == "stamp":
                text = "Штамп: клик — поставить номер   ·   Ctrl+Z — отменить   ·   Esc — закрыть"
            elif self.tool == "sticker":
                text = "Стикер: выберите иконку и кликните по выделению   ·   V — двигать и масштабировать   ·   Esc — закрыть"
            elif self.tool == "brush":
                text = "Кисть: рисуйте от руки активным цветом   ·   Ctrl+Z — отменить   ·   Esc — закрыть"
            elif self.tool == "highlighter":
                text = "Маркер: проведите полупрозрачную линию   ·   Ctrl+Z — отменить   ·   Esc — закрыть"
            elif self.tool == "select":
                text = "Выбор: клик — выделить, тяните — переместить, уголки — масштаб, Delete — удалить, двойной клик — текст   ·   Esc — закрыть"
            elif self.tool == "text":
                text = "Текст: клик — ввести текст, Enter — вставить   ·   Esc — закрыть"
            elif self.tool == "blur":
                text = "Мозаика: растяните область — пиксели скроют данные   ·   Esc — закрыть"
            elif self.tool == "gaussian":
                text = "Блюр: растяните область — мягкое размытие скроет данные   ·   Esc — закрыть"
            elif self.tool == "spotlight":
                text = "Мульти-акцент: тяните несколько зон — остальное затемнится   ·   Esc — закрыть"
            elif self.tool == "ellipse":
                text = "Фигурное выделение (Круг): растяните овал — фон станет прозрачным   ·   Esc — закрыть"
            elif self.tool == "lasso":
                text = "Лассо: обведите область от руки — фон станет прозрачным   ·   Esc — закрыть"
            elif self.tool == "ruler":
                text = "Линейка: наведите на элемент — расстояния до его границ в px   ·   Esc — закрыть"
            self.canvas.itemconfigure(self.hint, text=text)
        self._raise_panel()

    # --- color picker --------------------------------------------------

    def _hex_at(self, x, y):
        sw, sh = self.shot.size
        px = self.shot.getpixel(
            (min(max(int(x), 0), sw - 1), min(max(int(y), 0), sh - 1))
        )
        return "#{:02X}{:02X}{:02X}".format(*px[:3])

    def _hide_picker(self):
        for item in (self.pick_bg, self.pick_swatch, self.pick_text):
            if item:
                self.canvas.delete(item)
        self.pick_bg = self.pick_swatch = self.pick_text = None

    def _show_magnifier(self, source, sx, sy, copied=False):
        canvas = getattr(self, "canvas", None)
        win = getattr(self, "win", None)
        if canvas is None or source is None or win is None:
            return
        cell_w, cell_h = MAG_SIZE, MAG_SIZE + MAG_BAR
        sx = min(max(int(sx), 0), source.width - 1)
        sy = min(max(int(sy), 0), source.height - 1)
        key = (id(source), sx, sy, bool(copied))
        if key == self._magnifier_key and self.magnifier_item is not None and canvas.type(self.magnifier_item):
            self._position_magnifier(sx, sy, cell_w, cell_h)
            return
        mag = magnifier_image(source, sx, sy, copied=copied)
        if self.magnifier_photo is None:
            self.magnifier_photo = ImageTk.PhotoImage(mag)
        else:
            try:
                self.magnifier_photo.paste(mag)
            except Exception:
                self.magnifier_photo = ImageTk.PhotoImage(mag)
        self._magnifier_key = key
        self.magnifier_args = (source, sx, sy)
        if self.magnifier_item is None or not canvas.type(self.magnifier_item):
            self.magnifier_item = canvas.create_image(0, 0, anchor="nw", image=self.magnifier_photo)
        else:
            canvas.itemconfigure(self.magnifier_item, image=self.magnifier_photo)
        self._position_magnifier(sx, sy, cell_w, cell_h)

    def _position_magnifier(self, sx, sy, cell_w, cell_h):
        canvas = self.canvas
        x = min(max(sx + 22, 4), max(4, self.vw - cell_w - 4))
        y = min(max(sy + 22, 4), max(4, self.vh - cell_h - 4))
        if sx + 22 + cell_w > self.vw:
            x = max(4, sx - cell_w - 22)
        if sy + 22 + cell_h > self.vh:
            y = max(4, sy - cell_h - 22)
        canvas.coords(self.magnifier_item, x, y)
        canvas.tag_raise(self.magnifier_item)

    def _hide_magnifier(self):
        canvas = getattr(self, "canvas", None)
        if canvas is not None and self.magnifier_item is not None:
            try:
                canvas.delete(self.magnifier_item)
            except Exception:
                pass
        self.magnifier_item = None
        self.magnifier_photo = None
        self.magnifier_args = None
        self._magnifier_key = None

    def _copy_magnifier_hex(self):
        args = self.magnifier_args
        if not args:
            return None
        source, sx, sy = args
        color = image_hex(source, sx, sy)
        pyperclip.copy(color)
        if getattr(self, "win", None) is not None:
            self._show_magnifier(source, sx, sy, copied=True)
        return color

    def _clear_ruler(self):
        canvas = getattr(self, "canvas", None)
        if canvas is not None:
            for item in self.ruler_items:
                try:
                    canvas.delete(item)
                except Exception:
                    pass
        self.ruler_items = []

    def _show_ruler(self, x, y):
        canvas = getattr(self, "canvas", None)
        if canvas is None or self.work is None or not self.box:
            return
        self._clear_ruler()
        bx, by = self.box[0], self.box[1]
        rx, ry = self._rel(x, y)
        left, top, right, bottom = measure_extent(self.work, rx, ry)
        cx, cy = bx + rx, by + ry
        color = theme.ACCENT
        items = [
            canvas.create_line(bx + left, cy, bx + right, cy, fill=color, width=1),
            canvas.create_line(cx, by + top, cx, by + bottom, fill=color, width=1),
        ]
        for px in (bx + left, bx + right):
            items.append(canvas.create_line(px, cy - 4, px, cy + 4, fill=color, width=1))
        for py in (by + top, by + bottom):
            items.append(canvas.create_line(cx - 4, py, cx + 4, py, fill=color, width=1))
        items.append(canvas.create_rectangle(cx - 3, cy - 3, cx + 3, cy + 3, outline=color, width=1))
        label = (
            f"←{rx - left} →{right - rx} px   ↑{ry - top} ↓{bottom - ry} px"
        )
        tx = min(max(cx + 10, 4), max(4, self.vw - 220))
        ty = min(max(cy - 26, 4), max(4, self.vh - 24))
        items.append(
            canvas.create_rectangle(
                tx - 4, ty - 3, tx + len(label) * 7 + 6, ty + 17,
                fill=theme.CARD, outline=theme.BORDER,
            )
        )
        items.append(
            canvas.create_text(tx, ty + 7, anchor="w", text=label, fill=theme.TEXT, font=theme.MONO)
        )
        self.ruler_items = items
        if getattr(self, "hint", None):
            canvas.tag_raise(self.hint)

    def _motion(self, event):
        if self.panel is None:
            if not self.start:
                self._update_hover(event.x, event.y)
            return
        if self.resizing or self.obj_drag:
            return
        if self.tool is None:
            self._update_cursor(event.x, event.y)
            return
        if self.tool == "picker":
            self._show_magnifier(self.shot, event.x, event.y)
            return
        if self.tool == "ruler":
            if self._inside(event.x, event.y):
                self._show_ruler(event.x, event.y)
            return

    def _pick(self, x, y):
        color = self._hex_at(x, y)
        self.close()
        self.master.after(0, lambda: self.on_action("pick", color))

    # --- action bar ----------------------------------------------------

    def _key_h(self, event):
        if self.panel is None or self.text_edit:
            return
        self._toggle_collapsed()
        return "break"

    def _key_grain(self, event):
        if self.panel is None or self.text_edit or self.drawing or event.state & 0x0004:
            return
        self._toggle_grain()
        return "break"

    def _toggle_grain(self):
        self.grain = not self.grain
        self._set_panel_button_active(self.grain_button, self.grain)
        self._render()

    def _toggle_collapsed(self):
        if self.panel is None:
            return
        self._hide_tooltip()
        self.collapsed = not self.collapsed
        if self.collapsed:
            self.panel_body.pack_forget()
            self.panel_pill.pack(padx=1, pady=1)
        else:
            self.panel_pill.pack_forget()
            self.panel_body.pack(padx=1, pady=1)
        self._measure_panel()
        self._place_panel()
        self._raise_panel()

    def _raise_panel(self):
        panel = self.panel
        if panel is None:
            return
        try:
            panel.attributes("-topmost", True)
        except Exception:
            pass
        try:
            panel.lift()
        except Exception:
            pass
        try:
            hwnd = _user32.GetAncestor(panel.winfo_id(), GA_ROOT) or panel.winfo_id()
            _user32.SetWindowPos(
                hwnd,
                wintypes.HWND(HWND_TOPMOST),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            pass

    def _measure_panel(self):
        frame = self.panel_frame
        if frame is None:
            return
        try:
            frame.update_idletasks()
            self.panel_size = (frame.winfo_reqwidth(), frame.winfo_reqheight())
            if getattr(self, "panel_style", "expanded") != "minimal" and self.panel_rows:
                self.panel_copy_center = self._compute_copy_center()
        except Exception:
            pass

    def _compute_copy_center(self):
        button = self.panel_copy_button
        body = self.panel_body
        bar = self.panel_main_bar
        if button is None or body is None or bar is None:
            return getattr(self, "panel_copy_center", 0) or self.panel_size[0] / 2
        try:
            body_w = body.winfo_reqwidth()
            bar_w = bar.winfo_reqwidth()
            bar_x = max(0, (body_w - bar_w) // 2)
            for row in self.panel_rows:
                row_x = max(0, (bar_w - row.winfo_reqwidth()) // 2)
                offset = 0
                for child in row.pack_slaves():
                    padx = child.pack_info().get("padx", 0)
                    if isinstance(padx, (tuple, list)):
                        left, right = (int(v) for v in padx)
                    else:
                        left = right = int(padx)
                    if child is button:
                        return (
                            1
                            + bar_x
                            + row_x
                            + offset
                            + left
                            + button.winfo_reqwidth() / 2
                        )
                    offset += left + child.winfo_reqwidth() + right
        except Exception:
            pass
        return getattr(self, "panel_copy_center", 0) or self.panel_size[0] / 2

    def _panel_button(self, bar, text, command, primary=False, icon=False):
        if icon:
            return tk.Button(
                bar,
                text=text,
                command=command,
                bd=0,
                relief="flat",
                highlightthickness=0,
                takefocus=0,
                bg=theme.WHITE_PILL if primary else theme.CARD,
                fg=theme.ON_WHITE if primary else theme.TEXT,
                activebackground=theme.WHITE_PILL_HOVER if primary else theme.HOVER,
                activeforeground=theme.ON_WHITE if primary else theme.TEXT,
                font=PANEL_ICON_FONT,
                width=2,
                padx=4,
                pady=0,
                cursor="hand2",
            )
        return tk.Button(
            bar,
            text=text,
            command=command,
            bd=0,
            relief="flat",
            highlightthickness=0 if primary else 1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.BORDER,
            takefocus=0,
            bg=theme.WHITE_PILL if primary else theme.CARD,
            fg=theme.ON_WHITE if primary else theme.TEXT,
            activebackground=theme.WHITE_PILL_HOVER if primary else theme.HOVER,
            activeforeground=theme.ON_WHITE if primary else theme.TEXT,
            font=theme.FONT_BOLD if primary else theme.FONT_SMALL,
            padx=18 if primary else 7,
            pady=8 if primary else 5,
            cursor="hand2",
        )

    def _set_panel_button_active(self, button, active):
        if button is None:
            return
        try:
            options = {
                "bg": theme.HOVER if active else theme.CARD,
                "fg": theme.ACCENT if active else theme.TEXT,
            }
            if getattr(self, "panel_style", "expanded") != "minimal":
                options["font"] = theme.FONT_BOLD_SMALL if active else theme.FONT_SMALL
            button.configure(**options)
        except Exception:
            pass

    def _panel_item_command(self, key):
        if key in TOOL_KEYS:
            return lambda k=key: self._select_tool(k)
        if key == "wrap":
            return self._toggle_wrap
        if key == "grain":
            return self._toggle_grain
        if key == "undo":
            return self._undo
        if key == "trim":
            return self._smart_trim
        if key == "copy":
            return lambda: self._act("copy")
        if key == "save":
            return lambda: self._act("save")
        if key == "pin":
            return lambda: self._act("pin")
        if key == "collapse":
            return self._toggle_collapsed
        return lambda: None

    def _register_panel_item(self, key, button):
        self.panel_buttons[key] = button
        if key in TOOL_KEYS:
            self.tool_buttons[key] = button
        elif key == "wrap":
            self.wrap_button = button
        elif key == "grain":
            self.grain_button = button

    def _apply_panel_button_states(self):
        for key, button in self.tool_buttons.items():
            self._set_panel_button_active(button, key == self.tool)
        self._set_panel_button_active(self.wrap_button, self.wrap)
        self._set_panel_button_active(self.grain_button, self.grain)

    def _panel_tooltip(self, key):
        label = config.PANEL_ITEM_LABELS.get(key, key)
        hotkey = PANEL_HOTKEYS.get(key)
        return f"{label} ({hotkey})" if hotkey else label

    def _bind_tooltip(self, button, text):
        button.bind(
            "<Enter>",
            lambda _e, b=button, t=text: self._show_tooltip(b, t),
            add="+",
        )
        button.bind("<Leave>", lambda _e: self._hide_tooltip(), add="+")

    def _show_tooltip(self, button, text):
        self._hide_tooltip()
        try:
            parent = self.panel or self.win or self.master
            if parent is None or not text:
                return
            tip = tk.Toplevel(parent)
            tip.withdraw()
            tip.overrideredirect(True)
            tip.attributes("-topmost", True)
            tip.configure(bg=theme.BORDER)
            label = tk.Label(
                tip,
                text=text,
                bg=theme.CARD,
                fg=theme.TEXT,
                font=theme.FONT_SMALL,
                padx=8,
                pady=4,
            )
            label.pack(padx=1, pady=1)
            tip.update_idletasks()
            bw = max(1, button.winfo_width())
            bh = max(1, button.winfo_height())
            bx = button.winfo_rootx()
            by = button.winfo_rooty()
            tw, th = tip.winfo_reqwidth(), tip.winfo_reqheight()
            tx = bx + bw + 6
            if tx + tw > self.vx + self.vw - 4:
                tx = bx - tw - 6
            tx = min(max(tx, self.vx + 4), max(self.vx + 4, self.vx + self.vw - tw - 4))
            ty = min(
                max(by + (bh - th) // 2, self.vy + 4),
                max(self.vy + 4, self.vy + self.vh - th - 4),
            )
            tip.geometry(f"{tw}x{th}+{tx}+{ty}")
            tip.deiconify()
            self.tooltip = tip
            self.tooltip_label = label
            self.tooltip_text = text
        except Exception:
            self._hide_tooltip()

    def _hide_tooltip(self):
        tip = getattr(self, "tooltip", None)
        if tip is not None:
            try:
                tip.destroy()
            except Exception:
                pass
        self.tooltip = None
        self.tooltip_label = None
        self.tooltip_text = None

    def _place_panel(self):
        panel = self.panel
        if panel is None or not self.box or not getattr(self, "panel_size", (0, 0))[0]:
            return
        pw, ph = self.panel_size
        if getattr(self, "panel_style", "expanded") == "minimal":
            x, y = compact_panel_position(
                self.box, pw, ph, self.vx, self.vy, self.vw, self.vh
            )
        else:
            full_pw, full_ph = getattr(self, "panel_full_size", (0, 0))
            if full_pw <= 0 or full_ph <= 0:
                full_pw, full_ph = pw, ph
            anchor_x = self.panel_anchor[0] if self.panel_anchor else self.vx + self.box[2]
            x, y = panel_position(
                anchor_x,
                self.box,
                full_pw,
                full_ph,
                self.vx,
                self.vy,
                self.vw,
                self.vh,
                center=self.panel_copy_center,
            )
            if self.collapsed:
                # Keep the mini button's right edge on the full panel's right edge.
                x = x + full_pw - pw
                _, y = panel_position(
                    anchor_x,
                    self.box,
                    pw,
                    ph,
                    self.vx,
                    self.vy,
                    self.vw,
                    self.vh,
                )
        try:
            panel.geometry(f"{pw}x{ph}+{x}+{y}")
            # Flush before raising: raising inside a button click drops a pending move.
            panel.update_idletasks()
        except Exception:
            pass
        _round_panel_region(
            panel, 18 if getattr(self, "panel_style", "expanded") == "minimal" else 24
        )
        self._raise_panel()

    def _show_panel(self, x1, y1, x2, y2):
        panel = tk.Toplevel(self.win or self.master)
        panel.withdraw()
        panel.overrideredirect(True)
        panel.attributes("-topmost", True)
        panel.configure(bg=theme.BORDER)
        panel.attributes("-alpha", PANEL_ALPHA)
        panel.bind("<KeyPress>", self._key_press)
        self.panel = panel
        self.collapsed = False
        self.panel_size_label = None
        self.tool_buttons = {}
        self.panel_buttons = {}
        self.wrap_button = None
        self.grain_button = None
        self.color_buttons = {}
        self.thickness_buttons = {}
        self.sticker_buttons = {}
        self.wrap_preset_buttons = {}
        self.frame_buttons = {}
        self.wrap_row = None
        self.panel_rows = []
        self.panel_main_bar = None
        self.panel_copy_button = None
        self.panel_copy_center = 0
        self._hide_tooltip()

        active = []
        for key in getattr(self, "panel_items", config.PANEL_DEFAULT_ORDER):
            if key in config.PANEL_ITEM_LABELS and key not in active:
                active.append(key)

        frame = tk.Frame(panel, bg=theme.BORDER)
        frame.pack()
        self.panel_frame = frame
        body = tk.Frame(frame, bg=theme.CARD)
        body.pack(padx=1, pady=1)
        self.panel_body = body
        bar = tk.Frame(body, bg=theme.CARD)
        bar.pack()
        self.panel_main_bar = bar

        if getattr(self, "panel_style", "expanded") == "minimal":
            bar.configure(padx=4, pady=3)
            for key in active:
                button = self._panel_button(
                    bar,
                    PANEL_ICONS.get(key, "•"),
                    self._panel_item_command(key),
                    primary=(key == "copy"),
                    icon=True,
                )
                button.pack(side="top")
                self._register_panel_item(key, button)
                self._bind_tooltip(button, self._panel_tooltip(key))
                if key == "dnd":
                    button.bind("<ButtonPress-1>", self._start_dnd)
            self._apply_panel_button_states()
            self.panel_pill = self._panel_button(
                frame, "▸", self._toggle_collapsed, icon=True
            )
            self._bind_tooltip(self.panel_pill, "Развернуть (H)")
            frame.update_idletasks()
            pw, ph = frame.winfo_reqwidth(), frame.winfo_reqheight()
            self.panel_size = (pw, ph)
            self.panel_full_size = (pw, ph)
            self.panel_copy_center = 0
            self._place_panel()
            panel.deiconify()
            self._raise_panel()
            return

        rows = self.panel_rows
        row_groups = getattr(self, "panel_layout", None) or config.active_panel_rows({})
        for keys in row_groups:
            if not keys:
                continue
            current_row = tk.Frame(bar, bg=theme.CARD)
            current_row.pack(anchor="center")
            rows.append(current_row)
            for key in keys:
                label = PANEL_BUTTON_LABELS.get(key) or config.PANEL_ITEM_LABELS[key]
                button = self._panel_button(
                    bar, label, self._panel_item_command(key), primary=(key == "copy")
                )
                button.pack(in_=current_row, side="left", padx=(0, 3), pady=2)
                self._register_panel_item(key, button)
        self.panel_copy_button = self.panel_buttons.get("copy")
        self._apply_panel_button_states()

        palette = tk.Frame(body, bg=theme.CARD)
        palette.pack(fill="x", padx=10, pady=(0, 5))
        tk.Label(
            palette, text="Цвет:", bg=theme.CARD, fg=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(0, 6))
        for _name, color in COLORS:
            swatch = tk.Canvas(
                palette,
                width=24,
                height=24,
                bg=theme.CARD,
                highlightthickness=0,
                cursor="hand2",
            )
            swatch.pack(side="left", padx=(0, 4))
            ring = swatch.create_oval(2, 2, 21, 21, outline=theme.CARD, width=2)
            swatch.create_oval(5, 5, 18, 18, fill=color, outline=theme.BORDER, width=1)
            swatch.bind("<Button-1>", lambda _e, c=color: self._select_color(c))
            self.color_buttons[color] = (swatch, ring)
        self._select_color(self.color)

        tk.Frame(palette, bg=theme.BORDER, width=1).pack(side="left", fill="y", padx=6, pady=2)
        tk.Label(
            palette, text="Толщина:", bg=theme.CARD, fg=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(2, 6))
        for key, label in THICKNESSES:
            button = self._panel_button(
                palette, label, lambda k=key: self._select_thickness(k)
            )
            button.pack(side="left", padx=(0, 3))
            self.thickness_buttons[key] = button
        self._select_thickness(self.thickness)

        tk.Frame(palette, bg=theme.BORDER, width=1).pack(side="left", fill="y", padx=6, pady=2)
        tk.Label(
            palette, text="Стикер:", bg=theme.CARD, fg=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(2, 6))
        for key, glyph in STICKERS:
            button = self._panel_button(
                palette, glyph, lambda k=key: self._select_sticker(k)
            )
            button.pack(side="left", padx=(0, 3))
            self.sticker_buttons[key] = button
        for key, button in self.sticker_buttons.items():
            self._set_panel_button_active(button, key == self.sticker)

        tk.Frame(palette, bg=theme.BORDER, width=1).pack(side="left", fill="y", padx=6, pady=2)
        self.panel_size_label = tk.Label(
            palette,
            text=f"{x2 - x1} × {y2 - y1}",
            bg=theme.CARD,
            fg=theme.MUTED,
            font=theme.MONO,
        )
        self.panel_size_label.pack(side="left", padx=(2, 8))

        self.wrap_row = tk.Frame(body, bg=theme.CARD)
        tk.Label(
            self.wrap_row, text="Градиент:", bg=theme.CARD, fg=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(0, 6))
        for i, (name, colors) in enumerate(WRAP_GRADIENTS):
            holder = tk.Canvas(
                self.wrap_row, width=36, height=22, bg=theme.CARD,
                highlightthickness=0, cursor="hand2",
            )
            holder.pack(side="left", padx=(0, 4))
            for k, rgb in enumerate(colors):
                x0 = 3 + k * 8
                holder.create_rectangle(
                    x0, 3, x0 + 8, 19,
                    fill="#{:02X}{:02X}{:02X}".format(*rgb), outline="",
                )
            ring = holder.create_rectangle(1, 1, 35, 21, outline=theme.BORDER, width=1)
            holder.bind("<Button-1>", lambda _e, idx=i: self._select_wrap_preset(idx))
            self.wrap_preset_buttons[i] = (holder, ring)
        self.wrap_preset_label = tk.Label(
            self.wrap_row, text="", bg=theme.CARD, fg=theme.TEXT, font=theme.FONT_SMALL
        )
        self.wrap_preset_label.pack(side="left", padx=(2, 10))
        tk.Frame(self.wrap_row, bg=theme.BORDER, width=1).pack(side="left", fill="y", padx=6, pady=2)
        tk.Label(
            self.wrap_row, text="Рамка:", bg=theme.CARD, fg=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(0, 6))
        for key, label in WRAP_FRAME_LABELS:
            button = self._panel_button(
                self.wrap_row, label, lambda k=key: self._select_wrap_frame(k)
            )
            button.pack(side="left", padx=(0, 3))
            self.frame_buttons[key] = button
        self._select_wrap_preset(self.wrap_preset)
        self._select_wrap_frame(self.wrap_frame)
        if self.wrap:
            self.wrap_row.pack(fill="x", padx=10, pady=(0, 5))

        self.panel_pill = self._panel_button(frame, "Панель ▸", self._toggle_collapsed)

        self._measure_panel()
        self.panel_full_size = self.panel_size
        if self.panel_copy_center <= 0:
            self.panel_copy_center = self.panel_size[0] / 2
        self._place_panel()
        panel.deiconify()
        self._raise_panel()

    def _start_dnd(self, event=None):
        if self.work is None or self.win is None:
            return "break"
        if self.text_edit:
            self._commit_text()
        try:
            image = self.work.copy()
            if self.wrap:
                image = wrap_image(
                    image,
                    padding=self.wrap_padding,
                    radius=self.wrap_radius,
                    gradient=self.wrap_preset,
                    frame=self.wrap_frame,
                )
            if self.grain:
                image = add_grain(image, self.grain_strength)
            folder = os.path.join(tempfile.gettempdir(), "eclipse_dnd")
            os.makedirs(folder, exist_ok=True)
            # shortcut: one fixed temp PNG per process, overwritten on the next drag
            path = os.path.join(folder, f"eclipse_{os.getpid()}.png")
            image.save(path, "PNG")
        except Exception:
            self._set_hint("Не удалось подготовить файл для перетаскивания")
            return "break"
        win, panel = self.win, self.panel
        win.withdraw()
        if panel is not None:
            panel.withdraw()
        try:
            dropped = dnd.drag_file(path)
        except Exception:
            dropped = False
        if dropped:
            self.close()
        elif self.win is win:
            try:
                win.deiconify()
                win.attributes("-topmost", True)
                win.lift()
                win.focus_force()
                if panel is self.panel and panel is not None:
                    panel.deiconify()
                    self._raise_panel()
            except Exception:
                pass
        return "break"

    def _set_hint(self, text):
        if getattr(self, "hint", None) is None:
            return
        try:
            self.canvas.itemconfigure(self.hint, text=text)
        except Exception:
            pass

    def _act(self, action):
        if self.text_edit:
            self._commit_text()
        meta = self._edit_meta() if action == "copy" else None
        image = self.work.copy()
        if self.wrap and action in ("copy", "save"):
            image = wrap_image(
                image,
                padding=self.wrap_padding,
                radius=self.wrap_radius,
                gradient=self.wrap_preset,
                frame=self.wrap_frame,
            )
        if self.grain:
            image = add_grain(image, self.grain_strength)
        if action in ("copy", "save") and not self.wrap:
            image = crop_to_content(image)
        if meta is not None:
            image._eclipse_meta = meta
        pos = (self.vx + self.box[0], self.vy + self.box[1])
        self.close()
        self.master.after(0, lambda: self.on_action(action, image, pos))
