"""
Generates the built-in app backgrounds (assets/backgrounds/*.jpg, 1920x1080).
Run from the project root:  python assets/generate_backgrounds.py
"""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1920, 1080
OUT = Path(__file__).resolve().parent / "backgrounds"
rng = np.random.default_rng(7)


def radial(cx, cy, r, color, strength=1.0):
    """Soft radial glow layer (float RGB array)."""
    y, x = np.mgrid[0:H, 0:W]
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / r
    a = np.clip(1 - d, 0, 1) ** 2 * strength
    return a[..., None] * np.array(color, dtype=np.float32)[None, None, :]


def base_gradient(top, bottom):
    t = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    return np.array(top, np.float32) * (1 - t) + np.array(bottom, np.float32) * t + np.zeros((H, W, 3), np.float32)


def to_img(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def bokeh(img, colors, n, rmin, rmax, alpha=(25, 70), blur=6):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        r = rng.uniform(rmin, rmax)
        c = colors[rng.integers(len(colors))]
        d.ellipse([x - r, y - r, x + r, y + r], fill=c + (int(rng.uniform(*alpha)),))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def waveform(img, color, y0, amp, glow=14, width=3, freq=1.0, phase=0.0):
    """Glowing sound-wave line across the image."""
    line = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(line)
    pts = []
    for x in range(0, W + 1, 4):
        t = x / W
        env = math.sin(math.pi * t) ** 1.5
        y = y0 + amp * env * (math.sin(2 * math.pi * (3.2 * freq * t) + phase) * 0.6
                              + math.sin(2 * math.pi * (11 * freq * t) + phase * 2) * 0.4)
        pts.append((x, y))
    d.line(pts, fill=color + (255,), width=width, joint="curve")
    g = line.filter(ImageFilter.GaussianBlur(glow))
    out = img.convert("RGBA")
    out.alpha_composite(g)
    out.alpha_composite(g)
    out.alpha_composite(line)
    return out.convert("RGB")


def eq_bars(img, color, y_mid, x0, x1, n=64, hmax=180, alpha=60):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    bw = (x1 - x0) / n
    for i in range(n):
        t = i / (n - 1)
        h = hmax * (0.25 + 0.75 * abs(math.sin(t * 9.3) * math.cos(t * 3.1))) * math.sin(math.pi * t)
        x = x0 + i * bw
        d.rounded_rectangle([x + bw * 0.22, y_mid - h / 2, x + bw * 0.78, y_mid + h / 2], radius=bw * 0.28,
                            fill=color + (alpha,))
    out = img.convert("RGBA")
    out.alpha_composite(layer.filter(ImageFilter.GaussianBlur(1.2)))
    return out.convert("RGB")


def vignette(img, strength=0.55):
    y, x = np.mgrid[0:H, 0:W]
    d = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2)
    v = 1 - strength * np.clip(d - 0.35, 0, 1)
    return to_img(np.asarray(img, np.float32) * v[..., None])


def red_waves():
    a = base_gradient((18, 4, 8), (6, 2, 4))
    a += radial(W * 0.22, H * 0.28, 900, (150, 10, 35), 0.9)
    a += radial(W * 0.85, H * 0.80, 800, (110, 0, 25), 0.8)
    img = to_img(a)
    img = eq_bars(img, (255, 60, 85), H * 0.56, W * 0.08, W * 0.92, n=72, hmax=260, alpha=34)
    img = waveform(img, (255, 45, 70), H * 0.56, 120, glow=18, width=4)
    img = waveform(img, (255, 140, 155), H * 0.56, 70, glow=10, width=2, freq=1.4, phase=1.2)
    img = bokeh(img, [(255, 60, 90), (255, 120, 140), (200, 20, 50)], 70, 4, 26, (18, 60), 5)
    return vignette(img, 0.6)


def midnight():
    a = base_gradient((8, 10, 28), (3, 4, 12))
    a += radial(W * 0.75, H * 0.2, 950, (70, 40, 160), 0.85)
    a += radial(W * 0.15, H * 0.9, 850, (20, 70, 150), 0.7)
    img = to_img(a)
    img = waveform(img, (140, 120, 255), H * 0.62, 110, glow=20, width=3)
    img = waveform(img, (90, 200, 255), H * 0.62, 60, glow=10, width=2, freq=1.3, phase=2.0)
    img = bokeh(img, [(150, 130, 255), (90, 190, 255), (220, 200, 255)], 90, 3, 22, (15, 55), 4)
    return vignette(img, 0.55)


def golden():
    a = base_gradient((20, 12, 4), (7, 4, 2))
    a += radial(W * 0.5, H * 0.45, 1000, (150, 90, 15), 0.85)
    a += radial(W * 0.1, H * 0.15, 600, (110, 40, 10), 0.6)
    img = to_img(a)
    img = eq_bars(img, (255, 200, 90), H * 0.58, W * 0.12, W * 0.88, n=60, hmax=220, alpha=30)
    img = waveform(img, (255, 190, 70), H * 0.58, 100, glow=18, width=3)
    img = bokeh(img, [(255, 210, 120), (255, 170, 60), (255, 235, 190)], 80, 3, 24, (15, 55), 5)
    return vignette(img, 0.6)


BUILTIN = {
    "h_red_waves": red_waves,
    "midnight_blue": midnight,
    "golden_cinema": golden,
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILTIN.items():
        img = fn()
        p = OUT / f"{name}.jpg"
        img.save(p, "JPEG", quality=88, optimize=True, progressive=True)
        img.resize((320, 180), Image.LANCZOS).save(OUT / f"{name}_thumb.jpg", "JPEG", quality=85)
        print(f"Saved {p} ({p.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
