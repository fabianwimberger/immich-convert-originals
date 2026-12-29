"""Tests for shared security helpers: URL validation."""

import pytest

from app.security import (
    normalize_immich_api_base,
    validate_asset_id,
    validate_immich_api_base,
)


class TestValidateAssetId:
    @pytest.mark.parametrize(
        "asset_id",
        [
            "abc?bar=1",
            "abc#foo",
            "abc/def",
            "abc%2Fdef",
            "../escape",
            "",
            "a b",
        ],
    )
    def test_rejects_path_query_fragment_and_empty_ids(self, asset_id):
        with pytest.raises(ValueError, match="Unsafe asset ID"):
            validate_asset_id(asset_id)

    @pytest.mark.parametrize(
        "asset_id",
        [
            "a1",
            "A1_b-2.3",
            "a1b2c3d4-e5f6-4789-abcd-0123456789ab",
        ],
    )
    def test_accepts_plain_and_uuid_style_ids(self, asset_id):
        assert validate_asset_id(asset_id) == asset_id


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

    def test_userinfo_error_explains_how_to_fix(self):
        with pytest.raises(ValueError, match="remove them from the URL") as exc_info:
            validate_immich_api_base("https://user:pass@saved-host/api")
        assert "username or password" in str(exc_info.value)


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
