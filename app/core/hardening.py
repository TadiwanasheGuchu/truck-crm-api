# app/core/hardening.py
"""Security middleware: rate limiting and response headers.

The rate limiter is a fixed-window, in-memory counter per client IP — simple
and dependency-free. It is per-process: behind multiple workers each process
has its own budget, which is acceptable as a brake on brute force. Move to a
Redis-backed limiter if exact global limits ever matter.
"""
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import settings

LOGIN_PATH = "/api/v1/auth/login"


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._buckets: dict[tuple, int] = {}
        self._window_seen: int = 0

    def _hit(self, key: str, limit: int) -> bool:
        window = int(time.time() // 60)
        if window != self._window_seen:
            # new minute: drop all previous windows' counters
            self._buckets = {k: v for k, v in self._buckets.items() if k[1] == window}
            self._window_seen = window
        bucket = (key, window)
        count = self._buckets.get(bucket, 0) + 1
        self._buckets[bucket] = count
        return count > limit

    async def dispatch(self, request: Request, call_next):
        if not settings.RATE_LIMIT_ENABLED:
            return await call_next(request)
        client_ip = request.client.host if request.client else "unknown"
        if request.url.path == LOGIN_PATH and request.method == "POST":
            limited = self._hit(f"login:{client_ip}", settings.LOGIN_RATE_LIMIT_PER_MINUTE)
        elif request.url.path.startswith("/api/"):
            limited = self._hit(f"api:{client_ip}", settings.API_RATE_LIMIT_PER_MINUTE)
        else:
            limited = False
        if limited:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests", "code": 429},
                headers={"Retry-After": "60"},
            )
        return await call_next(request)


class AuditContextMiddleware:
    """Pure ASGI middleware: stamps the requesting user id into the audit
    contextvar. Runs in the request's own context, so the value survives the
    threadpool hops FastAPI uses for sync endpoints (a set() inside a sync
    dependency would be lost)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            import jwt as _jwt

            from app.core.security import decode_token
            from app.services.audit import current_user_id

            auth = ""
            for name, value in scope.get("headers") or []:
                if name == b"authorization":
                    auth = value.decode("latin-1")
                    break
            if auth.lower().startswith("bearer "):
                try:
                    current_user_id.set(decode_token(auth[7:], "access"))
                except _jwt.InvalidTokenError:
                    current_user_id.set(None)
            else:
                current_user_id.set(None)
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if settings.ENV == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
            )
        return response
