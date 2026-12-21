import copy
import ctypes
import math
import tkinter as tk
from ctypes import wintypes

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageGrab, ImageTk

from . import theme

TOOLS = (
    ("select", "Выбор"),
    ("arrow", "Стрелка"),
    ("rect", "Рамка"),
    ("brush", "Кисть"),
    ("highlighter", "Маркер"),
    ("text", "Текст"),
    ("blur", "Блюр"),
    ("spotlight", "Акцент"),
    ("stamp", "Штамп"),
    ("picker", "Пипетка"),
)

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


def wrap_image(image, padding=36, radius=16):
    """Screenshot on a dark gradient card with rounded corners and soft shadow."""
    img = image.convert("RGB")
    w, h = img.size
    width, height = w + padding * 2, h + padding * 2
    corners = Image.new("RGB", (2, 2))
    corners.putpixel((0, 0), (40, 40, 50))
    corners.putpixel((1, 0), (30, 30, 40))
    corners.putpixel((0, 1), (24, 24, 32))
    corners.putpixel((1, 1), (12, 12, 16))
    out = corners.resize((width, height), Image.BICUBIC).convert("RGBA")

    shadow_alpha = Image.new("L", (width, height), 0)
    ImageDraw.Draw(shadow_alpha).rounded_rectangle(
        (padding, padding, padding + w - 1, padding + h - 1), radius, fill=190
    )
    shadow_alpha = shadow_alpha.filter(ImageFilter.GaussianBlur(14))
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow.putalpha(shadow_alpha)
    out.alpha_composite(shadow, (0, 8))

    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
    fg = img.convert("RGBA")
    fg.putalpha(mask)
    out.alpha_composite(fg, (padding, padding))
    ImageDraw.Draw(out).rounded_rectangle(
        (padding, padding, padding + w - 1, padding + h - 1),
        radius,
        outline=(255, 255, 255, 36),
        width=1,
    )
    return out.convert("RGB")


def spotlight(image, box, opacity=0.6):
    """Dim everything outside box except the selected accent area."""
    base = image.convert("RGBA")
    l, t, r, b = box
    l, t = max(0, l), max(0, t)
    r, b = min(base.width, r), min(base.height, b)
    layer = Image.new("RGBA", base.size, (0, 0, 0, int(255 * opacity)))
    ImageDraw.Draw(layer).rectangle((l, t, r - 1, b - 1), fill=(0, 0, 0, 0))
    return Image.alpha_composite(base, layer).convert("RGB")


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


