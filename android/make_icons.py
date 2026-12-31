"""Makes the app's icons from avatar/logo.png. Run it again only when the logo changes: python android/make_icons.py (needs Pillow)."""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).parent.parent
RES = ROOT / "android/app/src/main/res"
logo = Image.open(ROOT / "avatar/logo.png").convert("RGBA")
logo = logo.crop(logo.getchannel("A").getbbox())


def fitted(size: int, width: float, white=False) -> Image.Image:
    """The logo in the middle of a clear square, `width` of it wide."""
    w = round(size * width)
    small = logo.resize((w, round(w * logo.height / logo.width)), Image.Resampling.LANCZOS)
    if white:
        shape = Image.new("RGBA", small.size, "white")
        shape.putalpha(small.getchannel("A"))
        small = shape
    out = Image.new("RGBA", (size, size))
    out.paste(small, ((size - small.width) // 2, (size - small.height) // 2))
    return out


def save(image: Image.Image, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, optimize=True)


# Launchers cut the icon to a circle or another shape and always show the middle 66 of its 108 units.
save(fitted(432, 0.6), RES / "drawable-xxxhdpi/icon_front.png")
save(fitted(432, 0.6, white=True), RES / "drawable-xxxhdpi/icon_mono.png")  # for themed icons, which the phone colours itself
save(fitted(96, 1, white=True), RES / "drawable-xxxhdpi/small_icon.png")  # in the status bar
tab = Image.new("RGBA", (512, 512))
ImageDraw.Draw(tab).ellipse((0, 0, 511, 511), fill="#0b0e12")
tab.alpha_composite(fitted(512, 0.8))
save(tab.resize((96, 96), Image.Resampling.LANCZOS), ROOT / "frontend/src/logo.png")  # the browser's tab on the laptop
