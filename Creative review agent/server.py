"""Web server. Run:  python server.py   then open http://127.0.0.1:8000"""
import argparse
import hashlib
import hmac

import uvicorn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent import chat, config, intake, llm, report, store
from agent.knowledge import list_clients

WEB = config.ROOT / "web" / "dist"
app = FastAPI(title="Creative Review Agent", docs_url=None, redoc_url=None, openapi_url=None)
if not config.APP_ACCESS_CODE:
    # without a login, only answer to local addresses (blocks DNS rebinding)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


def _token():
    return hashlib.sha256(("creative-review:" + config.APP_ACCESS_CODE).encode()).hexdigest()


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        if request.method != "GET" and request.headers.get("x-requested-with") != "creative-review":
            return JSONResponse({"detail": "Request refused."}, 403)  # stops other websites posting here
        if config.APP_ACCESS_CODE and path != "/api/login" \
                and not hmac.compare_digest(request.cookies.get("access", ""), _token()):
            return JSONResponse({"detail": "Access code required."}, 401)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Login(BaseModel):
    code: str


class Text(BaseModel):
    text: str


class Dismiss(BaseModel):
    version: int
    number: int
    reason: str = ""


def _session(session_id):
    session = store.get(session_id)
    if not session:
        raise HTTPException(404, "That conversation was not found.")
    return session


def _ready(session_id):
    session = _session(session_id)
    if session["busy"]:
        raise HTTPException(409, "I am still reviewing. One moment.")
    return session


def _version(session, version):
    if not 1 <= version <= len(session["versions"]):
        raise HTTPException(404, "That review was not found.")
    return session["versions"][version - 1]


@app.post("/api/login")
def login(body: Login):
    if config.APP_ACCESS_CODE and not hmac.compare_digest(body.code.encode(), config.APP_ACCESS_CODE.encode()):
        raise HTTPException(401, "Wrong access code.")
    response = JSONResponse({"ok": True})
    response.set_cookie("access", _token(), httponly=True, samesite="strict", max_age=12 * 3600)
    return response


@app.get("/api/info")
def info():
    return {"ai": llm.available(), "model": config.OPENROUTER_MODEL if llm.available() else None,
            "clients": list_clients(), "max_mb": config.MAX_UPLOAD_MB}


@app.post("/api/session")
def create(client: str = ""):
    clients = [c["slug"] for c in list_clients()]
    if not clients:
        raise HTTPException(503, "No client knowledge folder was found. See knowledge/README.md.")
    if client and client not in clients:
        raise HTTPException(404, "Unknown client workspace.")
    return chat.start(client or clients[0])


@app.get("/api/session/{session_id}")
def read(session_id: str):
    return _session(session_id)


@app.post("/api/session/{session_id}/message")
def message(session_id: str, body: Text):
    session = _ready(session_id)
    chat.on_text(session, body.text)
    store.save(session)
    return session


@app.post("/api/session/{session_id}/upload")
def upload(session_id: str, file: UploadFile = File(...)):
    session = _ready(session_id)
    data = file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        meta = intake.accept(session["client"], file.filename or "", data)
    except intake.UploadError as exc:
        raise HTTPException(400, str(exc))
    chat.on_upload(session, meta)
    store.save(session)
    return session


@app.post("/api/session/{session_id}/dismiss")
def dismiss(session_id: str, body: Dismiss):
    session = _ready(session_id)
    _version(session, body.version)
    try:
        chat.dismiss(session, body.version, body.number, body.reason)
    except intake.UploadError as exc:
        raise HTTPException(404, str(exc))
    return session


@app.get("/api/session/{session_id}/page/{version}/{page}")
def page_image(session_id: str, version: int, page: int):
    session = _session(session_id)
    if version == 0 and session["upload"]:
        upload_id = session["upload"]["id"]  # preview before the first review
    else:
        upload_id = _version(session, version)["upload_id"]
    path = intake.folder_for(session["client"], upload_id) / f"page-{int(page)}.png"
    if not path.is_file():
        raise HTTPException(404, "No preview.")
    return FileResponse(path, media_type="image/png")


@app.get("/api/session/{session_id}/report/{version}.{kind}")
def download(session_id: str, version: int, kind: str):
    session = _session(session_id)
    result = _version(session, version)
    name = f"creative-review-v{version}"
    if kind == "pdf":
        return Response(report.as_pdf(session["client"], result), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
    if kind == "html":
        return HTMLResponse(report.as_html(session["client"], result),
                            headers={"Content-Disposition": f'attachment; filename="{name}.html"'})
    raise HTTPException(404, "Unknown report type.")


@app.get("/api/history")
def history(client: str = ""):
    clients = [c["slug"] for c in list_clients()]
    slug = client or (clients[0] if clients else "")
    if slug not in clients:
        raise HTTPException(404, "Unknown client workspace.")
    return store.history(slug)


if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost") and not config.APP_ACCESS_CODE:
        raise SystemExit("Set APP_ACCESS_CODE in .env before sharing the app on the network.")
    uvicorn.run(app, host=args.host, port=args.port)
