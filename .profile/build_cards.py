"""Builds the SVG cards of the profile README (dark, minimal, animated).

Usage:
    python .profile/build_cards.py            # uses the numbers in profile.json
    python .profile/build_cards.py --fetch    # refreshes the numbers from the GitHub API first

Needs: pip install fonttools brotli
All texts come from .profile/profile.json. The fonts are embedded and subset to the
letters each card uses, so the cards look the same on every computer.
"""

import base64
import io
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from myth_icons import MYTH  # noqa: E402  (mythological line icons)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".profile" / "profile.json"
FONTS = ROOT / ".profile" / "fonts"
OUT = ROOT / "assets" / "cards"


# ---------------------------------------------------------------- design tokens

C = {
    "card": "#0a0a0b",
    "line": "#1e1e21",
    "line2": "#2a2a2e",
    "text": "#ededed",
    "text2": "#98989e",
    "text3": "#7a7a80",
    "accent": "#f1e6c8",
}
W = 840
PAD = 28
EASE = "cubic-bezier(.2,.7,.2,1)"

SECTIONS = {
    "about": ("01 — ABOUT", "About"),
    "experience": ("02 — EXPERIENCE", "Experience"),
    "projects": ("03 — PROJECTS", "Selected work"),
    "stack": ("04 — STACK", "The armory"),
    "certifications": ("05 — CERTIFICATIONS", "Certifications"),
    "now": ("06 — NOW", "Right now"),
    "stats": ("07 — ACTIVITY", "Activity"),
    "footer": ("08 — CODEX", "Keep reading"),
}

# each section is guarded by a figure from a different mythology (the same realms as his Notion)
SECTION_ICONS = {
    "about": "eye",            # Eye of Horus, Egyptian: who I am
    "experience": "feather",   # Feather of Ma'at, the scribe Thoth, Egyptian: the work
    "projects": "anvil",       # Hephaestus' anvil, Greek: what I forge
    "stack": "well",           # Mímir's well, Norse: where knowledge comes from
    "certifications": "laurel",  # Laurel wreath, Greek: victories
    "now": "janus",            # Janus' gate, Roman: now and next
    "stats": "ouroboros",      # Ouroboros: the daily cycle
    "footer": "flame",         # Hestia's hearth, Greek: home
}

# ---------------------------------------------------------------- fonts

FONT_SPECS = {
    # Cinzel Decorative: carved, ornamented capitals for his name, titles and labels;
    # Almendra: a calligraphic book hand for the text, like a manuscript.
    "sans": ("Almendra.woff2", 400, "Almendra", "Georgia, 'Times New Roman', serif"),
    "sansm": ("AlmendraBold.woff2", 700, "Almendra", "Georgia, 'Times New Roman', serif"),
    "ital": ("AlmendraItalic.woff2", 400, "Almendra Italic", "Georgia, 'Times New Roman', serif"),
    "sansb": ("CinzelDecorative.woff2", 400, "Cinzel Decorative", "'Trajan Pro', Georgia, serif"),
    "title": ("CinzelDecorativeBold.woff2", 700, "Cinzel Decorative", "'Trajan Pro', Georgia, serif"),
    "mono": ("CinzelDecorative.woff2", 400, "Cinzel Decorative", "'Trajan Pro', Georgia, serif"),
}
# optical size corrections, so each family looks as large as the layout expects
SCALE = {"sans": 1.1, "sansm": 1.08, "ital": 1.1, "sansb": 0.92, "title": 0.9, "mono": 0.86}
_instances = {}
_metrics = {}


def font_bytes(key):
    """Returns the font as TTF bytes, fixed at the weight we use."""
    if key not in _instances:
        file, weight, _, _ = FONT_SPECS[key]
        font = TTFont(FONTS / file, recalcTimestamp=False)
        if "fvar" in font:
            font = instancer.instantiateVariableFont(font, {"wght": weight})
        font.flavor = None
        buf = io.BytesIO()
        font.save(buf)
        _instances[key] = buf.getvalue()
    return _instances[key]


def text_width(text, key, size, spacing=0.0):
    """Measures a line of text in pixels, using the real letter widths of the font."""
    if key not in _metrics:
        font = TTFont(io.BytesIO(font_bytes(key)))
        _metrics[key] = (font.getBestCmap(), font["hmtx"].metrics, font["head"].unitsPerEm)
    cmap, hmtx, upm = _metrics[key]
    total = 0
    for ch in text:
        glyph = cmap.get(ord(ch))
        total += hmtx[glyph][0] if glyph else upm * 0.55
    return total / upm * size * SCALE.get(key, 1) + spacing * max(len(text) - 1, 0)


def wrap(text, key, size, max_w):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if text_width(trial, key, size) <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def clip(lines, n, key, size, max_w):
    """Keeps at most n lines; the last one gets an ellipsis if text was cut."""
    if len(lines) <= n:
        return lines
    last = lines[n - 1]
    while last and text_width(last + "…", key, size) > max_w:
        last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
    return lines[: n - 1] + [last.rstrip(" ,.;:") + "…"]


# ---------------------------------------------------------------- card


