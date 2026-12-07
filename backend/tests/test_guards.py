"""Guards: every API route needs sign-in unless listed as public, and every response has security headers."""
from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.api import PUBLIC_API_PATHS, app
from app.auth import current_user


def _uses(dependant, func) -> bool:
    return any(d.call is func or _uses(d, func) for d in dependant.dependencies)


def routes_missing_sign_in(application: FastAPI, public: set[str]) -> list[str]:
    missing = []
    for route in application.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/api/"):
            if route.path not in public and not _uses(route.dependant, current_user):
                missing.append(f"{sorted(route.methods)} {route.path}")
    return missing


def test_every_api_route_requires_sign_in():
    missing = routes_missing_sign_in(app, PUBLIC_API_PATHS)
    assert not missing, f"API routes without Depends(current_user): {missing}"


def test_guard_catches_an_unprotected_route():
    probe = FastAPI()

    @probe.get("/api/open")
    def open_route():
        return {}

    @probe.get("/api/closed")
    def closed_route(user=Depends(current_user)):
        return {}

    assert routes_missing_sign_in(probe, set()) == ["['GET'] /api/open"]


def test_sign_in_fails_closed_until_auth0_is_set_up():
    probe = FastAPI()

    @probe.get("/api/closed")
    def closed_route(user=Depends(current_user)):
        return {"secret": True}

    r = TestClient(probe).get("/api/closed")
    assert r.status_code == 401
    assert "secret" not in r.text


def test_security_headers_on_pages_and_api():
    with TestClient(app) as client:
        for path in ("/", "/api/health"):
            h = client.get(path).headers
            csp = h["content-security-policy"]
            assert "script-src 'self' https://cdn.auth0.com" in csp
            assert "style-src 'self'" in csp
            assert "unsafe-inline" not in csp
            assert "frame-ancestors 'none'" in csp
            assert h["x-content-type-options"] == "nosniff"
            assert h["x-frame-options"] == "DENY"
        assert client.get("/api/health").headers["cache-control"] == "no-store"
