import ctypes
import sys


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Eclipse")
        except Exception:
            pass

    from eclipse.app import EclipseApp

    EclipseApp().run()


if __name__ == "__main__":
    main()