class Card:
    """Collects the SVG of one card, its animations and the letters it uses per font."""

    def __init__(self, width, height, title, frame=True):
        self.w, self.h, self.title, self.frame = width, height, title, frame
        self.parts, self.defs, self.css, self.used = [], [], [], {}
        self.step = 0

    # -- primitives
    def text(self, x, y, s, key, size, fill, spacing=0, anchor="start", extra=""):
        self.used.setdefault(key, set()).update(s)
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        anchor_attr = f' text-anchor="{anchor}"' if anchor != "start" else ""
        size = round(size * SCALE.get(key, 1), 2)
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" class="f-{key}" font-size="{size}" fill="{fill}"{anchor_attr}{ls} {extra}>'
            f"{escape(s)}</text>"
        )

    def add(self, svg):
        self.parts.append(svg)

    def line(self, x1, y1, x2, y2, color=None, width=1):
        self.add(f'<path d="M{x1:.1f} {y1:.1f}H{x2:.1f}" stroke="{color or C["line"]}" stroke-width="{width}"/>'
                 if y1 == y2 else
                 f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{color or C["line"]}" stroke-width="{width}"/>')

    # -- staggered load-in: everything between open() and close() rises and fades in together
    def open(self, delay=None):
        if delay is None:
            delay = 0.08 + self.step * 0.08
            self.step += 1
        self.parts.append(f'<g class="in" style="animation-delay:{delay:.2f}s">')
        return delay

    def close(self):
        self.parts.append("</g>")

    # -- output
    def font_css(self):
        css = []
        for key, chars in self.used.items():
            _, weight, family, fallback = FONT_SPECS[key]
            opts = subset.Options()
            opts.flavor = "woff2"
            opts.layout_features = ["kern", "lnum", "pnum"]  # no ligatures: Cinzel Decorative and Almendra have ornamental ones
            sub = subset.Subsetter(opts)
            font = TTFont(io.BytesIO(font_bytes(key)), recalcTimestamp=False)
            sub.populate(text="".join(sorted(chars)) + " ")
            sub.subset(font)
            buf = io.BytesIO()
            font.flavor = "woff2"
            font.save(buf)
            data = base64.b64encode(buf.getvalue()).decode()
            name = f"{family.replace(' ', '')}{weight}{key}"
            css.append(f"@font-face{{font-family:'{name}';src:url(data:font/woff2;base64,{data}) format('woff2');}}")
            css.append(f".f-{key}{{font-family:'{name}',{fallback};font-weight:{weight};font-variant-numeric:lining-nums;}}")
        return "".join(css)

    def render(self):
        base_css = (
            f"@keyframes up{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1;transform:none}}}}"
            f".in{{animation:up .9s {EASE} both}}"
            "@keyframes pop{from{opacity:0;transform:scale(.2)}to{opacity:1;transform:none}}"
            ".pop{transform-box:fill-box;transform-origin:center;animation:pop .6s cubic-bezier(.3,1.4,.5,1) both}"
            "@keyframes halo{0%{transform:scale(1);opacity:.55}100%{transform:scale(3.2);opacity:0}}"
            ".halo{transform-box:fill-box;transform-origin:center;animation:halo 2.8s ease-out infinite}"
            "@keyframes breathe{0%,100%{opacity:.55}50%{opacity:1}}"
            ".breathe{animation:breathe 5s ease-in-out infinite}"
            "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}"
            "@keyframes grow{from{transform:scaleX(0)}to{transform:none}}"
            f".grow{{transform-box:fill-box;transform-origin:left center;animation:grow 1.4s {EASE} both}}"
            "@keyframes ink{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}"
            f".ink{{stroke-dasharray:1;stroke-dashoffset:0;animation:ink 2.4s {EASE} both}}"
            "@keyframes turn{to{transform:rotate(360deg)}}"
            ".turn{transform-box:fill-box;transform-origin:center;animation:turn 240s linear infinite}"
            # a bright arc travelling around every seal, like a comet around a planet
            "@keyframes orbit{to{transform:rotate(360deg)}}"
            ".orbit{transform-box:view-box;animation:orbit 9s linear infinite}"
            # a line of light running along a separator, then fading into it
            "@keyframes sweep{0%{transform:scaleX(0);opacity:1}55%{transform:scaleX(1);opacity:1}100%{transform:scaleX(1);opacity:0}}"
            f".sweep{{transform-box:fill-box;transform-origin:left center;transform:scaleX(1);opacity:0;animation:sweep 1.6s {EASE} both}}"
            # text being written: a card-coloured cover shrinks to the right and an ivory quill-stroke leads it
            "@keyframes unveil{from{transform:scaleX(1)}to{transform:scaleX(0)}}"
            f".unveil{{transform-box:fill-box;transform-origin:right center;transform:scaleX(0);animation:unveil 1.1s {EASE} both}}"
            "@keyframes quill{0%{transform:translateX(0);opacity:0}6%{opacity:1}90%{opacity:1}100%{transform:translateX(var(--w));opacity:0}}"
            f".quill{{opacity:0;animation:quill 1.1s {EASE} both}}"
            # tiles rising one after another
            "@keyframes rise{from{opacity:0;transform:translateY(10px) scale(.96)}to{opacity:1;transform:none}}"
            f".rise{{transform-box:fill-box;transform-origin:center;animation:rise .8s {EASE} both}}"
            # flame of the hearth
            "@keyframes flick{0%,100%{opacity:1;transform:scaleY(1)}35%{opacity:.8;transform:scaleY(.93)}65%{opacity:.95;transform:scaleY(1.05)}}"
            ".flick{transform-box:fill-box;transform-origin:50% 85%;animation:flick 2.4s ease-in-out infinite}"
        )
        css = self.font_css() + base_css + "".join(self.css) + \
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        bg = ""
        if self.frame:
            bg = (f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="14" '
                  f'fill="{C["card"]}" stroke="{C["line"]}"/>')
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h:.0f}" '
            f'viewBox="0 0 {self.w} {self.h:.0f}" role="img" aria-label="{escape(self.title)}">'
            f"<title>{escape(self.title)}</title>"
            f"<defs>{''.join(self.defs)}<style>{css}</style></defs>"
            f"{bg}{''.join(self.parts)}</svg>"
        )


def section_header(c, key, d, right=None):
    """A seal with the section's mythological figure, mono label, title and a hairline.
    Returns the y where content can start."""
    label, title = d.get("sections", {}).get(key, SECTIONS[key])
    fig = SECTION_ICONS.get(key)
    lx = PAD
    if fig:
        cx, cy, r = PAD + 26, 64, 26
        c.add(f'<g class="in" style="animation-delay:.02s"><circle cx="{cx}" cy="{cy}" r="{r}" fill="#111113" '
              f'stroke="{C["line2"]}"/><circle cx="{cx}" cy="{cy}" r="{r + 5}" fill="none" stroke="{C["line"]}"/></g>')
        c.add(f'<g class="orbit" style="transform-origin:{cx}px {cy}px"><circle cx="{cx}" cy="{cy}" r="{r + 5}" fill="none" '
              f'stroke="{C["accent"]}" stroke-opacity=".75" stroke-width="1.3" stroke-linecap="round" '
              f'stroke-dasharray="16 {2 * 3.1416 * (r + 5) - 16:.1f}"/></g>')
        if key == "footer":
            c.add('<g class="flick">')
        elif key == "stats":
            c.add('<g class="ouro">')
        myth(c, fig, cx - 16, cy - 16, 32, C["accent"], opacity=1, width=1.5, delay=0.1, dur=2.0)
        if key in ("footer", "stats"):
            c.add("</g>")
        lx = PAD + 72
    c.open()
    c.text(lx, 54, label, "mono", 11.5, C["text3"], spacing=1.8)
    c.text(lx, 85, title, "sansb", 22, C["text"], spacing=-0.3)
    if right:
        c.text(c.w - PAD, 85, right, "mono", 11.5, C["text3"], spacing=1.6, anchor="end")
    c.close()
    c.open()
    c.line(PAD, 116.5, c.w - PAD, 116.5)
    c.close()
    sweep(c, PAD, c.w - PAD, 116.5, 0.35)
    return 152


