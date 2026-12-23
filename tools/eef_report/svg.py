"""SVG figures for articles, slides and reports. Standard library only, deterministic output.

One canvas width, one type scale, one palette (validated for colour-vision deficiency on white).
Text is measured with the font's own advance widths: a text that would leave the canvas, or lie over
another text, raises LayoutError, so a clipped or overlapping label cannot be published.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

W, MARGIN = 960, 24
FONT = "'DejaVu Sans', Verdana, sans-serif"  # Verdana has the same advance widths
INK, MUTED, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
BLUE, ORANGE, AQUA, GRAY, PALE = "#257de0", "#f47230", "#00b894", "#b4b4b4", "#dedede"
GOOD, WARN, BAD = "#0aac23", "#fbb315", "#dc3c3d"
CLASSES = {"measured": BLUE, "estimated": ORANGE, "simulated": AQUA, "mixed": MUTED}
TITLE, SUB, LABEL, SMALL = 17, 13, 12.5, 11

# DejaVu Sans advance widths, thousandths of an em, for U+0020 to U+007E.
_REG = (318, 401, 460, 838, 636, 950, 780, 275, 390, 390, 500, 838, 318, 361, 318, 337, 636, 636, 636, 636, 636, 636, 636, 636,
        636, 636, 337, 337, 838, 838, 838, 531, 1000, 684, 686, 698, 770, 632, 575, 775, 752, 295, 295, 656, 557, 863, 748, 787,
        603, 787, 695, 635, 611, 732, 684, 989, 685, 611, 685, 390, 337, 390, 838, 500, 500, 613, 635, 550, 635, 615, 352, 635,
        634, 278, 278, 579, 278, 974, 634, 612, 635, 635, 411, 521, 392, 634, 592, 818, 592, 592, 525, 636, 337, 636, 838)
_BOLD = (348, 456, 521, 838, 696, 1002, 872, 306, 457, 457, 523, 838, 380, 415, 380, 365, 696, 696, 696, 696, 696, 696, 696, 696,
         696, 696, 400, 400, 838, 838, 838, 580, 1000, 774, 762, 734, 830, 683, 683, 821, 837, 372, 372, 775, 637, 995, 837, 850,
         733, 850, 770, 720, 682, 812, 774, 1103, 771, 724, 725, 457, 365, 457, 838, 500, 500, 675, 716, 593, 716, 678, 435, 716,
         712, 343, 343, 665, 343, 1042, 712, 687, 716, 716, 493, 595, 478, 712, 652, 924, 645, 652, 582, 712, 365, 712, 838)


class LayoutError(Exception):
    pass


def width(text: str, size: float, bold: bool = False) -> float:
    t = _BOLD if bold else _REG
    return sum(t[ord(c) - 32] if 32 <= ord(c) < 127 else 1000 for c in text) * size / 1000


def wrap(text: str, size: float, room: float, bold: bool = False) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        nxt = f"{cur} {word}".strip()
        if cur and width(nxt, size, bold) > room:
            lines.append(cur)
            cur = word
        else:
            cur = nxt
    return [*lines, cur] if cur else lines


def num(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".")


def nice_ticks(vmax: float, n: int = 5) -> list[float]:
    """0 to a round number at or above vmax."""
    if vmax <= 0:
        return [0, 1]
    mag = 1.0
    while mag * 10 <= vmax / n:
        mag *= 10
    while mag > vmax / n:
        mag /= 10
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag * n >= vmax)
    out, v = [0.0], 0.0
    while v < vmax - 1e-9:
        v = round(v + step, 10)
        out.append(v)
    return out


class Fig:
    """Header (title, subtitle, evidence class), a body drawn by the caller from self.y, and a
    footer (source and notes) written by `finish`."""

    def __init__(self, title: str, subtitle: str, cls: str):
        self.title, self.subtitle, self.cls = title, subtitle, cls
        self.el: list[str] = []
        self.boxes: list[tuple[float, float, float, float, str]] = []
        tag = {"mixed": "measured and estimated"}.get(cls, cls)
        tw = width(tag, SMALL, True) + 26
        for i, line in enumerate(wrap(title, TITLE, W - 2 * MARGIN - tw - 16, True)):
            self.text(MARGIN, 34 + 22 * i, line, TITLE, bold=True)
            self.y = 34 + 22 * i
        self.el.append(f'<rect x="{num(W - MARGIN - tw)}" y="19" width="{num(tw)}" height="20" rx="10" fill="none" stroke="{AXIS}"/>')
        self.el.append(f'<circle cx="{num(W - MARGIN - tw + 11)}" cy="29" r="4" fill="{CLASSES[cls]}"/>')
        self.text(W - MARGIN - 9, 33, tag, SMALL, "end", bold=True, color=MUTED)
        for line in wrap(subtitle, SUB, W - 2 * MARGIN):
            self.y += 20
            self.text(MARGIN, self.y, line, SUB, color=MUTED)
        self.y += 26

    def text(self, x, y, s, size=LABEL, anchor="start", bold=False, color=INK, tip=None):
        s = str(s)
        w = width(s, size, bold)
        x0 = x - {"start": 0, "middle": w / 2, "end": w}[anchor]
        if x0 < 0 or x0 + w > W:
            raise LayoutError(f"text leaves the canvas: {s!r} at {x0:.0f}..{x0 + w:.0f}")
        box = (x0, y - size * 0.74, x0 + w, y + size * 0.2, s)
        for b in self.boxes:
            if box[0] < b[2] - 0.5 and b[0] < box[2] - 0.5 and box[1] < b[3] - 0.5 and b[1] < box[3] - 0.5:
                raise LayoutError(f"text overlap: {s!r} over {b[4]!r}")
        self.boxes.append(box)
        self.el.append(f'<text x="{num(x)}" y="{num(y)}" font-size="{num(size)}" fill="{color}"'
                       + (f' text-anchor="{anchor}"' if anchor != "start" else "") + (' font-weight="bold"' if bold else "")
                       + f">{escape(s)}{f'<title>{escape(tip)}</title>' if tip else ''}</text>")

    def rect(self, x, y, w, h, fill, tip="", rx=0, stroke=None, dash=False):
        self.el.append(f'<rect x="{num(x)}" y="{num(y)}" width="{num(max(w, 0))}" height="{num(h)}" fill="{fill}"'
                       + (f' rx="{rx}"' if rx else "") + (f' stroke="{stroke}"' if stroke else "")
                       + (' stroke-dasharray="4 3"' if dash else "")
                       + (f"><title>{escape(tip)}</title></rect>" if tip else "/>"))

    def bar(self, x, y, w, h, fill, tip="", end=True):
        """A bar from the baseline: square there, 4 px round at the data end. At least 1.5 px, so a
        small non-zero value is visible; a missing value is never drawn as a bar."""
        w = max(w, 1.5)
        r = min(4, w / 2, h / 2) if end else 0
        self.el.append(f'<path d="M{num(x)},{num(y)} h{num(w - r)} a{num(r)},{num(r)} 0 0 1 {num(r)},{num(r)} v{num(h - 2 * r)} '
                       f'a{num(r)},{num(r)} 0 0 1 -{num(r)},{num(r)} h-{num(w - r)} z" fill="{fill}">'
                       + (f"<title>{escape(tip)}</title>" if tip else "") + "</path>")

    def missing(self, x, y, h, why):
        self.rect(x, y, width(why, SMALL) + 16, h, "none", stroke=AXIS, dash=True)
        self.text(x + 8, y + h / 2 + 4, why, SMALL, color=MUTED)

    def line(self, x1, y1, x2, y2, color=GRID, w=1, dash=""):
        self.el.append(f'<line x1="{num(x1)}" y1="{num(y1)}" x2="{num(x2)}" y2="{num(y2)}" stroke="{color}" stroke-width="{num(w)}"'
                       + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")

    def dot(self, x, y, r, fill, tip="", opacity=1.0):
        self.el.append(f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(r)}" fill="{fill}"' + (f' fill-opacity="{opacity}"' if opacity < 1 else "")
                       + (f"><title>{escape(tip)}</title></circle>" if tip else "/>"))

    def legend(self, items: list[tuple[str, str]]):
        x = MARGIN
        for color, label in items:
            need = 18 + width(label, SMALL + 1) + 22
            if x + need > W - MARGIN:
                x, self.y = MARGIN, self.y + 20
            self.rect(x, self.y - 10, 12, 12, color, rx=2)
            self.text(x + 18, self.y, label, SMALL + 1, color=MUTED)
            x += need
        self.y += 24

    def finish(self, source: str, notes: list[str] = ()) -> str:
        self.y += 10
        self.line(MARGIN, self.y, W - MARGIN, self.y)
        self.y += 6
        for t in (*notes, f"Source: {source}"):
            for line in wrap(t, SMALL, W - 2 * MARGIN):
                self.y += 15
                self.text(MARGIN, self.y, line, SMALL, color=MUTED)
        h = num(self.y + 14)
        return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" font-family="{FONT}" role="img">',
                          f"<title>{escape(self.title)}</title>", f"<desc>{escape(self.subtitle)} Evidence class: {escape(self.cls)}.</desc>",
                          f'<rect width="{W}" height="{h}" fill="{SURFACE}"/>', *self.el, "</svg>"]) + "\n"


def hbars(fig: Fig, rows: list[dict], fmt, left: float | None = None, bar_h: float = 16, gap: float = 9, vmax: float | None = None,
          ticks: bool = False, unit: str = ""):
    """rows: {label, parts: [(value, colour, name)] | None, why, total: text}. One shared scale from
    zero; a row without a value is a dashed placeholder with its reason."""
    left = left or min(MARGIN + 12 + max(width(r["label"], LABEL) for r in rows), W * 0.55)
    ends = [r.get("total") or fmt(sum(v for v, _, _ in r["parts"])) for r in rows if r["parts"]]
    room = W - MARGIN - left - 10 - max([width(e, LABEL) for e in ends] or [0])
    top = vmax or max([sum(v for v, _, _ in r["parts"]) for r in rows if r["parts"]] or [1]) or 1
    y0 = fig.y
    if ticks:
        tk = [t for t in nice_ticks(top) if t <= top * 1.0001]
        for t in tk:
            x = left + room * t / top
            fig.line(x, y0 - 2, x, y0 + len(rows) * (bar_h + gap), GRID)
    for r in rows:
        fig.text(left - 10, fig.y + bar_h / 2 + 4.5, r["label"], LABEL, "end")
        if r["parts"] is None:
            fig.missing(left, fig.y, bar_h, r["why"])
        else:
            x, live = left, [p for p in r["parts"] if p[0] > 0]
            for i, (v, color, name) in enumerate(live):
                w = room * v / top
                last = i == len(live) - 1
                fig.bar(x, fig.y, w if last else max(w - 2, 1), bar_h, color, f"{r['label']}: {name + ' ' if name else ''}{fmt(v)}", end=last)
                x += w
            fig.text(max(x, left) + 7, fig.y + bar_h / 2 + 4.5, r.get("total") or fmt(sum(v for v, _, _ in r["parts"])), LABEL)
        fig.y += bar_h + gap
    fig.line(left, y0 - 4, left, fig.y - gap + 4, AXIS)
    if ticks:
        for t in tk:
            fig.text(left + room * t / top, fig.y + 10, f"{t:,g}" + (f" {unit}" if t == tk[-1] else ""), SMALL, "middle", color=MUTED)
        fig.y += 14
