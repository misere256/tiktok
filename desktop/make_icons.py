"""Génère les icônes de l'app (PNG, ICO Windows, ICNS macOS) à partir du logo (ciseaux sur carré rouge)."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ACCENT = (229, 72, 77, 255)
WHITE = (255, 255, 255, 255)


def draw(size: int = 1024) -> Image.Image:
    ss = 4  # sur-échantillonnage pour des bords nets
    s = size * ss
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pad = round(s * 0.06)  # marge type macOS
    d.rounded_rectangle([pad, pad, s - pad, s - pad], radius=round(s * 0.2), fill=ACCENT)

    # Même dessin que le favicon (repère 32×32), ramené dans le carré
    k = (s - 2 * pad) / 32
    def p(x, y):
        return (pad + x * k, pad + y * k)
    w = round(2.4 * k)
    for cx, cy in ((10, 10), (10, 22)):
        r = 3 * k
        x, y = p(cx, cy)
        d.ellipse([x - r, y - r, x + r, y + r], outline=WHITE, width=w)
    for a, b in (((24, 9), (12.1, 20)), ((19.1, 18.4), (24, 23)), ((12.1, 12), (15.5, 15.1))):
        d.line([p(*a), p(*b)], fill=WHITE, width=w)
        for pt in (a, b):  # extrémités arrondies
            x, y = p(*pt)
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=WHITE)
    return img.resize((size, size), Image.LANCZOS)


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    img = draw(1024)
    img.save(out / "icon.png")
    img.save(out / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    img.save(out / "icon.icns")
    print(f"Icônes générées dans {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "build" / "icons")
