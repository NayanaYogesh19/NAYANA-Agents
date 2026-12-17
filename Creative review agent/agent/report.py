"""The marked-up creative and the HTML / PDF review reports. The original is only ever read."""
import base64
import html
import io

import fitz
from PIL import Image, ImageDraw, ImageFont

from . import intake

COLOURS = {"critical": "#C8102E", "major": "#E4572E", "minor": "#B7791F", "suggestion": "#3E6B8A"}


def _font(size):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def marked_page(slug, result, page):
    """A copy of one page with numbered marks. Returns PNG bytes."""
    path = intake.folder_for(slug, result["upload_id"]) / f"page-{page}.png"
    img = Image.open(path).convert("RGB")
    draw = ImageDraw.Draw(img)
    radius = max(14, img.width // 60)
    line = max(3, img.width // 350)
    font = _font(radius)
    for f in result["findings"]:
        if f["page"] != page or f["dismissed"] or not f["box"]:
            continue
        x, y, w, h = f["box"]
        x0, y0, x1, y1 = x * img.width, y * img.height, (x + w) * img.width, (y + h) * img.height
        colour = COLOURS[f["severity"]]
        draw.rectangle([x0, y0, max(x1, x0 + 2), max(y1, y0 + 2)], outline=colour, width=line)
        cx = min(max(x0, radius), img.width - radius)
        cy = min(max(y0, radius), img.height - radius)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=colour, outline="white", width=2)
        draw.text((cx, cy), str(f["n"]), fill="white", font=font, anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _body(slug, result, image_src):
    e = lambda v: html.escape(str(v or ""))
    ctx = result["context"]
    live = [f for f in result["findings"] if not f["dismissed"]]
    out = [f"<h1>Creative Review Report</h1><p class='meta'>{e(result['file'])} · {e(ctx['type_label'])} · "
           f"{e(ctx['platform_label'])} · reviewed {e(result['created'])}</p>",
           f"<h2 class='v {e(result['verdict']['key'])}'>{e(result['verdict']['label'])}</h2>"]
    if result["summary"]:
        out.append(f"<p>{e(result['summary'])}</p>")
    names = {"fix": "Fix", "look": "Look", "pass": "Pass", "skipped": "Not checked", "part": "Part checked", "none": "No image"}
    out.append("<h3>Scorecard</h3><table><tr><th>Area</th><th>Result</th><th>Points</th></tr>" + "".join(
        f"<tr><td>{e(c['name'])}</td><td>{names[c['state']]}</td><td>{c['count']}</td></tr>"
        for c in result["scorecard"]) + "</table>")
    for i in range(1, len(result["pages"]) + 1):
        if i == 1 or any(f["page"] == i and f["box"] for f in live):
            out.append(f"<h3>Marked creative, page {i}</h3>{image_src(i)}")
    out.append("<h3>What to fix</h3>")
    if not live:
        out.append("<p>No points found in the areas that were checked.</p>")
    for f in live:
        out.append(f"<h4><span style='color:{COLOURS[f['severity']]}'>{f['n']}. {e(f['severity'].title())}</span> · "
                   f"{e(f['title'])}</h4><p>"
                   + "".join(f"<b>Client feedback:</b> {e(s['wording'])}<br>" for s in f.get("feedback", []))
                   + f"{e(f['detail'])}<br><b>Fix:</b> {e(f['fix'])}<br>"
                   f"<small>{e(f['label'])}{' · check by a person' if f['kind'] == 'check' else ''}"
                   + (f" · {e(f['rule_id'])} · {e(f['source'])}" if f["rule_id"] else "") + "</small></p>")
        for q in f["questions"]:
            out.append(f"<p><small>Open question: {e(q)}</small></p>")
    dismissed = [f for f in result["findings"] if f["dismissed"]]
    if dismissed:
        out.append("<h3>Set aside by the reviewer</h3><ul>" + "".join(
            f"<li>{e(f['title'])}: {e(f['dismissed'])}</li>" for f in dismissed) + "</ul>")
    if result["notes"]:
        out.append("<h3>Limits of this check</h3><ul>" + "".join(f"<li>{e(n)}</li>" for n in result["notes"]) + "</ul>")
    out.append("<p class='meta'>A person makes the final decision before anything is shared.</p>")
    return "".join(out)


CSS = """body{font-family:Segoe UI,Arial,sans-serif;color:#1b1a24;max-width:820px;margin:24px auto;padding:0 20px}
h1{margin-bottom:2px}h4{margin-bottom:2px}.meta,small{color:#6b6877}img{max-width:100%;border:1px solid #ddd}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:5px 8px;text-align:left}
.v{padding:10px 14px;border-radius:8px;color:#fff;background:#3E6B8A}.v.ready{background:#2F7D5B}
.v.improve{background:#B7791F}.v.major{background:#C8102E}"""


def as_html(slug, result):
    def image(i):
        data = base64.b64encode(marked_page(slug, result, i)).decode()
        return f"<img alt='page {i}' src='data:image/png;base64,{data}'>"

    return (f"<!doctype html><html lang='en'><meta charset='utf-8'><title>Creative Review Report</title>"
            f"<style>{CSS}</style><body>{_body(slug, result, image)}</body></html>")


def as_pdf(slug, result):
    archive = fitz.Archive()

    def image(i):
        data = marked_page(slug, result, i)
        archive.add(data, f"p{i}.png")
        size = Image.open(io.BytesIO(data)).size
        scale = min(500 / size[0], 560 / size[1])
        return f"<p><img src='p{i}.png' width='{int(size[0] * scale)}' height='{int(size[1] * scale)}'></p>"

    body = _body(slug, result, image)
    story = fitz.Story(html=body, user_css=CSS.replace("max-width:820px;margin:24px auto;padding:0 20px", ""),
                       archive=archive)
    out = io.BytesIO()
    writer = fitz.DocumentWriter(out)
    box = fitz.paper_rect("a4")
    more = True
    while more:
        device = writer.begin_page(box)
        more, _ = story.place(box + (40, 40, -40, -40))
        story.draw(device)
        writer.end_page()
    writer.close()
    return out.getvalue()
