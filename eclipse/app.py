import ctypes
import re
import threading
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
import pystray
from PIL import ImageGrab

from . import APP_VERSION, clipboard, config, history, monitors, theme
from .hotkeys import HotkeyManager
from .icon import tray_icon
from .overlay import Overlay
from .ui import MainWindow, PinWindow


def active_window_title():
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value
    except Exception:
        return ""


def sanitize_title(title, limit=80):
    part = re.sub(r'[\s<>:"/\\|?*\x00-\x1f]+', "-", (title or "").strip())
    part = re.sub(r"-{2,}", "-", part).strip("-. ")
    return part[:limit].rstrip("-. ") or "screenshot"


FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}


def save_path(base_dir, title, now=None, fmt="PNG"):
    now = now or datetime.now()
    ext = FORMATS.get(str(fmt).upper(), ".png")
    folder = Path(base_dir) / now.strftime("%Y-%m")
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{now:%Y-%m-%d_%H-%M-%S}_{sanitize_title(title)}"
    path = folder / f"{stem}{ext}"
    counter = 2
    while path.exists():
        path = folder / f"{stem}-{counter}{ext}"
        counter += 1
    return path


class EclipseApp:
    def __init__(self):
        self.cfg = config.load()
        self.history = history.load()
        self.history_lock = threading.Lock()
        self.last_region = None
        self.last_title = ""
        self.pins = []

        theme.register_fonts()
        ctk.set_appearance_mode("dark")
        self.root = ctk.CTk()
        theme.select_fonts(self.root)
        self.root.withdraw()
        self.window = MainWindow(self)
        self.overlay = Overlay(self.root, self.on_action, self._remember_region)
        self.overlay.apply_config(self.cfg)

        self.tray = pystray.Icon(
            "eclipse",
            tray_icon(),
            f"Eclipse {APP_VERSION}",
            menu=pystray.Menu(
                pystray.MenuItem(
                    "Открыть", lambda *_: self.root.after(0, self.show_window), default=True
                ),
                pystray.MenuItem("Снять область", lambda *_: self.root.after(0, self.capture)),
                pystray.MenuItem(
                    "Снять монитор под курсором",
                    lambda *_: self.root.after(0, self.capture_monitor),
                ),
                pystray.MenuItem(
                    "Мгновенное копирование",
                    lambda *_: self.root.after(0, self.capture_quick_copy),
                ),
                pystray.MenuItem(
                    "Мгновенное сохранение",
                    lambda *_: self.root.after(0, self.capture_quick_save),
                ),
                pystray.MenuItem(
                    "Скриншот через 3 сек", lambda *_: self.root.after(0, self.capture_delayed)
                ),
                pystray.MenuItem(
                    "Повторить последний захват",
                    lambda *_: self.root.after(0, self.repeat_last),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    "Вернуть клики закреплённым", lambda *_: self.root.after(0, self.restore_pins)
                ),
                pystray.MenuItem("Выход", self._quit),
            ),
        )

        self.watcher = clipboard.Watcher(self._on_clipboard)
        self.watcher.seed(self.history)
        self.hotkeys = HotkeyManager(self._on_hotkey)
        self.register_hotkeys()

    def run(self):
        self.watcher.start()
        threading.Thread(target=self.tray.run, daemon=True).start()
        self.root.mainloop()

    def _on_hotkey(self, index):
        # shortcut: root.after from another thread works on CPython/Windows
        actions = {
            0: self.capture,
            1: self.show_window,
            2: self.repeat_last,
            3: self.capture_delayed,
            4: self.capture_quick_copy,
            5: self.capture_quick_save,
            6: self.capture_monitor,
        }
        self.root.after(0, actions.get(index, self.show_window))

    def register_hotkeys(self):
        errors = self.hotkeys.set(
            {
                0: self.cfg["capture_hotkey"],
                1: self.cfg["window_hotkey"],
                2: self.cfg["repeat_hotkey"],
                3: self.cfg["delay_hotkey"],
                4: self.cfg["quick_copy_hotkey"],
                5: self.cfg["quick_save_hotkey"],
                6: self.cfg["monitor_hotkey"],
            }
        )
        for error in errors:
            self.notify(f"Хоткей {error}")

    def apply_settings(self):
        self.overlay.apply_config(self.cfg)
        self.register_hotkeys()

    def show_window(self):
        self.window.show()

    def capture(self):
        if self.overlay.win:
            return
        was_visible = self.window.visible
        self.window.hide()
        # Let the window fade out before grabbing, otherwise it ends up in the screenshot.
        self.root.after(320 if was_visible else 0, self._show_overlay)

    def _show_overlay(self, action=None):
        if self.overlay.win:
            return
        self.last_title = active_window_title()
        self.overlay.show(action)

    def capture_quick_copy(self):
        self.capture_quick("quick_copy")

    def capture_quick_save(self):
        self.capture_quick("quick_save")

    def capture_quick(self, mode):
        if self.overlay.win:
            return
        was_visible = self.window.visible
        self.window.hide()
        self.root.after(
            320 if was_visible else 0, lambda: self._show_overlay(mode)
        )

    def capture_delayed(self, delay=3000):
        if self.overlay.win:
            return
        self.window.hide()
        self.root.after(delay, self.capture)

    def capture_monitor(self):
        if self.overlay.win:
            return
        was_visible = self.window.visible
        self.window.hide()
        self.root.after(320 if was_visible else 0, self._grab_monitor)

    def _grab_monitor(self):
        try:
            image = monitors.capture_monitor_under_cursor()
            clipboard.copy_image(image)
            self.notify("Монитор под курсором скопирован")
        except Exception as exc:
            self.notify(f"Не удалось снять монитор: {exc}")

    def edit_history(self, item):
        meta = item.get("edit")
        if not meta or self.overlay.win:
            return
        was_visible = self.window.visible
        self.window.hide()
        self.root.after(320 if was_visible else 0, lambda: self._show_edit(meta))

    def _show_edit(self, meta):
        if self.overlay.win:
            return
        self.last_title = active_window_title()
        self.overlay.show(edit=meta)

    def _pin(self, image, pos):
        pin = PinWindow(self.root, image, pos, on_close=self._forget_pin)
        self.pins.append(pin)
        return pin

    def _forget_pin(self, pin):
        if pin in self.pins:
            self.pins.remove(pin)

    def restore_pins(self):
        for pin in list(self.pins):
            try:
                pin.set_ghost(False)
            except Exception:
                pass

    def _remember_region(self, region):
        self.last_region = region

    def repeat_last(self):
        if self.overlay.win:
            return
        if not self.last_region:
            self.notify("Нет последнего выделения")
            return
        was_visible = self.window.visible
        self.window.hide()
        self.root.after(320 if was_visible else 0, self._repeat_grab)

    def _repeat_grab(self):
        try:
            image = ImageGrab.grab(bbox=self.last_region, all_screens=True)
            clipboard.copy_image(image)
            self.notify("Область скопирована")
        except Exception as exc:
            self.notify(f"Не удалось скопировать: {exc}")

    def on_action(self, action, image, pos=None):
        meta = getattr(image, "_eclipse_meta", None)
        if action == "pick":
            clipboard.copy_text(image)
            self.notify(f"Цвет {image} скопирован")
        elif action == "pin":
            self._pin(image, pos)
        elif action == "copy":
            try:
                key = None
                if meta is not None:
                    key = clipboard._image_key(image.convert("RGB"))
                    watcher = getattr(self, "watcher", None)
                    if watcher is not None:
                        watcher._last = ("image", key)
                clipboard.copy_image(image)
                if meta is not None:
                    self._remember_entry(history.make_image_entry(image, meta=meta, key=key))
                self.notify("Скриншот скопирован")
            except Exception as exc:
                self.notify(f"Не удалось скопировать: {exc}")
        elif action == "save":
            try:
                fmt = str(self.cfg.get("save_format", "PNG")).upper()
                path = self._save_path(fmt)
                if fmt == "JPEG":
                    image.convert("RGB").save(path, format="JPEG", quality=95)
                elif fmt == "WEBP":
                    image.save(path, format="WEBP", quality=95)
                else:
                    image.save(path, format="PNG")
                self.notify(f"Сохранено: {path.name}")
            except Exception as exc:
                self.notify(f"Не удалось сохранить: {exc}")

    def _save_path(self, fmt="PNG"):
        return save_path(self.cfg["save_dir"], self.last_title, fmt=fmt)

    def _remember_entry(self, entry):
        with self.history_lock:
            self.history.insert(0, entry)
            del self.history[history.LIMIT:]
            try:
                history.save(self.history)
            except OSError:
                pass
        if self.window.visible:
            self.root.after(0, self.window.refresh_history)

    def _on_clipboard(self, entry):
        self._remember_entry(entry)

    def notify(self, message):
        try:
            self.tray.notify(message, f"Eclipse {APP_VERSION}")
        except Exception:
            pass

    def _quit(self, icon=None, item=None):
        self.tray.stop()
        self.root.after(0, self.root.destroy)
