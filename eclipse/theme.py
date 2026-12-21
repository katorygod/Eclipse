BG = "#000000"
CARD = "#1C1C1E"
FIELD = "#2C2C2E"
HOVER = "#2C2C2E"
BORDER = "#3A3A3C"
TEXT = "#F2F2F7"
MUTED = "#8E8E93"
ACCENT = "#0A84FF"
ACCENT_HOVER = "#0071E3"

UI_FAMILIES = (
    "Segoe UI Variable Display",
    "Segoe UI Variable Text",
    "Segoe UI",
    "Inter",
    "Arial",
)
MONO_FAMILIES = ("Cascadia Mono", "Cascadia Code", "JetBrains Mono", "Consolas")

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"

FONT = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_BOLD = (FONT_FAMILY, 10, "bold")
FONT_BOLD_SMALL = (FONT_FAMILY, 9, "bold")
FONT_TITLE = (FONT_FAMILY, 22, "bold")
FONT_SUBTITLE = (FONT_FAMILY, 12, "bold")
FONT_EDITOR = (FONT_FAMILY, 11)
MONO = (MONO_FAMILY, 9)


def select_fonts(root):
    """Pick the first installed modern family for Tk/CTk widgets."""
    global FONT_FAMILY, MONO_FAMILY
    global FONT, FONT_SMALL, FONT_BOLD, FONT_BOLD_SMALL, FONT_TITLE, FONT_SUBTITLE, FONT_EDITOR, MONO
    try:
        import tkinter.font as tkfont

        families = tkfont.families(root=root)
    except Exception:
        families = ()
    lookup = {name.casefold(): name for name in families}
    for name in UI_FAMILIES:
        if name.casefold() in lookup:
            FONT_FAMILY = lookup[name.casefold()]
            break
    for name in MONO_FAMILIES:
        if name.casefold() in lookup:
            MONO_FAMILY = lookup[name.casefold()]
            break
    FONT = (FONT_FAMILY, 10)
    FONT_SMALL = (FONT_FAMILY, 9)
    FONT_BOLD = (FONT_FAMILY, 10, "bold")
    FONT_BOLD_SMALL = (FONT_FAMILY, 9, "bold")
    FONT_TITLE = (FONT_FAMILY, 22, "bold")
    FONT_SUBTITLE = (FONT_FAMILY, 12, "bold")
    FONT_EDITOR = (FONT_FAMILY, 11)
    MONO = (MONO_FAMILY, 9)
