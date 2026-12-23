import ctypes
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageTk

from . import APP_VERSION, autostart, clipboard, config, history, theme
from .hotkeys import MOD_VKS, MOD_ORDER, RECORD_VKS, VK_NAMES, hold_snipping, parse
from .icon import tray_icon
from .overlay import COLORS, PANEL_BUTTON_LABELS, PANEL_ICONS
from .resources import resource_path


GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
PIN_MIN_ALPHA = 0.2
PIN_MIN_SIDE = 24


def clamp_alpha(value):
    return max(PIN_MIN_ALPHA, min(1.0, float(value)))


def scale_window_size(base_size, scale):
    scale = max(0.1, min(8.0, float(scale)))
    return (
        max(PIN_MIN_SIDE, int(round(base_size[0] * scale))),
        max(PIN_MIN_SIDE, int(round(base_size[1] * scale))),
    )


def set_click_through(hwnd, enabled):
    """Toggle WS_EX_TRANSPARENT on a top-level window (ghost mode)."""
    user32 = ctypes.windll.user32
    get = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    put = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    get.argtypes = (ctypes.c_void_p, ctypes.c_int)
    get.restype = ctypes.c_ssize_t
    put.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t)
    put.restype = ctypes.c_ssize_t
    handle = ctypes.c_void_p(hwnd)
    style = get(handle, GWL_EXSTYLE)
    if enabled:
        style |= WS_EX_TRANSPARENT | WS_EX_LAYERED
    else:
        style &= ~WS_EX_TRANSPARENT
    put(handle, GWL_EXSTYLE, style)


def dark_titlebar(win):
    try:
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        enabled = ctypes.c_int(1)
        for attr in (20, 19):  # Win11 / Win10 2004+
            if (
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(enabled), ctypes.sizeof(enabled)
                )
                == 0
            ):
                break
    except Exception:
        pass
    try:  # Win11 rounded window corners (DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_ROUND)
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        pref = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref)
        )
    except Exception:
        pass


def _set_window_icon(win):
    try:
        win.iconbitmap(str(resource_path("assets/icon.ico")))
        return None
    except Exception:
        icon = ImageTk.PhotoImage(tray_icon(32))
        win.iconphoto(True, icon)
        return icon


HISTORY_PREVIEW = (300, 150)


