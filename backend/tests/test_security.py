"""Tests for shared security helpers: URL validation and origin checks."""

import pytest

from app.security import (
    host_is_allowed,
    normalize_immich_api_base,
    normalize_origin,
    origin_allowed_by_cors,
    origin_matches_request,
    referer_matches_request,
    request_origin_schemes,
    validate_immich_api_base,
)


class TestValidateImmichApiBase:
    @pytest.mark.parametrize(
        "value",
        [
            "http://evil\\@saved-host/api",
            "https://saved-host/api\\evil",
            "https://user@saved-host/api",
            "https://user:pass@saved-host/api",
            "http://saved-host%40evil.com/api",
            "ftp://saved-host/api",
            "javascript:alert(1)",
            "http:example.com/api",
            "http:/example.com/api",
            "http:///example.com/api",
            "https://",
            "https://example.com:99999/api",
            "https://example.com:abc/api",
            "not a url",
            "https://example.com/api\nX-Injected: yes",
        ],
    )
    def test_rejects_unsafe_or_malformed_urls(self, value):
        with pytest.raises(ValueError):
            validate_immich_api_base(value)

    @pytest.mark.parametrize(
        "value",
        [
            "https://photos.example.com/api",
            "  HTTPS://PHOTOS.EXAMPLE.COM:443/api/  ",
            "http://photos.example.com:80/api?x=1",
            "https://bücher.example/api",
            "https://example.com/api/a%2Fb",
            "https://[::1]:8443/api",
        ],
    )
    def test_accepts_plain_http_urls(self, value):
        assert validate_immich_api_base(value) == value.strip()

    def test_empty_allowed_for_clearing(self):
        assert validate_immich_api_base("   ") == ""


class TestNormalizeImmichApiBase:
    def test_case_default_port_and_trailing_slash_are_trivial(self):
        assert normalize_immich_api_base(
            "HTTPS://PHOTOS.EXAMPLE.COM:443/api/"
        ) == normalize_immich_api_base("https://photos.example.com/api")
        assert normalize_immich_api_base(
            "http://Photos.Example.com:80/api"
        ) == normalize_immich_api_base("http://photos.example.com/api")

    def test_scheme_host_port_and_path_changes_are_significant(self):
        base = normalize_immich_api_base("https://photos.example.com/api")
        assert normalize_immich_api_base("http://photos.example.com/api") != base
        assert normalize_immich_api_base("https://photos.example.com:8443/api") != base
        assert normalize_immich_api_base("https://other.example.com/api") != base
        assert normalize_immich_api_base("https://photos.example.com/api/v2") != base
        assert normalize_immich_api_base("https://photos.example.com/api?x=1") != base

    def test_unicode_host_matches_its_punycode_form(self):
        assert normalize_immich_api_base(
            "https://bücher.example/api"
        ) == normalize_immich_api_base("https://xn--bcher-kva.example/api")

    def test_percent_encoded_path_is_preserved(self):
        assert normalize_immich_api_base(
            "https://example.com/api/a%2Fb"
        ) != normalize_immich_api_base("https://example.com/api/a/b")

    def test_backslash_and_userinfo_never_equal_plain_url(self):
        plain = normalize_immich_api_base("http://saved-host/api")
        assert normalize_immich_api_base("http://evil\\@saved-host/api") != plain
        assert normalize_immich_api_base("http://evil@saved-host/api") != plain


class TestOriginChecks:
    @pytest.mark.parametrize(
        "origin,schemes,host,expected",
        [
            ("http://test", {"http"}, "test", True),
            ("http://test:80", {"http"}, "test", True),
            ("http://test:8000", {"http"}, "test:8000", True),
            ("http://test:8000", {"http"}, "test", False),
            ("https://test:443", {"https"}, "test", True),
            ("https://test", {"https"}, "test:443", True),
            ("https://test", {"http"}, "test", False),
            ("https://test", {"http", "https"}, "test", True),
            ("http://evil.example", {"http"}, "test", False),
            ("null", {"http"}, "test", False),
            ("http://test/path", {"http"}, "test", False),
            ("http://user@test", {"http"}, "test", False),
            ("http://test\\@evil", {"http"}, "test", False),
            ("", {"http"}, "test", False),
        ],
    )
    def test_origin_matches_request(self, origin, schemes, host, expected):
        assert origin_matches_request(origin, schemes, host) is expected

    def test_referer_matches_same_origin_only(self):
        assert referer_matches_request("http://test/page?x=1", {"http"}, "test")
        assert not referer_matches_request("http://evil.example/page", {"http"}, "test")
        assert not referer_matches_request("javascript:alert(1)", {"http"}, "test")

    @pytest.mark.parametrize(
        "request_scheme,forwarded,expected",
        [
            ("http", None, {"http"}),
            ("https", None, {"https"}),
            ("ws", None, {"http"}),
            ("wss", None, {"https"}),
            ("http", "https", {"http", "https"}),
            ("https", "https", {"https"}),
            ("ws", "wss", {"http", "https"}),
            ("wss", "wss", {"https"}),
            ("wss", "https", {"https"}),
            ("http", "wss", {"http", "https"}),
            ("http", "https, http", {"http", "https"}),
            ("http", "wss, http", {"http", "https"}),
            ("http", "bogus", {"http"}),
        ],
    )
    def test_request_origin_schemes_maps_forwarded_values(
        self, request_scheme, forwarded, expected
    ):
        assert request_origin_schemes(request_scheme, forwarded) == expected

    def test_forwarded_wss_allows_https_origin(self):
        schemes = request_origin_schemes("http", "wss")
        assert origin_matches_request(
            "https://photos.example.com", schemes, "photos.example.com"
        )

    def test_normalize_origin_and_cors_matching(self):
        assert (
            normalize_origin("HTTPS://Photos.Example.com:443/")
            == "https://photos.example.com"
        )
        assert (
            normalize_origin("http://Photos.Example.com:80")
            == "http://photos.example.com"
        )
        assert (
            normalize_origin("https://photos.example.com:8443/")
            == "https://photos.example.com:8443"
        )
        assert normalize_origin("null") is None
        assert normalize_origin("https://photos.example.com/api") is None

        allowed = ["https://App.Example.com:443/"]
        assert origin_allowed_by_cors("https://app.example.com", allowed)
        assert origin_allowed_by_cors("https://app.example.com:443", allowed)
        assert origin_allowed_by_cors("https://APP.EXAMPLE.COM", allowed)
        assert not origin_allowed_by_cors("http://app.example.com", allowed)
        assert not origin_allowed_by_cors("https://evil.example", allowed)
        assert not origin_allowed_by_cors("null", allowed)
        assert origin_allowed_by_cors("https://anything.example", ["*"])

    def test_optional_trusted_hosts(self):
        assert host_is_allowed("anything.example", [])
        assert host_is_allowed("photos.example.com:8000", ["photos.example.com"])
        assert not host_is_allowed("evil.example", ["photos.example.com"])
        assert not host_is_allowed("", ["photos.example.com"])
