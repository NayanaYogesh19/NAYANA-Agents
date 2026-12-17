"""Checks that code can measure. They need no AI and give the same answer every time."""
import re
from collections import Counter

import fitz
from PIL import Image

from . import accounts, logo, typography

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
                severity="minor" if what.startswith(("Capital letters differ", "Wording differs")) else None))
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
        return "violation", "Capital letters differ from the approved form"
    if match == "term":
        return None
    if match == "industry_name" or re.sub(r"\band\b", "&", literal.lower()) == canon.lower():
        return "violation", "Wording differs from the approved form"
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
                    "The approved colours are missing as backgrounds, headings or accents.",
                    "Use the brand colours for backgrounds, headings or accents.",
                    kind="violation", severity="minor", category="colour")]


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
def _size_text(sizes):
    return ", ".join(f"{a} × {b}" for a, b in sizes)


def _wrong_size(text, meta, folder):
    """Why the file is not one of the sizes written in the rule, or None."""
    pixels = [(int(a), int(b)) for a, b in re.findall(r"(\d{3,4})\s*[x×]\s*(\d{3,4})(?!\s*mm)", text)]
    paper = [(int(a), int(b)) for a, b in re.findall(r"(\d{2,4})\s*[x×]\s*(\d{2,4})\s*mm", text)]
    w, h = meta["width"], meta["height"]
    if meta["ext"] == "pptx":
        return None
    if meta["ext"] == "pdf":
        if not paper:
            return None
        with fitz.open(folder / "original.pdf") as doc:
            got = sorted(side * 25.4 / 72 for side in (doc[0].rect.width, doc[0].rect.height))
        if any(all(-2 <= g - want <= 8 for g, want in zip(got, sorted(size))) for size in paper):
            return None  # up to 8 mm over is bleed
        return f"The page is {got[0]:.0f} × {got[1]:.0f} mm. Allowed: {_size_text(paper)} mm."
    if pixels:
        return None if (w, h) in pixels else f"The file is {w} × {h} px. Allowed: {_size_text(pixels)} px."
    for a, b in paper:  # an image for print: right shape at 300 dpi
        short, long = sorted((a, b))
        got = sorted((w, h))
        if abs(got[0] / got[1] - short / long) < 0.01 and got[0] >= round(short / 25.4 * 300) - 5:
            return None
    return f"The file is {w} × {h} px, which is not {_size_text(paper)} mm at 300 dpi." if paper else None


