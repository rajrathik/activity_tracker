"""Security headers added to every response.

The Content-Security-Policy lets the browser run only our own scripts and styles (plus the
Auth0 SDK from cdn.auth0.com). Inline <script>, <style>, style="..." and onclick="..." are
blocked, which stops most injected-HTML attacks and keeps HTML, CSS and JS in separate files.
"""
from starlette.middleware.base import BaseHTTPMiddleware


def build_csp(auth0_domain: str) -> str:
    auth0 = f" https://{auth0_domain}" if auth0_domain else ""
    # The Auth0 SDK uses a hidden frame for silent sign-in; no frames at all until then.
    frames = auth0.strip() or "'none'"
    return "; ".join([
        "default-src 'self'",
        "script-src 'self' https://cdn.auth0.com",
        "style-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        f"connect-src 'self'{auth0}",
        f"frame-src {frames}",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


def security_headers(auth0_domain: str, https_only: bool) -> dict[str, str]:
    headers = {
        "Content-Security-Policy": build_csp(auth0_domain),
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if https_only:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return headers


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, headers: dict[str, str]):
        super().__init__(app)
        self.headers = headers

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        for name, value in self.headers.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith("/api/"):
            # Personal data: never let browsers or proxies cache API responses.
            response.headers["Cache-Control"] = "no-store"
        return response
