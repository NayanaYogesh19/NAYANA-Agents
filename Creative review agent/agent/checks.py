"""Checks that code can measure. They need no AI and give the same answer every time."""
import re
from collections import Counter

import fitz
from PIL import Image

_SYMBOL_FONTS = ("symbol", "wingding", "dingbat", "emoji", "webding", "cambriamath")
_ORDER = ["suggestion", "minor", "major", "critical"]


def finding(kb, rec, title, detail, fix, *, kind="violation", severity=None, category=None,
            box=None, page=1, engine="measured"):
    sev = kb.severity(rec) if rec else "suggestion"
    if severity and _ORDER.index(severity) < _ORDER.index(sev):
        sev = severity  # a check may lower the rule's severity, never raise it
    return {
        "category": category or (kb.category(rec) if rec else "layout"),
        "title": title, "detail": detail, "fix": fix, "severity": sev, "kind": kind,
        "label": kb.label(rec) if rec else "Reviewer suggestion",
        "rule_id": rec["id"] if rec else None,
        "rule_title": rec.get("title") if rec else None,
        "rule_wording": kb.wording(rec) if rec else None,
        "source": kb.source_text(rec) if rec else None,
        "questions": kb.questions_for(rec["id"]) if rec else [],
        "box": box, "page": page, "engine": engine, "dismissed": None,
    }


# ---- names, taglines and calls to action ------------------------------------
def _key(text):
    return re.sub(r"[^a-z0-9&]", "", re.sub(r"\band\b", "&", text.lower()))


def _distance(a, b, cap=3):
    """Damerau-Levenshtein, stopping early once it reaches `cap`."""
    if abs(len(a) - len(b)) >= cap:
        return cap
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cost = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cost = min(cost, prev2[j - 2] + 1)
            cur.append(cost)
        if min(cur) >= cap:
            return cap
        prev2, prev = prev, cur
    return min(prev[-1], cap)


def _words(text):
    # web addresses, emails and hashtags are not brand-name mentions
    text = re.sub(r"(https?://\S+|www\.\S+|\S+@\S+|\S+\.(?:ai|com|io|in|org)\b\S*|[#@]\w+)", " | ", text)
    return re.findall(r"\||[A-Za-z0-9&][A-Za-z0-9&'\-]*[.,]?", text)


def _match_style(rec):
    if rec.get("subcategory") in ("tagline", "cta", "service", "service_name"):
        return rec["subcategory"]
    return rec.get("match") or "term"


def check_names(kb, text, page=1, engine="measured"):
    words = _words(text or "")
    out, used = [], set()
    rules = sorted(kb.name_rules(), key=lambda r: len(kb.wording(r)), reverse=True)
    for rec in rules:
        canon = kb.wording(rec)
        if isinstance(rec.get("wording"), list):
            continue
        key = _key(canon)
        if len(key) < 5:
            continue
        match = _match_style(rec)
        variants = {v.lower() for v in rec.get("accepted_variants", [])}
        n = len(canon.split())
        best = {}
        for size in sorted({max(1, n - 1), n, n + 1}):
            for start in range(len(words) - size + 1):
                span = set(range(start, start + size))
                if span & used or "|" in words[start:start + size]:
                    continue
                raw = " ".join(words[start:start + size])
                literal = raw.rstrip(",") if canon.endswith(".") else raw.rstrip(".,")
                dist = _distance(_key(literal), key)
                # only product names are checked for typos; ordinary phrases would give false alarms
                allowed = 0 if match != "exact_name" or len(key) < 7 else (1 if len(key) < 10 else 2)
                if dist <= allowed and (start not in best or dist < best[start][0]):
                    best[start] = (dist, size, literal)
        for start in sorted(best, key=lambda s: (best[s][0], abs(best[s][1] - n))):
            dist, size, literal = best[start]
            span = set(range(start, start + size))
            if span & used:
                continue
            used |= span
            problem = _judge(literal, canon, match, dist)
            if not problem or literal.lower().rstrip(".") in variants:
                continue
            kind, what = problem
            where = " (as read from the image)" if engine == "ai" else ""
            out.append(finding(
                kb, rec, f"{what}: “{literal}”",
                f"The creative says “{literal}”{where}. The approved form is “{canon}”.",
                f"Change it to “{canon}”.", kind=kind, category="copy", page=page, engine=engine,
                severity=None if kind == "violation" else "minor"))
    return out


