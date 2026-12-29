"""Tests for immich_api module using responses to mock HTTP."""

import base64
import hashlib
import json
import logging
from unittest.mock import patch

import pytest
import requests
import responses

from app.services.immich_client import Asset, ImmichClient


@pytest.fixture
def client() -> ImmichClient:
    return ImmichClient(
        api_base="https://example.com/api/",
        api_key="test_key",
        retry_max=2,
        retry_backoff=0,
    )


class TestSharedSession:
    def test_creates_and_reuses_single_session(self):
        ImmichClient._session = None
        try:
            first = ImmichClient._shared_session()
            assert isinstance(first, requests.Session)
            assert (
                first.get_adapter(
                    "https://example.com"
                ).poolmanager.connection_pool_kw.get("maxsize")
                == 32
            )
            assert ImmichClient._shared_session() is first
        finally:
            ImmichClient._session = None

    def test_returns_preset_session_untouched(self, monkeypatch):
        preset = requests.Session()
        monkeypatch.setattr(ImmichClient, "_session", preset)
        assert ImmichClient._shared_session() is preset


class TestSslVerification:
    def test_insecure_ssl_logs_a_warning(self, caplog):
        with caplog.at_level(logging.WARNING):
            ImmichClient(
                api_base="https://example.com/api/",
                api_key="test_key",
                verify_ssl=False,
            )
        assert "certificate verification disabled" in caplog.text.lower()
        assert "example.com" in caplog.text

    def test_api_requests_verify_certificates_by_default(self, client):
        response = requests.Response()
        response.status_code = 200
        with patch.object(
            client._shared_session(), "request", return_value=response
        ) as request:
            client._request_with_retry("GET", "https://example.com/api/test")
        assert request.call_args.kwargs["verify"] is True

    def test_api_requests_can_skip_certificate_verification(self, client):
        client._verify_ssl = False
        assert client.verify_ssl is False
        response = requests.Response()
        response.status_code = 200
        with patch.object(
            client._shared_session(), "request", return_value=response
        ) as request:
            client._request_with_retry("GET", "https://example.com/api/test")
        assert request.call_args.kwargs["verify"] is False

    def test_uploads_can_skip_certificate_verification(self, client, tmp_path):
        client._verify_ssl = False
        upload = tmp_path / "asset.jpg"
        upload.write_bytes(b"asset")
        response = requests.Response()
        response.status_code = 201
        response._content = b'{"id":"new-asset"}'
        with patch(
            "app.services.immich_client.requests.request", return_value=response
        ) as request:
            asset_id, error = client.upload_asset(str(upload), "created", "modified")
        assert asset_id == "new-asset"
        assert error is None
        assert request.call_args.kwargs["verify"] is False


class TestAssetFromDict:
    def test_full_dict(self):
        data = {
            "id": "asset-1",
            "originalFileName": "photo.jpg",
            "originalPath": "/uploads/photo.jpg",
            "originalMimeType": "image/jpeg",
            "type": "IMAGE",
            "fileCreatedAt": "2023-01-01T00:00:00Z",
            "fileModifiedAt": "2023-01-01T00:00:00Z",
        }
        asset = Asset.from_dict(data)
        assert asset.id == "asset-1"
        assert asset.original_file_name == "photo.jpg"
        assert asset.original_mime_type == "image/jpeg"
        assert asset.visibility is None
        assert asset.live_photo_video_id is None
        assert asset.is_trashed is False

    def test_live_photo_fields(self):
        data = {
            "id": "asset-1",
            "originalFileName": "photo.jpg",
            "originalPath": "/uploads/photo.jpg",
            "type": "IMAGE",
            "fileCreatedAt": "2023-01-01T00:00:00Z",
            "fileModifiedAt": "2023-01-01T00:00:00Z",
            "visibility": "timeline",
            "livePhotoVideoId": "video-1",
            "isTrashed": True,
        }
        asset = Asset.from_dict(data)
        assert asset.visibility == "timeline"
        assert asset.live_photo_video_id == "video-1"
        assert asset.is_trashed is True

    def test_missing_optional_mime_type(self):
        data = {
            "id": "asset-2",
            "originalFileName": "photo.jpg",
            "originalPath": "/uploads/photo.jpg",
            "type": "IMAGE",
            "fileCreatedAt": "2023-01-01T00:00:00Z",
            "fileModifiedAt": "2023-01-01T00:00:00Z",
        }
        asset = Asset.from_dict(data)
        assert asset.original_mime_type is None

    def test_unexpected_types_still_parse(self):
        data = {
            "id": "asset-3",
            "originalFileName": 123,
            "originalPath": None,
            "originalMimeType": "image/jpeg",
            "type": "VIDEO",
            "fileCreatedAt": "2023-01-01T00:00:00Z",
            "fileModifiedAt": "2023-01-01T00:00:00Z",
        }
        asset = Asset.from_dict(data)
        assert asset.original_file_name == 123
        assert asset.original_path is None

    def test_owner_id_parsed(self):
        data = {
            "id": "asset-4",
            "originalFileName": "photo.jpg",
            "originalPath": "/uploads/photo.jpg",
            "type": "IMAGE",
            "fileCreatedAt": "2023-01-01T00:00:00Z",
            "fileModifiedAt": "2023-01-01T00:00:00Z",
            "ownerId": "user-42",
        }
        assert Asset.from_dict(data).owner_id == "user-42"

    def test_missing_owner_id_is_none(self):
        data = {
            "id": "asset-5",
            "originalFileName": "photo.jpg",
            "originalPath": "/uploads/photo.jpg",
            "type": "IMAGE",
            "fileCreatedAt": "2023-01-01T00:00:00Z",
            "fileModifiedAt": "2023-01-01T00:00:00Z",
        }
        assert Asset.from_dict(data).owner_id is None

    def test_library_id_parsed(self):
        data = {
            "id": "asset-6",
            "originalFileName": "photo.jpg",
            "originalPath": "/mnt/photos/photo.jpg",
            "type": "IMAGE",
            "fileCreatedAt": "2023-01-01T00:00:00Z",
            "fileModifiedAt": "2023-01-01T00:00:00Z",
            "libraryId": "lib-1",
        }
        assert Asset.from_dict(data).library_id == "lib-1"


