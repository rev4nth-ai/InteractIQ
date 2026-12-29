"""Limits and headers that protect the server and the people whose data it holds."""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from classroom_analytics.api.settings import max_upload_bytes

MB = 1024 * 1024
TOO_LARGE = "This request is too large."

# Google addresses are needed for the Drive file picker only.
CONTENT_POLICY = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self' https://accounts.google.com https://apis.google.com",
        "style-src 'self' 'unsafe-inline' https://accounts.google.com",
        "img-src 'self' data: blob: https://*.googleusercontent.com https://ssl.gstatic.com",
        "media-src 'self' blob:",
        "connect-src 'self' https://accounts.google.com https://www.googleapis.com https://content.googleapis.com",
        "frame-src https://accounts.google.com https://docs.google.com https://content.googleapis.com",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)
HEADERS = {
    "content-security-policy": CONTENT_POLICY,
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "same-origin",
    "permissions-policy": "microphone=(self), display-capture=(self), camera=(self), geolocation=(), payment=()",
    "cross-origin-opener-policy": "same-origin-allow-popups",
}


def body_limit(path: str) -> int:
    if path.endswith("/recording"):
        return 2 * max_upload_bytes() + MB  # class recording and teacher microphone
    if path.endswith("/materials"):
        return 26 * MB
    if path.endswith("/ground-truth"):
        return 12 * MB  # a long class with its corrected transcript
    return 2 * MB


class Guard:
    """Refuses oversized bodies before they are stored and adds security headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope["path"])
        request_headers = {name.lower(): value for name, value in scope["headers"]}
        secure = request_headers.get(b"x-forwarded-proto") == b"https"
        limit = body_limit(path)
        seen = 0

        async def guarded_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                present = {name.lower() for name, _ in message.get("headers") or []}
                extra = dict(HEADERS)
                if path.startswith("/api/"):
                    extra["cache-control"] = "no-store"
                elif path.startswith("/assets/"):
                    extra["cache-control"] = "public, max-age=31536000, immutable"
                else:
                    extra["cache-control"] = "no-cache"
                if secure:
                    extra["strict-transport-security"] = "max-age=31536000"
                message["headers"] = [
                    *(message.get("headers") or []),
                    *((k.encode(), v.encode()) for k, v in extra.items() if k.encode() not in present),
                ]
            await send(message)

        async def counted_receive() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body") or b"")
                if seen > limit:
                    raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        length = request_headers.get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, guarded_send)
            return
        await self.app(scope, counted_receive, guarded_send)


class RateLimit:
    """Counts recent attempts in memory. One API process serves the whole site."""

    def __init__(self) -> None:
        self._attempts: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: float) -> None:
        now = time.monotonic()
        with self._lock:
            attempts = self._attempts.setdefault(key, deque())
            while attempts and attempts[0] <= now - window_s:
                attempts.popleft()
            if len(attempts) >= limit:
                wait = int(attempts[0] + window_s - now) + 1
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many attempts. Try again in {max(1, round(wait / 60))} minute(s).",
                    headers={"Retry-After": str(wait)},
                )
            attempts.append(now)
            if len(self._attempts) > 10_000:
                for stale in [k for k, v in self._attempts.items() if not v or v[-1] <= now - 3600]:
                    del self._attempts[stale]

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()


LIMITS = RateLimit()


def client_address(request: Request) -> str:
    """
    The visitor's address. Cloudflare sets ``CF-Connecting-IP`` and overwrites any value a
    visitor sends, but it can only be trusted from the tunnel, which connects over loopback.
    """
    host = request.client.host if request.client else "unknown"
    if host in {"127.0.0.1", "::1"}:
        return request.headers.get("cf-connecting-ip") or host
    return host


def limit_sign_in(request: Request, action: str, email: str = "") -> None:
    """Slow down guessing without letting a stranger lock a teacher's account."""
    address = client_address(request)
    per_address, per_email, window_s = {
        "login": (60, 10, 300),
        "signup": (10, 5, 3600),
        "recover": (20, 3, 3600),
        "refresh": (240, 240, 300),
    }[action]
    LIMITS.check(f"{action}:{address}", per_address, window_s)
    if email:
        LIMITS.check(f"{action}:{address}:{email.strip().lower()}", per_email, window_s)


def limit_user(user: dict, action: str, per_hour: int) -> None:
    if user.get("user_id"):
        LIMITS.check(f"{action}:{user['user_id']}", per_hour, 3600)