def _judge(literal, canon, match, dist):
    if literal == canon:
        return None
    if dist:
        return "violation", "Name or wording is misspelt"
    if literal.upper() == literal and literal.upper() == canon.upper():
        return None  # an all-capitals headline is fine
    if literal.lower() == canon.lower():
        if match in ("term", "tagline", "cta"):
            return None
        odd_capitals = any(ch.isupper() for w in literal.split() for ch in w[1:]) and literal != literal.upper()
        if match == "exact_name" and odd_capitals:
            return "violation", "Wrong capital letters"
        return "check", "Check the capital letters"
    if match == "term":
        return None
    if match == "industry_name" or re.sub(r"\band\b", "&", literal.lower()) == canon.lower():
        return "check", "Check the wording"
    return "violation", "Wrong spacing or punctuation"


# ---- colour ------------------------------------------------------------------
def _lab(rgb):
    def linear(c):
        c /= 255
        return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    r, g, b = (linear(c) for c in rgb)
    x = (r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047
    y = r * 0.2126 + g * 0.7152 + b * 0.0722
    z = (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def _rgb(hexcode):
    return tuple(int(hexcode[i:i + 2], 16) for i in (1, 3, 5))


def palette(kb, image_paths, size=8):
    counts = Counter()
    for path in image_paths:
        img = Image.open(path).convert("RGB")
        img.thumbnail((300, 300))
        q = img.quantize(colors=16, method=Image.Quantize.MEDIANCUT).convert("RGB")
        for n, rgb in q.getcolors(100000):
            counts[rgb] += n
    total = sum(counts.values()) or 1
    brand = {h: _lab(_rgb(h)) for h in kb.brand_colours()}
    merged = []
    for rgb, n in counts.most_common():
        lab = _lab(rgb)
        for m in merged:
            if sum((a - b) ** 2 for a, b in zip(lab, m["lab"])) < 100:
                m["share"] += n / total
                break
        else:
            merged.append({"lab": lab, "hex": "#%02X%02X%02X" % rgb, "share": n / total})
    for m in merged:
        near = min(((sum((a - b) ** 2 for a, b in zip(m["lab"], lab)) ** 0.5, h) for h, lab in brand.items()),
                   default=(999, None))
        m["brand"] = near[1] if near[0] <= 14 else None
        m["neutral"] = not m["brand"] and (m["lab"][1] ** 2 + m["lab"][2] ** 2) ** 0.5 < 8
    merged.sort(key=lambda m: m["share"], reverse=True)
    return [{"hex": m["hex"], "share": round(m["share"], 3), "brand": m["brand"], "neutral": m["neutral"]}
            for m in merged[:size]]


def check_colour(kb, swatches):
    brand = kb.brand_colours()
    if not brand:
        return []
    in_brand = sum(s["share"] for s in swatches if s["brand"] and s["brand"] != "#FFFFFF")
    if in_brand >= 0.05:
        return []
    rec = kb.by_id[next(iter(brand.values()))]
    return [finding(kb, rec, "Brand colours hardly appear",
                    f"Only about {in_brand:.0%} of the surface is close to a brand colour. "
                    "Photographs can cause this, so please look.",
                    "Use the brand colours for backgrounds, headings or accents.",
                    kind="check", category="colour")]


# ---- fonts and contrast ------------------------------------------------------
def _family(font_name):
    return re.sub(r"^[A-Z]{6}\+", "", font_name)


def _lum(rgb):
    r, g, b = ((c / 255 / 12.92) if c / 255 <= 0.03928 else (((c / 255) + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _is_brand_font(font, allowed):
    plain = font.lower().replace(" ", "")
    return any(plain.startswith(a.lower().replace(" ", "")) for a in allowed) or any(s in plain for s in _SYMBOL_FONTS)


def _font_finding(kb, rec, allowed, font, where, box, page):
    names = " and ".join(sorted(allowed))
    return finding(kb, rec, f"Off-brand font: {font}", f"“{font}” is used {where}. The brand fonts are {names}.",
                   f"Set this text in {names}.", category="typography", box=box, page=page)


def check_fonts_pptx(kb, slides):
    allowed, rec = kb.font_families()
    out, seen = [], set()
    for i, slide in enumerate(slides, 1):
        for font in slide["fonts"]:
            if allowed and font not in seen and not _is_brand_font(font, allowed):
                seen.add(font)
                out.append(_font_finding(kb, rec, allowed, font, f"first on slide {i}", None, i))
    return out


def check_pdf(kb, pdf_path, image_paths):
    """Returns (findings, per-page text, number of text spans)."""
    allowed, font_rec = kb.font_families()
    access = next((r for r in kb.records
                   if r.get("subcategory") == "accessibility" and r.get("authority") == "external_advice"), None)
    fonts, low, texts, spans_total = {}, [], [], 0
    with fitz.open(pdf_path) as doc:
        for number, page in enumerate(doc, 1):
            texts.append(page.get_text("text"))
            img = Image.open(image_paths[number - 1]).convert("RGB")
            sx, sy = img.width / page.rect.width, img.height / page.rect.height
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        text = span["text"].strip()
                        if not text:
                            continue
                        spans_total += 1
                        x0, y0, x1, y1 = span["bbox"]
                        box = [max(0, x0 / page.rect.width), max(0, y0 / page.rect.height),
                               min(1, (x1 - x0) / page.rect.width), min(1, (y1 - y0) / page.rect.height)]
                        fonts.setdefault(_family(span["font"]), (number, box, text))
                        crop = (max(0, int(x0 * sx)), max(0, int(y0 * sy)),
                                min(img.width, int(x1 * sx) + 1), min(img.height, int(y1 * sy) + 1))
                        if len(text) < 3 or crop[2] - crop[0] < 4 or crop[3] - crop[1] < 4:
                            continue
                        fg = ((span["color"] >> 16) & 255, (span["color"] >> 8) & 255, span["color"] & 255)
                        around = [c for c in img.crop(crop).getcolors(1_000_000)
                                  if sum(abs(a - b) for a, b in zip(c[1], fg)) > 40]
                        if not around:
                            continue
                        background = max(around)[1]
                        large = span["size"] >= 18 or (span["size"] >= 14 and "bold" in span["font"].lower())
                        need, ratio = (3.0 if large else 4.5), contrast(fg, background)
                        if ratio < need:
                            low.append((ratio, need, text, box, number))
    out = []
    if allowed:
        for font, (page_no, box, text) in fonts.items():
            if not _is_brand_font(font, allowed):
                where = f"for “{text[:40]}” on page {page_no}"
                out.append(_font_finding(kb, font_rec, allowed, font, where, box, page_no))
    for ratio, need, text, box, page_no in sorted(low)[:5]:
        out.append(finding(kb, access, f"Hard to read: “{text[:40]}”",
                           f"Contrast is {ratio:.1f}:1. At least {need:g}:1 is recommended.",
                           "Darken or lighten the text, or put a solid panel behind it.",
                           category="readability", box=box, page=page_no))
    return out, texts, spans_total


# ---- size and format ---------------------------------------------------------
def check_platform(kb, meta, creative_type, platform):
    out = []
    if meta["ext"] in ("pdf", "pptx"):
        return out
    w, h = meta["width"], meta["height"]
    if min(w, h) < 600:
        out.append(finding(kb, None, f"Low resolution: {w} × {h}", "This may look soft on sharp screens.",
                           "Export at 1080 px or more on the short side.", category="platform"))
    for rec in kb.records:
        if rec.get("subcategory") != "ad_specs" or creative_type not in rec.get("creative_types", []) \
                or platform not in rec.get("platforms", []):
            continue
        sizes = [(int(a), int(b)) for a, b in re.findall(r"(\d{3,4})x(\d{3,4})", kb.wording(rec))]
        if sizes and not any(abs((w / h) - (a / b)) < 0.02 for a, b in sizes):
            nice = ", ".join(f"{a}×{b}" for a, b in sizes)
            out.append(finding(kb, rec, f"Unusual shape for this placement: {w} × {h}",
                               f"The listed sizes are {nice}.", f"Resize to one of: {nice}.", category="platform"))
    return out