def sweep(c, x1, x2, y, delay):
    """A line of light runs along a separator, left to right, and fades into it."""
    c.add(f'<rect class="sweep" x="{x1:.1f}" y="{y - 0.5:.1f}" width="{x2 - x1:.1f}" height="1.4" fill="{C["accent"]}" '
          f'style="animation-delay:{delay:.2f}s"/>')


def unveil(c, x, y, w, size, delay):
    """Covers a line of text that is then 'written' from left to right, with an ivory quill-stroke leading."""
    top, h = y - size * 1.05, size * 1.45
    c.add(f'<rect class="unveil" x="{x - 2:.1f}" y="{top:.1f}" width="{w + 6:.1f}" height="{h:.1f}" fill="{C["card"]}" '
          f'style="animation-delay:{delay:.2f}s"/>'
          f'<rect class="quill" x="{x - 2:.1f}" y="{top:.1f}" width="1.4" height="{h:.1f}" fill="{C["accent"]}" '
          f'style="--w:{w + 6:.1f}px;animation-delay:{delay:.2f}s"/>')


def binary_band(c, x, y, w, seed=3, speed=26, opacity=0.35, px=1.4):
    """A thin band of the same binary code as the hands, drifting sideways forever."""
    import random as _r
    rnd = _r.Random(seed)
    G = {"0": [".##.", "#..#", "#.##", "##.#", "#..#", ".##."], "1": [".#..", "##..", ".#..", ".#..", ".#..", "###."]}
    cell = 6 * px
    n = int(w // cell) + 1
    rects = []
    for i in range(n):
        g = G[rnd.choice("01")]
        for gy, row in enumerate(g):
            for gx, ch in enumerate(row):
                if ch == "#":
                    rects.append(f"M{i * cell + gx * px:.1f} {gy * px:.1f}h{px}v{px}h-{px}z")
    strip_w = n * cell
    path = "".join(rects)
    cid = f"bb{seed}"
    c.defs.append(f'<clipPath id="{cid}"><rect x="{x}" y="{y - 1}" width="{w}" height="{6 * px + 2}"/></clipPath>')
    c.css.append(f"@keyframes drift{seed}{{from{{transform:translateX(0)}}to{{transform:translateX(-{strip_w:.1f}px)}}}}"
                 f".drift{seed}{{animation:drift{seed} {speed}s linear infinite}}")
    c.add(f'<g clip-path="url(#{cid})" opacity="{opacity}"><g class="drift{seed}"><g transform="translate({x} {y})">'
          f'<path d="{path}" fill="{C["accent"]}"/><path d="{path}" fill="{C["accent"]}" transform="translate({strip_w:.1f} 0)"/>'
          f'</g></g></g>')


def tile_label(c, x, y, text, max_w, size=10.5, spacing=1.4):
    """Mono label under a big number; wraps to a second line instead of touching the next column."""
    words, lines, line = text.upper().split(), [], ""
    for w in words:
        t = f"{line} {w}".strip()
        if text_width(t, "mono", size, spacing) <= max_w or not line:
            line = t
        else:
            lines.append(line); line = w
    lines.append(line)
    for i, ln in enumerate(lines):
        c.text(x, y + i * 16, ln, "mono", size, C["text3"], spacing=spacing)
    return len(lines)


# ---------------------------------------------------------------- mythological figures


def myth(c, key, x, y, size, color, opacity=1.0, width=1.4, delay=0.0, dur=2.4):
    """Draws a figure as fine lines that ink themselves in (stroke-dashoffset on pathLength=1)."""
    fig = MYTH[key]
    s = size / 24
    paths = "".join(
        f'<path d="{d}" pathLength="1" class="ink" style="animation-delay:{delay + i * 0.12:.2f}s;animation-duration:{dur}s"/>'
        for i, d in enumerate(fig["paths"]))
    dots = "".join(
        f'<circle cx="{a}" cy="{b}" r="{r}" fill="{color}" stroke="none" class="pop" '
        f'style="animation-delay:{delay + dur * 0.8:.2f}s"/>' for a, b, r in fig["dots"])
    c.add(f'<g transform="translate({x:.1f} {y:.1f}) scale({s:.4f})" fill="none" stroke="{color}" '
          f'stroke-width="{width / s:.3f}" stroke-linecap="round" stroke-linejoin="round" opacity="{opacity}">'
          f"{paths}{dots}</g>")


# ---------------------------------------------------------------- icons

ICONS = {
    "linkedin": "M4 9h3v11H4zM5.5 4a1.6 1.6 0 1 1 0 3.2 1.6 1.6 0 0 1 0-3.2zM10 9h3v1.6c.5-1 1.8-1.9 3.6-1.9 3 0 3.4 2 3.4 4.6V20h-3v-5.8c0-1.4 0-3-1.9-3s-2.1 1.4-2.1 2.9V20h-3z",
    "mail": "M3 6h18v12H3zM3 6l9 7 9-7",
    "book": "M5 4h11a2 2 0 0 1 2 2v14H7a2 2 0 0 1-2-2zM5 18a2 2 0 0 1 2-2h11",
    "arrow": "M7 17 17 7M9 7h8v8",
    "down": "M12 5v14M6 13l6 6 6-6",
}


def icon(c, name, x, y, size, color, fill=False):
    s = size / 24
    if fill:
        style = f'fill="{color}"'
    else:
        style = (f'fill="none" stroke="{color}" stroke-width="{1.5 / s:.2f}" '
                 'stroke-linecap="round" stroke-linejoin="round"')
    c.add(f'<path d="{ICONS[name]}" transform="translate({x:.1f} {y:.1f}) scale({s:.3f})" {style}/>')


# ---------------------------------------------------------------- cards


def card_hero(d):
    H = 300
    c = Card(W, H, f"{d['name']}: {d['role']}. " + ". ".join(f"{m['label'].title()}: {m['value']}" for m in d["meta_row"]))
    ex, ey, es = 690, 110, 124  # the Yggdrasil emblem: the root of everything he builds
    c.defs.append(f'<clipPath id="cardclip"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="13"/></clipPath>')
    c.css.append(
        "@keyframes drift{0%{transform:translate(0,0);opacity:0}15%{opacity:var(--o)}"
        "85%{opacity:var(--o)}100%{transform:translate(var(--dx),var(--dy));opacity:0}}"
        ".dust{animation:drift linear infinite}"
        ".cursor{animation:blink 1.05s step-end infinite}"
    )
    # an astrolabe ring turning very slowly around the emblem
    ticks = "".join(
        f'<path d="M{ex} {ey - 82}V{ey - (77 if k % 6 else 73)}" transform="rotate({k * 5} {ex} {ey})"/>'
        for k in range(72))
    c.add(f'<g class="in" style="animation-delay:.6s"><g class="turn" stroke="{C["accent"]}" stroke-opacity=".22" '
          f'stroke-width=".8" fill="none"><circle cx="{ex}" cy="{ey}" r="82"/>{ticks}</g>'
          f'<circle cx="{ex}" cy="{ey}" r="90" fill="none" stroke="{C["line"]}"/></g>')
    myth(c, "yggdrasil", ex - es / 2, ey - es / 2, es, C["accent"], opacity=0.9, width=1.1, delay=0.3, dur=3.2)

    x = PAD + 8
    c.open(0.05)
    c.text(x, 62, d["meta"], "mono", 11.5, C["text3"], spacing=1.8)
    c.close()
    c.open(0.15)
    c.text(x - 2, 118, d["name"], "sansb", 48, C["text"], spacing=0.4)
    c.close()
    c.open(0.25)
    c.text(x, 146, d["role"], "sans", 15, C["text2"])
    c.close()

    # typing line: each phrase is revealed by a clip that grows, holds and shrinks
    ty, size = 190, 16.5
    c.open(0.35)
    c.text(x, ty, "—", "ital", size, C["text3"])
    tx = x + 26
    slot, n = 4.2, len(d["typing"])
    total = slot * n
    for i, phrase in enumerate(d["typing"]):
        pw = text_width(phrase, "ital", size)
        a = i * slot / total
        b = (i * slot + 1.7) / total
        e = (i * slot + 3.5) / total
        f = (i * slot + 4.0) / total
        keys = sorted({0.0, a, b, e, f, 1.0})
        vals = {0.0: 0, a: 0, b: pw, e: pw, f: 0, 1.0: 0}
        kt = ";".join(f"{k:.4f}" for k in keys)
        wv = ";".join(f"{vals[k]:.1f}" for k in keys)
        xv = ";".join(f"{tx + vals[k] + 3:.1f}" for k in keys)
        vis = ";".join("1" if a <= k < f else "0" for k in keys)
        c.defs.append(
            f'<clipPath id="type{i}"><rect x="{tx}" y="{ty - 16}" height="24" width="0">'
            f'<animate attributeName="width" dur="{total}s" repeatCount="indefinite" keyTimes="{kt}" values="{wv}"/>'
            f"</rect></clipPath>"
        )
        c.add(f'<g clip-path="url(#type{i})">')
        c.text(tx, ty, phrase, "ital", size, C["text"])
        c.add("</g>")
        c.add(
            f'<g opacity="0"><animate attributeName="opacity" dur="{total}s" repeatCount="indefinite" '
            f'keyTimes="{kt}" values="{vis}" calcMode="discrete"/>'
            f'<rect class="cursor" y="{ty - 15}" width="1.6" height="19" fill="{C["accent"]}" x="{tx}">'
            f'<animate attributeName="x" dur="{total}s" repeatCount="indefinite" keyTimes="{kt}" values="{xv}"/></rect></g>'
        )
    c.close()

    # meta row
    c.open(0.5)
    c.line(PAD, 220.5, W - PAD, 220.5)
    c.close()
    mx = x
    for i, m in enumerate(d["meta_row"]):
        c.open(0.6 + i * 0.08)
        c.text(mx, 248, m["label"], "mono", 10.5, C["text3"], spacing=1.8)
        c.text(mx, 270, m["value"], "sans", 13, C["text2"])
        c.close()
        mx += max(text_width(m["value"], "sans", 13), text_width(m["label"], "mono", 10.5, 1.8)) + 44
    return c


def card_button(btn):
    size = 13
    w = int(text_width(btn["label"], "sansm", size) + 66)
    c = Card(w, 44, btn["label"], frame=False)
    c.add(f'<rect x="2.5" y="2.5" width="{w - 5}" height="39" rx="19.5" fill="{C["card"]}" stroke="{C["line2"]}"/>')
    icon(c, btn["icon"], 20, 14, 16, C["text2"], fill=btn["icon"] == "linkedin")
    c.text(44, 26.5, btn["label"], "sansm", size, C["text"])
    return c


def card_about(d):
    """Who he is, in his own words, and the sentence he lives by. No numbers here."""
    a = d["about"]
    c = Card(W, 10, "About: " + " ".join(a["lines"]) + " " + a["quote"])
    y = section_header(c, "about", d) + 4
    for pi, para in enumerate(a["lines"]):
        c.open()
        for i, ln in enumerate(wrap(para, "sans", 15.5, W - PAD * 2)):
            c.text(PAD, y, ln, "sans", 15.5, C["text"] if pi == 0 else C["text2"])
            y += 27
        c.close()
        y += 6
    y += 18
    c.open()
    c.line(PAD, y + 0.5, W - PAD, y + 0.5)
    c.close()
    y += 46
    c.open()
    c.add(f'<rect x="{PAD}" y="{y - 17}" width="2" height="22" fill="{C["accent"]}" opacity=".8"/>')
    for i, ln in enumerate(wrap(a["quote"], "ital", 17, W - PAD * 2 - 20)):
        c.text(PAD + 18, y + i * 26, ln, "ital", 17, C["text"])
    c.close()
    c.h = y + 38
    return c


def card_experience(d):
    exp = d["experience"]
    c = Card(W, 10, "Experience: " + " ".join(
        f"{e['role']} at {e['org']} ({e['period'].title()}): " + " ".join(e["bullets"]) for e in exp))
    y = section_header(c, "experience", d) + 6
    tx = 64           # text column
    nx = PAD + 12     # node column
    bw = W - tx - PAD - 16
    nodes = []
    for k, e in enumerate(exp):
        delay = 0.35 + k * 0.55
        nodes.append((y - 5, e.get("current"), delay))
        c.open(delay)
        c.text(tx, y, e["role"], "sansb", 17, C["text"], spacing=-0.2)
        rw = text_width(e["role"], "sansb", 17, -0.2)
        c.text(tx + rw + 10, y, e["org"], "sans", 15, C["text2"])
        c.text(tx, y + 24, e["period"], "mono", 11, C["text3"], spacing=1.6)
        c.close()
        by = y + 54
        for j, b in enumerate(e["bullets"]):
            c.open(delay + 0.12 + j * 0.07)
            c.add(f'<rect x="{tx}" y="{by - 5}" width="6" height="1" fill="{C["text3"]}"/>')
            lines = wrap(b, "sans", 13.5, bw)
            for li, ln in enumerate(lines):
                c.text(tx + 16, by + li * 21, ln, "sans", 13.5, C["text2"])
            c.close()
            by += len(lines) * 21 + 8
        y = by + 34
    # the line that draws itself, from the first node to the last
    top, bottom = nodes[0][0], nodes[-1][0]
    length = bottom - top
    c.css.append(f"@keyframes draw{{from{{stroke-dashoffset:{length:.0f}}}to{{stroke-dashoffset:0}}}}"
                 f".draw{{stroke-dasharray:{length:.0f};animation:draw {0.55 * (len(nodes) - 1) + .2:.2f}s linear .4s both}}")
    track = f'<path d="M{nx} {top}V{bottom}" stroke="{C["line"]}"/>' \
            f'<path class="draw" d="M{nx} {top}V{bottom}" stroke="{C["line2"]}" stroke-width="1.2"/>'
    dots = []
    for ny, current, delay in nodes:
        if current:
            dots.append(
                f'<g opacity=".12"><circle cx="{nx}" cy="{ny}" r="10" fill="{C["accent"]}" class="breathe"/></g>'
                f'<circle cx="{nx}" cy="{ny}" r="4" fill="none" stroke="{C["accent"]}" stroke-opacity=".7" class="halo"/>'
                f'<circle cx="{nx}" cy="{ny}" r="4" fill="{C["accent"]}" class="pop" style="animation-delay:{delay:.2f}s"/>'
            )
        else:
            dots.append(
                f'<circle cx="{nx}" cy="{ny}" r="4.5" fill="{C["card"]}" stroke="{C["text3"]}" class="pop" '
                f'style="animation-delay:{delay:.2f}s"/>'
                f'<circle cx="{nx}" cy="{ny}" r="1.6" fill="{C["text2"]}" class="pop" style="animation-delay:{delay + .1:.2f}s"/>'
            )
    c.parts.insert(0, track + "".join(dots))
    c.h = y - 14
    return c


def card_projects_header(d):
    c = Card(W, 138, "Projects: selected work, linked below.")
    n_main, n_more = len(d["projects"]), len(d.get("projects_more", []))
    section_header(c, "projects", d)
    c.h = 138
    return c


ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


def project_mark(c, p, cx, cy, r):
    """The project's own sign in a seal: its real logo when it has one (Aegir), else a mythological figure."""
    c.add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#111113" stroke="{C["line2"]}"/>'
          f'<circle cx="{cx}" cy="{cy}" r="{r + 5}" fill="none" stroke="{C["line"]}"/>')
    logo = p.get("logo")
    if logo:
        svg = (ROOT / ".profile" / "icons" / f"{logo}.svg").read_text()
        import re as _re
        d_ = _re.search(r'<path d="([^"]+)"', svg).group(1)
        g = _re.search(r'<g transform="([^"]+)"', svg)
        size = r * 1.55
        s_ = size / 512
        inner = f'<g transform="{g.group(1)}">' if g else "<g>"
        c.add(f'<g class="pop" style="animation-delay:.15s"><g transform="translate({cx - size / 2:.1f} {cy - size / 2:.1f}) scale({s_:.5f})">'
              f'{inner}<path d="{d_}" fill="{C["accent"]}"/></g></g></g>')
    else:
        size = r * 1.25
        myth(c, p.get("figure", "anvil"), cx - size / 2, cy - size / 2, size, C["accent"], width=1.4, delay=0.15, dur=2.0)