def _button(master, text, command, primary=False, on_card=False, **kwargs):
    height = kwargs.get("height", 38)
    kwargs.setdefault("height", height)
    kwargs.setdefault("corner_radius", height // 2)
    if primary:
        return ctk.CTkButton(
            master,
            text=text,
            command=command,
            border_width=0,
            fg_color=theme.WHITE_PILL,
            hover_color=theme.WHITE_PILL_HOVER,
            text_color=theme.ON_WHITE,
            font=theme.FONT_BOLD,
            **kwargs,
        )
    return ctk.CTkButton(
        master,
        text=text,
        command=command,
        border_width=1,
        border_color=theme.BORDER,
        fg_color=theme.FIELD if on_card else theme.CARD,
        hover_color=theme.HOVER,
        text_color=theme.TEXT,
        font=theme.FONT_MEDIUM,
        **kwargs,
    )


def _entry(master, **kwargs):
    kwargs.setdefault("height", 38)
    kwargs.setdefault("corner_radius", 12)
    return ctk.CTkEntry(
        master,
        border_width=1,
        border_color=theme.BORDER,
        fg_color=theme.FIELD,
        text_color=theme.TEXT,
        placeholder_text_color=theme.MUTED,
        font=theme.FONT,
        **kwargs,
    )


def _canvas_round_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    r = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = (
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    )
    return canvas.create_polygon(points, smooth=True, splinesteps=12, **kwargs)


class HotkeyRecorder:
    """Field that records a key combination while clicked instead of taking typed text."""

    def __init__(self, master, app, var, on_status, on_start):
        self.app = app
        self.var = var
        self.on_status = on_status
        self.on_start = on_start
        self.recording = False
        self._prev = set()
        self.entry = _entry(master, textvariable=var)
        self.entry.configure(state="readonly", cursor="hand2")
        self.entry.bind("<Button-1>", lambda _e: self.start())

    def start(self):
        if self.recording:
            return
        self.on_start(self)
        self.recording = True
        self._prev = set()
        self.saved = self.var.get()
        self.on_status("")
        self.var.set("Нажмите комбинацию…")
        # Pause global hotkeys so the old combo can be re-recorded, and keep
        # Snipping Tool quiet while PrintScreen is being captured.
        hold_snipping(True)
        self.app.hotkeys.set({})
        self.entry.after(30, self._tick)

    def cancel(self):
        if self.recording:
            self._finish(self.saved)

    def _tick(self):
        if not self.recording:
            return
        down = {vk for vk in RECORD_VKS if ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000}
        prev, self._prev = self._prev, down
        new = down - prev
        if 0x1B in new:  # Esc cancels recording
            self.cancel()
            return
        prefix = [m for m in MOD_ORDER if any(MOD_VKS[vk] == m for vk in down if vk in MOD_VKS)]
        keys = [VK_NAMES[vk] for vk in new if vk in VK_NAMES]
        if keys:
            spec = "+".join(prefix + [keys[0]])
            try:
                parse(spec)
            except ValueError as exc:
                self.on_status(str(exc))
                self.var.set(self.saved)
            else:
                self._finish(spec)
                return
        elif prefix:
            self.var.set("+".join(prefix) + "+…")
        self.entry.after(30, self._tick)

    def _finish(self, spec):
        self.recording = False
        self.var.set(spec)
        hold_snipping(False)
        self.app.register_hotkeys()  # restore previously saved global hotkeys


class MainWindow:
    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.visible = False
        self.active_recorder = None
        self._placed = False
        self._rows = []
        self._cards = {}
        self._empty = None
        self.vars = {}
        self.history_selected = []

        root = self.root
        root.title(f"Eclipse {APP_VERSION}")
        root.configure(fg_color=theme.BG)
        root.geometry("880x840")
        root.minsize(820, 640)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        self._icon = _set_window_icon(root)
        root.update_idletasks()
        dark_titlebar(root)

        self._build()

    def _build(self):
        self._build_header()
        self.tabs = ctk.CTkFrame(self.root, fg_color="transparent")
        self.tabs.pack(fill="x", padx=22, pady=(0, 12))
        self.tab_buttons = {}
        for name in ("История буфера", "Настройки"):
            button = _button(
                self.tabs, name, lambda n=name: self._switch_tab(n), width=176, height=38
            )
            button.pack(side="left", padx=(0, 8))
            self.tab_buttons[name] = button
        self._active_tab = "История буфера"
        self._style_tabs()

        self.content = ctk.CTkFrame(self.root, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=22, pady=(0, 20))
        self.tab_history = ctk.CTkFrame(self.content, fg_color="transparent")
        self.tab_settings = ctk.CTkFrame(self.content, fg_color="transparent")
        self._build_history(self.tab_history)
        self._build_settings(self.tab_settings)
        self._switch_tab("История буфера")

    def _build_header(self):
        card = ctk.CTkFrame(
            self.root,
            height=86,
            corner_radius=22,
            fg_color=theme.CARD,
            border_width=1,
            border_color=theme.BORDER,
        )
        card.pack(fill="x", padx=22, pady=(18, 12))
        # Draw dots on the card's own rounded canvas so no square child covers its corners.
        canvas = card._canvas
        self.header_canvas = canvas
        inner = ctk.CTkFrame(
            canvas, fg_color=theme.CARD, bg_color=theme.CARD, corner_radius=0
        )
        self.header_inner = inner
        self.header_window = canvas.create_window(16, 1, anchor="nw", window=inner)

        logo = ctk.CTkFrame(inner, fg_color=theme.CARD, corner_radius=0)
        logo.pack(side="left", padx=(4, 0))
        ctk.CTkLabel(
            logo, text=f"Eclipse {APP_VERSION.rsplit('.', 1)[0]}", font=theme.FONT_TITLE, text_color=theme.TEXT
        ).pack(side="left")
        _button(inner, "Скрыть", self.hide, width=80, height=38).pack(side="right")
        _button(
            inner, "Снять монитор", self.app.capture_monitor, width=132, height=38
        ).pack(side="right", padx=(0, 8))
        _button(
            inner, "Через 3 сек", self.app.capture_delayed, width=112, height=38
        ).pack(side="right", padx=(0, 8))
        _button(
            inner, "Снять область", self.app.capture, primary=True, width=136, height=38
        ).pack(side="right", padx=(0, 8))
        canvas.bind("<Configure>", self._on_header_resize)

    def _on_header_resize(self, event):
        canvas = self.header_canvas
        canvas.delete("dots")
        width, height = max(1, event.width), max(1, event.height)
        radius = 22
        safe_radius = radius - 4
        for x in range(14, max(14, width - 6), 20):
            for y in range(12, max(12, height - 6), 20):
                px, py = x + 1, y + 1
                cx = min(max(px, radius), max(radius, width - radius))
                cy = min(max(py, radius), max(radius, height - radius))
                if (px - cx) ** 2 + (py - cy) ** 2 > safe_radius ** 2:
                    continue
                canvas.create_oval(
                    x, y, x + 2, y + 2, fill=theme.DOT, outline="", tags="dots"
                )
        canvas.tag_raise("dots")
        canvas.coords(self.header_window, 16, 1)
        canvas.itemconfigure(
            self.header_window,
            width=max(10, width - 32),
            height=max(10, height - 2),
        )

    def _style_tabs(self):
        for name, button in self.tab_buttons.items():
            active = name == self._active_tab
            button.configure(
                fg_color=theme.FIELD if active else theme.CARD,
                hover_color=theme.HOVER,
                border_color="#3A4150" if active else theme.BORDER,
                text_color=theme.TEXT if active else theme.MUTED,
            )

    def _switch_tab(self, value):
        self._active_tab = value
        self._style_tabs()
        self.tab_history.pack_forget()
        self.tab_settings.pack_forget()
        (self.tab_history if value == "История буфера" else self.tab_settings).pack(
            fill="both", expand=True
        )

    def _build_history(self, tab):
        self.search = _entry(tab, placeholder_text="Поиск по истории")
        self.search.pack(fill="x", pady=(0, 10))
        self.search.bind("<KeyRelease>", lambda _e: self.refresh_history())

        merge = ctk.CTkFrame(tab, fg_color="transparent")
        merge.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(
            merge, text="Склеить выбранные:", text_color=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left")
        _button(
            merge,
            "Вертикально",
            lambda: self._collage("vertical"),
            on_card=True,
            width=112,
            height=34,
        ).pack(side="left", padx=(8, 0))
        _button(
            merge,
            "Горизонтально",
            lambda: self._collage("horizontal"),
            on_card=True,
            width=124,
            height=34,
        ).pack(side="left", padx=(6, 0))
        ctk.CTkLabel(
            merge, text="Отступ", text_color=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(10, 4))
        self.collage_gap = tk.StringVar(value="16")
        _entry(merge, textvariable=self.collage_gap, width=56, height=34).pack(side="left")
        ctk.CTkLabel(
            merge, text="px", text_color=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="left", padx=(4, 0))

        self.scroll = ctk.CTkScrollableFrame(
            tab,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_fg_color="transparent",
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color="#3A4150",
        )
        self.scroll.pack(fill="both", expand=True)
        self.scroll.grid_columnconfigure(0, weight=1, uniform="history")
        self.scroll.grid_columnconfigure(1, weight=1, uniform="history")

    def _section(self, parent, title):
        card = ctk.CTkFrame(
            parent,
            corner_radius=16,
            fg_color=theme.CARD,
            border_width=1,
            border_color=theme.BORDER,
        )
        card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(
            card, text=title, text_color=theme.TEXT, font=theme.FONT_SUBTITLE, anchor="w"
        ).pack(fill="x", padx=16, pady=(12, 4))
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="x", pady=(0, 8))
        return body

    def _settings_label(self, parent, text, row):
        ctk.CTkLabel(
            parent, text=text, text_color=theme.MUTED, font=theme.FONT, anchor="w"
        ).grid(row=row, column=0, sticky="w", padx=(16, 10), pady=6)

    def _select_accent(self, color):
        self.accent_color = color
        for value, (swatch, ring) in self.accent_buttons.items():
            swatch.itemconfigure(
                ring, outline=theme.TEXT if value == color else theme.CARD, width=2
            )

    def _build_settings(self, tab):
        scroll = ctk.CTkScrollableFrame(
            tab,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_fg_color="transparent",
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color="#3A4150",
        )
        scroll.pack(fill="both", expand=True)
        content = scroll

        general = self._section(content, "Основные")
        general.grid_columnconfigure(1, weight=1)
        self.autostart_var = tk.IntVar(value=1 if autostart.is_enabled() else 0)
        ctk.CTkSwitch(
            general,
            text="Запускать вместе с Windows",
            variable=self.autostart_var,
            onvalue=1,
            offvalue=0,
            progress_color=theme.ACCENT,
            fg_color=theme.BORDER,
            button_color=theme.WHITE_PILL,
            button_hover_color=theme.WHITE_PILL_HOVER,
            text_color=theme.TEXT,
            font=theme.FONT,
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(4, 10))
        self._settings_label(general, "Папка сохранения", 1)
        var = tk.StringVar(value=self.app.cfg["save_dir"])
        self.vars["save_dir"] = var
        _entry(general, textvariable=var).grid(row=1, column=1, sticky="ew", pady=6)
        _button(general, "Обзор", self._browse, on_card=True, width=84).grid(
            row=1, column=2, padx=(8, 16), pady=6
        )
        self._settings_label(general, "Формат файла", 2)
        self.format_segment = ctk.CTkSegmentedButton(
            general,
            values=["PNG", "JPEG", "WebP"],
            width=240,
            height=36,
            corner_radius=18,
            border_width=0,
            fg_color=theme.FIELD,
            selected_color=theme.HOVER,
            selected_hover_color="#252B35",
            unselected_color=theme.FIELD,
            unselected_hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=theme.FONT_MEDIUM,
            dynamic_resizing=False,
        )
        self.format_segment.grid(
            row=2, column=1, columnspan=2, sticky="w", padx=(0, 16), pady=(6, 14)
        )
        fmt = str(self.app.cfg.get("save_format", "PNG")).upper()
        self.format_segment.set(
            "WebP" if fmt == "WEBP" else ("JPEG" if fmt == "JPEG" else "PNG")
        )

        hotkeys = self._section(content, "Хоткеи")
        hotkeys.grid_columnconfigure(1, weight=1)
        rows = (
            ("Скриншот", "capture_hotkey"),
            ("Мгновенное копирование", "quick_copy_hotkey"),
            ("Мгновенное сохранение", "quick_save_hotkey"),
            ("Открыть окно", "window_hotkey"),
            ("Скриншот через 3 сек", "delay_hotkey"),
            ("Повтор последней области", "repeat_hotkey"),
            ("Монитор под курсором", "monitor_hotkey"),
        )
        for index, (label, key) in enumerate(rows):
            self._settings_label(hotkeys, label, index)
            var = tk.StringVar(value=self.app.cfg.get(key, config.DEFAULTS[key]))
            self.vars[key] = var
            recorder = HotkeyRecorder(
                hotkeys, self.app, var, self._status, self._recorder_started
            )
            recorder.entry.grid(
                row=index, column=1, columnspan=2, sticky="ew", pady=6, padx=(0, 16)
            )
        _button(
            hotkeys,
            "Назначить PrintScreen",
            self._assign_printscreen,
            on_card=True,
            width=200,
            height=36,
        ).grid(row=len(rows), column=0, columnspan=2, sticky="w", padx=16, pady=(6, 12))
        ctk.CTkLabel(
            hotkeys,
            text="Кликните по полю хоткея и нажмите комбинацию   ·   Esc — отмена",
            text_color=theme.MUTED,
            font=theme.FONT_SMALL,
            anchor="w",
        ).grid(row=len(rows) + 1, column=0, columnspan=3, sticky="w", padx=16, pady=(0, 14))

        editor = self._section(content, "Обёртка и редактор")
        editor.grid_columnconfigure(1, weight=1)
        self.wrap_var = tk.IntVar(value=1 if self.app.cfg.get("wrap_default") else 0)
        ctk.CTkSwitch(
            editor,
            text="Включать обёртку Shots.so по умолчанию",
            variable=self.wrap_var,
            onvalue=1,
            offvalue=0,
            progress_color=theme.ACCENT,
            fg_color=theme.BORDER,
            button_color=theme.WHITE_PILL,
            button_hover_color=theme.WHITE_PILL_HOVER,
            text_color=theme.TEXT,
            font=theme.FONT,
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(4, 10))
        for index, (label, key, default) in enumerate(
            (
                ("Отступы обёртки, px", "wrap_padding", 36),
                ("Радиус скругления, px", "wrap_radius", 16),
                ("Сила шума, %", "grain_strength", 9),
            ),
            start=1,
        ):
            self._settings_label(editor, label, index)
            var = tk.StringVar(value=str(self.app.cfg.get(key, default)))
            self.vars[key] = var
            _entry(editor, textvariable=var, width=100).grid(
                row=index, column=1, sticky="w", pady=6, padx=(0, 16)
            )
        self._settings_label(editor, "Цвет акцента по умолчанию", 4)
        palette = ctk.CTkFrame(editor, fg_color="transparent")
        palette.grid(row=4, column=1, columnspan=2, sticky="w", padx=(0, 16), pady=(6, 14))
        color = str(self.app.cfg.get("accent_color", theme.ACCENT))
        self.accent_color = color if any(c == color for _, c in COLORS) else theme.ACCENT
        self.accent_buttons = {}
        for _name, value in COLORS:
            swatch = tk.Canvas(
                palette,
                width=26,
                height=26,
                bg=theme.CARD,
                highlightthickness=0,
                cursor="hand2",
            )
            swatch.pack(side="left", padx=(0, 6))
            ring = swatch.create_oval(2, 2, 23, 23, outline=theme.CARD, width=2)
            swatch.create_oval(6, 6, 19, 19, fill=value, outline=theme.BORDER, width=1)
            swatch.bind("<Button-1>", lambda _e, c=value: self._select_accent(c))
            self.accent_buttons[value] = (swatch, ring)
        self._select_accent(self.accent_color)

        panel = self._section(content, "Панель оверлея")
        panel.grid_columnconfigure(1, weight=1)
        self._settings_label(panel, "Стиль панели", 0)
        self.panel_style = config.panel_style(self.app.cfg)
        self.panel_style_segment = ctk.CTkSegmentedButton(
            panel,
            values=[
                config.PANEL_STYLE_LABELS["expanded"],
                config.PANEL_STYLE_LABELS["minimal"],
            ],
            height=36,
            corner_radius=18,
            border_width=0,
            fg_color=theme.FIELD,
            selected_color=theme.HOVER,
            selected_hover_color="#252B35",
            unselected_color=theme.FIELD,
            unselected_hover_color=theme.HOVER,
            text_color=theme.TEXT,
            font=theme.FONT_SMALL,
            dynamic_resizing=False,
            command=self._select_panel_style,
        )
        self.panel_style_segment.configure(width=560)
        self.panel_style_segment.grid(
            row=0, column=1, columnspan=2, sticky="w", padx=(0, 16), pady=(6, 12)
        )
        self.panel_style_segment.set(config.PANEL_STYLE_LABELS[self.panel_style])

        self.panel_order = config.panel_order(self.app.cfg)
        self.panel_split = config.panel_row_split(self.app.cfg)
        self.panel_hidden = config.panel_hidden(self.app.cfg)
        self._panel_fonts = {}
        self._panel_canvas_w = 0
        self._panel_hits = {}
        self._panel_cross = None
        self._panel_hover = None
        self._panel_press = None
        self._panel_drag = None
        self._panel_drop = None
        self._panel_rows_meta = []
        self._panel_flat_meta = []

        builder = ctk.CTkFrame(
            panel,
            fg_color=theme.FIELD,
            corner_radius=12,
            border_width=1,
            border_color=theme.BORDER,
        )
        builder.grid(
            row=1, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 12)
        )
        builder.grid_columnconfigure(0, weight=1)
        builder_header = ctk.CTkFrame(builder, fg_color="transparent")
        builder_header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 2))
        ctk.CTkLabel(
            builder_header,
            text="Конструктор панели оверлея",
            text_color=theme.TEXT,
            font=theme.FONT_MEDIUM,
        ).pack(side="left")
        _button(
            builder_header,
            "Сбросить по умолчанию",
            self._reset_panel_items,
            on_card=True,
            width=190,
            height=30,
        ).pack(side="right")
        ctk.CTkLabel(
            builder,
            text="Перетащите кнопку, чтобы изменить порядок или ряд   ·   Правый клик — скрыть",
            text_color=theme.MUTED,
            font=theme.FONT_SMALL,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(0, 4))
        self.panel_canvas = tk.Canvas(
            builder,
            bg=theme.BG,
            highlightthickness=0,
            bd=0,
            height=170,
            cursor="hand2",
        )
        self.panel_canvas.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 4))
        self.panel_canvas.bind("<Configure>", self._panel_canvas_configured)
        self.panel_canvas.bind("<ButtonPress-1>", self._panel_mouse_down)
        self.panel_canvas.bind("<B1-Motion>", self._panel_mouse_move)
        self.panel_canvas.bind("<ButtonRelease-1>", self._panel_mouse_up)
        self.panel_canvas.bind("<Button-3>", self._panel_context_hide)
        self.panel_canvas.bind("<Motion>", self._panel_mouse_hover)
        self.panel_canvas.bind("<Leave>", self._panel_mouse_leave)
        self.panel_hidden_bar = ctk.CTkFrame(builder, fg_color="transparent")
        self.panel_hidden_bar.grid(
            row=3, column=0, sticky="ew", padx=12, pady=(0, 10)
        )
        self._refresh_panel_builder()

        actions = ctk.CTkFrame(tab, fg_color="transparent")
        actions.pack(fill="x", pady=(8, 0))
        _button(actions, "Сохранить", self._save, primary=True, width=132, height=40).pack(
            side="left"
        )
        self.status = ctk.CTkLabel(
            actions, text="", text_color=theme.MUTED, font=theme.FONT_SMALL, anchor="w"
        )
        self.status.pack(side="left", padx=12)

    def _select_panel_style(self, value):
        style = self.panel_style
        for key, label in config.PANEL_STYLE_LABELS.items():
            if value == label:
                style = key
                break
        if style == self.panel_style:
            return
        self.panel_style = style
        self._clear_panel_interaction()
        self._commit_panel_config("Стиль панели сохранён")
        self._refresh_panel_builder()

    def _panel_label(self, key):
        return PANEL_BUTTON_LABELS.get(key) or config.PANEL_ITEM_LABELS.get(key, key)

    def _panel_font(self, size, bold=False):
        family = theme.FONT_MEDIUM_FAMILY if bold else theme.FONT_FAMILY
        cache_key = ("text", family, size, bold)
        font = self._panel_fonts.get(cache_key)
        if font is None:
            font = tkfont.Font(
                root=self.root, family=family, size=size, weight="bold" if bold else "normal"
            )
            self._panel_fonts[cache_key] = font
        return font

    def _panel_icon_font(self, size):
        cache_key = ("icon", size)
        font = self._panel_fonts.get(cache_key)
        if font is None:
            font = tkfont.Font(root=self.root, family="Segoe UI Symbol", size=size)
            self._panel_fonts[cache_key] = font
        return font

    def _clear_panel_interaction(self):
        self._panel_hover = None
        self._panel_press = None
        self._panel_drag = None
        self._panel_drop = None
        self._panel_cross = None

    def _commit_panel_config(self, message=""):
        hidden = [key for key in self.panel_order if key in set(self.panel_hidden)]
        self.panel_hidden = hidden
        self.app.cfg.update(
            panel_style=self.panel_style,
            panel_order=list(self.panel_order),
            panel_row_split=int(self.panel_split),
            panel_hidden=list(hidden),
        )
        try:
            config.save(self.app.cfg)
        except OSError:
            self._status("Не удалось сохранить настройки панели")
            return False
        self.app.apply_settings()
        if message:
            self._status(message)
        return True

    def _refresh_panel_builder(self):
        self._draw_panel_preview()
        self._render_panel_hidden_bar()

    def _panel_canvas_configured(self, event):
        width = int(event.width)
        if width > 1 and abs(width - self._panel_canvas_w) >= 2:
            self._panel_canvas_w = width
            self._draw_panel_preview()

    def _preview_metrics(self, rows, max_w):
        chosen = None
        for size, padx, gap in ((11, 6, 2), (10, 5, 2), (9, 4, 2), (8, 3, 2)):
            regular = self._panel_font(size, False)
            bold = self._panel_font(size, True)
            plans = []
            fits = True
            for keys in rows:
                widths = []
                total = 0
                for key in keys:
                    font = bold if key == "copy" else regular
                    width = max(20, font.measure(self._panel_label(key)) + padx * 2)
                    widths.append(width)
                    total += width + gap
                if keys and total - gap > max_w:
                    fits = False
                plans.append(widths)
            chosen = (size, padx, gap, plans)
            if fits:
                break
        return chosen

    def _draw_panel_preview(self):
        canvas = getattr(self, "panel_canvas", None)
        if canvas is None:
            return
        try:
            canvas.delete("all")
        except tk.TclError:
            return
        width = canvas.winfo_width()
        if width <= 1:
            width = 720
        width = max(360, width)
        self._panel_hits = {}
        self._panel_cross = None
        self._panel_rows_meta = []
        self._panel_flat_meta = []
        hidden = set(self.panel_hidden)
        if self.panel_style == "minimal":
            height = self._draw_minimal_preview(canvas, width, hidden)
        else:
            height = self._draw_expanded_preview(canvas, width, hidden)
        if int(canvas.cget("height")) != height:
            canvas.configure(height=height)
        self._draw_drag_overlay(canvas, width, height)

    def _draw_expanded_preview(self, canvas, width, hidden):
        margin = 8
        panel_x1, panel_x2 = margin, width - margin
        max_w = max(120, panel_x2 - panel_x1 - 20)
        order, split = self.panel_order, self.panel_split
        rows = [
            [key for key in order[:split] if key not in hidden],
            [key for key in order[split:] if key not in hidden],
        ]
        size, _padx, gap, widths = self._preview_metrics(rows, max_w)
        regular = self._panel_font(size, False)
        bold = self._panel_font(size, True)
        row_h = max(22, size + 14)
        band0 = (14, 14 + row_h)
        band1 = (band0[1] + 4, band0[1] + 4 + row_h)
        palette_y = band1[1] + 6
        palette_h = 28
        height = palette_y + palette_h + 12
        _canvas_round_rect(
            canvas,
            panel_x1,
            6,
            panel_x2,
            height - 6,
            12,
            fill=theme.CARD,
            outline=theme.BORDER,
        )
        center_x = (panel_x1 + panel_x2) / 2
        empty_font = self._panel_font(max(8, size - 1), False)
        for row_index, keys in enumerate(rows):
            y1, y2 = (band0, band1)[row_index]
            row_meta = {"band": (y1, y2), "items": [], "empty_x": panel_x1 + 20}
            if not keys:
                canvas.create_rectangle(
                    panel_x1 + 14,
                    y1,
                    panel_x2 - 14,
                    y2,
                    outline=theme.BORDER,
                    dash=(3, 3),
                )
                canvas.create_text(
                    center_x,
                    (y1 + y2) / 2,
                    text="Перетащите кнопки сюда",
                    fill=theme.MUTED,
                    font=empty_font,
                )
                self._panel_rows_meta.append(row_meta)
                continue
            total = sum(widths[row_index]) + gap * (len(keys) - 1)
            x = center_x - total / 2
            for key, button_w in zip(keys, widths[row_index]):
                x1, x2 = x, x + button_w
                primary = key == "copy"
                dragged = self._panel_drag is not None and self._panel_drag.get("key") == key
                hovered = self._panel_hover == key
                if primary:
                    fill = theme.WHITE_PILL_HOVER if (hovered or dragged) else theme.WHITE_PILL
                    fg = theme.ON_WHITE
                    outline = theme.ACCENT if dragged else ""
                else:
                    fill = theme.HOVER if (hovered or dragged) else theme.FIELD
                    fg = theme.TEXT
                    outline = theme.ACCENT if dragged else theme.BORDER
                _canvas_round_rect(
                    canvas, x1, y1, x2, y2, 4, fill=fill, outline=outline, width=1
                )
                canvas.create_text(
                    (x1 + x2) / 2,
                    (y1 + y2) / 2,
                    text=self._panel_label(key),
                    fill=fg,
                    font=bold if primary else regular,
                )
                self._panel_hits[key] = (x1, y1, x2, y2)
                row_meta["items"].append(
                    {"key": key, "x1": x1, "y1": y1, "x2": x2, "y2": y2}
                )
                x = x2 + gap
            self._panel_rows_meta.append(row_meta)
        self._draw_palette_preview(canvas, panel_x1, panel_x2, palette_y, palette_h, size)
        self._draw_hover_cross(canvas)
        return height

    def _draw_palette_preview(self, canvas, x1, x2, y1, height, size):
        font = self._panel_font(max(8, size - 2), False)
        mono = self._panel_font(max(8, size - 2), False)
        cy = y1 + height / 2
        x = x1 + 12
        canvas.create_text(x, cy, text="Цвет:", fill=theme.MUTED, font=font, anchor="w")
        x += font.measure("Цвет:") + 6
        for _name, color in COLORS:
            canvas.create_oval(x, cy - 5, x + 10, cy + 5, fill=color, outline=theme.BORDER)
            x += 15
        x += 4
        canvas.create_line(x, y1 + 7, x, y1 + height - 7, fill=theme.BORDER)
        x += 8
        canvas.create_text(x, cy, text="Толщина:", fill=theme.MUTED, font=font, anchor="w")
        x += font.measure("Толщина:") + 5
        _canvas_round_rect(
            canvas, x, cy - 8, x + 62, cy + 8, 4, fill=theme.FIELD, outline=theme.BORDER
        )
        canvas.create_text(x + 31, cy, text="Средняя", fill=theme.TEXT, font=font)
        x += 68
        canvas.create_line(x, y1 + 7, x, y1 + height - 7, fill=theme.BORDER)
        x += 8
        canvas.create_text(x, cy, text="Стикер:", fill=theme.MUTED, font=font, anchor="w")
        x += font.measure("Стикер:") + 6
        for glyph in ("✓", "✕"):
            canvas.create_text(x + 7, cy, text=glyph, fill=theme.TEXT, font=font)
            x += 18
        x += 2
        canvas.create_line(x, y1 + 7, x, y1 + height - 7, fill=theme.BORDER)
        x += 8
        if x < x2 - 10:
            canvas.create_text(
                x, cy, text="800 × 450", fill=theme.MUTED, font=mono, anchor="w"
            )

    def _draw_minimal_preview(self, canvas, width, hidden):
        active = [key for key in self.panel_order if key not in hidden]
        count = max(1, len(active))
        cell = max(14, min(24, 300 // count))
        pad = 10
        height = max(64, pad * 2 + cell * len(active))
        center = width / 2
        _canvas_round_rect(
            canvas,
            center - 18,
            6,
            center + 18,
            height - 6,
            12,
            fill=theme.CARD,
            outline=theme.BORDER,
        )
        icon_font = self._panel_icon_font(max(8, min(11, cell - 4)))
        y = pad
        for key in active:
            button_w = 24 if cell >= 18 else 22
            button_h = cell - 3 if cell >= 18 else cell - 1
            x1, x2 = center - button_w / 2, center + button_w / 2
            y1, y2 = y, y + button_h
            primary = key == "copy"
            dragged = self._panel_drag is not None and self._panel_drag.get("key") == key
            hovered = self._panel_hover == key
            if primary:
                fill = theme.WHITE_PILL_HOVER if (hovered or dragged) else theme.WHITE_PILL
                fg = theme.ON_WHITE
                outline = theme.ACCENT if dragged else ""
            else:
                fill = theme.HOVER if (hovered or dragged) else theme.CARD
                fg = theme.TEXT
                outline = theme.ACCENT if dragged else ""
            _canvas_round_rect(
                canvas, x1, y1, x2, y2, 4, fill=fill, outline=outline, width=1
            )
            canvas.create_text(
                center, (y1 + y2) / 2, text=PANEL_ICONS.get(key, "•"), fill=fg, font=icon_font
            )
            self._panel_hits[key] = (x1, y1, x2, y2)
            self._panel_flat_meta.append({"key": key, "y1": y1, "y2": y2})
            y += cell
        self._draw_hover_cross(canvas)
        return height

    def _draw_hover_cross(self, canvas):
        key = self._panel_hover
        if key is None or key not in self._panel_hits:
            return
        x1, y1, x2, y2 = self._panel_hits[key]
        radius = 6 if self.panel_style != "minimal" else max(4, min(6, (y2 - y1) / 2))
        cx = x2 - radius + 1
        cy = y1 + radius - 1
        canvas.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius,
            fill=theme.BG, outline=theme.BORDER, width=1,
        )
        canvas.create_text(
            cx, cy, text="×", fill=theme.MUTED, font=self._panel_font(max(8, radius + 2), True)
        )
        self._panel_cross = (cx - radius, cy - radius, cx + radius, cy + radius, key)

    def _draw_drag_overlay(self, canvas, width, height):
        drag = self._panel_drag
        if drag is None:
            return
        drop = self._panel_drop
        if drop:
            if drop["kind"] == "row":
                x = drop["x"]
                canvas.create_line(
                    x, drop["y1"] - 2, x, drop["y2"] + 2, fill=theme.ACCENT, width=2
                )
            else:
                y = drop["y"]
                canvas.create_line(
                    drop["x1"], y, drop["x2"], y, fill=theme.ACCENT, width=2
                )
        key = drag["key"]
        if self.panel_style == "minimal":
            label = PANEL_ICONS.get(key, "•")
            font = self._panel_icon_font(10)
            pad = 6
        else:
            label = self._panel_label(key)
            font = self._panel_font(9, key == "copy")
            pad = 6
        ghost_w = font.measure(label) + pad * 2
        ghost_h = font.metrics("linespace") + 6
        gx = min(max(drag["x"] + 10, 4), max(4, width - ghost_w - 4))
        gy = min(max(drag["y"] + 10, 4), max(4, height - ghost_h - 4))
        _canvas_round_rect(
            canvas, gx, gy, gx + ghost_w, gy + ghost_h, 4,
            fill=theme.HOVER, outline=theme.ACCENT, width=1,
        )
        canvas.create_text(
            gx + ghost_w / 2, gy + ghost_h / 2, text=label, fill=theme.TEXT, font=font
        )

    def _panel_key_at(self, x, y):
        for key, (x1, y1, x2, y2) in self._panel_hits.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return key
        return None

    def _panel_drop_target(self, x, y, drag_key):
        if self.panel_style == "minimal":
            items = [it for it in self._panel_flat_meta if it["key"] != drag_key]
            index = 0
            for item in items:
                if y > (item["y1"] + item["y2"]) / 2:
                    index += 1
                else:
                    break
            if not items:
                marker_y = 24
            elif index == 0:
                marker_y = items[0]["y1"] - 2
            elif index >= len(items):
                marker_y = items[-1]["y2"] + 2
            else:
                marker_y = (items[index - 1]["y2"] + items[index]["y1"]) / 2
            center = max(1, self.panel_canvas.winfo_width()) / 2
            return {
                "kind": "flat",
                "index": index,
                "y": marker_y,
                "x1": center - 16,
                "x2": center + 16,
            }
        rows_meta = self._panel_rows_meta
        if not rows_meta:
            return None
        target_row = 0
        nearest = 10**9
        for index, meta in enumerate(rows_meta):
            y1, y2 = meta["band"]
            if y1 <= y <= y2:
                target_row = index
                break
            distance = abs(y - (y1 + y2) / 2)
            if distance < nearest:
                nearest = distance
                target_row = index
        meta = rows_meta[target_row]
        items = [it for it in meta["items"] if it["key"] != drag_key]
        insert_index = 0
        for item in items:
            if x > (item["x1"] + item["x2"]) / 2:
                insert_index += 1
            else:
                break
        if not items:
            marker_x = meta["empty_x"]
        elif insert_index == 0:
            marker_x = items[0]["x1"] - 2
        elif insert_index >= len(items):
            marker_x = items[-1]["x2"] + 2
        else:
            marker_x = (items[insert_index - 1]["x2"] + items[insert_index]["x1"]) / 2
        y1, y2 = meta["band"]
        return {
            "kind": "row",
            "row": target_row,
            "index": insert_index,
            "x": marker_x,
            "y1": y1,
            "y2": y2,
        }

    def _panel_mouse_down(self, event):
        self._panel_press = None
        self._panel_drag = None
        self._panel_drop = None
        cross = self._panel_cross
        if cross and cross[0] <= event.x <= cross[2] and cross[1] <= event.y <= cross[3]:
            self._hide_panel_item(cross[4])
            return "break"
        key = self._panel_key_at(event.x, event.y)
        if key is not None:
            self._panel_press = {"key": key, "x": event.x, "y": event.y}
        return None

    def _panel_mouse_move(self, event):
        press = self._panel_press
        if press is None:
            return
        if self._panel_drag is None:
            if abs(event.x - press["x"]) + abs(event.y - press["y"]) < 4:
                return
            self._panel_drag = {
                "key": press["key"],
                "x": event.x,
                "y": event.y,
                "last": (event.x, event.y),
            }
            self._panel_hover = None
            self._panel_cross = None
        else:
            if self._panel_drag["last"] == (event.x, event.y):
                return
            self._panel_drag["x"] = event.x
            self._panel_drag["y"] = event.y
            self._panel_drag["last"] = (event.x, event.y)
        self._panel_drop = self._panel_drop_target(
            event.x, event.y, self._panel_drag["key"]
        )
        self._draw_panel_preview()

    def _panel_mouse_up(self, event):
        drag = self._panel_drag
        drop = self._panel_drop
        self._panel_press = None
        self._panel_drag = None
        self._panel_drop = None
        if drag and drop:
            state = {
                "panel_order": list(self.panel_order),
                "panel_row_split": self.panel_split,
                "panel_hidden": list(self.panel_hidden),
            }
            if drop["kind"] == "row":
                order, split = config.move_panel_item(
                    state, drag["key"], drop["row"], drop["index"]
                )
            else:
                order, split = config.reorder_panel_flat(
                    state, drag["key"], drop["index"]
                )
            if order != self.panel_order or split != self.panel_split:
                self.panel_order = order
                self.panel_split = split
                self._panel_hover = None
                self._commit_panel_config("Порядок панели сохранён")
                self._refresh_panel_builder()
                return
        self._draw_panel_preview()

    def _panel_mouse_hover(self, event):
        if self._panel_press is not None or self._panel_drag is not None:
            return
        key = self._panel_key_at(event.x, event.y)
        if key != self._panel_hover:
            self._panel_hover = key
            self._draw_panel_preview()

    def _panel_mouse_leave(self, event):
        if self._panel_press is not None or self._panel_drag is not None:
            return
        if self._panel_hover is not None:
            self._panel_hover = None
            self._draw_panel_preview()

    def _panel_context_hide(self, event):
        key = self._panel_key_at(event.x, event.y)
        if key is not None:
            self._hide_panel_item(key)
        return "break"

    def _hide_panel_item(self, key):
        hidden = set(self.panel_hidden)
        if key in hidden or key not in self.panel_order:
            return
        active = [item for item in self.panel_order if item not in hidden]
        if len(active) <= 1:
            self._status("Оставьте хотя бы одну кнопку панели")
            return
        self.panel_hidden.append(key)
        self._clear_panel_interaction()
        self._commit_panel_config("Кнопка скрыта")
        self._refresh_panel_builder()

    def _restore_panel_item(self, key):
        if key not in self.panel_hidden:
            return
        self.panel_hidden = [item for item in self.panel_hidden if item != key]
        self._clear_panel_interaction()
        self._commit_panel_config("Кнопка возвращена")
        self._refresh_panel_builder()

    def _render_panel_hidden_bar(self):
        for child in self.panel_hidden_bar.winfo_children():
            child.destroy()
        hidden = set(self.panel_hidden)
        hidden_keys = [key for key in self.panel_order if key in hidden]
        ctk.CTkLabel(
            self.panel_hidden_bar,
            text="Скрытые кнопки:",
            text_color=theme.MUTED,
            font=theme.FONT_SMALL,
        ).pack(side="left", padx=(0, 6), pady=2)
        if not hidden_keys:
            ctk.CTkLabel(
                self.panel_hidden_bar,
                text="нет",
                text_color=theme.MUTED,
                font=theme.FONT_SMALL,
            ).pack(side="left", pady=2)
            return
        for key in hidden_keys:
            chip = tk.Button(
                self.panel_hidden_bar,
                text=f"+ {self._panel_label(key)}",
                command=lambda k=key: self._restore_panel_item(k),
                bd=0,
                relief="flat",
                highlightthickness=1,
                highlightbackground=theme.BORDER,
                highlightcolor=theme.BORDER,
                takefocus=0,
                bg=theme.CARD,
                fg=theme.TEXT,
                activebackground=theme.HOVER,
                activeforeground=theme.TEXT,
                font=theme.FONT_SMALL,
                padx=7,
                pady=2,
                cursor="hand2",
            )
            chip.pack(side="left", padx=(0, 4), pady=1)

    def _reset_panel_items(self):
        self.panel_order = list(config.PANEL_DEFAULT_ORDER)
        self.panel_split = config.PANEL_DEFAULT_SPLIT
        self.panel_hidden = []
        self.panel_style = "expanded"
        self.panel_style_segment.set(config.PANEL_STYLE_LABELS["expanded"])
        self._clear_panel_interaction()
        self._commit_panel_config("Панель сброшена по умолчанию")
        self._refresh_panel_builder()

    def _recorder_started(self, recorder):
        if self.active_recorder and self.active_recorder is not recorder:
            self.active_recorder.cancel()
        self.active_recorder = recorder

    def _browse(self):
        path = filedialog.askdirectory(
            initialdir=self.vars["save_dir"].get() or str(Path.home())
        )
        if path:
            self.vars["save_dir"].set(path)

    def _assign_printscreen(self):
        if self.active_recorder:
            self.active_recorder.cancel()
        self.vars["capture_hotkey"].set("printscreen")
        self._save()

    def _save(self):
        if self.active_recorder:
            self.active_recorder.cancel()
        capture = self.vars["capture_hotkey"].get().strip().lower()
        window = self.vars["window_hotkey"].get().strip().lower()
        repeat = self.vars["repeat_hotkey"].get().strip().lower()
        delay_key = self.vars["delay_hotkey"].get().strip().lower()
        quick_copy = self.vars["quick_copy_hotkey"].get().strip().lower()
        quick_save = self.vars["quick_save_hotkey"].get().strip().lower()
        monitor = self.vars["monitor_hotkey"].get().strip().lower()
        for spec in (capture, window, repeat, delay_key, quick_copy, quick_save, monitor):
            try:
                parse(spec)
            except ValueError as exc:
                self._status(str(exc))
                return
        try:
            padding = int(self.vars["wrap_padding"].get().strip())
            radius = int(self.vars["wrap_radius"].get().strip())
            grain = int(self.vars["grain_strength"].get().strip())
        except ValueError:
            self._status("Отступы, радиус и шум должны быть числами")
            return
        if not (0 <= padding <= 200 and 0 <= radius <= 100 and 0 <= grain <= 100):
            self._status("Отступы: 0–200 px, радиус: 0–100 px, шум: 0–100 %")
            return
        hidden_set = set(self.panel_hidden)
        hidden = [key for key in self.panel_order if key in hidden_set]
        if len(hidden) == len(self.panel_order):
            self._status("Оставьте хотя бы одну кнопку панели")
            return
        style = self.panel_style
        for key, label in config.PANEL_STYLE_LABELS.items():
            if self.panel_style_segment.get() == label:
                style = key
                break
        folder = Path(self.vars["save_dir"].get().strip() or config.DEFAULTS["save_dir"])
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self._status("Не удалось создать папку")
            return
        try:
            autostart.set_enabled(bool(self.autostart_var.get()))
        except OSError:
            self._status("Не удалось изменить автозапуск")
            return

        fmt = self.format_segment.get().upper()
        if fmt == "WEBP":
            fmt = "WebP"
        elif fmt == "JPEG":
            fmt = "JPEG"
        else:
            fmt = "PNG"
        self.app.cfg.update(
            capture_hotkey=capture,
            window_hotkey=window,
            repeat_hotkey=repeat,
            delay_hotkey=delay_key,
            quick_copy_hotkey=quick_copy,
            quick_save_hotkey=quick_save,
            monitor_hotkey=monitor,
            save_dir=str(folder),
            save_format=fmt,
            wrap_default=bool(self.wrap_var.get()),
            wrap_padding=padding,
            wrap_radius=radius,
            grain_strength=grain,
            accent_color=self.accent_color,
            panel_style=style,
            panel_order=list(self.panel_order),
            panel_row_split=int(self.panel_split),
            panel_hidden=hidden,
        )
        config.save(self.app.cfg)
        self.app.apply_settings()
        self._status("Сохранено")

    def _status(self, text):
        self.status.configure(text=text)

    def refresh_history(self):
        query = self.search.get().strip().casefold()
        with self.app.history_lock:
            all_items = list(self.app.history)
        self.history_selected = [
            s for s in self.history_selected if any(s is item for item in all_items)
        ]
        if query:
            items = [
                item
                for item in all_items
                if item["kind"] == "text" and query in item["text"].casefold()
            ]
        else:
            items = all_items

        visible = {id(item) for item in items}
        for key, entry in list(self._cards.items()):
            if key not in visible:
                try:
                    entry["card"].destroy()
                except Exception:
                    pass
                del self._cards[key]
        if self._empty is not None:
            try:
                self._empty.destroy()
            except Exception:
                pass
            self._empty = None

        self._rows = []
        self.scroll.grid_columnconfigure(0, weight=1, uniform="history")
        self.scroll.grid_columnconfigure(1, weight=1, uniform="history")
        if not items:
            empty = ctk.CTkLabel(
                self.scroll,
                text="Ничего не найдено" if query else "История пуста",
                text_color=theme.MUTED,
                font=theme.FONT,
            )
            empty.grid(row=0, column=0, columnspan=2, pady=32)
            self._empty = empty
            self._rows.append(empty)
            return
        for item in items:
            entry = self._cards.get(id(item))
            if entry is None:
                self._row(item)
                continue
            var = entry.get("var")
            if var is not None:
                want = 1 if any(item is s for s in self.history_selected) else 0
                if var.get() != want:
                    var.set(want)
        row = col = 0
        for item in items:
            entry = self._cards[id(item)]
            card = entry["card"]
            self._rows.append(card)
            if item["kind"] == "text":
                if col:
                    col = 0
                    row += 1
                card.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 12))
                row += 1
                continue
            padx = (0, 6) if col == 0 else (6, 0)
            card.grid(row=row, column=col, sticky="nsew", padx=padx, pady=(0, 12))
            col += 1
            if col == 2:
                col = 0
                row += 1

    def _preview_photo(self, item):
        cached = item.get("tk_preview")
        if cached is not None:
            return cached
        width, height = HISTORY_PREVIEW
        canvas = Image.new("RGB", (width, height), theme.BG)
        source = item["image"].convert("RGB")
        source.thumbnail((width - 12, height - 12), Image.LANCZOS)
        canvas.paste(source, ((width - source.width) // 2, (height - source.height) // 2))
        photo = ctk.CTkImage(light_image=canvas, dark_image=canvas, size=(width, height))
        item["tk_preview"] = photo
        return photo

    def _row(self, item):
        card = ctk.CTkFrame(
            self.scroll,
            corner_radius=16,
            fg_color=theme.CARD,
            border_width=1,
            border_color=theme.BORDER,
            cursor="hand2",
        )
        if item["kind"] == "text":
            head = ctk.CTkFrame(card, fg_color="transparent")
            head.pack(fill="x", padx=14, pady=(12, 0))
            ctk.CTkLabel(
                head, text="Текст", text_color=theme.MUTED, font=theme.FONT_BOLD_SMALL
            ).pack(side="left")
            ctk.CTkLabel(
                head,
                text=item["time"].strftime("%H:%M"),
                text_color=theme.MUTED,
                font=theme.FONT_SMALL,
            ).pack(side="right")
            preview = " ".join(item["text"].split())
            if len(preview) > 220:
                preview = preview[:220] + "…"
            ctk.CTkLabel(
                card,
                text=preview,
                text_color=theme.TEXT,
                font=theme.FONT,
                anchor="w",
                justify="left",
                wraplength=740,
            ).pack(fill="x", padx=14, pady=(10, 10))
            foot = ctk.CTkFrame(card, fg_color="transparent")
            foot.pack(fill="x", padx=14, pady=(0, 12))
            _button(
                foot,
                "Копировать",
                lambda it=item: self._copy(it),
                on_card=True,
                width=118,
                height=34,
            ).pack(side="right")
            self._bind_copy(card, item)
            self._cards[id(item)] = {"card": card, "var": None}
            return card

        checked = any(item is s for s in self.history_selected)
        var = tk.IntVar(value=1 if checked else 0)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkCheckBox(
            top,
            text="Выбрать",
            variable=var,
            command=lambda it=item, v=var: self._toggle_history_item(it, v),
            width=24,
            checkbox_width=20,
            checkbox_height=20,
            corner_radius=6,
            border_width=2,
            border_color=theme.BORDER,
            fg_color=theme.WHITE_PILL,
            hover_color=theme.WHITE_PILL_HOVER,
            checkmark_color=theme.ON_WHITE,
            text_color=theme.MUTED,
            font=theme.FONT_SMALL,
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text=item["time"].strftime("%H:%M"),
            text_color=theme.MUTED,
            font=theme.FONT_SMALL,
        ).pack(side="right")

        preview_frame = ctk.CTkFrame(card, fg_color=theme.BG, corner_radius=12)
        preview_frame.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(
            preview_frame,
            text="",
            image=self._preview_photo(item),
            width=HISTORY_PREVIEW[0],
            height=HISTORY_PREVIEW[1],
        ).pack(padx=8, pady=8)

        meta = ctk.CTkFrame(card, fg_color="transparent")
        meta.pack(fill="x", padx=12, pady=(0, 2))
        ctk.CTkLabel(
            meta,
            text=f"{item['size'][0]} × {item['size'][1]}",
            text_color=theme.TEXT,
            font=theme.FONT_MEDIUM,
        ).pack(side="left")
        if item.get("edit"):
            ctk.CTkLabel(
                meta, text="слои", text_color=theme.MUTED, font=theme.FONT_SMALL
            ).pack(side="right")

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(6, 12))
        _button(
            actions,
            "Копировать",
            lambda it=item: self._copy(it),
            on_card=True,
            width=118,
            height=34,
        ).pack(side="left")
        if item.get("edit"):
            _button(
                actions,
                "Редактировать",
                lambda it=item: self.app.edit_history(it),
                on_card=True,
                width=138,
                height=34,
            ).pack(side="left", padx=(8, 0))
        self._bind_copy(card, item)
        self._cards[id(item)] = {"card": card, "var": var}
        return card

    def _toggle_history_item(self, item, var):
        if var.get():
            if not any(item is s for s in self.history_selected):
                self.history_selected.append(item)
        else:
            self.history_selected = [s for s in self.history_selected if s is not item]

    def _collage(self, orientation):
        try:
            gap = int(self.collage_gap.get().strip())
        except ValueError:
            self.app.notify("Отступ должен быть числом")
            return
        if not 0 <= gap <= 200:
            self.app.notify("Отступ: 0–200 px")
            return
        with self.app.history_lock:
            order = list(self.app.history)
        selected = [
            item
            for item in order
            if item["kind"] == "image"
            and any(item is s for s in self.history_selected)
        ]
        if not 2 <= len(selected) <= 3:
            self.app.notify("Выберите 2–3 скриншота")
            return
        try:
            image = history.combine(selected, orientation, gap)
            clipboard.copy_image(image)
            self.app.notify(f"Склеено ({len(selected)}) и скопировано")
        except Exception as exc:
            self.app.notify(f"Не удалось склеить: {exc}")

    def _bind_copy(self, widget, item):
        if isinstance(widget, (ctk.CTkButton, ctk.CTkCheckBox)):
            return
        widget.bind("<Button-1>", lambda _e: self._copy(item))
        for child in widget.winfo_children():
            self._bind_copy(child, item)

    def _copy(self, item):
        if item["kind"] == "text":
            clipboard.copy_text(item["text"])
        else:
            clipboard.copy_image(item["image"])
        self.app.notify("Скопировано в буфер")

    def show(self):
        if not self._placed:
            w, h = 880, 840
            x = max(0, (self.root.winfo_screenwidth() - w) // 2)
            y = max(0, (self.root.winfo_screenheight() - h) // 2)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
            self._placed = True
        self.autostart_var.set(1 if autostart.is_enabled() else 0)
        self.refresh_history()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.visible = True

    def hide(self):
        if self.active_recorder:
            self.active_recorder.cancel()
        self.root.withdraw()
        self.visible = False


class PinWindow(tk.Toplevel):
    """Topmost reference sticker: drag, wheel = opacity, Ctrl+wheel = zoom, RMB menu."""

    def __init__(self, master, image, pos=None, on_close=None):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.source = image
        self.base_size = image.size
        self.scale = 1.0
        self.alpha = 1.0
        self.ghost = False
        self.on_close = on_close
        self._drag = None
        self.ghost_var = tk.BooleanVar(master=self, value=False)
        w, h = image.size
        x, y = pos or (200, 200)
        x = min(max(int(x), 0), max(0, self.winfo_screenwidth() - w))
        y = min(max(int(y), 0), max(0, self.winfo_screenheight() - h))
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.photo = ImageTk.PhotoImage(image)
        self.label = tk.Label(
            self,
            image=self.photo,
            bd=0,
            bg=theme.CARD,
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.BORDER,
            cursor="fleur",
        )
        self.label.pack()
        for widget in (self, self.label):
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<Double-Button-1>", lambda _e: self.destroy())
            widget.bind("<Button-3>", self._context_menu)
            widget.bind("<MouseWheel>", self._on_wheel)
        self.deiconify()

    def _hwnd(self):
        try:
            user32 = ctypes.windll.user32
            user32.GetAncestor.argtypes = (ctypes.c_void_p, ctypes.c_uint)
            user32.GetAncestor.restype = ctypes.c_void_p
            root = user32.GetAncestor(ctypes.c_void_p(self.winfo_id()), 2)
            return root or self.winfo_id()
        except Exception:
            return self.winfo_id()

    def _start_drag(self, event):
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            dx, dy = self._drag
            self.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def set_alpha(self, value):
        self.alpha = clamp_alpha(value)
        try:
            self.attributes("-alpha", self.alpha)
        except Exception:
            pass

    def _on_wheel(self, event):
        if not event.delta:
            return "break"
        steps = event.delta / 120.0
        if getattr(event, "state", 0) & 0x0004:  # Ctrl + wheel
            self._zoom(1.12**steps)
        else:
            self.set_alpha(self.alpha + 0.05 * steps)
        return "break"

    def _zoom(self, factor):
        new_scale = max(0.1, min(8.0, self.scale * factor))
        w, h = scale_window_size(self.base_size, new_scale)
        resized = self.source if (w, h) == self.base_size else self.source.resize(
            (w, h), Image.LANCZOS
        )
        self.photo = ImageTk.PhotoImage(resized)
        self.label.configure(image=self.photo)
        self.scale = new_scale
        self.geometry(f"{w}x{h}+{self.winfo_x()}+{self.winfo_y()}")

    def set_ghost(self, enabled):
        enabled = bool(enabled)
        try:
            set_click_through(self._hwnd(), enabled)
        except Exception:
            return
        self.ghost = enabled
        try:
            self.ghost_var.set(1 if enabled else 0)
        except Exception:
            pass

    def _toggle_ghost(self):
        self.set_ghost(bool(self.ghost_var.get()))

    def _context_menu(self, event):
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=theme.CARD,
            fg=theme.TEXT,
            activebackground=theme.HOVER,
            activeforeground=theme.TEXT,
            bd=0,
            font=theme.FONT_SMALL,
        )
        menu.add_checkbutton(
            label="Пропускать клики (Ghost)",
            variable=self.ghost_var,
            command=self._toggle_ghost,
        )
        menu.add_separator()
        menu.add_command(label="Закрыть", command=self.destroy)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def destroy(self):
        callback, self.on_close = self.on_close, None
        if callback:
            callback(self)
        super().destroy()


