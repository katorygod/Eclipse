import ctypes
import sys


def main():
    if sys.platform == "win32":
        try:
            from eclipse.monitors import enable_dpi_awareness

            enable_dpi_awareness()
        except Exception:
            pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Eclipse")
        except Exception:
            pass

    from eclipse.app import EclipseApp

    EclipseApp().run()


if __name__ == "__main__":
    main()
