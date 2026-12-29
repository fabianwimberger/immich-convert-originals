"""Tests for the global security headers."""

from app.main import CONTENT_SECURITY_POLICY


def _directives(header: str) -> dict[str, str]:
    directives = {}
    for part in header.split(";"):
        piece = part.strip()
        if not piece:
            continue
        name, _, value = piece.partition(" ")
        directives[name] = value
    return directives


class TestSecurityHeaders:
    async def test_api_responses_carry_security_headers(self, client):
        resp = await client.get("/api/health")
        assert resp.status_code == 200
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert resp.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
        assert resp.headers["x-frame-options"] == "DENY"
        assert resp.headers["referrer-policy"] == "no-referrer"

    async def test_frontend_html_and_scripts_get_headers(self, client):
        for path in ("/", "/js/app.js", "/css/styles.css"):
            resp = await client.get(path)
            assert resp.status_code == 200, path
            assert resp.headers["x-content-type-options"] == "nosniff", path
            assert "content-security-policy" in resp.headers, path

    def test_csp_allows_frontend_without_unsafe_scripts(self):
        directives = _directives(CONTENT_SECURITY_POLICY)
        assert directives["default-src"] == "'self'"
        assert directives["script-src"] == "'self'"
        assert "unsafe-inline" not in directives["script-src"]
        assert "unsafe-eval" not in directives["script-src"]
        assert "unsafe-inline" in directives["style-src"]
        assert directives["object-src"] == "'none'"
        assert directives["frame-ancestors"] == "'none'"
        assert directives["base-uri"] == "'self'"
        assert "data:" in directives["img-src"]


class TestDocsCspExemption:
    async def test_swagger_and_redoc_skip_csp(self, client):
        for path in ("/docs", "/redoc", "/openapi.json"):
            resp = await client.get(path)
            assert resp.status_code == 200, path
            assert "content-security-policy" not in resp.headers, path
            assert resp.headers["x-frame-options"] == "DENY", path
            assert resp.headers["x-content-type-options"] == "nosniff", path