def card_project(p, index):
    """A project as a page of a codex: its sign, name, two lines, the tools, and where it lives.
    Each tile is exactly half of the 840 px column, so two tiles side by side are as wide as every other card;
    the 16 px gutter between them is built into the tiles (8 px on the inner side of each)."""
    TW, PH, G = W // 2, 262, 8
    left = index % 2 == 1
    ox = 0 if left else G               # where the tile's own box starts
    PW = TW - G                          # width of the visible box
    status = p["status"].upper()
    live = status == "LIVE"
    where = (p["site"] if live and p.get("site") else "built with a Compass UOL squad" if status == "SQUAD" else status.lower())
    c = Card(TW, PH, f"{p['name']}: {p['desc']} Stack: {', '.join(p['stack'])}. " +
             (f"Live at {where}." if live else f"{where[0].upper() + where[1:]}."), frame=False)
    c.add(f'<rect x="{ox + 0.5}" y=".5" width="{PW - 1}" height="{PH - 1}" rx="14" fill="{C["card"]}" stroke="{C["line"]}"/>')
    ip = ox + PAD
    right = ox + PW - PAD
    c.open(0.05)
    project_mark(c, p, ip + 24, 50, 24)
    c.add(f'<circle cx="{right - 14}" cy="42" r="14" fill="none" stroke="{C["line2"]}"/>')
    icon(c, "arrow", right - 21, 35, 14, C["text2"])
    c.close()
    c.open(0.15)
    c.text(ip, 116, p["name"], "title", 20, C["text"], spacing=0.3)
    c.close()
    c.open(0.25)
    lines = clip(wrap(p["desc"], "sans", 13.5, right - ip), 2, "sans", 13.5, right - ip)
    for i, ln in enumerate(lines):
        c.text(ip, 144 + i * 21, ln, "sans", 13.5, C["text2"])
    c.close()
    c.open(0.32)
    items, sep = list(p["stack"]), "  ·  "
    while items and text_width(sep.join(items), "mono", 10.5, 0.8) > right - ip:
        items.pop()
    c.text(ip, 196, sep.join(items), "mono", 10.5, C["text3"], spacing=0.8)
    c.close()
    c.open(0.4)
    c.line(ip, 212.5, right, 212.5)
    # the last row sits in the middle of the space under the line, never on the floor of the card
    myth(c, "globe" if live else "shield", ip - 1, 229, 16, C["accent"] if live else C["text3"], width=1.3, delay=0.4, dur=1.6)
    c.text(ip + 24, 242, where, "ital", 14, C["text"] if live else C["text2"])
    c.close()
    return c