class TestRequestWithRetry:
    @responses.activate
    def test_retries_on_429_with_backoff(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(responses.GET, "https://example.com/api/test", status=429)
        responses.add(responses.GET, "https://example.com/api/test", status=429)
        responses.add(responses.GET, "https://example.com/api/test", json={"ok": True})

        response = client._request_with_retry("GET", "https://example.com/api/test")
        assert response.status_code == 200
        assert len(responses.calls) == 3

    @responses.activate
    def test_retries_on_500(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(responses.GET, "https://example.com/api/test", status=500)
        responses.add(responses.GET, "https://example.com/api/test", json={"ok": True})

        response = client._request_with_retry("GET", "https://example.com/api/test")
        assert response.status_code == 200
        assert len(responses.calls) == 2

    @responses.activate
    def test_raises_on_401(self, client):
        responses.add(responses.GET, "https://example.com/api/test", status=401)
        with pytest.raises(RuntimeError, match="Authentication failed"):
            client._request_with_retry("GET", "https://example.com/api/test")

    @responses.activate
    def test_raises_on_403(self, client):
        responses.add(responses.GET, "https://example.com/api/test", status=403)
        with pytest.raises(RuntimeError, match="Forbidden"):
            client._request_with_retry("GET", "https://example.com/api/test")

    @responses.activate
    def test_no_retry_on_404(self, client):
        responses.add(responses.GET, "https://example.com/api/test", status=404)
        response = client._request_with_retry("GET", "https://example.com/api/test")
        assert response.status_code == 404
        assert len(responses.calls) == 1

    @responses.activate
    def test_request_exception_raises_after_retries(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.GET,
            "https://example.com/api/test",
            body=requests.RequestException("boom"),
        )
        responses.add(
            responses.GET,
            "https://example.com/api/test",
            body=requests.RequestException("boom"),
        )
        responses.add(
            responses.GET,
            "https://example.com/api/test",
            body=requests.RequestException("boom"),
        )
        with pytest.raises(RuntimeError, match="Request failed"):
            client._request_with_retry("GET", "https://example.com/api/test")


class TestRedirects:
    @responses.activate
    def test_same_host_redirect_keeps_api_key(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/old",
            status=302,
            headers={"Location": "/api/new"},
        )
        responses.add(
            responses.GET,
            "https://example.com/api/new",
            json={"ok": True},
        )
        response = client._request_with_retry("GET", "https://example.com/api/old")
        assert response.status_code == 200
        assert response.json() == {"ok": True}
        assert len(responses.calls) == 2
        assert responses.calls[1].request.headers["x-api-key"] == "test_key"

    @responses.activate
    def test_http_to_https_same_host_upgrade_is_followed(self, client):
        responses.add(
            responses.GET,
            "http://example.com/api/old",
            status=301,
            headers={"Location": "https://example.com/api/new"},
        )
        responses.add(
            responses.GET,
            "https://example.com/api/new",
            json={"ok": True},
        )
        response = client._request_with_retry("GET", "http://example.com/api/old")
        assert response.status_code == 200
        assert len(responses.calls) == 2

    @responses.activate
    def test_cross_host_redirect_is_refused_before_second_request(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/old",
            status=302,
            headers={"Location": "https://evil.example/api/new"},
        )
        responses.add(
            responses.GET,
            "https://evil.example/api/new",
            json={"stolen": True},
        )
        with pytest.raises(RuntimeError, match="different origin"):
            client._request_with_retry("GET", "https://example.com/api/old")
        assert len(responses.calls) == 1
        assert "evil.example" not in responses.calls[0].request.url

    @responses.activate
    def test_same_host_different_port_is_refused(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/old",
            status=302,
            headers={"Location": "https://example.com:8443/api/new"},
        )
        with pytest.raises(RuntimeError, match="different origin"):
            client._request_with_retry("GET", "https://example.com/api/old")
        assert len(responses.calls) == 1

    @responses.activate
    def test_https_downgrade_to_http_is_refused(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/old",
            status=302,
            headers={"Location": "http://example.com/api/new"},
        )
        with pytest.raises(RuntimeError, match="different origin"):
            client._request_with_retry("GET", "https://example.com/api/old")
        assert len(responses.calls) == 1

    @pytest.mark.parametrize(
        "location,expected",
        [
            ("/api/new", "https://example.com/api/new"),
            ("/api/new?existing=1", "https://example.com/api/new?existing=1"),
        ],
    )
    def test_redirect_drops_query_params_after_first_hop(self, location, expected):
        calls = []

        def send(method, url, **kwargs):
            calls.append((method, url, kwargs))
            response = requests.Response()
            response.url = url
            if len(calls) == 1:
                response.status_code = 302
                response.headers["Location"] = location
            else:
                response.status_code = 200
            response._content = b"{}"
            response._content_consumed = True
            return response

        response = ImmichClient._send_with_redirects(
            send,
            "GET",
            "https://example.com/api/old",
            headers={"x-api-key": "test_key"},
            timeout=(1, 1),
            verify=True,
            body={"params": {"size": "thumbnail"}},
        )
        assert response.status_code == 200
        assert calls[0][2]["params"] == {"size": "thumbnail"}
        assert "params" not in calls[1][2]
        assert calls[1][1] == expected

    @pytest.mark.parametrize(
        "location",
        [
            "https://evil\\@example.com/api/new",
            "https://user@example.com/api/new",
        ],
    )
    @responses.activate
    def test_redirect_with_backslash_or_userinfo_is_refused(self, client, location):
        responses.add(
            responses.GET,
            "https://example.com/api/old",
            status=302,
            headers={"Location": location},
        )
        with pytest.raises(RuntimeError, match="different origin"):
            client._request_with_retry("GET", "https://example.com/api/old")
        assert len(responses.calls) == 1

    @responses.activate
    def test_upload_cross_host_redirect_is_refused(self, client, tmp_path):
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            status=307,
            headers={"Location": "https://evil.example/api/assets"},
        )
        responses.add(
            responses.POST,
            "https://evil.example/api/assets",
            json={"id": "new-asset"},
            status=201,
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id is None
        assert "different origin" in error
        assert len(responses.calls) == 1

    @responses.activate
    def test_upload_same_host_redirect_is_followed(self, client, tmp_path):
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            status=307,
            headers={"Location": "/api/v2/assets"},
        )
        responses.add(
            responses.POST,
            "https://example.com/api/v2/assets",
            json={"id": "new-asset"},
            status=201,
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id == "new-asset"
        assert error is None
        assert len(responses.calls) == 2
        assert responses.calls[1].request.headers["x-api-key"] == "test_key"


SEARCH_URL = "https://example.com/api/search/metadata"


def _asset_dict(asset_id: str, asset_type: str = "IMAGE") -> dict:
    return {
        "id": asset_id,
        "originalFileName": f"{asset_id}.jpg",
        "originalPath": f"/p/{asset_id}.jpg",
        "originalMimeType": "image/jpeg",
        "type": asset_type,
        "fileCreatedAt": "2023-01-01T00:00:00Z",
        "fileModifiedAt": "2023-01-01T00:00:00Z",
    }


def _search_response(ids: list[str], next_cursor: str | None) -> dict:
    return {
        "assets": {
            "count": len(ids),
            "items": [_asset_dict(i) for i in ids],
            "nextCursor": next_cursor,
        }
    }


def _request_bodies() -> list[dict]:
    return [json.loads(call.request.body) for call in responses.calls]


class TestSearchAssets:
    @responses.activate
    def test_structured_body_shape(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        result = client.search_assets(size=100, asset_type="IMAGE")
        assert result.items == []
        assert result.next_cursor is None
        body = json.loads(responses.calls[0].request.body)
        assert body == {
            "filter": {
                "type": {"eq": "IMAGE"},
                "visibility": {"eq": "timeline"},
                "trashedAt": {"eq": None},
            },
            "orderBy": {"field": "fileCreatedAt", "direction": "desc"},
            "size": 100,
        }

    @responses.activate
    def test_never_sends_deprecated_flat_fields(self, client):
        # Immich rejects flat fields combined with filter/orderBy/cursor.
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(
            size=10,
            asset_type="VIDEO",
            cursor="abc",
            with_archived=True,
            with_deleted=True,
            original_filename="x",
            original_path="/p",
            taken_after="2023-01-01T00:00:00Z",
            taken_before="2023-12-31T23:59:59Z",
        )
        body = json.loads(responses.calls[0].request.body)
        assert set(body) == {"filter", "orderBy", "size", "cursor"}

    @responses.activate
    def test_cursor_sent_when_given(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(size=10, asset_type="IMAGE", cursor="next-1")
        body = json.loads(responses.calls[0].request.body)
        assert body["cursor"] == "next-1"

    @responses.activate
    def test_returns_next_cursor(self, client):
        responses.add(
            responses.POST, SEARCH_URL, json=_search_response(["a1"], "next-1")
        )
        result = client.search_assets(size=1, asset_type="IMAGE")
        assert [a.id for a in result.items] == ["a1"]
        assert result.next_cursor == "next-1"

    @responses.activate
    def test_date_filters_included_when_set(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(
            size=10,
            asset_type="VIDEO",
            taken_after="2023-01-01T00:00:00Z",
            taken_before="2023-12-31T23:59:59Z",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["takenAt"] == {
            "gte": "2023-01-01T00:00:00Z",
            "lte": "2023-12-31T23:59:59Z",
        }

    @responses.activate
    def test_single_date_bound(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(
            size=10, asset_type="VIDEO", taken_after="2023-01-01T00:00:00Z"
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["takenAt"] == {"gte": "2023-01-01T00:00:00Z"}

    @responses.activate
    def test_date_filters_omitted_when_none(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(size=10, asset_type="IMAGE")
        body = json.loads(responses.calls[0].request.body)
        assert "takenAt" not in body["filter"]

    @responses.activate
    def test_filename_and_path_filters_are_substring_matches(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(
            size=10,
            asset_type="IMAGE",
            original_filename="  x.jpg ",
            original_path="/uploads/x.jpg",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["originalFileName"] == {"like": "x.jpg"}
        assert body["filter"]["originalPath"] == {"like": "/uploads/x.jpg"}

    @responses.activate
    def test_blank_filename_is_ignored(self, client):
        # Immich rejects an empty "like"; the flat field trimmed it away.
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(size=10, asset_type="IMAGE", original_filename="   ")
        body = json.loads(responses.calls[0].request.body)
        assert "originalFileName" not in body["filter"]

    @responses.activate
    def test_with_deleted_drops_trash_filter(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(size=10, asset_type="IMAGE", with_deleted=True)
        body = json.loads(responses.calls[0].request.body)
        assert "trashedAt" not in body["filter"]

    @responses.activate
    def test_without_deleted_excludes_trashed(self, client):
        # The structured filter includes trashed assets unless told otherwise.
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(size=10, asset_type="IMAGE", with_deleted=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["trashedAt"] == {"eq": None}

    @responses.activate
    def test_with_archived_true_excludes_only_locked(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(size=10, asset_type="IMAGE", with_archived=True)
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["visibility"] == {"ne": "locked"}

    @responses.activate
    def test_with_archived_false_restricts_to_timeline(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.search_assets(size=10, asset_type="IMAGE", with_archived=False)
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["visibility"] == {"eq": "timeline"}

    @responses.activate
    def test_returns_asset_dataclasses(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a1"], None))
        result = client.search_assets(size=10, asset_type="IMAGE")
        assert len(result.items) == 1
        assert isinstance(result.items[0], Asset)
        assert result.items[0].id == "a1"

    @responses.activate
    def test_non_200_raises(self, client):
        responses.add(responses.POST, SEARCH_URL, status=500)
        with pytest.raises(RuntimeError, match="Search failed: HTTP 500"):
            client.search_assets(size=10, asset_type="IMAGE")

    @responses.activate
    def test_response_without_cursor_means_immich_too_old(self, client):
        # Before v3.2 Immich ignores the structured filter and answers with
        # an unfiltered page and no cursor; that must not be acted on.
        responses.add(
            responses.POST,
            SEARCH_URL,
            json={"assets": {"items": [_asset_dict("a1")], "nextPage": "2"}},
        )
        with pytest.raises(RuntimeError, match=r"Immich v3\.2\.0 or newer"):
            client.search_assets(size=10, asset_type="IMAGE")

    @responses.activate
    def test_null_assets_is_reported_as_missing_cursor(self, client):
        responses.add(responses.POST, SEARCH_URL, json={"assets": None})
        with pytest.raises(RuntimeError, match="did not return a search cursor"):
            client.search_assets(size=10, asset_type="IMAGE")


class TestSearchAllAssets:
    @responses.activate
    def test_follows_cursor_until_null(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 2)
        responses.add(
            responses.POST, SEARCH_URL, json=_search_response(["a1", "a2"], "c1")
        )
        responses.add(
            responses.POST, SEARCH_URL, json=_search_response(["a3", "a4"], "c2")
        )
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a5"], None))
        result = client.search_all_assets(asset_type="IMAGE", with_archived=True)
        assert [a.id for a in result] == ["a1", "a2", "a3", "a4", "a5"]
        bodies = _request_bodies()
        assert [b.get("cursor") for b in bodies] == [None, "c1", "c2"]
        # Every page carries the same filter and page size.
        assert all(b["filter"] == bodies[0]["filter"] for b in bodies)
        assert all(b["size"] == 2 for b in bodies)
        assert bodies[0]["filter"]["visibility"] == {"ne": "locked"}

    @responses.activate
    def test_full_last_page_ends_on_null_cursor(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 2)
        responses.add(
            responses.POST, SEARCH_URL, json=_search_response(["a1", "a2"], None)
        )
        result = client.search_all_assets(asset_type="IMAGE")
        assert [a.id for a in result] == ["a1", "a2"]
        assert len(responses.calls) == 1

    @responses.activate
    def test_empty_library(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        assert client.search_all_assets(asset_type="VIDEO") == []
        assert len(responses.calls) == 1

    @responses.activate
    def test_stops_when_a_page_repeats(self, client, monkeypatch, caplog):
        # An API that ignores the cursor keeps returning page 1 with a new
        # cursor every time. The loop must end instead of growing forever.
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 2)
        for n in range(5):
            responses.add(
                responses.POST,
                SEARCH_URL,
                json=_search_response(["a1", "a2"], f"c{n}"),
            )
        with caplog.at_level(logging.WARNING):
            result = client.search_all_assets(asset_type="IMAGE")
        assert [a.id for a in result] == ["a1", "a2"]
        assert len(responses.calls) == 2
        assert "all seen before" in caplog.text

    @responses.activate
    def test_partial_overlap_keeps_only_new_assets(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 2)
        responses.add(
            responses.POST, SEARCH_URL, json=_search_response(["a1", "a2"], "c1")
        )
        responses.add(
            responses.POST, SEARCH_URL, json=_search_response(["a2", "a3"], "c2")
        )
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        result = client.search_all_assets(asset_type="IMAGE")
        assert [a.id for a in result] == ["a1", "a2", "a3"]

    @responses.activate
    def test_short_page_with_cursor_keeps_going(self, client, monkeypatch):
        # nextCursor decides: a server that caps the page size below ours
        # must not truncate the result after the first page.
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 3)
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a1"], "c1"))
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a2"], "c2"))
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a3"], None))
        result = client.search_all_assets(asset_type="IMAGE")
        assert [a.id for a in result] == ["a1", "a2", "a3"]
        assert len(responses.calls) == 3

    @responses.activate
    def test_stops_on_empty_page_even_with_cursor(self, client, caplog):
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a1"], "c1"))
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], "c2"))
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a2"], None))
        with caplog.at_level(logging.WARNING):
            result = client.search_all_assets(asset_type="IMAGE")
        assert [a.id for a in result] == ["a1"]
        assert len(responses.calls) == 2
        assert "empty page with a next cursor" in caplog.text

    @responses.activate
    def test_stops_when_cursor_does_not_advance(self, client, monkeypatch, caplog):
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 1)
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a1"], "same"))
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a2"], "same"))
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a3"], "same"))
        with caplog.at_level(logging.WARNING):
            result = client.search_all_assets(asset_type="IMAGE")
        assert [a.id for a in result] == ["a1", "a2"]
        assert len(responses.calls) == 2
        assert "same cursor twice" in caplog.text

    @responses.activate
    def test_error_on_later_page_raises(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 1)
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a1"], "c1"))
        responses.add(responses.POST, SEARCH_URL, status=400)
        with pytest.raises(RuntimeError, match="Search failed: HTTP 400"):
            client.search_all_assets(asset_type="IMAGE")


class TestGetThumbnail:
    @responses.activate
    def test_happy_path(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1/thumbnail",
            body=b"\xff\xd8\xff\x00fake-jpeg",
            status=200,
            content_type="image/jpeg",
        )
        content, content_type, error = client.get_thumbnail("a1")
        assert content == b"\xff\xd8\xff\x00fake-jpeg"
        assert content_type == "image/jpeg"
        assert error is None
        assert responses.calls[0].request.params["size"] == "thumbnail"

    @responses.activate
    def test_non_200_returns_error(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1/thumbnail",
            status=404,
        )
        content, content_type, error = client.get_thumbnail("a1")
        assert content is None
        assert "HTTP 404" in error

    @pytest.mark.parametrize("asset_id", ["abc?bar=1", "abc#foo", "a/b", "a%2Fb"])
    @responses.activate
    def test_rejects_unsafe_asset_id(self, client, asset_id):
        with pytest.raises(ValueError, match="Unsafe asset ID"):
            client.get_thumbnail(asset_id)
        assert len(responses.calls) == 0

    @responses.activate
    def test_exception_returns_error(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1/thumbnail",
            body=requests.ConnectionError("refused"),
        )
        content, content_type, error = client.get_thumbnail("a1")
        assert content is None
        assert "refused" in error or "Request failed" in error


class TestDownloadOriginal:
    @responses.activate
    def test_streams_bytes_and_returns_size(self, client, tmp_path):
        self._add_asset(b"hello world")
        out_path = str(tmp_path / "downloaded.bin")
        size, error = client.download_original("a1", out_path)
        assert size == 11
        assert error is None
        with open(out_path, "rb") as f:
            assert f.read() == b"hello world"

    @staticmethod
    def _add_metadata(**metadata):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1",
            json={"id": "a1", **metadata},
            status=200,
        )

    @classmethod
    def _add_asset(cls, body: bytes, **metadata):
        cls._add_metadata(**metadata)
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1/original",
            body=body,
            status=200,
        )

    @responses.activate
    def test_matching_checksum_accepted(self, client, tmp_path):
        body = b"hello world"
        checksum = base64.b64encode(hashlib.sha1(body).digest()).decode()
        self._add_asset(body, checksum=checksum, libraryId=None)
        size, error = client.download_original("a1", str(tmp_path / "out.bin"))
        assert (size, error) == (11, None)

    @responses.activate
    def test_checksum_mismatch_returns_error(self, client, tmp_path):
        checksum = base64.b64encode(hashlib.sha1(b"other").digest()).decode()
        self._add_asset(b"hello world", checksum=checksum, libraryId=None)
        size, error = client.download_original("a1", str(tmp_path / "out.bin"))
        assert size == 0
        assert error.startswith("Checksum mismatch")

    @responses.activate
    def test_external_library_checksum_not_verified(self, client, tmp_path):
        # Immich stores sha1("path:<file path>") for external library assets.
        checksum = base64.b64encode(
            hashlib.sha1(b"path:/mnt/photos/photo.jpg").digest()
        ).decode()
        self._add_asset(b"hello world", checksum=checksum, libraryId="lib-1")
        size, error = client.download_original("a1", str(tmp_path / "out.bin"))
        assert (size, error) == (11, None)

    @responses.activate
    def test_404_returns_error_tuple(self, client, tmp_path):
        self._add_metadata()
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1/original",
            status=404,
        )
        out_path = str(tmp_path / "downloaded.bin")
        size, error = client.download_original("a1", out_path)
        assert size == 0
        assert "Download failed: HTTP 404" in error

    @responses.activate
    def test_500_returns_error_tuple(self, client, tmp_path):
        self._add_metadata()
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1/original",
            status=500,
        )
        out_path = str(tmp_path / "downloaded.bin")
        size, error = client.download_original("a1", out_path)
        assert size == 0
        assert "Download failed: HTTP 500" in error

    @responses.activate
    def test_failed_asset_lookup_aborts_download(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(responses.GET, "https://example.com/api/assets/a1", status=500)
        size, error = client.download_original("a1", str(tmp_path / "out.bin"))
        assert size == 0
        assert error == "Asset lookup failed: HTTP 500"
        assert all("/original" not in c.request.url for c in responses.calls)

    @responses.activate
    def test_asset_lookup_exception_aborts_download(
        self, client, tmp_path, monkeypatch
    ):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1",
            body=requests.ConnectionError("refused"),
        )
        size, error = client.download_original("a1", str(tmp_path / "out.bin"))
        assert size == 0
        assert error.startswith("Asset lookup failed")
        assert all("/original" not in c.request.url for c in responses.calls)


class TestUploadAsset:
    @responses.activate
    def test_happy_path_returns_id(self, client, tmp_path):
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            json={"id": "new-asset-1"},
            status=201,
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
            filename="upload.bin",
        )
        assert asset_id == "new-asset-1"
        assert error is None

    def _upload_duplicate(self, client, tmp_path, existing, restore_status=200):
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            json={"id": "old-1", "status": "duplicate"},
            status=200,
        )
        responses.add(responses.GET, "https://example.com/api/assets/old-1", **existing)
        responses.add(
            responses.POST,
            "https://example.com/api/trash/restore/assets",
            json={"count": 1},
            status=restore_status,
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")
        return client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )

    @responses.activate
    def test_trashed_duplicate_is_restored_before_use(self, client, tmp_path):
        result = self._upload_duplicate(
            client, tmp_path, {"json": {"id": "old-1", "isTrashed": True}}
        )

        assert result == ("old-1", None)
        assert json.loads(responses.calls[2].request.body) == {"ids": ["old-1"]}

    @responses.activate
    def test_live_duplicate_is_used_as_is(self, client, tmp_path):
        result = self._upload_duplicate(
            client, tmp_path, {"json": {"id": "old-1", "isTrashed": False}}
        )

        assert result == ("old-1", None)
        assert len(responses.calls) == 2

    @responses.activate
    def test_trashed_duplicate_that_cannot_be_restored_fails(self, client, tmp_path):
        result = self._upload_duplicate(
            client,
            tmp_path,
            {"json": {"id": "old-1", "isTrashed": True}},
            restore_status=400,
        )

        assert result == (None, "Restore from trash failed: HTTP 400")

    @responses.activate
    def test_unreadable_duplicate_fails(self, client, tmp_path):
        missing = self._upload_duplicate(client, tmp_path, {"status": 404})
        assert missing == (None, "Duplicate asset check failed: HTTP 404")

    @responses.activate
    def test_unreachable_duplicate_fails(self, client, tmp_path):
        result = self._upload_duplicate(
            client, tmp_path, {"body": requests.ConnectionError("down")}
        )

        assert result[0] is None
        assert result[1].startswith("Duplicate asset check failed: ")

    def test_uses_upload_timeout_not_default_timeout(self, tmp_path):
        client = ImmichClient(
            api_base="https://example.com/api/",
            api_key="test_key",
            timeout=(10, 300),
            upload_timeout=(60, 300),
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")

        with patch("app.services.immich_client.requests.request") as mock_request:
            mock_request.return_value.status_code = 201
            mock_request.return_value.json.return_value = {"id": "new-asset-1"}
            client.upload_asset(
                file_path=str(file_path),
                file_created_at="2023-01-01T00:00:00Z",
                file_modified_at="2023-01-01T00:00:00Z",
            )

        assert mock_request.call_args.kwargs["timeout"] == (60, 300)

    @responses.activate
    def test_retries_on_500(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(responses.POST, "https://example.com/api/assets", status=500)
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            json={"id": "new-asset-2"},
            status=201,
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id == "new-asset-2"
        assert error is None

    @responses.activate
    def test_error_extracts_json_message(self, client, tmp_path):
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            json={"message": "Bad request"},
            status=400,
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id is None
        assert "Bad request" in error

    @responses.activate
    def test_error_falls_back_to_text(self, client, tmp_path):
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            body="plain text error",
            status=400,
        )
        file_path = tmp_path / "upload.bin"
        file_path.write_bytes(b"data")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id is None
        assert "plain text error" in error


class TestCopyAssetData:
    @responses.activate
    def test_happy_path(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": True, "visibility": "timeline"},
        )
        responses.add(responses.PUT, "https://example.com/api/assets", status=204)
        responses.add(responses.PUT, "https://example.com/api/assets/copy", status=204)
        success, error = client.copy_asset_data("src", "dst")
        assert success is True
        assert error is None

        update_body = json.loads(responses.calls[1].request.body)
        assert update_body == {
            "ids": ["dst"],
            "isFavorite": True,
            "visibility": "timeline",
        }
        copy_body = json.loads(responses.calls[2].request.body)
        assert copy_body == {
            "sourceId": "src",
            "targetId": "dst",
            "albums": True,
            "stack": True,
            "favorite": False,
            "sharedLinks": False,
            "sidecar": False,
        }

    @responses.activate
    def test_live_photo_video_is_linked_to_the_target(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "livePhotoVideoId": "video-1"},
        )
        responses.add(responses.PUT, "https://example.com/api/assets/dst", json={})
        responses.add(responses.PUT, "https://example.com/api/assets/copy", status=204)

        assert client.copy_asset_data("src", "dst") == (True, None)
        assert json.loads(responses.calls[1].request.body) == {
            "livePhotoVideoId": "video-1"
        }

    @responses.activate
    def test_given_live_photo_video_replaces_the_source_one(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "livePhotoVideoId": "video-1"},
        )
        responses.add(responses.PUT, "https://example.com/api/assets/dst", json={})
        responses.add(responses.PUT, "https://example.com/api/assets/copy", status=204)

        result = client.copy_asset_data("src", "dst", live_photo_video_id="video-2")

        assert result == (True, None)
        assert json.loads(responses.calls[1].request.body) == {
            "livePhotoVideoId": "video-2"
        }

    @responses.activate
    def test_live_photo_link_failure_is_reported(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "livePhotoVideoId": "video-1"},
        )
        responses.add(responses.PUT, "https://example.com/api/assets/dst", status=400)

        success, error = client.copy_asset_data("src", "dst")
        assert success is False
        assert error == "Live photo link failed: HTTP 400"

    @responses.activate
    def test_live_photo_link_network_error_is_reported(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "livePhotoVideoId": "video-1"},
        )
        responses.add(
            responses.PUT,
            "https://example.com/api/assets/dst",
            body=requests.ConnectionError("down"),
        )

        success, error = client.copy_asset_data("src", "dst")
        assert success is False
        assert error.startswith("Live photo link failed: ")

    @responses.activate
    def test_rating_zero_sent_as_null(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False, "rating": 0},
        )
        responses.add(responses.PUT, "https://example.com/api/assets", status=204)
        responses.add(responses.PUT, "https://example.com/api/assets/copy", status=204)
        success, error = client.copy_asset_data("src", "dst")
        assert success is True
        update_body = json.loads(responses.calls[1].request.body)
        assert update_body["rating"] is None

    @responses.activate
    def test_rating_in_range_passed_through(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False, "rating": 4},
        )
        responses.add(responses.PUT, "https://example.com/api/assets", status=204)
        responses.add(responses.PUT, "https://example.com/api/assets/copy", status=204)
        success, error = client.copy_asset_data("src", "dst")
        assert success is True
        update_body = json.loads(responses.calls[1].request.body)
        assert update_body["rating"] == 4

    @responses.activate
    def test_source_not_found(self, client):
        responses.add(responses.GET, "https://example.com/api/assets/src", status=404)
        success, error = client.copy_asset_data("src", "dst")
        assert success is False
        assert "Source asset not found" in error

    @responses.activate
    def test_update_error(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False, "visibility": "timeline"},
        )
        responses.add(
            responses.PUT,
            "https://example.com/api/assets",
            json={"message": "Bad request"},
            status=400,
        )
        success, error = client.copy_asset_data("src", "dst")
        assert success is False
        assert "Bad request" in error