def _stamp_font(size):
    for name in ("SegUIVar.ttf", "segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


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
    small = region.resize((max(1, w // strength), max(1, h // strength)), Image.BILINEAR)
    return small.resize((w, h), Image.NEAREST)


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
    if kind in ("rect", "blur", "spotlight"):
        x1, y1, x2, y2 = obj["box"]
        margin = max(2, int(obj.get("width", 3)))
        return (
            min(x1, x2) - margin,
            min(y1, y2) - margin,
            max(x1, x2) + margin,
            max(y1, y2) + margin,
        )
    if kind in ("brush", "highlighter"):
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
    return (0, 0, 0, 0)


def move_object(obj, dx, dy):
    """Translate an object in place."""
    kind = obj.get("kind")
    if kind == "arrow":
        obj["start"] = (obj["start"][0] + dx, obj["start"][1] + dy)
        obj["end"] = (obj["end"][0] + dx, obj["end"][1] + dy)
    elif kind in ("rect", "blur", "spotlight"):
        x1, y1, x2, y2 = obj["box"]
        obj["box"] = (x1 + dx, y1 + dy, x2 + dx, y2 + dy)
    elif kind in ("brush", "highlighter"):
        obj["points"] = [(x + dx, y + dy) for x, y in obj.get("points", [])]
    elif kind == "text":
        x, y = obj.get("pos", (0, 0))
        obj["pos"] = (x + dx, y + dy)
    elif kind == "stamp":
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
    elif kind in ("rect", "blur", "spotlight"):
        x1, y1, x2, y2 = obj["box"]
        nx1, ny1 = point(x1, y1)
        nx2, ny2 = point(x2, y2)
        obj["box"] = (nx1, ny1, nx2, ny2)
    elif kind in ("brush", "highlighter"):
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
        elif kind == "blur":
            box = _clamp_box(obj["box"], width, height)
            if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
                img.paste(pixelate(img, box), (box[0], box[1]))
        elif kind == "spotlight":
            box = _clamp_box(obj["box"], width, height)
            if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
                img = spotlight(img, box)
    return img


def add_grain(image, strength):
    """Add subtle monochrome film grain; strength is a 0..100 percentage."""
    try:
        strength = max(0, min(100, int(strength)))
    except (TypeError, ValueError):
        strength = 0
    result = image.convert("RGB").copy()
    if strength <= 0:
        return result
    noise = Image.effect_noise(result.size, max(1, strength)).convert("L")
    grain = Image.merge("RGB", (noise, noise, noise))
    return ImageChops.add(result, grain, scale=1.0, offset=-128)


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
        color = cfg.get("accent_color", theme.ACCENT)
        if isinstance(color, str) and len(color) == 7 and color.startswith("#"):
            self.default_color = color
        else:
            self.default_color = theme.ACCENT
        if self.win:
            self.wrap = self.wrap_default
            self.color = self.default_color

    # --- lifecycle -----------------------------------------------------

    def show(self, action=None):
        if self.win:
            return
        self.vx, self.vy, self.vw, self.vh = virtual_screen()
        self.shot = ImageGrab.grab(bbox=(0, 0, self.vw, self.vh), all_screens=True)
        self.dim = ImageTk.PhotoImage(ImageEnhance.Brightness(self.shot).enhance(0.45))

        win = tk.Toplevel(self.master)
        self.win = win
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{self.vw}x{self.vh}{self.vx:+d}{self.vy:+d}")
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

    def close(self):
        if not self.win:
            return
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
            elif self.tool == "select" and self._inside(event.x, event.y):
                self._begin_object_drag(event.x, event.y)
            elif self.tool == "stamp" and self._inside(event.x, event.y):
                self._place_stamp(event.x, event.y)
            elif self.tool == "text" and self._inside(event.x, event.y):
                self._begin_text_drag(event.x, event.y)
            elif self.tool and self._inside(event.x, event.y):
                sx, sy = self._rel(event.x, event.y)
                self.drawing = {"start": (sx, sy), "end": (sx, sy), "items": []}
                if self.tool in ("brush", "highlighter"):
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
            if self.tool in ("brush", "highlighter") and end != self.drawing["points"][-1]:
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
            if self.tool in ("brush", "highlighter") and end != self.drawing["points"][-1]:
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
        try:
            self.overlay_hwnd = (
                _user32.GetAncestor(self.win.winfo_id(), GA_ROOT) or self.win.winfo_id()
            )
        except Exception:
            pass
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
        self.hover_box = self.press_box = None
        self.box = box
        self.base = self.shot.crop(box).copy()
        self.objects = []
        self.selected = None
        self.obj_drag = None
        self.work = self.base.copy()
        self.undo_stack = []
        self.stamp_count = 0
        self.tool = None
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
        self.photo = ImageTk.PhotoImage(self.work)
        self.work_item = self.canvas.create_image(x1, y1, anchor="nw", image=self.photo)
        self.outline = self.canvas.create_rectangle(x1, y1, x2, y2, outline=theme.ACCENT, width=2)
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
        nx1, ny1, nx2, ny2 = new
        ox1, oy1, ox2, oy2 = old
        dx, dy = ox1 - nx1, oy1 - ny1
        self.base = self.shot.crop(new).copy()
        for obj in self.objects:
            move_object(obj, dx, dy)
        self.work = render_objects(self.base, self.objects)
        self.photo = ImageTk.PhotoImage(self.work)
        self.canvas.itemconfigure(self.work_item, image=self.photo)
        self.canvas.coords(self.work_item, nx1, ny1)
        self.canvas.coords(self.outline, nx1, ny1, nx2, ny2)
        self._update_handles()
        if self.panel_size_label is not None:
            self.panel_size_label.configure(text=f"{nx2 - nx1} × {ny2 - ny1}")
        if self.on_region:
            self.on_region(
                (self.vx + nx1, self.vy + ny1, self.vx + nx2, self.vy + ny2)
            )
        self._place_panel()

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
        elif self.tool == "blur":
            items.append(
                self.canvas.create_rectangle(
                    bx + x1, by + y1, bx + x2, by + y2,
                    outline=theme.ACCENT, width=2, dash=(4, 3), fill=theme.MUTED, stipple="gray50",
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
        elif self.tool in ("blur", "spotlight"):
            left, top = min(x1, x2), min(y1, y2)
            right, bottom = max(x1, x2), max(y1, y2)
            if right - left < 4 or bottom - top < 4:
                return
            obj = {"kind": self.tool, "box": (left, top, right, bottom)}
        if obj is None:
            return
        self._add_object(obj)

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

    def _render(self):
        image = add_grain(self.work, self.grain_strength) if self.grain else self.work
        self.photo = ImageTk.PhotoImage(image)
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
        # Physical and injected Ctrl+Z; match the virtual key, not the keysym.
        if event.keycode == 0x5A:
            self._undo()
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
        if keycode == 87:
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
        if self.wrap_button is not None:
            self.wrap_button.configure(
                bg=theme.HOVER if self.wrap else theme.CARD,
                fg=theme.ACCENT if self.wrap else theme.TEXT,
                font=theme.FONT_BOLD_SMALL if self.wrap else theme.FONT_SMALL,
            )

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
            active = name == key
            button.configure(
                bg=theme.HOVER if active else theme.CARD,
                fg=theme.ACCENT if active else theme.TEXT,
                font=theme.FONT_BOLD_SMALL if active else theme.FONT_SMALL,
            )

    def _select_tool(self, key):
        if self.text_edit:
            self._commit_text()
        self.tool = None if self.tool == key else key
        for name, button in self.tool_buttons.items():
            active = name == self.tool
            button.configure(
                bg=theme.HOVER if active else theme.CARD,
                fg=theme.ACCENT if active else theme.TEXT,
                font=theme.FONT_BOLD_SMALL if active else theme.FONT_SMALL,
            )
        self.canvas.configure(
            cursor="crosshair" if self.tool and self.tool != "select" else "arrow"
        )
        self._hide_picker()
        if self.tool != "select":
            self._select_object(None)
        if self.panel is not None:
            text = "Рисуйте по выделению   ·   V — выбор   ·   Ctrl+Z — отменить   ·   W — обёртка   ·   G — шум   ·   Esc — закрыть"
            if self.tool == "picker":
                text = "Пипетка: клик — скопировать HEX цвета   ·   Esc — закрыть"
            elif self.tool == "stamp":
                text = "Штамп: клик — поставить номер   ·   Ctrl+Z — отменить   ·   Esc — закрыть"
            elif self.tool == "brush":
                text = "Кисть: рисуйте от руки активным цветом   ·   Ctrl+Z — отменить   ·   Esc — закрыть"
            elif self.tool == "highlighter":
                text = "Маркер: проведите полупрозрачную линию   ·   Ctrl+Z — отменить   ·   Esc — закрыть"
            elif self.tool == "select":
                text = "Выбор: клик — выделить, тяните — переместить, уголки — масштаб, Delete — удалить, двойной клик — текст   ·   Esc — закрыть"
            elif self.tool == "text":
                text = "Текст: клик — ввести текст, Enter — вставить   ·   Esc — закрыть"
            elif self.tool == "spotlight":
                text = "Акцент: выделите область, остальное затемнится   ·   Esc — закрыть"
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
        if self.tool != "picker":
            return
        color = self._hex_at(event.x, event.y)
        x = min(max(event.x + 14, 4), self.vw - 108)
        y = min(max(event.y + 14, 4), self.vh - 34)
        if self.pick_bg is None:
            self.pick_bg = self.canvas.create_rectangle(
                x, y, x + 104, y + 26, fill="#111111", outline=theme.BORDER
            )
            self.pick_swatch = self.canvas.create_rectangle(
                x + 5, y + 5, x + 21, y + 21, fill=color, outline="#FFFFFF"
            )
            self.pick_text = self.canvas.create_text(
                x + 27, y + 13, anchor="w", text=color, fill=theme.TEXT, font=theme.MONO
            )
        else:
            self.canvas.coords(self.pick_bg, x, y, x + 104, y + 26)
            self.canvas.coords(self.pick_swatch, x + 5, y + 5, x + 21, y + 21)
            self.canvas.itemconfigure(self.pick_swatch, fill=color)
            self.canvas.coords(self.pick_text, x + 27, y + 13)
            self.canvas.itemconfigure(self.pick_text, text=color)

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
        if self.grain_button is not None:
            self.grain_button.configure(
                bg=theme.HOVER if self.grain else theme.CARD,
                fg=theme.ACCENT if self.grain else theme.TEXT,
                font=theme.FONT_BOLD_SMALL if self.grain else theme.FONT_SMALL,
            )
        self._render()

    def _toggle_collapsed(self):
        if self.panel is None:
            return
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
        except Exception:
            pass

    def _panel_button(self, bar, text, command, primary=False):
        return tk.Button(
            bar,
            text=text,
            command=command,
            bd=0,
            relief="flat",
            highlightthickness=0,
            takefocus=0,
            bg=theme.ACCENT if primary else theme.CARD,
            fg="white" if primary else theme.TEXT,
            activebackground=theme.ACCENT_HOVER if primary else theme.HOVER,
            activeforeground="white" if primary else theme.TEXT,
            font=theme.FONT_BOLD if primary else theme.FONT_SMALL,
            padx=20 if primary else 8,
            pady=8 if primary else 4,
            cursor="hand2",
        )

    def _place_panel(self):
        panel = self.panel
        if panel is None or not self.box or not getattr(self, "panel_size", (0, 0))[0]:
            return
        pw, ph = self.panel_size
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
        frame = tk.Frame(panel, bg=theme.BORDER)
        frame.pack()
        self.panel_frame = frame
        body = tk.Frame(frame, bg=theme.CARD)
        body.pack(padx=1, pady=1)
        self.panel_body = body
        bar = tk.Frame(body, bg=theme.CARD)
        bar.pack()
        self.panel_size_label = tk.Label(
            bar, text=f"{x2 - x1} × {y2 - y1}", bg=theme.CARD, fg=theme.MUTED, font=theme.MONO
        )
        self.panel_size_label.pack(side="left", padx=(10, 6), pady=5)

        for key, text in TOOLS:
            button = self._panel_button(bar, text, lambda k=key: self._select_tool(k))
            button.pack(side="left", padx=(0, 3), pady=4)
            self.tool_buttons[key] = button
        self.wrap_button = self._panel_button(bar, "Обёртка (W)", self._toggle_wrap)
        self.wrap_button.pack(side="left", padx=(0, 3), pady=4)
        if self.wrap:
            self.wrap_button.configure(
                bg=theme.HOVER, fg=theme.ACCENT, font=theme.FONT_BOLD_SMALL
            )
        self.grain_button = self._panel_button(bar, "Шум (G)", self._toggle_grain)
        self.grain_button.pack(side="left", padx=(0, 3), pady=4)
        if self.grain:
            self.grain_button.configure(
                bg=theme.HOVER, fg=theme.ACCENT, font=theme.FONT_BOLD_SMALL
            )
        self._panel_button(bar, "Отменить", self._undo).pack(side="left", padx=(0, 3), pady=4)

        tk.Frame(bar, bg=theme.BORDER, width=1).pack(side="left", fill="y", padx=5, pady=6)

        copy_button = self._panel_button(
            bar, "Копировать", lambda: self._act("copy"), primary=True
        )
        copy_button.pack(side="left", padx=(0, 3), pady=4)
        for text, action in (("Сохранить", "save"), ("Закрепить", "pin")):
            self._panel_button(bar, text, lambda a=action: self._act(a)).pack(
                side="left", padx=(0, 3), pady=4
            )
        self._panel_button(bar, "−", self._toggle_collapsed).pack(
            side="left", padx=(0, 3), pady=4
        )
        tk.Label(
            bar, text="Esc", bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT_FAMILY, 8)
        ).pack(side="left", padx=(4, 8))

        palette = tk.Frame(body, bg=theme.CARD)
        palette.pack(fill="x", padx=10, pady=(0, 5))
        tk.Label(
            palette, text="Цвет:", bg=theme.CARD, fg=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(0, 6))
        self.color_buttons = {}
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
        self.thickness_buttons = {}
        for key, label in THICKNESSES:
            button = self._panel_button(
                palette, label, lambda k=key: self._select_thickness(k)
            )
            button.pack(side="left", padx=(0, 3))
            self.thickness_buttons[key] = button
        self._select_thickness(self.thickness)
        self.panel_pill = self._panel_button(frame, "Панель ▸", self._toggle_collapsed)

        frame.update_idletasks()
        pw, ph = frame.winfo_reqwidth(), frame.winfo_reqheight()
        copy_center = pw / 2
        offset = 0
        for child in bar.pack_slaves():
            padx = child.pack_info().get("padx", 0)
            if isinstance(padx, (tuple, list)):
                left, right = (int(v) for v in padx)
            else:
                left = right = int(padx)
            if child is copy_button:
                copy_center = 1 + offset + left + copy_button.winfo_reqwidth() / 2
                break
            offset += left + child.winfo_reqwidth() + right
        self.panel_size = (pw, ph)
        self.panel_full_size = (pw, ph)
        self.panel_copy_center = copy_center
        self._place_panel()
        panel.deiconify()
        self._raise_panel()

    def _act(self, action):
        if self.text_edit:
            self._commit_text()
        image = self.work.copy()
        if self.wrap and action in ("copy", "save"):
            image = wrap_image(
                image, padding=self.wrap_padding, radius=self.wrap_radius
            )
        if self.grain:
            image = add_grain(image, self.grain_strength)
        pos = (self.vx + self.box[0], self.vy + self.box[1])
        self.close()
        self.master.after(0, lambda: self.on_action(action, image, pos))
