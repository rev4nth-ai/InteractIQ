"""Supabase Auth integration and JWT verification."""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any
from urllib.parse import quote

import httpx
import jwt
from jwt import PyJWKClient

from classroom_analytics.api.settings import load_local_env

load_local_env()

_JWK_CLIENT: PyJWKClient | None = None
RECHECK_S = 30.0
_RECENT: dict[str, tuple[float, dict[str, Any]]] = {}


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def supabase_url() -> str:
    return os.environ.get("SUPABASE_URL", "").strip().rstrip("/")


def publishable_key() -> str:
    return (
        os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
        or os.environ.get("SUPABASE_ANON_KEY", "").strip()
    )


def secret_key() -> str:
    return (
        os.environ.get("SUPABASE_SECRET_KEY", "").strip()
        or os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    )


def jwt_secret() -> str:
    return os.environ.get("SUPABASE_JWT_SECRET", "").strip()


def auth_configured() -> bool:
    return bool(supabase_url() and publishable_key())


def auth_redirect_url() -> str:
    """Where confirmation and recovery emails should send the browser."""
    explicit = os.environ.get("INTERACTIQ_AUTH_REDIRECT_URL", "").strip().rstrip("/")
    if explicit:
        return explicit
    public = os.environ.get("INTERACTIQ_PUBLIC_BASE_URL", "").strip().rstrip("/")
    if public:
        return f"{public}/auth/callback"
    return "http://127.0.0.1:5173/auth/callback"


def auth_required() -> bool:
    """Login is on unless it is switched off on purpose. Missing settings never open the site."""
    return os.environ.get("INTERACTIQ_REQUIRE_AUTH", "").strip().lower() not in {"0", "false", "no"}


def anonymous_user() -> dict[str, Any]:
    return {
        "user_id": None,
        "email": None,
        "role": "admin",
        "display_name": "Local operator",
        "auth_disabled": True,
    }


def _headers(token: str | None = None, *, admin: bool = False) -> dict[str, str]:
    key = secret_key() if admin else publishable_key()
    headers = {"apikey": key, "Content-Type": "application/json"}
    headers["Authorization"] = f"Bearer {token or key}"
    return headers


def _auth_request(method: str, path: str, *, json_body: dict[str, Any] | None = None, token: str | None = None, admin: bool = False) -> dict[str, Any]:
    if not auth_configured():
        raise AuthError(503, "Supabase Auth is not configured.")
    url = f"{supabase_url()}{path}"
    try:
        response = httpx.request(method, url, headers=_headers(token, admin=admin), json=json_body, timeout=20.0)
    except httpx.HTTPError as exc:
        raise AuthError(503, "The authentication service could not be reached. Try again shortly.") from exc
    payload: dict[str, Any]
    try:
        payload = response.json()
    except Exception:  # noqa: BLE001
        payload = {"detail": response.text[:200]}
    if response.status_code >= 400:
        detail = payload.get("msg") or payload.get("error_description") or payload.get("error") or payload.get("detail") or "Authentication failed."
        status = 401 if response.status_code in {400, 401, 403} else response.status_code
        raise AuthError(status, str(detail))
    return payload if isinstance(payload, dict) else {"data": payload}


def signup(email: str, password: str, display_name: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"email": email, "password": password}
    if display_name:
        body["data"] = {"display_name": display_name}
    redirect = quote(auth_redirect_url(), safe="")
    payload = _auth_request("POST", f"/auth/v1/signup?redirect_to={redirect}", json_body=body)
    return _session_payload(payload)


def login(email: str, password: str) -> dict[str, Any]:
    payload = _auth_request("POST", "/auth/v1/token?grant_type=password", json_body={"email": email, "password": password})
    return _session_payload(payload)


def refresh(refresh_token: str) -> dict[str, Any]:
    payload = _auth_request("POST", "/auth/v1/token?grant_type=refresh_token", json_body={"refresh_token": refresh_token})
    return _session_payload(payload)


def logout(access_token: str) -> None:
    _RECENT.pop(_fingerprint(access_token), None)
    try:
        _auth_request("POST", "/auth/v1/logout", token=access_token)
    except AuthError:
        return


