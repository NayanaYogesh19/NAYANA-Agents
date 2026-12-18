"""Web server. Run:  python server.py   then open http://127.0.0.1:8000"""
import argparse
import hashlib
import hmac
from collections import Counter

import fitz
import uvicorn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent import accounts, auth, celery_app, chat, config, db, intake, llm, report, store
from agent.knowledge import CATEGORIES, Knowledge

WEB = config.ROOT / "web" / "dist"
app = FastAPI(title="Creative Review Agent", docs_url=None, redoc_url=None, openapi_url=None)
if not (config.APP_ACCESS_CODE or auth.google_enabled()):
    # without a login, only answer to local addresses (blocks DNS rebinding)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.on_event("startup")
def _startup():
    if db.enabled():
        db.init_db()


def _token():
    return hashlib.sha256(("creative-review:" + config.APP_ACCESS_CODE).encode()).hexdigest()


def _redirect_uri(request: Request) -> str:
    if config.GOOGLE_REDIRECT_URI:
        return config.GOOGLE_REDIRECT_URI
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}/api/auth/callback"


_AUTH_OPEN = {"/api/login", "/api/auth/login", "/api/auth/callback", "/api/auth/logout", "/api/health"}


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    request.state.user = None
    if path.startswith("/api/"):
        if request.method != "GET" and request.headers.get("x-requested-with") != "creative-review":
            return JSONResponse({"detail": "Request refused."}, 403)  # stops other websites posting here
        if auth.google_enabled():
            user = auth.read_session(request.cookies.get("cr_user", ""))
            request.state.user = user
            if path not in _AUTH_OPEN and not user:
                return JSONResponse({"detail": "Sign in with Google to continue.", "auth": "google"}, 401)
        elif config.APP_ACCESS_CODE and path not in _AUTH_OPEN \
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


class Change(BaseModel):
    id: str
    text: str


class NewRule(BaseModel):
    title: str
    text: str


class Confirm(BaseModel):
    changed: list[Change] = []
    added: list[NewRule] = []


class Dismiss(BaseModel):
    version: int
    number: int
    reason: str = ""


def _brand(kb):
    """What the screen shows about an account, all taken from its own records."""
    rules = [r for r in kb.records if r.get("category") != "competitor_reference"]
    areas, sources = Counter(kb.category(r) for r in rules), Counter(kb.label(r) for r in rules)
    return {"colours": list(kb.brand_colours())[:12], "fonts": sorted(kb.font_families()[0]),
            "areas": [{"name": name, "count": areas[key]} for key, name in CATEGORIES],
            "sources": [{"name": name, "count": count} for name, count in sources.most_common()]}


def _public(account):
    kb = Knowledge(account["slug"])
    return {"id": account["id"], "name": account["name"], "website": account["website"], "theme": account["theme"],
            "connected": kb.connected, "rules": len(kb.records), "brand": _brand(kb),
            "logo": f"/api/accounts/{account['id']}/logo" if account["logo_path"] else None}


def _account(account_id=""):
    """The requested account, or the first one with knowledge connected."""
    if account_id:
        account = accounts.get(account_id)
        if not account:
            raise HTTPException(404, "Unknown or disabled account.")
        return account
    available = accounts.list_accounts()
    if not available:
        raise HTTPException(503, "No client knowledge folder was found. See knowledge/README.md.")
    return next((a for a in available if Knowledge(a["slug"]).connected), available[0])


def _session(session_id, request, required=False):
    """A conversation, only if the caller's active account owns it."""
    session = store.get(session_id)
    if not session:
        raise HTTPException(404, "That conversation was not found.")
    account = accounts.by_slug(session["client"])
    if not account or session.get("account_id", account["id"]) != account["id"]:
        raise HTTPException(404, "That conversation's account is not available.")
    sent = request.headers.get("x-account-id")
    if required and not sent:
        raise HTTPException(400, "No account was selected.")
    if sent and sent != account["id"]:
        raise HTTPException(409, "That conversation belongs to a different account.")
    session["account_id"] = account["id"]  # conversations saved before accounts had IDs
    return session


def _ready(session_id, request):
    session = _session(session_id, request, required=True)
    if session["busy"]:
        raise HTTPException(409, "I am still reviewing. One moment.")
    return session


def _version(session, version):
    if not 1 <= version <= len(session["versions"]):
        raise HTTPException(404, "That review was not found.")
    return session["versions"][version - 1]


@app.get("/api/health")
def health():
    return {"ok": True, "database": db.enabled(), "celery": celery_app.enabled(), "google_auth": auth.google_enabled()}


@app.get("/api/auth/login")
def auth_login(request: Request):
    if not auth.google_enabled():
        raise HTTPException(404, "Google sign-in is not configured.")
    state = auth.sign_state()
    response = RedirectResponse(auth.authorize_url(_redirect_uri(request), state))
    response.set_cookie("oauth_state", state, httponly=True, samesite="lax", max_age=600)
    return response