class TestDeleteAssets:
    @responses.activate
    def test_happy_path(self, client):
        responses.add(responses.DELETE, "https://example.com/api/assets", status=204)
        success, error = client.delete_assets(["a1", "a2"])
        assert success is True
        assert error is None

    @responses.activate
    def test_error_path(self, client):
        responses.add(responses.DELETE, "https://example.com/api/assets", status=500)
        success, error = client.delete_assets(["a1"])
        assert success is False
        assert "Delete failed: HTTP 500" in error

    @responses.activate
    def test_network_exception_returns_error(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.DELETE,
            "https://example.com/api/assets",
            body=requests.ConnectionError("boom"),
        )
        success, error = client.delete_assets(["a1"])
        assert success is False
        assert "boom" in error or "Request failed" in error


class TestTestConnection:
    @responses.activate
    def test_success(self, client):
        responses.add(
            responses.POST,
            "https://example.com/api/search/metadata",
            json={"assets": {"items": [], "nextCursor": None}},
        )
        ok, error = client.test_connection()
        assert ok is True
        assert error is None

    @responses.activate
    def test_failure(self, client):
        responses.add(
            responses.POST,
            "https://example.com/api/search/metadata",
            status=500,
        )
        ok, error = client.test_connection()
        assert ok is False
        assert "Search failed" in error


