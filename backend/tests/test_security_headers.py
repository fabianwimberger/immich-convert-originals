"""Tests for the global security headers and cross-site request middleware."""

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.main import CONTENT_SECURITY_POLICY, app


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


class TestCrossSiteRequestChecks:
    async def test_same_origin_state_changing_request_is_allowed(self, client):
        resp = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={"Origin": "http://test"},
        )
        assert resp.status_code == 200

    @pytest.mark.parametrize(
        "method,path",
        [
            ("POST", "/api/settings/test-connection"),
            ("PUT", "/api/settings"),
            ("DELETE", "/api/runs/1"),
            ("POST", "/api/runs/1/apply-preview"),
            ("POST", "/api/runs/1/retry-failed"),
        ],
    )
    async def test_cross_origin_state_changing_request_is_blocked(
        self, client, method, path
    ):
        resp = await client.request(
            method, path, json={}, headers={"Origin": "http://evil.example"}
        )
        assert resp.status_code == 403
        assert resp.json()["detail"] == "Cross-origin request blocked"

    async def test_scheme_mismatch_is_blocked(self, client):
        resp = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={"Origin": "https://test"},
        )
        assert resp.status_code == 403

    async def test_forwarded_proto_allows_tls_proxy_origin(self, client):
        resp = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={"Origin": "https://test", "X-Forwarded-Proto": "https"},
        )
        assert resp.status_code == 200

    async def test_missing_origin_is_allowed_for_scripts(self, client):
        resp = await client.post("/api/settings/test-connection", json={})
        assert resp.status_code == 200

    async def test_cross_site_referer_is_blocked_without_origin(self, client):
        resp = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={"Referer": "http://evil.example/page"},
        )
        assert resp.status_code == 403

    async def test_same_origin_referer_is_allowed_without_origin(self, client):
        resp = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={"Referer": "http://test/page"},
        )
        assert resp.status_code == 200

    async def test_get_requests_are_not_origin_checked(self, client):
        resp = await client.get(
            "/api/health", headers={"Origin": "http://evil.example"}
        )
        assert resp.status_code == 200

    async def test_origin_in_cors_origins_is_allowed_for_writes(
        self, client, monkeypatch
    ):
        monkeypatch.setattr(settings, "CORS_ORIGINS", ["https://App.Example.com:443/"])
        resp = await client.put(
            "/api/settings",
            json={},
            headers={"Origin": "https://app.example.com"},
        )
        assert resp.status_code == 200

        default_port = await client.put(
            "/api/settings",
            json={},
            headers={"Origin": "https://app.example.com:443"},
        )
        assert default_port.status_code == 200

    async def test_sec_fetch_site_same_origin_is_allowed(self, client):
        resp = await client.put(
            "/api/settings",
            json={},
            headers={
                "Origin": "https://public.example.com",
                "Sec-Fetch-Site": "same-origin",
            },
        )
        assert resp.status_code == 200

    async def test_sec_fetch_site_cross_site_is_blocked(self, client):
        without_origin = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        assert without_origin.status_code == 403

        even_same_origin = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={
                "Origin": "http://test",
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert even_same_origin.status_code == 403

    async def test_sec_fetch_site_cross_site_allowed_when_cors_origin_configured(
        self, client, monkeypatch
    ):
        monkeypatch.setattr(settings, "CORS_ORIGINS", ["https://app.example.com"])
        resp = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={
                "Origin": "https://app.example.com",
                "Sec-Fetch-Site": "cross-site",
            },
        )
        assert resp.status_code == 200

    async def test_sec_fetch_site_same_site_still_checks_origin(self, client):
        resp = await client.post(
            "/api/settings/test-connection",
            json={},
            headers={
                "Origin": "http://evil.example",
                "Sec-Fetch-Site": "same-site",
            },
        )
        assert resp.status_code == 403


class TestOptionalTrustedHosts:
    async def test_unset_allows_any_host(self, client):
        resp = await client.get("/api/health", headers={"Host": "192.168.1.5:8000"})
        assert resp.status_code == 200

    async def test_configured_hosts_reject_unknown_host(self, client, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_HOSTS", ["photos.example.com"])
        blocked = await client.get("/api/health", headers={"Host": "evil.example"})
        assert blocked.status_code == 403
        assert blocked.json()["detail"] == "Host not allowed"

        allowed = await client.get(
            "/api/health", headers={"Host": "photos.example.com:8000"}
        )
        assert allowed.status_code == 200


class TestWebSocketOrigin:
    def test_missing_origin_is_allowed(self):
        with TestClient(app) as tc:
            with tc.websocket_connect("/ws"):
                pass

    def test_same_origin_is_allowed(self):
        with TestClient(app) as tc:
            with tc.websocket_connect("/ws", headers={"Origin": "http://testserver"}):
                pass

    @pytest.mark.parametrize(
        "origin", ["http://evil.example", "https://testserver", "null"]
    )
    def test_cross_origin_is_rejected(self, origin):
        with TestClient(app) as tc:
            with pytest.raises(WebSocketDisconnect) as exc:
                with tc.websocket_connect("/ws", headers={"Origin": origin}):
                    pass
        assert exc.value.code == 1008
