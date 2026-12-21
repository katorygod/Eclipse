from PIL import Image, ImageDraw

from .resources import resource_path

ACCENT = (10, 132, 255, 255)


def _crescent(size):
    # Draw large, then downsample so the edges stay smooth at icon sizes.
    scale = 8
    big = size * scale
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = round(big * 0.1)
    draw.ellipse((margin, margin, big - margin, big - margin), fill=ACCENT)
    # Bite out a circle to leave a crescent (an eclipse).
    draw.ellipse((big * 0.4, -big * 0.12, big * 1.16, big * 0.74), fill=(0, 0, 0, 0))
    return img.resize((size, size), Image.LANCZOS)


def tray_icon(size=64):
    path = resource_path("assets/icon.ico")
    if path.exists():
        try:
            return Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)
        except OSError:
            pass
    return _crescent(size)


def build_ico(path, sizes=(16, 24, 32, 48, 64, 128, 256)):
    _crescent(256).save(path, format="ICO", sizes=[(s, s) for s in sizes])