def card_projects_more(d):
    more = d.get("projects_more", [])
    c = Card(W, 10, "Also built: " + "; ".join(f"{m['name']}: {m['desc']}" for m in more))
    c.open()
    c.text(PAD, 44, "ALSO BUILT", "mono", 11.5, C["text3"], spacing=1.8)
    c.close()
    y = 62
    col = PAD + max(text_width(m["name"], "sansm", 14) for m in more) + 36
    for i, m in enumerate(more):
        delay = 0.2 + i * 0.35
        if i:
            c.line(PAD, y + 0.5, W - PAD, y + 0.5)
            sweep(c, PAD, W - PAD, y + 0.5, delay - 0.15)
        lines = wrap(m["desc"], "sans", 13, W - PAD - col)
        c.text(PAD, y + 30, m["name"], "sansm", 14, C["text"])
        for li, ln in enumerate(lines):
            c.text(col, y + 30 + li * 20, ln, "sans", 13, C["text2"])
        unveil(c, PAD, y + 30, text_width(m["name"], "sansm", 14), 14, delay)
        for li, ln in enumerate(lines):
            unveil(c, col, y + 30 + li * 20, text_width(ln, "sans", 13), 13, delay + 0.25)
        y += 48 + (len(lines) - 1) * 20
    c.h = y + 12
    return c


