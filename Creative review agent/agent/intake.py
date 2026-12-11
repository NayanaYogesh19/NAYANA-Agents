"""Validates uploads, keeps the original untouched and renders preview pages."""
import hashlib
import io
import json
import os
import re
import uuid
import zipfile
from xml.etree import ElementTree

import fitz
from PIL import Image

from . import config

Image.MAX_IMAGE_PIXELS = 50_000_000
MAX_PAGES = 40
PREVIEW_EDGE = 1600
_MAGIC = {
    "png": b"\x89PNG\r\n\x1a\n",
    "jpg": b"\xff\xd8\xff",
    "jpeg": b"\xff\xd8\xff",
    "webp": b"RIFF",
    "pdf": b"%PDF-",
    "pptx": b"PK\x03\x04",
}
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


class UploadError(ValueError):
    pass


def _save_preview(img, path):
    img = img.convert("RGBA")
    flat = Image.new("RGB", img.size, "white")
    flat.paste(img, mask=img.split()[3])
    flat.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE))
    flat.save(path, "PNG")
    return flat.size


def accept(client_slug, filename, data):
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if ext not in _MAGIC:
        raise UploadError("I can review PNG, JPG, WEBP, PDF and PPTX files.")
    if not data:
        raise UploadError("That file is empty.")
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise UploadError(f"That file is over the {config.MAX_UPLOAD_MB} MB limit.")
    if not data.startswith(_MAGIC[ext]) or (ext == "webp" and data[8:12] != b"WEBP"):
        raise UploadError(f"The file content does not match a .{ext} file.")

    upload_id = uuid.uuid4().hex
    folder = config.DATA_DIR / client_slug / "uploads" / upload_id
    folder.mkdir(parents=True)
    meta = {
        "id": upload_id,
        "name": re.sub(r"[^\w .()\-]", "_", os.path.basename(filename))[:120],
        "ext": ext,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "pages": [],
        "slides": [],
    }
    original = folder / f"original.{ext}"
    original.write_bytes(data)
    os.chmod(original, 0o444)  # the original is never edited

    try:
        if ext == "pdf":
            _render_pdf(data, folder, meta)
        elif ext == "pptx":
            _read_pptx(data, meta)
        else:
            Image.open(io.BytesIO(data)).verify()
            img = Image.open(io.BytesIO(data))
            meta["width"], meta["height"] = img.size
            width, height = _save_preview(img, folder / "page-1.png")
            meta["pages"].append({"w": width, "h": height})
    except UploadError:
        raise
    except Exception as exc:
        raise UploadError("I could not open that file. It may be damaged or password protected.") from exc

    (folder / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


def _render_pdf(data, folder, meta):
    with fitz.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise UploadError("That PDF is password protected.")
        if doc.page_count > MAX_PAGES:
            raise UploadError(f"That PDF has more than {MAX_PAGES} pages.")
        for i, page in enumerate(doc, 1):
            rect = page.rect
            zoom = min(PREVIEW_EDGE / max(rect.width, rect.height, 1), 3.0)
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            pix.save(folder / f"page-{i}.png")
            meta["pages"].append({"w": pix.width, "h": pix.height})
        first = doc[0].rect
        meta["width"], meta["height"] = round(first.width), round(first.height)


def _read_pptx(data, meta):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > 300 * 1024 * 1024:
            raise UploadError("That presentation is too large to open safely.")
        if "ppt/presentation.xml" not in z.namelist():
            raise UploadError("That is not a PowerPoint file.")
        names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                       key=lambda n: int(re.findall(r"\d+", n)[0]))
        for name in names:
            xml = z.read(name)
            if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
                raise UploadError("That presentation contains unsafe XML.")
            root = ElementTree.fromstring(xml)
            text = "\n".join("".join(t.text or "" for t in p.iter(f"{_A}t")) for p in root.iter(f"{_A}p"))
            fonts = sorted({e.get("typeface") for e in root.iter(f"{_A}latin")
                            if e.get("typeface") and not e.get("typeface").startswith("+")})
            meta["slides"].append({"text": text, "fonts": fonts})


def folder_for(client_slug, upload_id):
    if not re.fullmatch(r"[0-9a-f]{32}", upload_id):
        raise UploadError("Unknown file.")
    return config.DATA_DIR / client_slug / "uploads" / upload_id