class TestGetAsset:
    @responses.activate
    def test_success(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1",
            json={"id": "a1"},
        )
        ok, error = client.get_asset("a1")
        assert ok is True
        assert error is None

    @responses.activate
    def test_not_found(self, client):
        responses.add(responses.GET, "https://example.com/api/assets/a1", status=404)
        ok, error = client.get_asset("a1")
        assert ok is False
        assert "HTTP 404" in error

    @responses.activate
    def test_exception(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1",
            body=requests.ConnectionError("dead"),
        )
        ok, error = client.get_asset("a1")
        assert ok is False
        assert "dead" in error or "Request failed" in error


class TestUploadAssetAuthErrors:
    @responses.activate
    def test_401_returns_auth_error(self, client, tmp_path):
        responses.add(responses.POST, "https://example.com/api/assets", status=401)
        file_path = tmp_path / "f.bin"
        file_path.write_bytes(b"x")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id is None
        assert "Authentication failed" in error

    @responses.activate
    def test_403_returns_permission_error(self, client, tmp_path):
        responses.add(responses.POST, "https://example.com/api/assets", status=403)
        file_path = tmp_path / "f.bin"
        file_path.write_bytes(b"x")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id is None
        assert "Forbidden" in error

    @responses.activate
    def test_network_error_exhausts_retries(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.POST,
            "https://example.com/api/assets",
            body=requests.ConnectionError("refused"),
        )
        file_path = tmp_path / "f.bin"
        file_path.write_bytes(b"x")
        asset_id, error = client.upload_asset(
            file_path=str(file_path),
            file_created_at="2023-01-01T00:00:00Z",
            file_modified_at="2023-01-01T00:00:00Z",
        )
        assert asset_id is None
        assert "Upload failed after retries" in error