ICONS_DIR = ROOT / ".profile" / "icons"
_icon_paths = {}


def tool_icon(c, slug, x, y, size=18):
    """The tool's real mark (Simple Icons, CC0), in ivory."""
    if slug not in _icon_paths:
        import re as _re
        _icon_paths[slug] = _re.search(r'<path d="([^"]+)"', (ICONS_DIR / f"{slug}.svg").read_text()).group(1)
    s_ = size / 24
    c.add(f'<path d="{_icon_paths[slug]}" transform="translate({x:.1f} {y:.1f}) scale({s_:.4f})" fill="{C["text"]}"/>')


def card_stack(d):
    """Only tools with their real mark: the mark on one side, the name on the other."""
    groups = d["stack_icons"]
    c = Card(W, 10, "Stack: " + "; ".join(f"{g['group']}: {', '.join(t['name'] for t in g['tools'])}" for g in groups))
    y = section_header(c, "stack", d) - 20
    label_w, cols, row_h = 176, 4, 40
    cw = (W - PAD * 2 - label_w) / cols
    for gi, g in enumerate(groups):
        c.open()
        if gi:
            c.line(PAD, y + 0.5, W - PAD, y + 0.5)
        top = y + 20
        c.text(PAD, top + 19, g["group"].upper(), "mono", 11, C["text3"], spacing=1.2)
        c.close()
        for ii, t in enumerate(g["tools"]):
            r, k = divmod(ii, cols)
            tx, ty = PAD + label_w + k * cw, top + r * row_h
            c.add(f'<g class="rise" style="animation-delay:{0.25 + gi * 0.3 + ii * 0.07:.2f}s">')
            tool_icon(c, t["icon"], tx, ty + 4)
            c.text(tx + 30, ty + 19, t["name"], "sans", 14.5, C["text"])
            c.add("</g>")
        if gi:
            sweep(c, PAD, W - PAD, y + 0.5, 0.15 + gi * 0.3)
        y = top + ((len(g["tools"]) + cols - 1) // cols) * row_h + 4
    c.h = y + 16
    # a band of light scanning down the armory, slowly, forever
    c.defs.append(f'<clipPath id="scanclip"><rect x="1" y="120" width="{W - 2}" height="{c.h - 121:.0f}" rx="13"/></clipPath>'
                  f'<linearGradient id="scang" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{C["accent"]}" stop-opacity="0"/>'
                  f'<stop offset=".5" stop-color="{C["accent"]}" stop-opacity=".07"/><stop offset="1" stop-color="{C["accent"]}" stop-opacity="0"/></linearGradient>')
    c.css.append(f"@keyframes scan{{from{{transform:translateY(0)}}to{{transform:translateY({c.h:.0f}px)}}}}"
                 ".scan{animation:scan 7s cubic-bezier(.45,0,.55,1) 1.5s infinite}")
    c.parts.insert(0, f'<g clip-path="url(#scanclip)"><rect class="scan" x="0" y="-60" width="{W}" height="90" fill="url(#scang)"/></g>')
    return c


def card_certifications(d):
    certs = d["certifications"]
    c = Card(W, 10, "Certifications: " + "; ".join(f"{x['name']} ({x['issuer']}, {x['detail']})" for x in certs))
    y = section_header(c, "certifications", d) - 36
    col = PAD + max(text_width(x["name"], "sansm", 14) for x in certs) + 36
    for i, x in enumerate(certs):
        delay = 0.3 + i * 0.32
        if i:
            c.line(PAD, y + 0.5, W - PAD, y + 0.5)
            sweep(c, PAD, W - PAD, y + 0.5, delay - 0.2)
        myth(c, "laurel", PAD - 2, y + 16, 18, C["accent"], width=1.2, delay=delay, dur=1.4)
        c.text(PAD + 26, y + 31, x["name"], "sansm", 14, C["text"])
        c.text(col + 26, y + 31, x["issuer"], "sans", 13, C["text2"])
        c.text(W - PAD, y + 31, x["detail"].upper(), "mono", 10.5, C["text3"], spacing=1.4, anchor="end")
        unveil(c, PAD + 26, y + 31, text_width(x["name"], "sansm", 14), 14, delay + 0.1)
        unveil(c, col + 26, y + 31, text_width(x["issuer"], "sans", 13), 13, delay + 0.35)
        y += 48
    c.h = y + 12
    return c


def card_now(d):
    now = d["now"]
    c = Card(W, 10, "Right now: " + " ".join(now["current"]) + " Next up: " +
             "; ".join(f"{n['name']}: {n['desc']}" for n in now["next"]))
    y = section_header(c, "now", d)
    c.open()
    c.text(PAD, y, "CURRENT", "mono", 10.5, C["text3"], spacing=1.8)
    c.close()
    y += 32
    for i, item in enumerate(now["current"]):
        c.open()
        lines = wrap(item, "sans", 14, W - PAD * 2 - 22)
        if i == 0:
            c.add(f'<circle cx="{PAD + 4}" cy="{y - 5}" r="3" fill="none" stroke="{C["accent"]}" stroke-opacity=".7" class="halo"/>')
        c.add(f'<circle cx="{PAD + 4}" cy="{y - 5}" r="3" fill="{C["accent"] if i == 0 else C["text3"]}"/>')
        for li, ln in enumerate(lines):
            c.text(PAD + 22, y + li * 21, ln, "sans", 14, C["text"] if i == 0 else C["text2"])
        c.close()
        for li, ln in enumerate(lines):
            unveil(c, PAD + 22, y + li * 21, text_width(ln, "sans", 14), 14, 0.4 + i * 0.45 + li * 0.2)
        y += len(lines) * 21 + 11
    y += 18
    binary_band(c, PAD, y - 26, W - PAD * 2, seed=6, speed=30, opacity=0.3)
    c.open()
    c.text(PAD, y + 16, "NEXT UP", "mono", 10.5, C["text3"], spacing=1.8)
    c.close()
    y += 8
    y += 40
    for item in now["next"]:
        c.open()
        c.add(f'<circle cx="{PAD + 4}" cy="{y - 5}" r="3" fill="none" stroke="{C["text3"]}"/>')
        nw = text_width(item["name"], "sansm", 14)
        c.text(PAD + 22, y, item["name"], "sansm", 14, C["text"])
        lines = wrap(item["desc"], "sans", 14, W - PAD - (PAD + 22 + nw + 14))
        for li, ln in enumerate(lines):
            c.text(PAD + 22 + nw + 14, y + li * 21, ln, "sans", 14, C["text2"])
        c.close()
        unveil(c, PAD + 22, y, nw + 14 + text_width(lines[0], "sans", 14), 14, 2.9 + now["next"].index(item) * 0.45)
        y += len(lines) * 21 + 11
    c.h = y + 14
    return c


def odometer(c, x, y, text, size, delay):
    """Digits roll into place like an odometer; separators stay still."""
    key = "sansm"
    lh = size * 1.25
    cx = x
    for k, ch in enumerate(text):
        w = text_width(ch, key, size)
        if not ch.isdigit():
            c.text(cx, y, ch, key, size, C["text"])
            cx += w
            continue
        target = int(ch)
        turns = 10 + target  # one full turn, then stop on the digit
        col = "".join(f'<tspan x="{cx + w / 2:.1f}" dy="{lh if j else 0:.1f}">{j % 10}</tspan>' for j in range(turns + 1))
        c.used.setdefault(key, set()).update("0123456789")
        cid = f"odo{abs(hash((x, y, k))) % 10**8}"
        c.defs.append(f'<clipPath id="{cid}"><rect x="{cx - 2:.1f}" y="{y - size * 0.95:.1f}" width="{w + 4:.1f}" height="{size * 1.25:.1f}"/></clipPath>')
        c.css.append(f"@keyframes {cid}{{from{{transform:translateY(0)}}to{{transform:translateY(-{turns * lh:.1f}px)}}}}"
                     f".{cid}{{transform:translateY(-{turns * lh:.1f}px);animation:{cid} {1.6 + k * 0.25:.2f}s cubic-bezier(.2,.8,.2,1) {delay:.2f}s both}}")
        fs = round(size * SCALE.get(key, 1), 2)
        c.add(f'<g clip-path="url(#{cid})"><text class="f-{key} {cid}" y="{y:.1f}" font-size="{fs}" fill="{C["text"]}" '
              f'text-anchor="middle">{col}</text></g>')
        cx += w


def card_stats(d):
    s = d["stats"]
    c = Card(W, 10, (
        f"Activity: {s['contributions']} contributions in the last year, {s['repos']} public repositories, "
        f"{s['stars']} stars, {s['followers']} followers. Languages: "
        + ", ".join(f"{lang['name']} {lang['share'] * 100:.0f}%" for lang in s["languages"]) + "."
    ))
    y = section_header(c, "stats", d)
    c.css.append(".ouro{transform-box:view-box;transform-origin:%dpx 64px;animation:orbit 24s linear infinite}" % (PAD + 26))
    tiles = [(s["contributions"], "Yearly contributions"), (s["repos"], "Public repositories"),
             (s["stars"], "Stars"), (s["followers"], "Followers")]
    cw = (W - PAD * 2) / len(tiles)
    for i, (value, label) in enumerate(tiles):
        fx = PAD + i * cw
        c.open()
        if i:
            c.add(f'<path d="M{fx + 0.5:.1f} {y - 24}V{y + 50}" stroke="{C["line"]}"/>')
        ox = 0 if i == 0 else 26
        c.close()
        odometer(c, fx + ox, y + 8, f"{value:,}", 30, 0.3 + i * 0.15)
        c.open()
        tile_label(c, fx + ox, y + 34, label, cw - ox - 22)
        c.close()
    y += 96
    c.open()
    c.text(PAD, y, "LANGUAGES ACROSS MY REPOSITORIES", "mono", 10.5, C["text3"], spacing=1.8)
    c.close()
    y += 16
    shades = [C["accent"], "#bdbdc2", "#8b8b90", "#66666c", "#46464c", "#333338"]
    x, bw = float(PAD), W - PAD * 2
    gap = 3
    langs = s["languages"]
    total_gap = gap * (len(langs) - 1)
    for i, lang in enumerate(langs):
        w = max((bw - total_gap) * lang["share"], 3)
        c.add(f'<rect class="grow" x="{x:.1f}" y="{y}" width="{w:.1f}" height="6" rx="3" '
              f'fill="{shades[i % len(shades)]}" style="animation-delay:{0.5 + i * 0.12:.2f}s"/>')
        x += w + gap
    # a glint running over the language bars
    c.defs.append(f'<clipPath id="barclip"><rect x="{PAD}" y="{y}" width="{bw}" height="6" rx="3"/></clipPath>'
                  f'<linearGradient id="glint" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  f'<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.css.append(f"@keyframes glint{{from{{transform:translateX(0)}}to{{transform:translateX({bw + 160:.0f}px)}}}}"
                 ".glint{animation:glint 4.5s cubic-bezier(.45,0,.55,1) 2s infinite}")
    c.add(f'<g clip-path="url(#barclip)"><rect class="glint" x="{PAD - 160}" y="{y}" width="120" height="6" fill="url(#glint)"/></g>')
    y += 36
    lx = float(PAD)
    for i, lang in enumerate(langs):
        label = lang["name"]
        pct = f"{lang['share'] * 100:.0f}%"
        lw = text_width(label, "sans", 12.5)
        pw = text_width(pct, "mono", 11.5)
        if lx + 14 + lw + 6 + pw > W - PAD:
            lx, y = float(PAD), y + 24
        c.open()
        c.add(f'<rect x="{lx:.1f}" y="{y - 8}" width="8" height="8" rx="2" fill="{shades[i % len(shades)]}"/>')
        c.text(lx + 14, y, label, "sans", 12.5, C["text2"])
        c.text(lx + 14 + lw + 6, y, pct, "mono", 11.5, C["text3"])
        c.close()
        lx += 14 + lw + 6 + pw + 26
    c.h = y + 30
    return c


def card_footer(d):
    c = Card(W, 10, "Plain-text profile below: " + d["footer"]["line"])
    y = section_header(c, "footer", d)
    c.css.append("@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(4px)}}"
                 ".bob{animation:bob 2.4s ease-in-out infinite}")
    y += 4
    c.open()
    lines = wrap(d["footer"]["line"], "sans", 14, W - PAD * 2 - 40)
    for i, ln in enumerate(lines):
        c.text(PAD, y + i * 21, ln, "sans", 14, C["text2"])
    c.add('<g class="bob">')
    icon(c, "down", W - PAD - 18, y - 15, 18, C["accent"])
    c.add("</g>")
    c.close()
    c.h = y + (len(lines) - 1) * 21 + 34
    return c


# ---------------------------------------------------------------- data from GitHub

QUERY = """
query($login: String!) {
  user(login: $login) {
    followers { totalCount }
    contributionsCollection { contributionCalendar { totalContributions } }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      totalCount
      nodes { name stargazerCount languages(first: 10) { edges { size node { name } } } }
    }
  }
}
"""


def fetch_stats(d):
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("No GITHUB_TOKEN, keeping the numbers in profile.json")
        return
    body = json.dumps({"query": QUERY, "variables": {"login": d["login"]}}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=body,
                                 headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            user = json.load(r)["data"]["user"]
    except Exception as error:  # keep the last numbers instead of failing the whole build
        print(f"Could not read the GitHub API ({error}), keeping the numbers in profile.json")
        return
    repos = user["repositories"]
    sizes = {}
    for repo in repos["nodes"]:
        if repo["name"] == d["login"]:
            continue
        for e in repo["languages"]["edges"]:
            sizes[e["node"]["name"]] = sizes.get(e["node"]["name"], 0) + e["size"]
    total = sum(sizes.values()) or 1
    top = sorted(sizes.items(), key=lambda kv: -kv[1])
    langs = [{"name": n, "share": round(v / total, 3)} for n, v in top[:5]]
    rest = 1 - sum(lang["share"] for lang in langs)
    if rest > 0.005:
        langs.append({"name": "Other", "share": round(rest, 3)})
    d["stats"] = {
        "contributions": user["contributionsCollection"]["contributionCalendar"]["totalContributions"],
        "repos": repos["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos["nodes"]),
        "followers": user["followers"]["totalCount"],
        "languages": langs,
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }
    DATA.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- main


def main():
    d = json.loads(DATA.read_text(encoding="utf-8"))
    if "--fetch" in sys.argv:
        fetch_stats(d)
    OUT.mkdir(parents=True, exist_ok=True)
    cards = {
        "hero": card_hero(d),
        "about": card_about(d),
        "experience": card_experience(d),
        "projects-header": card_projects_header(d),
        "projects-more": card_projects_more(d),
        "stack": card_stack(d),
        "certifications": card_certifications(d),
        "now": card_now(d),
        "stats": card_stats(d),
        "footer": card_footer(d),
    }
    for b in d["buttons"]:
        cards[f"button-{b['slug']}"] = card_button(b)
    for i, p in enumerate(d["projects"], 1):
        cards[f"project-{p['slug']}"] = card_project(p, i)
    for name, card in cards.items():
        (OUT / f"{name}.svg").write_text(card.render(), encoding="utf-8")
    # small glyphs for the plain-text part of the README (ivory for dark mode, ink for light mode)
    gdir = ROOT / "assets" / "glyphs"
    gdir.mkdir(parents=True, exist_ok=True)
    for key in ("yggdrasil", "eye", "well", "feather", "anvil", "laurel", "janus"):
        fig = MYTH[key]
        for theme, color in (("dark", C["accent"]), ("light", "#3a3226")):
            paths = "".join(f'<path d="{p_}"/>' for p_ in fig["paths"])
            dots = "".join(f'<circle cx="{a}" cy="{b}" r="{r}" fill="{color}" stroke="none"/>' for a, b, r in fig["dots"])
            (gdir / f"{key}-{theme}.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" role="img" '
                f'aria-label="{escape(fig["name"])}"><g fill="none" stroke="{color}" stroke-width="1.5" '
                f'stroke-linecap="round" stroke-linejoin="round">{paths}{dots}</g></svg>', encoding="utf-8")
    print(f"{len(cards)} cards written to {OUT}")


if __name__ == "__main__":
    main()
