"""Measures the type on a creative from its pixels: size, contrast, hierarchy, margins and density.

No text recognition is used, so this never says what the words are or which typeface they are set in.
It finds lines of lettering as shapes and measures them. Everything here is a number against a stated
threshold, so the same file always gives the same answer.
"""
from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage

WORK_WIDTH = 1080  # every measurement is made on the page scaled to this width, so sizes read like a 1080 px post


@dataclass
class Line:
    x0: int
    y0: int
    x1: int
    y1: int
    ink: tuple      # lettering colour
    ground: tuple   # colour directly behind it
    ratio: float    # WCAG contrast of ink on ground
    busy: bool = False  # the ground behind it is not one steady colour (a photo or texture)

    @property
    def height(self):
        return self.y1 - self.y0

    @property
    def width(self):
        return self.x1 - self.x0


def _lum(rgb):
    out = []
    for c in rgb:
        c = c / 255
        out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]


def contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _load(path):
    img = Image.open(path).convert("RGB")
    scale = WORK_WIDTH / img.width
    return img.resize((WORK_WIDTH, max(1, round(img.height * scale))), Image.LANCZOS)


def _stroke_mask(arr):
    """Pixels that sit on a sharp, thin edge, which is what lettering is made of."""
    gray = arr @ np.array([0.299, 0.587, 0.114])
    local = ndimage.grey_dilation(gray, size=(3, 3)) - ndimage.grey_erosion(gray, size=(3, 3))
    edges = local > 28
    # accent bars and rules are long and thin, never lettering; left in, they glue separate lines together
    labels, _ = ndimage.label(edges, structure=np.ones((3, 3)))
    for n, sl in enumerate(ndimage.find_objects(labels), 1):
        bh, bw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if min(bh, bw) <= 8 and max(bh, bw) >= 60:
            edges[sl][labels[sl] == n] = False
    return edges


def _boxes(edges, w, spread, floor):
    """Boxes of joined lettering when letters are joined across a gap of about `spread` px."""
    joined = ndimage.binary_closing(edges, structure=np.ones((3, 9)))
    joined = ndimage.binary_dilation(joined, structure=np.ones((3, spread)))
    out = []
    for sl in ndimage.find_objects(ndimage.label(joined)[0]):
        if sl is None:
            continue
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        bh, bw = y1 - y0, x1 - x0
        if bh < floor or bh > 0.16 * w or bw < 1.2 * bh:
            continue
        out.append((x0, y0, x1, y1))
    return out


def _texty(edges, box, w):
    x0, y0, x1, y1 = box
    inside = edges[y0:y1, x0:x1]
    # lettering has a modest share of edge pixels; photographs and textures are far busier or flat
    if not 0.05 < inside.mean() < 0.62:
        return False
    # and many separate strokes along its length (letters), not one smooth shape
    columns = (inside.sum(axis=0) > 0).astype(int)
    return int((np.diff(columns) == 1).sum()) >= 4


def find_lines(img):
    """Lines of lettering as boxes. Letters are joined across wider and wider gaps until a whole line is one box."""
    arr = np.asarray(img, dtype=float)
    h, w = arr.shape[:2]
    edges = _stroke_mask(arr)
    base = [b for b in _boxes(edges, w, 17, 12) if _texty(edges, b, w)]
    for spread in (35, 60, 90):
        for big in _boxes(edges, w, spread, 12):
            inner = [b for b in base if b[0] >= big[0] - 1 and b[2] <= big[2] + 1 and b[1] >= big[1] - 1 and b[3] <= big[3] + 1]
            # the same line only if it is no taller than what it holds, so two stacked lines are never merged
            if len(inner) >= 2 and (big[3] - big[1]) <= 1.3 * max(b[3] - b[1] for b in inner) and _texty(edges, big, w):
                base = [b for b in base if b not in inner] + [big]
    return [b for b in base if (b[2] - b[0]) >= 0.06 * w]


def _tighten(edges, box):
    """Shrink a joined box to the rows and columns that really hold strokes."""
    x0, y0, x1, y1 = box
    inside = edges[y0:y1, x0:x1]
    rows = np.where(inside.sum(axis=1) >= max(2, 0.01 * (x1 - x0)))[0]
    cols = np.where(inside.sum(axis=0) > 0)[0]
    if not len(rows) or not len(cols):
        return box
    return x0 + cols[0], y0 + rows[0], x0 + cols[-1] + 1, y0 + rows[-1] + 1


def _colours(img, box):
    """Lettering colour and the colour behind it, from the two main colours inside the box."""
    x0, y0, x1, y1 = box
    crop = np.asarray(img.crop((x0, y0, x1, y1)), dtype=float).reshape(-1, 3)
    if len(crop) < 20:
        return None
    lum = crop @ np.array([0.299, 0.587, 0.114])
    # the ground is the commonest colour; the ink is the colour furthest from it that is still common
    ground = np.median(crop[lum >= np.percentile(lum, 50)] if np.mean(lum) > 127 else crop[lum <= np.percentile(lum, 50)], axis=0)
    dist = np.abs(crop - ground).sum(axis=1)
    far = crop[dist >= np.percentile(dist, 95)]
    if not len(far):
        return None
    # lettering is one steady colour; a gradient, a photo or glass rings are not, so they are not text
    if float(far.std(axis=0).max()) > 38:
        return None
    ink = np.median(far, axis=0)
    near = crop[dist <= np.percentile(dist, 50)]
    busy = float((near @ np.array([0.299, 0.587, 0.114])).std()) > 28
    return tuple(int(v) for v in ink), tuple(int(v) for v in ground), busy