@app.get("/api/auth/callback")
def auth_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if not auth.google_enabled():
        raise HTTPException(404, "Google sign-in is not configured.")
    if error or not code or not auth.verify_state(state, request.cookies.get("oauth_state", "")):
        raise HTTPException(400, "Google sign-in could not be verified.")
    try:
        user = auth.exchange_code(code, _redirect_uri(request))
    except auth.AuthError as exc:
        raise HTTPException(403, str(exc))
    response = RedirectResponse("/")
    response.delete_cookie("oauth_state")
    response.set_cookie("cr_user", auth.sign_session(user), httponly=True, samesite="lax", max_age=auth.SESSION_MAX_AGE)
    return response


@app.post("/api/auth/logout")
def auth_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie("cr_user")
    return response


@app.post("/api/login")
def login(body: Login):
    if config.APP_ACCESS_CODE and not hmac.compare_digest(body.code.encode(), config.APP_ACCESS_CODE.encode()):
        raise HTTPException(401, "Wrong access code.")
    response = JSONResponse({"ok": True})
    response.set_cookie("access", _token(), httponly=True, samesite="strict", max_age=12 * 3600)
    return response


@app.get("/api/info")
def info(request: Request):
    return {
        "ai": llm.available(),
        "model": config.OPENROUTER_MODEL if llm.available() else None,
        "accounts": [_public(a) for a in accounts.list_accounts()],
        "max_mb": config.MAX_UPLOAD_MB,
        "auth": {
            "google": auth.google_enabled(),
            "access_code": bool(config.APP_ACCESS_CODE),
            "user": getattr(request.state, "user", None),
        },
        "stack": {
            "database": "postgresql" if db.enabled() else "local-json",
            "queue": "celery-redis" if celery_app.enabled() else "local-thread",
        },
    }


@app.get("/api/accounts/{account_id}/logo")
def logo(account_id: str):
    path = _account(account_id)["logo_path"]
    if not path:
        raise HTTPException(404, "No logo.")
    return FileResponse(path, media_type=accounts.LOGO_TYPES[path.suffix.lower()])


# same sections and order as the client's knowledge repository document
RULE_SECTIONS = [
    ("team_rule", "Team rules for every creative"),
    ("people", "People: confirm from LinkedIn profiles"),
    ("official_brand_rule", "Official brand and logo rules"),
    ("client_feedback", "Client meeting feedback"),
    ("naming", "Approved names, taglines and calls to action"),
    ("pending_verification", "Team requirements"),
    ("official_website", "Official website"),
    ("internal_discussion", "Internal team notes"),
    ("external_advice", "Competitor, LinkedIn and accessibility references"),
]


@app.get("/api/accounts/{account_id}/rules")
def rules(account_id: str):
    kb = Knowledge(_account(account_id)["slug"])
    sections = {key: [] for key, _ in RULE_SECTIONS}
    for r in kb.records:
        key = {"naming_dictionary": "naming", "people": "people"}.get(r.get("category"), r.get("authority"))
        wording = r.get("wording", "")
        sections.setdefault(key, []).append({
            "id": r["id"], "title": r.get("title", ""), "profile": r.get("profile", ""), "label": kb.label(r), "severity": kb.severity(r), "source": kb.source_text(r),
            "wording": [str(x) for x in wording] if isinstance(wording, list) else [str(wording)]})
    names = dict(RULE_SECTIONS)
    return [{"name": names.get(key, "Other"), "rules": found} for key, found in sections.items() if found]


@app.get("/api/accounts/{account_id}/examples")
def examples(account_id: str):
    return _examples(Knowledge(_account(account_id)["slug"]))


def _examples(kb):
    return {"items": [{k: e[k] for k in ("id", "title", "type", "kind", "reason")} for e in kb.examples()],
            "removed": kb.removed_examples()}


@app.delete("/api/accounts/{account_id}/examples/{asset_id}")
def remove_example(account_id: str, asset_id: str):
    kb = Knowledge(_account(account_id)["slug"])
    if not kb.remove_example(asset_id):
        raise HTTPException(404, "No such example.")
    return _examples(kb)


@app.post("/api/accounts/{account_id}/examples/restore")
def restore_examples(account_id: str):
    kb = Knowledge(_account(account_id)["slug"])
    kb.restore_examples()
    return _examples(kb)


@app.get("/api/accounts/{account_id}/people/{person_id}/photo")
def person_photo(account_id: str, person_id: str):
    """A listed person's profile photo, for a reviewer to compare by eye. It is never sent to the AI."""
    path = Knowledge(_account(account_id)["slug"]).person_photo(person_id)
    if not path:
        raise HTTPException(404, "No photo for that person.")
    return FileResponse(path)


