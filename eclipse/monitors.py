"""Per-monitor DPI awareness and monitor lookup/capture."""

import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
try:
    user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.GetMonitorInfoW.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
    user32.GetCursorPos.restype = wintypes.BOOL
except Exception:
    pass

MONITOR_DEFAULTTONEAREST = 2
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def enable_dpi_awareness():
    """Turn on per-monitor-v2 awareness before any window is created."""
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return "per-monitor"
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
        return "system"
    except Exception:
        return None


def monitor_rect(x, y):
    """Monitor rectangle (physical pixels) containing the point, or None."""
    try:
        hmon = user32.MonitorFromPoint(
            wintypes.POINT(int(x), int(y)), MONITOR_DEFAULTTONEAREST
        )
        if not hmon:
            return None
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return None
        rc = info.rcMonitor
        return (rc.left, rc.top, rc.right, rc.bottom)
    except Exception:
        return None


def cursor_pos():
    pt = wintypes.POINT()
    try:
        if not user32.GetCursorPos(ctypes.byref(pt)):
            return None
    except Exception:
        return None
    return (pt.x, pt.y)


def cursor_monitor_bbox():
    """(left, top, right, bottom) of the monitor under the mouse cursor."""
    pos = cursor_pos()
    if pos:
        rect = monitor_rect(*pos)
        if rect:
            return rect
    return (
        user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        + user32.GetSystemMetrics(SM_CXVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        + user32.GetSystemMetrics(SM_CYVIRTUALSCREEN),
    )


def capture_monitor_under_cursor():
    """Grab the whole monitor under the cursor, including negative origins."""
    from PIL import ImageGrab

    return ImageGrab.grab(bbox=cursor_monitor_bbox(), all_screens=True)