def measure(path):
    """All the lines of lettering found on one page, plus the page size at the working width."""
    img = _load(path)
    arr = np.asarray(img, dtype=float)
    edges = _stroke_mask(arr)
    lines = []
    for box in find_lines(img):
        box = _tighten(edges, box)
        got = _colours(img, box)
        if not got:
            continue
        ink, ground, busy = got
        lines.append(Line(*box, ink, ground, contrast(ink, ground), busy))
    return img.size, lines


# ---- judgements --------------------------------------------------------------
def _hex(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _clusters(values, tolerance=0.12):
    """Group sizes that differ by less than `tolerance`, so one size is not counted twice."""
    groups = []
    for v in sorted(values):
        if groups and v <= groups[-1][-1] * (1 + tolerance):
            groups[-1].append(v)
        else:
            groups.append([v])
    return groups


def judge(metric, size, lines, params):
    """Problems for one metric: a list of (title, detail, fix, box, certain). box is [x, y, w, h] as page fractions."""
    width, height = size
    out = []

    def box(line):
        return [line.x0 / width, line.y0 / height, line.width / width, line.height / height]

    if metric == "min_size":
        floor = float(params.get("min_px", 20))
        for line in sorted(lines, key=lambda l: l.height)[:3]:
            if line.height < floor:
                out.append((f"Text is too small ({line.height} px)",
                            f"A line of text is about {line.height} px tall on a {WORK_WIDTH} px wide post. "
                            f"Under {floor:g} px it is hard to read on a phone.",
                            f"Make this text at least {floor:g} px tall at {WORK_WIDTH} px wide, or cut it.", box(line), True))
    elif metric == "contrast":
        normal, large = float(params.get("normal", 4.5)), float(params.get("large", 3.0))
        big = float(params.get("large_px", 36))
        accents = [_hex(c) for c in params.get("accents", [])]
        accent_floor = float(params.get("accent_min", 2.0))
        for line in sorted(lines, key=lambda l: l.ratio):
            need = large if line.height >= big else normal
            if line.ratio >= 0.9 * need:  # thin letters blur into their background, so the measure reads a little low
                continue
            # the brand's own accent colour, set large, is how the approved founder post is built
            if line.height >= big and line.ratio >= accent_floor and any(
                    sum(abs(a - b) for a, b in zip(line.ink, c)) < 90 for c in accents):
                continue
            out.append((f"Hard to read: contrast {line.ratio:.1f}:1",
                        f"Lettering {'#%02X%02X%02X' % line.ink} on {'#%02X%02X%02X' % line.ground} is {line.ratio:.1f}:1. "
                        f"{'Large' if need == large else 'Normal'} text needs {need:g}:1.",
                        "Darken or lighten the text, or put a solid panel behind it.", box(line), not line.busy))
            if len(out) >= 3:
                break
    elif metric == "hierarchy":
        heights = [l.height for l in lines if l.width >= 0.1 * width]
        if len(heights) >= 3:
            big, rest = max(heights), sorted(heights)[len(heights) // 2]
            need = float(params.get("headline_ratio", 1.4))
            if big < need * rest:
                out.append(("No clear headline",
                            f"The biggest line is {big / rest:.1f}× the usual line size. A headline should be at least {need:g}×.",
                            "Make the main message clearly larger than the supporting text.", None, True))
            most = int(params.get("max_sizes", 5))
            sizes = len(_clusters(heights))
            if sizes > most:
                out.append((f"{sizes} different text sizes",
                            f"The lettering comes in {sizes} sizes. More than {most} reads as cluttered.",
                            "Use fewer sizes: a headline, a sub-line and body text.", None, True))
    elif metric == "margin":
        edge = float(params.get("edge_pct", 4)) / 100 * min(width, height)
        story = abs(height / width - 16 / 9) < 0.03
        for line in lines:
            if line.width < 0.1 * width:
                continue
            gap = min(line.x0, line.y0, width - line.x1, height - line.y1)
            if gap < edge:
                out.append(("Text too close to the edge",
                            f"Lettering sits {max(gap, 0)} px from the edge. Keep at least {edge:.0f} px free, or it is trimmed on some screens.",
                            "Move the text inward.", box(line), True))
                break
        if story:
            top, bottom = float(params.get("story_top_px", 250)) * height / 1920, float(params.get("story_bottom_px", 340)) * height / 1920
            for line in lines:
                if line.y0 < top or line.y1 > height - bottom:
                    out.append(("Text inside the story's app-button zone",
                                "On a 9:16 story the top and bottom are covered by the app's own buttons and reply bar.",
                                "Keep text clear of the top 250 px and bottom 340 px (at 1080 × 1920).", box(line), True))
                    break
    elif metric == "density":
        most = int(params.get("max_lines", 16))
        if len(lines) > most:
            out.append(("Too much text for one post",
                        f"{len(lines)} lines of text were found. Over {most} is a wall of text on a social post.",
                        "Cut it down, or move the detail into the caption.", None, True))
    elif metric == "alignment":
        wide = [l for l in lines if l.width >= 0.12 * width]
        if len(wide) >= 4:
            tol = 0.012 * width
            left = max(sum(abs(l.x0 - o.x0) <= tol for o in wide) for l in wide)
            centre = max(sum(abs((l.x0 + l.x1) / 2 - (o.x0 + o.x1) / 2) <= tol for o in wide) for l in wide)
            right = max(sum(abs(l.x1 - o.x1) <= tol for o in wide) for l in wide)
            if max(left, centre, right) < 0.5 * len(wide):
                out.append(("Text is not aligned to one edge or centre",
                            f"Only {max(left, centre, right)} of {len(wide)} lines share a left edge, a centre or a right edge.",
                            "Align the text blocks to one left edge, or centre them all.", None, True))
    return out