class TestCopyAssetDataAlbums:
    @responses.activate
    def test_copy_endpoint_reports_json_error(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False},
        )
        responses.add(responses.PUT, "https://example.com/api/assets", status=204)
        responses.add(
            responses.PUT,
            "https://example.com/api/assets/copy",
            json={"message": "Bad request"},
            status=400,
        )
        ok, error = client.copy_asset_data("src", "dst")
        assert ok is False
        assert "Bad request" in error

    @responses.activate
    def test_copy_endpoint_falls_back_to_text(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False},
        )
        responses.add(responses.PUT, "https://example.com/api/assets", status=204)
        responses.add(
            responses.PUT,
            "https://example.com/api/assets/copy",
            body="plain text failure",
            status=500,
        )
        ok, error = client.copy_asset_data("src", "dst")
        assert ok is False
        assert "plain text failure" in error

    @responses.activate
    def test_update_error_falls_back_to_text(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False},
        )
        responses.add(
            responses.PUT,
            "https://example.com/api/assets",
            body="plain text failure",
            status=500,
        )
        ok, error = client.copy_asset_data("src", "dst")
        assert ok is False
        assert "plain text failure" in error

    @responses.activate
    def test_update_network_exception(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False},
        )
        responses.add(
            responses.PUT,
            "https://example.com/api/assets",
            body=requests.ConnectionError("update-boom"),
        )
        ok, error = client.copy_asset_data("src", "dst")
        assert ok is False
        assert "update-boom" in error or "Request failed" in error

    @responses.activate
    def test_copy_endpoint_network_exception(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.GET,
            "https://example.com/api/assets/src",
            json={"id": "src", "isFavorite": False},
        )
        responses.add(responses.PUT, "https://example.com/api/assets", status=204)
        responses.add(
            responses.PUT,
            "https://example.com/api/assets/copy",
            body=requests.ConnectionError("copy-boom"),
        )
        ok, error = client.copy_asset_data("src", "dst")
        assert ok is False
        assert "copy-boom" in error or "Album copy failed" in error


