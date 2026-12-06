"""Generate tools/packaging/netlab.ico from code (no external asset needed).

Run from the repository root:
    python tools/packaging/make_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "tools" / "packaging" / "netlab.ico"
BASE = 256
BACKGROUND = (14, 17, 22, 255)     # #0e1116, matches the desktop background
ACCENT = (45, 212, 191, 255)      # teal accent used by the UI
WHITE = (248, 250, 252, 255)


def render(size: int) -> Image.Image:
    image = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, BASE - 8, BASE - 8), radius=52, fill=BACKGROUND)
    draw.rounded_rectangle((8, BASE - 34, BASE - 8, BASE - 8), radius=18, fill=ACCENT)

    font_path = Path("C:/Windows/Fonts/segoeuib.ttf")
    if not font_path.is_file():
        font_path = Path("C:/Windows/Fonts/arialbd.ttf")
    font = ImageFont.truetype(str(font_path), 148)
    text = "N"
    box = draw.textbbox((0, 0), text, font=font)
    x = (BASE - (box[2] - box[0])) / 2 - box[0]
    y = (BASE - (box[3] - box[1])) / 2 - box[1] - 16
    draw.text((x, y), text, font=font, fill=WHITE)

    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    images = [render(size) for size, _ in sizes]
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    images[-1].save(TARGET, format="ICO", sizes=sizes, append_images=images[:-1])
    print(f"wrote {TARGET} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