def recover(email: str) -> dict[str, Any]:
    redirect = auth_redirect_url()
    _auth_request(
        "POST",
        f"/auth/v1/recover?redirect_to={quote(redirect, safe='')}",
        json_body={"email": email, "redirect_to": redirect},
    )
    return {"sent": True, "message": "If that account exists, a password reset email was requested."}


def update_password(access_token: str, password: str) -> dict[str, Any]:
    if not access_token:
        raise AuthError(401, "Authentication required.")
    _auth_request("PUT", "/auth/v1/user", json_body={"password": password}, token=access_token)
    _RECENT.clear()
    return {"updated": True}


def verify_access_token(token: str) -> dict[str, Any]:
    if not token:
        raise AuthError(401, "Authentication required.")
    try:
        claims = _decode_jwt(token)
    except AuthError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise AuthError(401, "Invalid or expired token.") from exc
    user_id = str(claims.get("sub") or "")
    if not user_id:
        raise AuthError(401, "Invalid token subject.")
    # The signature and expiry are checked on every request. Supabase is asked whether the
    # token was revoked at most every 30 seconds, so a sign-out elsewhere takes effect then.
    fingerprint = _fingerprint(token)
    recent = _RECENT.get(fingerprint)
    if recent is not None and recent[0] > time.monotonic():
        return dict(recent[1])
    remote = _auth_request("GET", "/auth/v1/user", token=token)
    if str(remote.get("id") or "") != user_id:
        raise AuthError(401, "Token identity mismatch.")
    identity = {
        "user_id": user_id,
        "email": remote.get("email") or claims.get("email"),
        "claims": claims,
        "user": remote,
    }
    if len(_RECENT) > 2000:
        _RECENT.clear()
    _RECENT[fingerprint] = (time.monotonic() + RECHECK_S, identity)
    return dict(identity)


def authenticate_header(authorization: str | None) -> dict[str, Any]:
    if not auth_required():
        return anonymous_user()
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthError(401, "Authentication required.")
    token = authorization.split(" ", 1)[1].strip()
    identity = verify_access_token(token)
    from classroom_analytics.api.access import ensure_profile

    profile = ensure_profile(identity)
    profile["access_token"] = token
    profile["auth_disabled"] = False
    return profile


def _decode_jwt(token: str) -> dict[str, Any]:
    header = jwt.get_unverified_header(token)
    alg = str(header.get("alg") or "")
    options = {"require": ["exp", "sub"]}
    if alg == "HS256":
        secret = jwt_secret()
        if not secret:
            raise AuthError(503, "JWT secret is not configured.")
        return jwt.decode(token, secret, algorithms=["HS256"], audience="authenticated", options=options)
    if alg not in {"ES256", "RS256"}:
        raise AuthError(401, "Unsupported token algorithm.")
    client = _jwk_client()
    signing_key = client.get_signing_key_from_jwt(token)
    return jwt.decode(token, signing_key.key, algorithms=[alg], audience="authenticated", options=options)


def _jwk_client() -> PyJWKClient:
    global _JWK_CLIENT
    if _JWK_CLIENT is None:
        if not supabase_url():
            raise AuthError(503, "Supabase Auth is not configured.")
        _JWK_CLIENT = PyJWKClient(f"{supabase_url()}/auth/v1/.well-known/jwks.json")
    return _JWK_CLIENT


def _session_payload(payload: dict[str, Any]) -> dict[str, Any]:
    user = payload.get("user") or {}
    session = payload.get("session") or payload
    access = session.get("access_token") or payload.get("access_token")
    refresh_token = session.get("refresh_token") or payload.get("refresh_token")
    confirmed = bool(user.get("email_confirmed_at") or user.get("confirmed_at") or access)
    result = {
        "user": {
            "id": user.get("id"),
            "email": user.get("email"),
        },
        "access_token": access,
        "refresh_token": refresh_token,
        "expires_in": session.get("expires_in") or payload.get("expires_in"),
        "token_type": "bearer",
        "email_confirmation_required": not bool(access),
        "confirmed": confirmed,
    }
    if access and user.get("id"):
        from classroom_analytics.api.access import ensure_profile

        result["profile"] = ensure_profile({"user_id": user.get("id"), "email": user.get("email"), "user": user})
    return result