class TestDownloadOriginalException:
    @responses.activate
    def test_connection_error_returns_tuple(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1",
            json={"id": "a1"},
            status=200,
        )
        responses.add(
            responses.GET,
            "https://example.com/api/assets/a1/original",
            body=requests.ConnectionError("refused"),
        )
        size, error = client.download_original("a1", str(tmp_path / "out.bin"))
        assert size == 0
        assert "refused" in error or "Download failed" in error


class TestGetAlbumAssets:
    @responses.activate
    def test_filter_shape(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a1"], None))
        result = client.get_album_assets("album-1")
        assert [a.id for a in result] == ["a1"]
        body = json.loads(responses.calls[0].request.body)
        # Same defaults as a library search: timeline only, trashed excluded,
        # locked never touched.
        assert body["filter"] == {
            "albumIds": {"any": ["album-1"]},
            "visibility": {"eq": "timeline"},
            "trashedAt": {"eq": None},
        }
        assert body["size"] == 500

    @responses.activate
    def test_archived_deleted_and_filename_filters(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a1"], None))
        client.get_album_assets(
            "album-1",
            asset_type="IMAGE",
            with_archived=True,
            with_deleted=True,
            original_filename="  pic ",
            taken_after="2023-01-01T00:00:00Z",
            taken_before="2023-12-31T23:59:59Z",
        )
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"] == {
            "type": {"eq": "IMAGE"},
            "albumIds": {"any": ["album-1"]},
            "visibility": {"ne": "locked"},
            "originalFileName": {"like": "pic"},
            "takenAt": {
                "gte": "2023-01-01T00:00:00Z",
                "lte": "2023-12-31T23:59:59Z",
            },
        }

    @responses.activate
    def test_locked_assets_excluded_when_archived_included(self, client):
        responses.add(responses.POST, SEARCH_URL, json=_search_response([], None))
        client.get_album_assets("album-1", with_archived=True)
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["visibility"] == {"ne": "locked"}

    @responses.activate
    def test_follows_cursor_across_pages(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.SEARCH_PAGE_SIZE", 2)
        responses.add(
            responses.POST, SEARCH_URL, json=_search_response(["a1", "a2"], "c1")
        )
        responses.add(responses.POST, SEARCH_URL, json=_search_response(["a3"], None))
        result = client.get_album_assets("album-1")
        assert [a.id for a in result] == ["a1", "a2", "a3"]
        assert [b.get("cursor") for b in _request_bodies()] == [None, "c1"]

    @responses.activate
    def test_error_raises(self, client):
        responses.add(responses.POST, SEARCH_URL, status=404)
        with pytest.raises(RuntimeError, match="Failed to get album: HTTP 404"):
            client.get_album_assets("album-1")


class TestServerInfo:
    @responses.activate
    def test_happy_path(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/server/version",
            json={"major": 1, "minor": 2, "patch": 3},
        )
        info = client.server_info()
        assert info == {"major": 1, "minor": 2, "patch": 3}

    @responses.activate
    def test_non_200_returns_none(self, client):
        responses.add(
            responses.GET, "https://example.com/api/server/version", status=500
        )
        assert client.server_info() is None

    @responses.activate
    def test_exception_returns_none(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/server/version",
            body=requests.ConnectionError("refused"),
        )
        assert client.server_info() is None


class TestListAlbums:
    @responses.activate
    def test_happy_path(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/albums",
            json=[
                {
                    "id": "album-1",
                    "albumName": "Vacation",
                    "assetCount": 42,
                },
                {
                    "id": "album-2",
                    "albumName": "Screenshots",
                    "assetCount": 3,
                },
            ],
        )
        albums = client.list_albums()
        assert len(albums) == 2
        assert albums[0]["id"] == "album-1"
        assert albums[0]["album_name"] == "Vacation"
        assert albums[0]["asset_count"] == 42

    @responses.activate
    def test_empty_list(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/albums",
            json=[],
        )
        albums = client.list_albums()
        assert albums == []

    @responses.activate
    def test_error_raises(self, client):
        responses.add(responses.GET, "https://example.com/api/albums", status=500)
        with pytest.raises(RuntimeError, match="Failed to list albums: HTTP 500"):
            client.list_albums()


class TestGetCurrentUserId:
    @responses.activate
    def test_returns_id_and_caches(self, client):
        responses.add(
            responses.GET,
            "https://example.com/api/users/me",
            json={"id": "user-1", "email": "a@example.com"},
        )
        assert client.get_current_user_id() == "user-1"
        assert client.get_current_user_id() == "user-1"
        assert len(responses.calls) == 1

    @responses.activate
    def test_error_returns_none(self, client):
        responses.add(responses.GET, "https://example.com/api/users/me", status=500)
        assert client.get_current_user_id() is None

    @responses.activate
    def test_auth_error_returns_none(self, client):
        responses.add(responses.GET, "https://example.com/api/users/me", status=401)
        assert client.get_current_user_id() is None
