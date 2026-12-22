"""Draw the app icon (a record in a crate) for the packaged app.

Writes packaging/icon.png (1024 px), icon.ico (Windows), icon.icns (macOS) and
src/cratewise/resources/icon.png (256 px, the launcher window's icon).
The same drawing is in ui/public/favicon.svg. Run after changing the design:

    uv run --group build scripts/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "packaging"
RESOURCES = REPO / "src" / "cratewise" / "resources"  # window icon of the desktop app
BG, DARK, ACCENT, GROOVE = "#12191c", "#0b0f11", "#4fd1c5", "#2a3a3d"


def draw(size: int = 1024) -> Image.Image:
    s = size / 64  # the SVG uses a 64-unit grid
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def box(x: float, y: float, w: float, h: float) -> list[float]:
        return [x * s, y * s, (x + w) * s, (y + h) * s]

    def circle(cx: float, cy: float, r: float) -> list[float]:
        return [(cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s]

    d.rounded_rectangle(box(2, 2, 60, 60), radius=14 * s, fill=BG)
    d.ellipse(circle(32, 27, 19), fill=DARK, outline=ACCENT, width=round(2 * s))
    d.ellipse(circle(32, 27, 13), outline=GROOVE, width=round(1.5 * s))
    d.ellipse(circle(32, 27, 6.5), fill=ACCENT)
    d.ellipse(circle(32, 27, 1.6), fill=BG)
    d.rounded_rectangle(box(9, 36, 46, 18), radius=4 * s, fill=ACCENT)
    d.rounded_rectangle(box(15, 41, 34, 3), radius=1.5 * s, fill="#5a8f8a")
    return img


def main() -> None:
    OUT.mkdir(exist_ok=True)
    big = draw(1024)
    big.save(OUT / "icon.png")
    big.save(OUT / "icon.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    big.save(OUT / "icon.icns")
    RESOURCES.mkdir(exist_ok=True)
    big.resize((256, 256), Image.Resampling.LANCZOS).save(RESOURCES / "icon.png")
    print(f"Wrote icon.png, icon.ico, icon.icns to {OUT}")


if __name__ == "__main__":
    main()
