#!/usr/bin/env python3
"""Create a clearly FAKE ID-card mock-up (transparent PNG) for demos.

Usage:  py scripts\\make_sample_mockup.py "C:\\temp\\priforge_demo\\mockups\\id_card"

Writes sample_id_01.png into the given folder (created if needed). The card is
ID-1 proportioned (85.6 x 54 mm), has transparent rounded corners, and says
SAMPLE on it, so it can be shared publicly. Needs Pillow only.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, R = 856, 540, 36          # 10 px per mm, corner radius


def font(size):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def build():
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), R, fill=(236, 240, 245, 255), outline=(150, 160, 175, 255), width=4)
    d.rounded_rectangle((0, 0, W - 1, 110), R, fill=(37, 99, 235, 255))
    d.rectangle((0, 60, W - 1, 110), fill=(37, 99, 235, 255))
    d.text((40, 30), "SAMPLE ID CARD", font=font(44), fill="white")
    photo = Image.new("RGBA", (230, 250), (203, 213, 225, 255))      # silhouette drawn on its own
    pd = ImageDraw.Draw(photo)                                         # layer so it stays inside the box
    pd.ellipse((60, 25, 170, 135), fill=(148, 163, 184, 255))
    pd.ellipse((30, 150, 200, 290), fill=(148, 163, 184, 255))
    im.paste(photo, (40, 150))
    d.rectangle((40, 150, 270, 400), outline=(100, 116, 139, 255), width=3)
    y = 160
    for width in (400, 330, 380, 300):
        d.rounded_rectangle((310, y, 310 + width, y + 28), 8, fill=(203, 213, 225, 255))
        y += 58
    d.text((310, 410), "NOT A REAL DOCUMENT", font=font(30), fill=(185, 28, 28, 255))
    d.text((310, 460), "0000-0000-0000", font=font(30), fill=(71, 85, 105, 255))
    return im


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "sample_id_01.png"
    build().save(dest)
    print("Wrote", dest)


if __name__ == "__main__":
    main()