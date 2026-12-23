from PIL import Image, ImageDraw

from .resources import resource_path

BG = (10, 11, 10, 255)
BORDER = (34, 38, 46, 255)
ACCENT = (10, 132, 255, 255)


def _crescent(size):
    # Draw large, then downsample so the edges stay smooth at icon sizes.
    scale = 8
    big = size * scale
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    margin = round(big * 0.04)
    draw.rounded_rectangle(
        (margin, margin, big - margin, big - margin),
        radius=round(big * 0.23),
        fill=BG,
        outline=BORDER,
        width=max(1, round(big * 0.008)),
    )
    # Bite a circle out of the moon to leave an eclipse crescent.
    draw.ellipse(
        (big * 0.17, big * 0.22, big * 0.77, big * 0.82), fill=(255, 255, 255, 255)
    )
    draw.ellipse(
        (big * 0.34, big * 0.09, big * 0.88, big * 0.63), fill=BG
    )
    draw.ellipse(
        (big * 0.65, big * 0.53, big * 0.75, big * 0.63), fill=ACCENT
    )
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
