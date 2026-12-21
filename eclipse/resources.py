import sys
from pathlib import Path


def resource_path(relative):
    """Resolve a bundled resource both in source runs and in a PyInstaller exe."""
    base = getattr(sys, "_MEIPASS", None)
    root = Path(base) if base else Path(__file__).resolve().parent.parent
    return root / relative
