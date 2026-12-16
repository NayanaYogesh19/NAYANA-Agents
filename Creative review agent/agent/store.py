"""Saves conversations and review history on disk, and mirrors reviews to Supabase if configured."""
import json
import re
import threading
import time
import uuid

import httpx

from . import config

_lock = threading.RLock()
_cache = {}


def _path(slug, session_id):
    return config.DATA_DIR / slug / "sessions" / f"{session_id}.json"


def new_session(client_slug, account_id):
    session = {
        "id": uuid.uuid4().hex, "client": client_slug, "account_id": account_id, "created": time.strftime("%Y-%m-%d %H:%M"),
        "messages": [], "stage": "await_file", "upload": None, "context": {}, "versions": [],
        "busy": False, "step": "",
    }
    _cache[session["id"]] = session
    save(session)
    return session


def get(session_id):
    if not re.fullmatch(r"[0-9a-f]{32}", session_id or ""):
        return None
    with _lock:
        if session_id not in _cache:
            for path in config.DATA_DIR.glob(f"*/sessions/{session_id}.json"):
                session = json.loads(path.read_text(encoding="utf-8"))
                if session.get("busy"):  # the server stopped in the middle of a review
                    session.update(busy=False, step="", stage="await_file")
                _cache[session_id] = session
        return _cache.get(session_id)


def save(session):
    with _lock:
        path = _path(session["client"], session["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(session, ensure_ascii=False), encoding="utf-8")
        for attempt in range(5):
            try:
                tmp.replace(path)
                break
            except PermissionError:  # Windows: a scanner or reader has the file open for a moment
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))


def history(client_slug, limit=15):
    items = []
    folder = config.DATA_DIR / client_slug / "sessions"
    with _lock:  # Windows cannot replace a file while it is being read
        paths = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if folder.is_dir() else []
        for path in paths:
            session = json.loads(path.read_text(encoding="utf-8"))
            if session["versions"]:
                last = session["versions"][-1]
                items.append({"id": session["id"], "file": last["file"], "when": last["created"],
                              "verdict": last["verdict"], "versions": len(session["versions"])})
            if len(items) >= limit:
                break
    return items


def mirror_review(session, version):
    """Best effort copy to Supabase. The local file stays the working copy."""
    if not (config.SUPABASE_URL and config.SUPABASE_SERVICE_ROLE_KEY):
        return
    result = session["versions"][version - 1]
    row = {"session_id": session["id"], "version": version, "client_slug": session["client"],
           "file_name": result["file"], "sha256": result["sha256"], "verdict": result["verdict"]["key"],
           "result": result}
    key = config.SUPABASE_SERVICE_ROLE_KEY
    try:
        httpx.post(f"{config.SUPABASE_URL}/rest/v1/reviews?on_conflict=session_id,version", json=row, timeout=15,
                   headers={"apikey": key, "Authorization": f"Bearer {key}",
                            "Prefer": "resolution=merge-duplicates"}).raise_for_status()
    except httpx.HTTPError:
        print("Supabase copy of the review failed; the local copy is saved.")