@app.get("/api/accounts/{account_id}/examples/{asset_id}")
def example(account_id: str, asset_id: str):
    """A picture of one approved example of this account: the image itself, or the first page of a PDF."""
    found = next((e for e in Knowledge(_account(account_id)["slug"]).examples() if e["id"] == asset_id), None)
    if not found:
        raise HTTPException(404, "No such example.")
    if found["path"].suffix.lower() != ".pdf":
        return FileResponse(found["path"])
    with fitz.open(found["path"]) as doc:
        page = doc[0]
        zoom = 900 / max(page.rect.width, page.rect.height)
        return Response(page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("png"),
                        media_type="image/png")


@app.post("/api/session")
def create(request: Request, account: str = ""):
    user = getattr(request.state, "user", None)
    return chat.start(_account(account)["slug"], user_email=user["email"] if user else None)


@app.get("/api/session/{session_id}")
def read(session_id: str, request: Request):
    return _session(session_id, request)


@app.post("/api/session/{session_id}/message")
def message(session_id: str, body: Text, request: Request):
    session = _ready(session_id, request)
    chat.on_text(session, body.text)
    store.save(session)
    return session


@app.post("/api/session/{session_id}/rules")
def confirm(session_id: str, body: Confirm, request: Request):
    session = _ready(session_id, request)
    try:
        chat.on_rules(session, {c.id: c.text for c in body.changed}, [(n.title, n.text) for n in body.added])
    except intake.UploadError as exc:
        raise HTTPException(409, str(exc))
    store.save(session)
    return session


@app.post("/api/session/{session_id}/upload")
def upload(session_id: str, request: Request, file: UploadFile = File(...)):
    session = _ready(session_id, request)
    kb = Knowledge(session["client"])
    if not kb.connected:
        raise HTTPException(409, chat.not_connected(kb.account["name"]))
    if not session.get("rules_ok") and not session["versions"]:
        raise HTTPException(409, "Check and save the rules before uploading a creative.")
    data = file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    try:
        meta = intake.accept(session["client"], file.filename or "", data)
    except intake.UploadError as exc:
        raise HTTPException(400, str(exc))
    chat.on_upload(session, meta)
    store.save(session)
    return session


class Answer(BaseModel):
    version: int
    number: int
    keep: bool
    change: str = ""


@app.post("/api/session/{session_id}/answer")
def answer(session_id: str, body: Answer, request: Request):
    session = _ready(session_id, request)
    _version(session, body.version)
    try:
        chat.answer(session, body.version, body.number, body.keep, body.change)
    except intake.UploadError as exc:
        raise HTTPException(404, str(exc))
    return session


class Wording(BaseModel):
    version: int
    changes: dict[int, str]


@app.post("/api/session/{session_id}/wording")
def wording(session_id: str, body: Wording, request: Request):
    session = _ready(session_id, request)
    _version(session, body.version)
    try:
        chat.confirm_wording(session, body.version, body.changes)
    except intake.UploadError as exc:
        raise HTTPException(404, str(exc))
    return session


class Website(BaseModel):
    version: int
    there: bool


@app.post("/api/session/{session_id}/website")
def website(session_id: str, body: Website, request: Request):
    session = _ready(session_id, request)
    _version(session, body.version)
    try:
        chat.confirm_website(session, body.version, body.there)
    except intake.UploadError as exc:
        raise HTTPException(404, str(exc))
    return session


@app.post("/api/session/{session_id}/dismiss")
def dismiss(session_id: str, body: Dismiss, request: Request):
    session = _ready(session_id, request)
    _version(session, body.version)
    try:
        chat.dismiss(session, body.version, body.number, body.reason)
    except intake.UploadError as exc:
        raise HTTPException(404, str(exc))
    return session


@app.get("/api/session/{session_id}/page/{version}/{page}")
def page_image(session_id: str, version: int, page: int, request: Request):
    session = _session(session_id, request)
    if version == 0 and session["upload"]:
        upload_id = session["upload"]["id"]  # preview before the first review
    else:
        upload_id = _version(session, version)["upload_id"]
    path = intake.folder_for(session["client"], upload_id) / f"page-{int(page)}.png"
    if not path.is_file():
        raise HTTPException(404, "No preview.")
    return FileResponse(path, media_type="image/png")


@app.get("/api/session/{session_id}/report/{version}.{kind}")
def download(session_id: str, version: int, kind: str, request: Request):
    session = _session(session_id, request)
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
def history(account: str = ""):
    return store.history(_account(account)["slug"])


if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "localhost") and not (config.APP_ACCESS_CODE or auth.google_enabled()):
        raise SystemExit("Set GOOGLE_CLIENT_ID/SECRET or APP_ACCESS_CODE in .env before sharing the app on the network.")
    uvicorn.run(app, host=args.host, port=args.port)
