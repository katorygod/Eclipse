import ctypes
import sys

from .resources import resource_path

# Dotify-inspired matte dark palette.
BG = "#0A0B0A"
CARD = "#121417"
FIELD = "#171B21"
HOVER = "#1D222A"
BORDER = "#22262E"
TEXT = "#F5F7FA"
MUTED = "#8B93A1"
ACCENT = "#0A84FF"
ACCENT_HOVER = "#0071E3"
DOT = "#1C2129"
WHITE_PILL = "#FFFFFF"
WHITE_PILL_HOVER = "#E5E7EB"
ON_WHITE = "#0A0B0A"

UI_FAMILIES = ("Inter", "Segoe UI Variable Text", "Segoe UI", "Arial")
DISPLAY_FAMILIES = ("Unbounded", "Segoe UI Variable Display", "Segoe UI", "Arial")
MONO_FAMILIES = ("Cascadia Mono", "Cascadia Code", "JetBrains Mono", "Consolas")

FONT_FILES = ("Unbounded-Bold.ttf", "Inter-Regular.ttf", "Inter-Medium.ttf")
FR_PRIVATE = 0x10

FONT_FAMILY = "Inter"
FONT_MEDIUM_FAMILY = "Inter Medium"
FONT_DISPLAY_FAMILY = "Unbounded"
MONO_FAMILY = "Consolas"

FONT = (FONT_FAMILY, 13)
FONT_SMALL = (FONT_FAMILY, 12)
FONT_MEDIUM = (FONT_MEDIUM_FAMILY, 13)
FONT_BOLD = (FONT_MEDIUM_FAMILY, 13, "bold")
FONT_BOLD_SMALL = (FONT_MEDIUM_FAMILY, 12, "bold")
FONT_TITLE = (FONT_DISPLAY_FAMILY, 24, "bold")
FONT_SUBTITLE = (FONT_DISPLAY_FAMILY, 14, "bold")
FONT_BADGE = (FONT_DISPLAY_FAMILY, 12, "bold")
FONT_EDITOR = (FONT_FAMILY, 13)
MONO = (MONO_FAMILY, 12)


def register_fonts():
    """Register bundled TTF files for this process only (FR_PRIVATE)."""
    if sys.platform != "win32":
        return []
    folder = resource_path("assets/fonts")
    loaded = []
    try:
        gdi32 = ctypes.windll.gdi32
        add = gdi32.AddFontResourceExW
        add.argtypes = (ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p)
        add.restype = ctypes.c_int
    except Exception:
        return []
    for name in FONT_FILES:
        path = folder / name
        if not path.exists():
            continue
        try:
            if add(str(path), FR_PRIVATE, None):
                loaded.append(str(path))
        except Exception:
            pass
    return loaded


def select_fonts(root):
    """Pick bundled/installed families for Tk/CTk widgets."""
    global FONT_FAMILY, FONT_MEDIUM_FAMILY, FONT_DISPLAY_FAMILY, MONO_FAMILY
    global FONT, FONT_SMALL, FONT_MEDIUM, FONT_BOLD, FONT_BOLD_SMALL
    global FONT_TITLE, FONT_SUBTITLE, FONT_BADGE, FONT_EDITOR, MONO
    try:
        import tkinter.font as tkfont

        families = tkfont.families(root=root)
    except Exception:
        families = ()
    lookup = {name.casefold(): name for name in families}

    def pick(candidates, fallback):
        for name in candidates:
            if name.casefold() in lookup:
                return lookup[name.casefold()]
        return fallback

    FONT_FAMILY = pick(UI_FAMILIES, "Segoe UI")
    FONT_MEDIUM_FAMILY = lookup.get("inter medium", FONT_FAMILY)
    FONT_DISPLAY_FAMILY = pick(DISPLAY_FAMILIES, FONT_FAMILY)
    MONO_FAMILY = pick(MONO_FAMILIES, "Consolas")
    FONT = (FONT_FAMILY, 13)
    FONT_SMALL = (FONT_FAMILY, 12)
    FONT_MEDIUM = (FONT_MEDIUM_FAMILY, 13)
    FONT_BOLD = (FONT_MEDIUM_FAMILY, 13, "bold")
    FONT_BOLD_SMALL = (FONT_MEDIUM_FAMILY, 12, "bold")
    FONT_TITLE = (FONT_DISPLAY_FAMILY, 24, "bold")
    FONT_SUBTITLE = (FONT_DISPLAY_FAMILY, 14, "bold")
    FONT_BADGE = (FONT_DISPLAY_FAMILY, 12, "bold")
    FONT_EDITOR = (FONT_FAMILY, 13)
    MONO = (MONO_FAMILY, 12)
