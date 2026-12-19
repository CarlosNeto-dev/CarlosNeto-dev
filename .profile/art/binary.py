"""Animated, transparent GIF of the two hands from The Creation of Adam made of moving binary code.
Reads tone.npy / alpha.npy written by hands.py (the fresco's light and the hands' matte, 1680 x 640).
Digits are drawn as crisp pixel glyphs (no anti-aliasing), so the transparency has no halo.
A pulse of brighter code travels along each arm toward the gap between the fingers, and never crosses it."""
import json, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
src, out = sys.argv[1], sys.argv[2]
T = np.load(f"{src}/tone.npy"); A = np.load(f"{src}/alpha.npy")
H, W = A.shape
gap = json.load(open(f"{src}/gap.json")); gxp = gap["gx"] / gap["w"] * W
GLYPH = {"0": [".##.", "#..#", "#.##", "##.#", "#..#", ".##."],
         "1": [".#..", "##..", ".#..", ".#..", ".#..", "###."]}
PX, CW, CH = 1, 6, 9                        # glyph pixel size, cell width/height (banner pixels, 2x)
COLS, ROWS = W // CW, H // CH
LEVELS = 14
N, MS = 20, 90                               # frames, ms per frame
rng = np.random.default_rng(5)
# per-cell base brightness from the fresco
base = np.zeros((ROWS, COLS)); phase = np.zeros((ROWS, COLS))
for r in range(ROWS):
    for c in range(COLS):
        a = A[r * CH:(r + 1) * CH, c * CW:(c + 1) * CW].mean()
        t = T[r * CH:(r + 1) * CH, c * CW:(c + 1) * CW].mean()
        base[r, c] = 0 if a < 0.2 else np.clip((0.22 + 1.1 * t ** 1.05) * a, 0, 1)
        x = c * CW + CW / 2
        phase[r, c] = x / gxp if x < gxp else (W - x) / (W - gxp)   # 0 at the shoulder, 1 at the fingertip
digits = rng.integers(0, 2, (ROWS, COLS))
CARD, EDGE, R = (10, 10, 11), (30, 30, 33), 28      # the same card as every other section (2x pixels)
def palette(fg, bg):
    pal = [0, 0, 0] + list(CARD) + list(EDGE)                      # 0 transparent corner, 1 card, 2 border
    for i in range(1, LEVELS + 1):
        k = 0.22 + 0.78 * (i - 1) / (LEVELS - 1)
        pal += [int(bg[j] + (fg[j] - bg[j]) * k) for j in range(3)]
    return pal + [0] * (768 - len(pal))
THEMES = {"card": palette((241, 230, 200), CARD)}
# rounded card with a 1 px (2 px at 2x) hairline, like the SVG cards
yy, xx = np.mgrid[0:H, 0:W]
cx = np.clip(xx, R, W - 1 - R); cy = np.clip(yy, R, H - 1 - R)
dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
frame_base = np.where(dist <= R - 2, 1, np.where(dist <= R, 2, 0)).astype(np.uint8)
frames_idx = []
for f in range(N):
    flip = rng.random((ROWS, COLS)) < 0.07
    digits = np.where(flip, 1 - digits, digits)
    p = f / N
    d = (phase - p) % 1.0
    boost = np.where(d < 0.14, 0.55 * (1 - d / 0.14), 0.0)
    lvl = np.clip(np.round((base * (1 + boost) + boost * 0.25 * (base > 0)) * LEVELS), 0, LEVELS).astype(int)
    lvl[base <= 0] = 0
    img = frame_base.copy()
    for r in range(ROWS):
        for c in range(COLS):
            L = lvl[r, c]
            if not L: continue
            g = GLYPH["1" if digits[r, c] else "0"]
            ox, oy = c * CW + 1, r * CH + 1
            for gy, row in enumerate(g):
                for gx, ch in enumerate(row):
                    if ch == "#":
                        img[oy + gy * PX:oy + (gy + 1) * PX, ox + gx * PX:ox + (gx + 1) * PX] = L + 2
    frames_idx.append(img)
for theme, pal in THEMES.items():
    frames = []
    for img in frames_idx:
        im = Image.fromarray(img, "P"); im.putpalette(pal); im.info["transparency"] = 0
        frames.append(im)
    frames[0].save(f"{out}/creation-binary.gif", save_all=True, append_images=frames[1:], duration=MS,
                   loop=0, disposal=2, transparency=0, optimize=False)
    print(theme, "ok")
