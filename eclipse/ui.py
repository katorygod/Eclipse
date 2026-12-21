import ctypes
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
from PIL import ImageTk

from . import autostart, clipboard, config, theme
from .hotkeys import MOD_VKS, MOD_ORDER, RECORD_VKS, VK_NAMES, hold_snipping, parse
from .icon import tray_icon
from .overlay import COLORS
from .resources import resource_path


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


def _button(master, text, command, primary=False, on_card=False, **kwargs):
    kwargs.setdefault("height", 32)
    kwargs.setdefault("corner_radius", 6)
    return ctk.CTkButton(
        master,
        text=text,
        command=command,
        border_width=0,
        fg_color=theme.ACCENT if primary else (theme.FIELD if on_card else theme.CARD),
        hover_color=theme.ACCENT_HOVER if primary else ("#3A3A3C" if on_card else theme.HOVER),
        text_color="#FFFFFF" if primary else theme.TEXT,
        font=theme.FONT,
        **kwargs,
    )


def _entry(master, **kwargs):
    return ctk.CTkEntry(
        master,
        height=34,
        corner_radius=6,
        border_width=0,
        fg_color=theme.FIELD,
        text_color=theme.TEXT,
        placeholder_text_color=theme.MUTED,
        font=theme.FONT,
        **kwargs,
    )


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
        self.vars = {}

        root = self.root
        root.title("Eclipse")
        root.configure(fg_color=theme.BG)
        root.geometry("640x740")
        root.minsize(560, 560)
        root.protocol("WM_DELETE_WINDOW", self.hide)
        self._icon = _set_window_icon(root)
        root.update_idletasks()
        dark_titlebar(root)

        self._build()

    def _build(self):
        header = ctk.CTkFrame(self.root, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(16, 8))
        ctk.CTkLabel(
            header, text="Eclipse", font=theme.FONT_TITLE, text_color=theme.TEXT
        ).pack(side="left")
        _button(header, "Снять область", self.app.capture, primary=True, width=124, height=34).pack(
            side="right"
        )
        _button(
            header, "Через 3 сек", self.app.capture_delayed, width=104, height=34
        ).pack(side="right", padx=(0, 8))
        _button(header, "Скрыть", self.hide, width=76, height=34).pack(side="right", padx=(0, 8))

        self.segment = ctk.CTkSegmentedButton(
            self.root,
            values=["История буфера", "Настройки"],
            command=self._switch_tab,
            height=36,
            corner_radius=6,
            border_width=0,
            fg_color=theme.CARD,
            selected_color=theme.ACCENT,
            selected_hover_color=theme.ACCENT_HOVER,
            unselected_color=theme.CARD,
            unselected_hover_color=theme.HOVER,
            text_color="#FFFFFF",
            text_color_disabled=theme.MUTED,
            font=theme.FONT_BOLD,
            dynamic_resizing=False,
        )
        self.segment.pack(fill="x", padx=18, pady=(6, 10))
        self.segment.set("История буфера")

        self.content = ctk.CTkFrame(self.root, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=18, pady=(0, 16))
        self.tab_history = ctk.CTkFrame(self.content, fg_color="transparent")
        self.tab_settings = ctk.CTkFrame(self.content, fg_color="transparent")
        self._build_history(self.tab_history)
        self._build_settings(self.tab_settings)
        self.tab_history.pack(fill="both", expand=True)

    def _switch_tab(self, value):
        self.tab_history.pack_forget()
        self.tab_settings.pack_forget()
        (self.tab_history if value == "История буфера" else self.tab_settings).pack(
            fill="both", expand=True
        )

    def _build_history(self, tab):
        self.search = _entry(tab, placeholder_text="Поиск по истории")
        self.search.pack(fill="x", pady=(0, 10))
        self.search.bind("<KeyRelease>", lambda _e: self.refresh_history())

        self.scroll = ctk.CTkScrollableFrame(
            tab,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_fg_color="transparent",
            scrollbar_button_color=theme.BORDER,
            scrollbar_button_hover_color="#48484A",
        )
        self.scroll.pack(fill="both", expand=True)

    def _section(self, parent, title):
        card = ctk.CTkFrame(parent, corner_radius=6, fg_color=theme.CARD, border_width=0)
        card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(
            card, text=title, text_color=theme.TEXT, font=theme.FONT_SUBTITLE, anchor="w"
        ).pack(fill="x", padx=14, pady=(10, 2))
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="x", pady=(0, 6))
        return body

    def _settings_label(self, parent, text, row):
        ctk.CTkLabel(
            parent, text=text, text_color=theme.MUTED, font=theme.FONT, anchor="w"
        ).grid(row=row, column=0, sticky="w", padx=(14, 10), pady=6)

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
            scrollbar_button_hover_color="#48484A",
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
            button_color="#FFFFFF",
            button_hover_color="#E5E5EA",
            text_color=theme.TEXT,
            font=theme.FONT,
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=14, pady=(2, 8))
        self._settings_label(general, "Папка сохранения", 1)
        var = tk.StringVar(value=self.app.cfg["save_dir"])
        self.vars["save_dir"] = var
        _entry(general, textvariable=var).grid(row=1, column=1, sticky="ew", pady=6)
        _button(general, "Обзор", self._browse, on_card=True, width=70).grid(
            row=1, column=2, padx=(6, 12), pady=6
        )
        self._settings_label(general, "Формат файла", 2)
        self.format_segment = ctk.CTkSegmentedButton(
            general,
            values=["PNG", "JPEG", "WebP"],
            height=32,
            corner_radius=6,
            border_width=0,
            fg_color=theme.FIELD,
            selected_color=theme.ACCENT,
            selected_hover_color=theme.ACCENT_HOVER,
            unselected_color=theme.FIELD,
            unselected_hover_color=theme.HOVER,
            text_color="#FFFFFF",
            font=theme.FONT_SMALL,
        )
        self.format_segment.grid(
            row=2, column=1, columnspan=2, sticky="w", padx=(0, 12), pady=(6, 12)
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
        )
        for index, (label, key) in enumerate(rows):
            self._settings_label(hotkeys, label, index)
            var = tk.StringVar(value=self.app.cfg.get(key, config.DEFAULTS[key]))
            self.vars[key] = var
            recorder = HotkeyRecorder(
                hotkeys, self.app, var, self._status, self._recorder_started
            )
            recorder.entry.grid(
                row=index, column=1, columnspan=2, sticky="ew", pady=6, padx=(0, 12)
            )
        _button(
            hotkeys,
            "Назначить PrintScreen",
            self._assign_printscreen,
            on_card=True,
            width=180,
            height=30,
        ).grid(row=len(rows), column=0, columnspan=2, sticky="w", padx=14, pady=(2, 10))
        ctk.CTkLabel(
            hotkeys,
            text="Кликните по полю хоткея и нажмите комбинацию   ·   Esc — отмена",
            text_color=theme.MUTED,
            font=theme.FONT_SMALL,
            anchor="w",
        ).grid(row=len(rows) + 1, column=0, columnspan=3, sticky="w", padx=14, pady=(0, 10))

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
            button_color="#FFFFFF",
            button_hover_color="#E5E5EA",
            text_color=theme.TEXT,
            font=theme.FONT,
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=14, pady=(2, 8))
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
            _entry(editor, textvariable=var, width=90).grid(
                row=index, column=1, sticky="w", pady=6, padx=(0, 12)
            )
        self._settings_label(editor, "Цвет акцента по умолчанию", 4)
        palette = ctk.CTkFrame(editor, fg_color="transparent")
        palette.grid(row=4, column=1, columnspan=2, sticky="w", padx=(0, 12), pady=(6, 12))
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

        actions = ctk.CTkFrame(tab, fg_color="transparent")
        actions.pack(fill="x", pady=(8, 0))
        _button(actions, "Сохранить", self._save, primary=True, width=110).pack(side="left")
        self.status = ctk.CTkLabel(
            actions, text="", text_color=theme.MUTED, font=theme.FONT, anchor="w"
        )
        self.status.pack(side="left", padx=10)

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
        for spec in (capture, window, repeat, delay_key, quick_copy, quick_save):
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
            save_dir=str(folder),
            save_format=fmt,
            wrap_default=bool(self.wrap_var.get()),
            wrap_padding=padding,
            wrap_radius=radius,
            grain_strength=grain,
            accent_color=self.accent_color,
        )
        config.save(self.app.cfg)
        self.app.apply_settings()
        self._status("Сохранено")

    def _status(self, text):
        self.status.configure(text=text)

    def refresh_history(self):
        for row in self._rows:
            row.destroy()
        self._rows = []

        query = self.search.get().strip().casefold()
        with self.app.history_lock:
            items = list(self.app.history)
        if query:
            items = [
                item
                for item in items
                if item["kind"] == "text" and query in item["text"].casefold()
            ]
        if not items:
            self._rows.append(
                ctk.CTkLabel(
                    self.scroll,
                    text="Ничего не найдено" if query else "История пуста",
                    text_color=theme.MUTED,
                    font=theme.FONT,
                )
            )
            self._rows[0].pack(pady=24)
            return
        for item in items:
            self._rows.append(self._row(item))

    def _row(self, item):
        row = ctk.CTkFrame(
            self.scroll, corner_radius=14, fg_color=theme.CARD, border_width=0, cursor="hand2"
        )
        row.pack(fill="x", pady=(0, 8), padx=(0, 4))

        if item["kind"] == "text":
            preview = " ".join(item["text"].split())
            if len(preview) > 160:
                preview = preview[:160] + "…"
            ctk.CTkLabel(
                row,
                text=preview,
                text_color=theme.TEXT,
                font=theme.FONT,
                anchor="w",
                justify="left",
                wraplength=400,
            ).pack(side="left", fill="x", expand=True, padx=14, pady=12)
        else:
            thumb = item["thumb"]
            if "tk" not in item:
                item["tk"] = ctk.CTkImage(light_image=thumb, dark_image=thumb, size=thumb.size)
            ctk.CTkLabel(
                row, text="", image=item["tk"], width=thumb.width, height=thumb.height
            ).pack(side="left", padx=(12, 10), pady=10)
            ctk.CTkLabel(
                row,
                text=f"Изображение {item['size'][0]}×{item['size'][1]}",
                text_color=theme.TEXT,
                font=theme.FONT,
            ).pack(side="left")

        ctk.CTkLabel(
            row, text=item["time"].strftime("%H:%M"), text_color=theme.MUTED, font=theme.FONT_SMALL
        ).pack(side="right", padx=12)
        self._bind_copy(row, item)
        return row

    def _bind_copy(self, widget, item):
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
            w, h = 640, 740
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
    """Topmost sticker of the selected area; drag to move, double/right click closes."""

    def __init__(self, master, image, pos=None):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        w, h = image.size
        x, y = pos or (200, 200)
        x = min(max(int(x), 0), max(0, self.winfo_screenwidth() - w))
        y = min(max(int(y), 0), max(0, self.winfo_screenheight() - h))
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.photo = ImageTk.PhotoImage(image)
        label = tk.Label(
            self,
            image=self.photo,
            bd=0,
            bg=theme.CARD,
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.BORDER,
            cursor="fleur",
        )
        label.pack()
        self._drag = None
        for widget in (self, label):
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<Double-Button-1>", lambda _e: self.destroy())
            widget.bind("<Button-3>", lambda _e: self.destroy())
        self.deiconify()

    def _start_drag(self, event):
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            dx, dy = self._drag
            self.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")


