"""Google Sign-In (OAuth 2.0) and signed session cookies."""
import secrets
from urllib.parse import urlencode

import httpx
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import config, db

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SESSION_MAX_AGE = 12 * 3600


class AuthError(RuntimeError):
    pass


def google_enabled():
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET)


def _serializer():
    return URLSafeTimedSerializer(config.SESSION_SECRET, salt="creative-review-auth")


def sign_session(user: dict) -> str:
    return _serializer().dumps(user)


def read_session(token: str) -> dict | None:
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    return data if isinstance(data, dict) and data.get("email") else None


def sign_state() -> str:
    return _serializer().dumps({"nonce": secrets.token_urlsafe(16)})


def verify_state(state: str, cookie_state: str) -> bool:
    if not state or not cookie_state or not secrets.compare_digest(state, cookie_state):
        return False
    try:
        _serializer().loads(state, max_age=600)
        return True
    except (BadSignature, SignatureExpired):
        return False


def authorize_url(redirect_uri: str, state: str) -> str:
    params = {
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def exchange_code(code: str, redirect_uri: str) -> dict:
    try:
        token_resp = httpx.post(
            GOOGLE_TOKEN_URL,
            timeout=15,
            data={
                "code": code,
                "client_id": config.GOOGLE_CLIENT_ID,
                "client_secret": config.GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        token_resp.raise_for_status()
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise AuthError("Google did not return an access token.")
        info_resp = httpx.get(
            GOOGLE_USERINFO_URL,
            timeout=15,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        info_resp.raise_for_status()
        info = info_resp.json()
    except httpx.HTTPError as exc:
        raise AuthError("Could not complete Google sign-in.") from exc

    email = (info.get("email") or "").strip().lower()
    if not email or not info.get("email_verified", False):
        raise AuthError("A verified Google email address is required.")
    if config.ALLOWED_EMAIL_DOMAINS:
        domain = email.rsplit("@", 1)[-1]
        if domain not in config.ALLOWED_EMAIL_DOMAINS:
            raise AuthError("Your Google account domain is not permitted.")

    user = {
        "email": email,
        "name": (info.get("name") or email.split("@")[0])[:120],
        "picture": str(info.get("picture") or "")[:400],
    }
    db.upsert_user(user["email"], user["name"], user["picture"])
    return user
