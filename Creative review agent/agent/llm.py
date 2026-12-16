"""Small OpenRouter client. The key stays on the server and is never logged."""
import base64
import io
import json
import re

import fitz
import httpx
from PIL import Image

from . import config

URL = "https://openrouter.ai/api/v1/chat/completions"


class LLMError(RuntimeError):
    pass


def available():
    return bool(config.OPENROUTER_API_KEY)


def image_part(path, edge=1568, background="white"):
    if str(path).lower().endswith((".svg", ".pdf")):  # a PDF is shown by its first page
        with fitz.open(path) as doc:
            zoom = max(1.0, 400 / max(doc[0].rect.width, 1))
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=True)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
    else:
        img = Image.open(path)
    img = img.convert("RGBA")
    flat = Image.new("RGB", img.size, background)
    flat.paste(img, mask=img.split()[3])
    flat.thumbnail((edge, edge))
    buf = io.BytesIO()
    flat.save(buf, "PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}


def complete(system, content, max_tokens=8000):
    if not available():
        raise LLMError("No OpenRouter key is set.")
    try:
        r = httpx.post(URL, timeout=180, headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"},
                       json={"model": config.OPENROUTER_MODEL, "max_tokens": max_tokens, "temperature": 0,
                             "messages": [{"role": "system", "content": system},
                                          {"role": "user", "content": content}]})
    except httpx.HTTPError as exc:
        raise LLMError("OpenRouter could not be reached.") from exc
    if r.status_code != 200:
        reason = {401: "the key was rejected", 402: "the account has no credit",
                  404: "the model name was not found", 429: "too many requests"}.get(r.status_code,
                                                                                     f"error {r.status_code}")
        raise LLMError(f"OpenRouter refused the request: {reason}.")
    try:
        return r.json()["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError("OpenRouter sent an unreadable answer.") from exc


def parse_json(text):
    match = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        raise LLMError("The AI answer was not in the expected format.")
    return data