def _off_gradient(path, colours):
    """(share of the outer background on the gradient, share of the page at its light end, at its deep end)."""
    img = Image.open(path).convert("RGB")
    img.thumbnail((200, 200))
    w, h = img.size

    def steps(start, end):
        return [_lab(tuple(round(a + (b - a) * i / 40) for a, b in zip(start, end))) for i in range(41)]

    wanted = [p for start, end in zip(colours, colours[1:]) for p in steps(start, end)] or [_lab(colours[0])]
    ramp = steps((255, 255, 255), colours[0]) + wanted
    quarter = max(1, len(wanted) // 4)
    seen = {}

    def distance(rgb, points):
        lab = _lab(rgb)
        return min(sum((a - b) ** 2 for a, b in zip(lab, p)) for p in points)

    edge = max(2, w // 25)
    # top, left and upper right: where the background shows even with a person or artwork on the page
    outer = [img.getpixel((x, y)) for y in range(h) for x in range(w)
             if y < edge or (x < edge and y < h * .85) or (x >= w - edge and y < h * .55)]
    for rgb in set(outer):
        seen[rgb] = distance(rgb, ramp) <= 81
    on = sum(seen[rgb] for rgb in outer) / len(outer)

    counts = img.getcolors(w * h)
    total = w * h
    # a gradient shows both of its ends; one flat or washed-out colour does not
    light, deep = (sum(n for n, rgb in counts if distance(rgb, part) <= 49) / total
                   for part in (wanted[:quarter], wanted[-quarter:]))
    return on, light, deep


def _dark_bars(path):
    """Sides of the page covered by a solid dark band."""
    img = Image.open(path).convert("L")
    img.thumbnail((400, 400))
    w, h = img.size
    found = []
    for side, turn in (("left", None), ("right", Image.Transpose.FLIP_LEFT_RIGHT),
                       ("top", Image.Transpose.TRANSPOSE), ("bottom", Image.Transpose.TRANSVERSE)):
        view = img if turn is None else img.transpose(turn)
        vw, vh = view.size
        depth = 0
        while depth < vw and sum(view.getpixel((depth, y)) < 70 for y in range(vh)) >= vh * .9:
            depth += 1
        if depth >= max(3, vw * .01):
            found.append((side, depth / vw))
    return found


def check_measured(kb, rules, meta, image_paths, folder):
    """Rules that say how to measure them: exact size, background gradient and dark borders."""
    out = []
    for rec in rules:
        kind, text = rec.get("check"), kb.wording(rec)
        if kind == "size":
            problem = _wrong_size(text, meta, folder)
            if problem:
                out.append(finding(kb, rec, f"Wrong size for {rec['title'].replace(' sizes', '')}", problem,
                                   "Export at one of the allowed sizes.", kind="violation", category="platform"))
        elif kind == "gradient":
            colours = [_rgb(c) for c in re.findall(r"#[0-9A-Fa-f]{6}", text)]
            for page, path in enumerate(image_paths, 1):
                if not colours:
                    break
                on, light, deep = _off_gradient(path, colours)
                names = re.findall(r"#[0-9A-Fa-f]{6}", text)
                gradient = len(colours) > 1
                if on < .9 or (gradient and (light < .1 or deep < .08)):
                    what = (f"Only {on:.0%} of the outer background follows the gradient." if on < .9
                            else f"The background never clearly reaches {names[-1]} (only {deep:.0%} of the page), "
                                 "so it looks like one flat colour." if deep < .08
                            else f"The light end {names[0]} is missing.")
                    out.append(finding(kb, rec, "Background is not the required gradient", what,
                                       "Use the gradient " + " to ".join(re.findall(r"#[0-9A-Fa-f]{6}", text)) + ".",
                                       kind="violation", category="colour", page=page))
        elif kind == "borders":
            for page, path in enumerate(image_paths, 1):
                bars = _dark_bars(path)
                if bars:
                    where = ", ".join(f"{side} ({share:.0%})" for side, share in bars)
                    out.append(finding(kb, rec, "Extra dark bars around the design",
                                       f"A solid dark band runs down the {where}.",
                                       "Remove the dark bands so the background reaches the edges.",
                                       kind="violation", category="layout", page=page))
    return out


_TYPE_CATEGORY = {"min_size": "readability", "contrast": "readability", "hierarchy": "typography",
                  "margin": "layout", "density": "layout", "alignment": "layout"}


def check_typography(kb, rules, image_paths):
    """Measures the lettering on each page against the typography rules. Returns (findings, pages with text found)."""
    out, with_text = [], 0
    recs = [r for r in rules if r.get("check") == "typography"]
    if not recs:
        return out, 0
    for page, path in enumerate(image_paths, 1):
        size, lines = typography.measure(path)
        if not lines:
            continue
        with_text += 1
        for rec in recs:
            for title, detail, fix, box, certain in typography.judge(rec.get("metric"), size, lines, rec.get("params") or {}):
                if not certain:
                    continue  # lettering over a photo cannot be measured reliably, so no verdict is made
                out.append(finding(kb, rec, title, detail, fix, kind="violation",
                                   category=_TYPE_CATEGORY.get(rec.get("metric"), "typography"), box=box, page=page))
    return out, with_text


def check_logo(kb, rules, image_paths):
    """Is the logo there, is it the dark or light one the background calls for, and is its lettering the right colour?

    Returns (findings, rule ids it has settled)."""
    out, settled = [], set()
    measured = False
    for rec in rules:
        art = rec.get("check") == "logo" and accounts.inside(kb.folder, rec.get("artwork", ""))
        if not art:
            continue
        right, measured = 0, bool(image_paths)
        for page, path in enumerate(image_paths, 1):
            found = logo.find(path, art)
            dark_ink = (rec.get("wordmark_dark") or "#002868", "dark")
            light_ink = (rec.get("wordmark_light") or "#FFFFFF", "light (white)")
            if not found or found["score"] < .70:
                out.append(finding(kb, rec, "I could not find the approved logo",
                                   "The approved logo artwork does not appear on this page: it is missing, redrawn or typed as text.",
                                   "Place the approved logo file on the page.", kind="violation", category="logo",
                                   page=page))
                continue
            need = dark_ink if found["background"] >= 128 else light_ink
            if found["dark"] != (need is dark_ink):
                out.append(finding(kb, rec, f"Wrong logo for this background: use the {need[1]} logo",
                                   f"The background behind the logo is {'light' if need is dark_ink else 'dark'}.",
                                   f"Use the {need[1]} logo.", kind="violation", category="logo", page=page))
            elif found["wordmark"] and _delta(found["wordmark"], _rgb(need[0])) > 22:
                got = "#%02X%02X%02X" % tuple(round(v) for v in found["wordmark"])
                out.append(finding(kb, rec, "The logo lettering is not the approved colour",
                                   f"The lettering measures {got}; the approved {need[1]} logo uses {need[0]}.",
                                   "Use the approved logo file without recolouring it.", kind="violation",
                                   category="logo", page=page))
            elif found["width"] < .15:
                out.append(finding(kb, rec, "The logo is small",
                                   f"It takes {found['width']:.0%} of the page width.",
                                   "Make the logo more prominent.", kind="violation", severity="minor", category="logo", page=page))
            else:
                right += 1
        if image_paths and right == len(image_paths):
            settled |= {rec["id"], *rec.get("settles", [])}
    if measured:
        settled.add("*logo")  # the measurement decides the logo; the AI's opinion is not added to it
    return out, settled


def _delta(rgb_a, rgb_b):
    return sum((a - b) ** 2 for a, b in zip(_lab(tuple(rgb_a)), _lab(tuple(rgb_b)))) ** .5


def check_people(kb, texts, seen, posted_as=None, approved=None):
    """Names printed on the creative and people the AI saw, compared with the people in the knowledge.

    approved: ids of the people whose approved photo was found on the creative, or None when it was not looked for.

    A name is confirmed when it matches the name read from the person's profile. A job title is confirmed only against
    a job_title a person has entered in the knowledge. A photo is never confirmed, because nothing here recognises faces.

    texts: {page: text}. seen: [{"name", "title", "photo"}] as reported by the AI, or None."""
    rules = [r for r in kb.records if r.get("check") == "person"]
    general = next((r for r in rules if not r.get("names")), None)
    people = [r for r in rules if r.get("names")]
    out, matched = [], {}
    for page, text in texts.items():
        words = _words(text or "")
        for rec in people:
            for name in rec["names"]:
                n, key = len(name.split()), _key(name)
                for start in range(len(words) - n + 1):
                    literal = " ".join(words[start:start + n]).rstrip(".,")
                    close = _distance(_key(literal), key)
                    if close > 2 or (len(name.split()) < 2 and close):
                        continue
                    if rec["id"] in matched:
                        break
                    matched[rec["id"]] = literal
                    proper = rec.get("confirmed_name")
                    if proper and _key(literal) == _key(proper):
                        break  # the printed name is the name on the profile
                    if proper:
                        out.append(finding(
                            kb, rec, f"Name differs from the profile: “{literal}”",
                            f"The creative says “{literal}”. The profile shows “{proper}”.",
                            f"Write the name as “{proper}”.", kind="violation", category="copy", page=page))
                    else:
                        out.append(finding(
                            kb, rec, f"Name not confirmed: {rec['title']}'s profile has not been read",
                            f"The creative says “{literal}”. {rec.get('status', 'The profile has not been read')}.",
                            f"Add {rec['title']}'s confirmed name from {rec.get('profile')} to the knowledge.",
                            kind="violation", severity="major", category="copy", page=page))
                    break
    known = {_key(n) for r in people for n in r["names"]}
    by_name = {_key(n): r for r in people for n in r["names"]}
    everything = _key(" ".join(texts.values()))
    titled = set()  # people whose job title was checked from what the AI read
    for person in seen or []:
        name, title = (person.get("name") or "").strip(), (person.get("title") or "").strip()
        rec = by_name.get(_key(name)) or next((r for k, r in by_name.items() if name and _distance(_key(name), k) <= 2), None)
        if name and rec is None:
            out.append(finding(kb, general, f"{name} is not in the knowledge profiles",
                               "This person is named on the creative but has no LinkedIn profile in the knowledge, "
                               "so the name and job title cannot be confirmed.",
                               "Add their LinkedIn profile to the knowledge, then review again.", kind="violation",
                               severity="major", category="copy"))
        if rec and title:
            titled.add(rec["id"])
            known_title = (rec.get("job_title") or "").strip()
            accepted = [_key(t) for t in [known_title, *(rec.get("title_aliases") or [])] if t]
            printed = _key(title)
            # a printed title may add the company after the job title ("..., CompanyName")
            fits = any(printed == a or printed.startswith(a) or printed.endswith(a) for a in accepted)
            if known_title and not fits:
                out.append(finding(kb, rec, f"Job title differs from the profile: “{title}”",
                                   f"The creative says “{title}”. The profile title in the knowledge is “{known_title}”.",
                                   f"Use “{known_title}”.", kind="violation", category="copy"))
            elif not known_title:
                out.append(finding(kb, rec, f"Job title not confirmed: “{title}”",
                                   f"{rec['title']}'s public profile shows no job title, so “{title}” cannot be confirmed "
                                   "by the app.",
                                   f"Add the title from {rec.get('profile')} to the knowledge.",
                                   kind="violation", severity="minor", category="copy"))
        if person.get("photo"):
            if name and rec and approved is not None and rec["id"] in approved:
                continue  # the approved picture of this person is the one used
            if name and rec and approved is not None and kb.person_photo(rec["id"]):
                out.append(finding(kb, rec, f"Photo is not the approved photo of {rec['title']}",
                                   f"The creative shows a picture labelled {rec['title']}, but the approved photo on file "
                                   "was not found on it. It is a different or heavily edited picture.",
                                   "Use the approved photo shown below.", kind="violation", severity="major",
                                   category="imagery"))
                out[-1]["photo_of"] = rec["id"]
            elif name and rec:
                out.append(finding(kb, rec, f"Photo not confirmed: compare with {rec['title']}'s LinkedIn profile",
                                   f"A photo is shown as {rec['title']}, and there is no approved photo to compare it with.",
                                   f"Add their approved photo, or compare by eye with {rec.get('profile')}.",
                                   kind="check", severity="major", category="imagery"))
            elif not approved:
                out.append(finding(kb, general, "A person is shown and nothing says who",
                                   "A photo of a person appears with no name I can match to the knowledge.",
                                   "Add the name and job title, and use their approved photo.",
                                   kind="violation", severity="major", category="imagery"))
    # an approved photo on the page must come with that person's name
    named = set(matched) | {r["id"] for r in (by_name.get(_key((p.get("name") or "").strip())) for p in seen or []) if r}
    for rec in people:
        if rec["id"] in (approved or ()) and rec["id"] not in named:
            out.append(finding(kb, rec, f"{rec['title']}'s photo is used without their name",
                               f"The picture is the approved photo of {rec['title']}, but their name is not on the creative.",
                               f"Add “{rec.get('confirmed_name') or rec['title']}” and the job title, or use the right photo.",
                               kind="violation", category="imagery"))
            out[-1]["photo_of"] = rec["id"]
    # every listed person who appears needs their designation printed with the name
    by_id = {r["id"]: r for r in people}
    for rid in matched:
        rec = by_id[rid]
        accepted = [_key(t) for t in [rec.get("job_title"), *(rec.get("title_aliases") or [])] if t]
        if accepted and rid not in titled and not any(t in everything for t in accepted):
            out.append(finding(kb, rec, f"Designation missing or wrong for {rec['title']}",
                               f"{rec['title']} is named, but the job title on their LinkedIn profile does not appear.",
                               f"Add “{rec['job_title']}” with the name.", kind="violation", category="copy"))
    if posted_as == "person" and not matched and not any(p.get("name") for p in seen or []):
        out.append(finding(kb, general, "Personal profile post with no name on it",
                           "This is a personal profile post, but no name and designation could be read.",
                           "Add the person's name and designation as on their LinkedIn profile.",
                           kind="violation", category="copy"))
    return out


def check_website(kb, rec, in_corner, lines):
    """The website address must be on the creative, in the bottom left.

    in_corner: it was read in the bottom-left piece of the page. lines: all the text read on the page."""
    url = str(rec.get("url", "")).lower()
    if not url or in_corner:
        return []
    if url not in " ".join(lines).lower().replace(" ", ""):
        return [finding(kb, rec, f"Website is missing: {url}", f"“{url}” does not appear on the creative.",
                        f"Add {url} at the bottom left.", category="layout", engine="ai")]
    return [finding(kb, rec, "Website is not at the bottom left", f"{url} is on the creative, but not in the bottom-left corner.",
                    f"Move {url} to the bottom left.", category="layout", engine="ai")]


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
