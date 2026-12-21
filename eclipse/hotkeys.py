import ctypes
import queue
import threading
import winreg
from ctypes import wintypes

user32 = ctypes.windll.user32

WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000

MOD_BITS = {"alt": 0x0001, "ctrl": 0x0002, "shift": 0x0004, "win": 0x0008}
MODS = {**MOD_BITS, "control": MOD_BITS["ctrl"]}
MOD_ORDER = ("ctrl", "alt", "shift", "win")

# Virtual-key codes used by parse() and by the settings recorder.
MOD_VKS = {
    0x10: "shift", 0x11: "ctrl", 0x12: "alt", 0x5B: "win", 0x5C: "win",
    0xA0: "shift", 0xA1: "shift", 0xA2: "ctrl", 0xA3: "ctrl", 0xA4: "alt", 0xA5: "alt",
}
VK_SNAPSHOT = 0x2C
VK_NAMES = {
    **{0x30 + d: str(d) for d in range(10)},
    **{0x41 + i: chr(0x41 + i).lower() for i in range(26)},
    **{0x70 + i: f"f{i + 1}" for i in range(12)},
    0x20: "space",
    VK_SNAPSHOT: "printscreen",
}
KEYS = {name: vk for vk, name in VK_NAMES.items()}
RECORD_VKS = [*MOD_VKS, *VK_NAMES, 0x1B]  # 0x1B = Esc cancels recording

# Win11 opens Snipping Tool on PrintScreen unless this value is 0.
SNIP_KEY = r"Control Panel\Keyboard"
SNIP_VALUE = "PrintScreenKeyForSnippingEnabled"
_UNSET = object()
_snip_prev = _UNSET  # value before we changed it; _UNSET means untouched
_snip_registered = False  # a hotkey using PrintScreen is active
_snip_hold = False  # recorder is waiting for a key press


def _sync_snipping():
    global _snip_prev
    want = _snip_registered or _snip_hold
    try:
        if want:
            if _snip_prev is not _UNSET:
                return
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, SNIP_KEY) as key:
                try:
                    prev = winreg.QueryValueEx(key, SNIP_VALUE)[0]
                except FileNotFoundError:
                    prev = None
                _snip_prev = prev
                if prev != 0:
                    winreg.SetValueEx(key, SNIP_VALUE, 0, winreg.REG_DWORD, 0)
        elif _snip_prev is not _UNSET:
            prev, _snip_prev = _snip_prev, _UNSET
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, SNIP_KEY) as key:
                if prev is None:
                    try:
                        winreg.DeleteValue(key, SNIP_VALUE)
                    except FileNotFoundError:
                        pass
                else:
                    winreg.SetValueEx(key, SNIP_VALUE, 0, winreg.REG_DWORD, prev)
    except OSError:
        pass


def hold_snipping(hold):
    """Keep Snipping Tool suppressed while the recorder waits for PrintScreen."""
    global _snip_hold
    _snip_hold = hold
    _sync_snipping()


def parse(spec):
    """Turn 'alt+shift+s' into (modifier mask, virtual-key code)."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("Пустой хоткей")
    *mod_parts, key = parts
    mods = 0
    for name in mod_parts:
        if name not in MODS:
            raise ValueError(f"Неизвестный модификатор: {name}")
        mods |= MODS[name]
    if key not in KEYS:
        raise ValueError(f"Неизвестная клавиша: {key}")
    if not mods and not (key.startswith("f") or key == "printscreen"):
        raise ValueError("Нужен модификатор: alt, ctrl, shift или win")
    return mods, KEYS[key]


class HotkeyManager(threading.Thread):
    """Owns the Win32 RegisterHotKey registrations and their message loop."""

    def __init__(self, on_trigger):
        super().__init__(daemon=True)
        self.on_trigger = on_trigger
        self._commands = queue.Queue()
        self._active = {}  # hotkey id -> binding index
        self._ready = threading.Event()
        self.start()
        self._ready.wait(2)

    def run(self):
        self._ready.set()
        msg = wintypes.MSG()
        while True:
            try:
                bindings, done, errors = self._commands.get(timeout=0.05)
            except queue.Empty:
                pass
            else:
                errors.extend(self._apply(bindings))
                done.set()
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == WM_HOTKEY and msg.wParam in self._active:
                    self.on_trigger(self._active[msg.wParam])

    def set(self, bindings):
        """bindings: {index: 'alt+shift+s'}. Returns a list of error strings."""
        done = threading.Event()
        errors = []
        self._commands.put((bindings, done, errors))
        done.wait(2)
        return errors

    def _apply(self, bindings):
        global _snip_registered
        errors = []
        _snip_registered = False
        for hotkey_id in list(self._active):
            user32.UnregisterHotKey(None, hotkey_id)
        self._active.clear()
        for index, spec in bindings.items():
            try:
                mods, vk = parse(spec)
            except ValueError as exc:
                errors.append(f"{spec}: {exc}")
                continue
            hotkey_id = 0xB000 + index
            if user32.RegisterHotKey(None, hotkey_id, mods | MOD_NOREPEAT, vk):
                self._active[hotkey_id] = index
                if vk == VK_SNAPSHOT:
                    _snip_registered = True
            else:
                errors.append(f"{spec}: занят другой программой")
        _sync_snipping()
        return errors
