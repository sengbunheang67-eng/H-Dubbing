"""
Generates the H Dubbing app icon (.png + .ico).

Design: bright red gradient squircle, white "H" whose crossbar is a sound wave (= dubbing).
Everything is drawn at 4x and scaled down for clean anti-aliased edges. Small sizes (16-32 px,
taskbar / title bar) get a simplified, bolder "H" so they stay readable.

Run from the project root:  python assets/generate_icon.py
"""
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter

SS = 4  # supersampling factor

TOP_LEFT = (255, 78, 98)     # gradient start
BOTTOM_RIGHT = (176, 0, 38)  # gradient end
SHADOW = (90, 0, 20)


def _squircle_mask(size: int, margin: float, radius: float) -> Image.Image:
    m = Image.new("L", (size, size), 0)
    p = size * margin
    ImageDraw.Draw(m).rounded_rectangle([p, p, size - p - 1, size - p - 1], radius=size * radius, fill=255)
    return m


def _gradient(size: int) -> Image.Image:
    """Diagonal red gradient."""
    g = Image.new("RGB", (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = tuple(int(a + (b - a) * t) for a, b in zip(TOP_LEFT, BOTTOM_RIGHT))
    return g


def _glyph(size: int, simple: bool) -> Image.Image:
    """White H mask. Full version: crossbar = 5 audio bars. Simple version: solid bold crossbar."""
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    s = size / 100.0
    if simple:
        stem_w, top, bot, left, right = 17 * s, 22 * s, 78 * s, 24 * s, 76 * s
        r = 4 * s
        d.rounded_rectangle([left, top, left + stem_w, bot], radius=r, fill=255)
        d.rounded_rectangle([right - stem_w, top, right, bot], radius=r, fill=255)
        d.rectangle([left + stem_w - 1, 43 * s, right - stem_w + 1, 57 * s], fill=255)
        return m
    stem_w, top, bot, left, right = 14 * s, 23 * s, 77 * s, 18 * s, 82 * s
    r = 4.5 * s
    d.rounded_rectangle([left, top, left + stem_w, bot], radius=r, fill=255)
    d.rounded_rectangle([right - stem_w, top, right, bot], radius=r, fill=255)
    # sound-wave crossbar: 5 rounded bars, tallest in the middle
    inner_l, inner_r = left + stem_w, right - stem_w
    n, gap = 5, 2.6 * s
    bar_w = (inner_r - inner_l - gap * (n + 1)) / n
    heights = (14, 26, 40, 26, 14)
    cy = 50 * s
    for i, h in enumerate(heights):
        x0 = inner_l + gap + i * (bar_w + gap)
        hh = h * s
        d.rounded_rectangle([x0, cy - hh / 2, x0 + bar_w, cy + hh / 2], radius=bar_w / 2, fill=255)
    # thin connector so the letter still reads as "H"
    d.rectangle([inner_l - 1, cy - 1.8 * s, inner_r + 1, cy + 1.8 * s], fill=255)
    return m


def render(px: int, simple: bool = False) -> Image.Image:
    size = px * SS
    margin, radius = (0.04, 0.22) if px <= 32 else (0.06, 0.23)
    tile = _squircle_mask(size, margin, radius)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # tile: gradient + soft top gloss + subtle inner edge
    body = _gradient(size).convert("RGBA")
    if not simple:
        gloss = Image.new("L", (size, size), 0)
        ImageDraw.Draw(gloss).ellipse([-size * 0.4, -size * 0.9, size * 1.4, size * 0.38], fill=34)
        gloss = gloss.filter(ImageFilter.GaussianBlur(size * 0.12))
        white = Image.new("RGBA", (size, size), (255, 255, 255, 255))
        body = Image.composite(white, body, gloss)
    out.paste(body, (0, 0), tile)

    glyph = _glyph(size, simple)
    if not simple:
        # soft drop shadow under the letter for depth
        sh = glyph.filter(ImageFilter.GaussianBlur(size * 0.018))
        sh = ImageChops.offset(sh, 0, int(size * 0.018))
        sh = ImageChops.multiply(sh, tile)
        shadow = Image.new("RGBA", (size, size), SHADOW + (0,))
        shadow.putalpha(sh.point(lambda v: int(v * 0.55)))
        out.alpha_composite(shadow)
    letter = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    out.paste(letter, (0, 0), ImageChops.multiply(glyph, tile))

    if not simple:
        # thin light rim on the tile edge
        rim = ImageChops.subtract(tile, _squircle_mask(size, margin + 0.008, radius - 0.006))
        rim_l = Image.new("RGBA", (size, size), (255, 255, 255, 0))
        rim_l.putalpha(rim.point(lambda v: int(v * 0.22)))
        out.alpha_composite(rim_l)
    return out.resize((px, px), Image.LANCZOS)


def create_app_icon():
    assets_dir = Path(__file__).resolve().parent
    big = render(512)
    big.save(assets_dir / "icon.png", format="PNG")
    print(f"Saved {assets_dir / 'icon.png'} (512x512)")

    frames = {s: render(s, simple=s <= 32) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)}
    ico_path = assets_dir / "icon.ico"
    frames[256].save(ico_path, format="ICO", sizes=[(s, s) for s in frames],
                     append_images=[frames[s] for s in frames if s != 256])
    print(f"Saved {ico_path} with sizes: {sorted(frames)}")
    return big, frames


if __name__ == "__main__":
    create_app_icon()
