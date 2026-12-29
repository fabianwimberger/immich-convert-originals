"""Tests for the asset browsing API routes."""

import json
import logging

import pytest
import responses

from app.routes import assets as assets_route


@pytest.fixture(autouse=True)
def _clear_thumbnail_cache():
    assets_route._thumbnail_cache.clear()
    yield
    assets_route._thumbnail_cache.clear()


@pytest.fixture(autouse=True)
def _clear_cursor_cache():
    assets_route._page_cursors.clear()
    yield
    assets_route._page_cursors.clear()


SEARCH_URL = "https://immich.example.com/api/search/metadata"


def _page(ids: list[str], next_cursor: str | None) -> dict:
    return {
        "assets": {
            "items": [
                {
                    "id": i,
                    "originalFileName": f"{i}.jpg",
                    "originalPath": f"/p/{i}.jpg",
                    "originalMimeType": "image/jpeg",
                    "type": "IMAGE",
                    "fileCreatedAt": "2023-01-01T00:00:00Z",
                    "fileModifiedAt": "2023-01-01T00:00:00Z",
                }
                for i in ids
            ],
            "nextCursor": next_cursor,
        }
    }


def _sent_cursors() -> list[str | None]:
    return [
        json.loads(c.request.body).get("cursor")
        for c in responses.calls
        if c.request.url == SEARCH_URL
    ]


async def _configure_connection(client):
    await client.put(
        "/api/settings",
        json={
            "immich_api_base": "https://immich.example.com/api/",
            "immich_api_key": "key",
        },
    )


class TestListAssetsUnconfigured:
    async def test_returns_424_when_not_configured(self, client):
        resp = await client.get("/api/assets")
        assert resp.status_code == 424


class TestListAssets:
    @responses.activate
    async def test_search_path(self, client):
        await _configure_connection(client)
        responses.add(
            responses.POST,
            "https://immich.example.com/api/search/metadata",
            json={
                "assets": {
                    "items": [
                        {
                            "id": "a1",
                            "originalFileName": "photo.jxl",
                            "originalPath": "/p/photo.jxl",
                            "originalMimeType": "image/jxl",
                            "type": "IMAGE",
                            "fileCreatedAt": "2023-01-01T00:00:00Z",
                            "fileModifiedAt": "2023-01-01T00:00:00Z",
                        },
                        {
                            "id": "a2",
                            "originalFileName": "photo.jpg",
                            "originalPath": "/p/photo.jpg",
                            "originalMimeType": "image/jpeg",
                            "type": "IMAGE",
                            "fileCreatedAt": "2023-01-01T00:00:00Z",
                            "fileModifiedAt": "2023-01-01T00:00:00Z",
                        },
                    ],
                    "nextCursor": None,
                }
            },
        )
        resp = await client.get("/api/assets", params={"asset_type": "IMAGE"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["page"] == 1
        assert len(data["items"]) == 2
        assert data["items"][0]["already_jxl"] is True
        assert data["items"][1]["already_jxl"] is False

    @responses.activate
    async def test_album_path_filters_by_type_and_paginates(self, client):
        await _configure_connection(client)
        responses.add(
            responses.POST,
            "https://immich.example.com/api/search/metadata",
            json={
                "assets": {
                    "items": [
                        {
                            "id": f"a{i}",
                            "originalFileName": f"f{i}.jpg",
                            "originalPath": f"/p/f{i}.jpg",
                            "originalMimeType": "image/jpeg",
                            "type": "IMAGE",
                            "fileCreatedAt": "2023-01-01T00:00:00Z",
                            "fileModifiedAt": "2023-01-01T00:00:00Z",
                        }
                        for i in range(3)
                    ],
                    "nextCursor": None,
                }
            },
        )
        responses.add(
            responses.POST,
            "https://immich.example.com/api/search/metadata",
            json={"assets": {"items": [], "nextCursor": None}},
        )
        resp = await client.get(
            "/api/assets",
            params={"asset_type": "IMAGE", "album_id": "album-1", "size": 2},
        )
        data = resp.json()
        assert len(data["items"]) == 2
        assert data["has_more"] is True
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"] == {
            "type": {"eq": "IMAGE"},
            "albumIds": {"any": ["album-1"]},
            "visibility": {"eq": "timeline"},
            "trashedAt": {"eq": None},
        }

    @responses.activate
    async def test_album_path_applies_archived_deleted_and_filename_filters(
        self, client
    ):
        await _configure_connection(client)
        responses.add(
            responses.POST,
            SEARCH_URL,
            json=_page(["a1"], None),
        )
        resp = await client.get(
            "/api/assets",
            params={
                "asset_type": "IMAGE",
                "album_id": "album-1",
                "include_archived": "true",
                "include_deleted": "true",
                "original_filename": "holiday",
                "taken_after": "2023-01-01T00:00:00Z",
                "taken_before": "2023-12-31T23:59:59Z",
            },
        )
        assert resp.status_code == 200
        assert [i["id"] for i in resp.json()["items"]] == ["a1"]
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"] == {
            "type": {"eq": "IMAGE"},
            "albumIds": {"any": ["album-1"]},
            "visibility": {"ne": "locked"},
            "originalFileName": {"like": "holiday"},
            "takenAt": {
                "gte": "2023-01-01T00:00:00Z",
                "lte": "2023-12-31T23:59:59Z",
            },
        }

    @responses.activate
    @pytest.mark.parametrize("album_id", [None, "album-1"])
    async def test_date_filters_are_left_to_immich(self, client, album_id):
        await _configure_connection(client)
        items = [
            {
                "id": "tz-offset",
                "originalFileName": "a.jpg",
                "originalPath": "/p/a.jpg",
                "originalMimeType": "image/jpeg",
                "type": "IMAGE",
                # Same instant as 2023-06-01T01:30:00Z, but lexically earlier
                # than the taken_after string.
                "fileCreatedAt": "2023-06-01T01:30:00+02:00",
                "fileModifiedAt": "2023-01-01T00:00:00Z",
            },
            {
                "id": "exif-differs",
                "originalFileName": "b.jpg",
                "originalPath": "/p/b.jpg",
                "originalMimeType": "image/jpeg",
                "type": "IMAGE",
                # Immich used EXIF takenAt inside the range; fileCreatedAt is
                # outside it and must not be re-filtered here.
                "fileCreatedAt": "2023-07-02T00:00:00Z",
                "fileModifiedAt": "2023-01-01T00:00:00Z",
            },
            {
                "id": "date-only",
                "originalFileName": "c.jpg",
                "originalPath": "/p/c.jpg",
                "originalMimeType": "image/jpeg",
                "type": "IMAGE",
                "fileCreatedAt": "2023-06-15",
                "fileModifiedAt": "2023-01-01T00:00:00Z",
            },
            {
                "id": "locked",
                "originalFileName": "d.jpg",
                "originalPath": "/p/d.jpg",
                "originalMimeType": "image/jpeg",
                "type": "IMAGE",
                "fileCreatedAt": "2023-06-15T00:00:00Z",
                "fileModifiedAt": "2023-01-01T00:00:00Z",
                "visibility": "locked",
            },
        ]
        responses.add(
            responses.POST,
            SEARCH_URL,
            json={"assets": {"items": items, "nextCursor": None}},
        )
        params = {
            "asset_type": "IMAGE",
            "taken_after": "2023-06-01T00:00:00.000Z",
            "taken_before": "2023-06-30T23:59:59.000Z",
        }
        if album_id:
            params["album_id"] = album_id
        resp = await client.get("/api/assets", params=params)
        assert resp.status_code == 200
        assert [i["id"] for i in resp.json()["items"]] == [
            "tz-offset",
            "exif-differs",
            "date-only",
        ]
        body = json.loads(responses.calls[0].request.body)
        assert body["filter"]["takenAt"] == {
            "gte": "2023-06-01T00:00:00.000Z",
            "lte": "2023-06-30T23:59:59.000Z",
        }
        assert body["filter"]["visibility"] == {"eq": "timeline"}
        if album_id:
            assert body["filter"]["albumIds"] == {"any": [album_id]}

    @responses.activate
    async def test_has_more_follows_next_cursor(self, client):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1", "a2"], None))
        resp = await client.get(
            "/api/assets", params={"asset_type": "IMAGE", "size": 2}
        )
        data = resp.json()
        # A full page is not proof of a next page any more.
        assert [i["id"] for i in data["items"]] == ["a1", "a2"]
        assert data["has_more"] is False

    @responses.activate
    async def test_next_and_previous_reuse_page_cursors(self, client):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1", "a2"], "c2"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3", "a4"], "c3"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a5"], None))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3", "a4"], "c3"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1", "a2"], "c2"))
        params = {"asset_type": "IMAGE", "size": 2}

        pages = []
        for page in (1, 2, 3, 2, 1):
            resp = await client.get("/api/assets", params={**params, "page": page})
            pages.append(resp.json())

        assert [[i["id"] for i in p["items"]] for p in pages] == [
            ["a1", "a2"],
            ["a3", "a4"],
            ["a5"],
            ["a3", "a4"],
            ["a1", "a2"],
        ]
        assert [p["has_more"] for p in pages] == [True, True, False, True, True]
        assert [p["page"] for p in pages] == [1, 2, 3, 2, 1]
        # One search per page view; going back reuses page 2's cursor, and
        # back on page 1 the search starts without one.
        assert _sent_cursors() == [None, "c2", "c3", "c2", None]

    @responses.activate
    async def test_jumping_ahead_walks_from_nearest_known_page(self, client):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1", "a2"], "c2"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3", "a4"], "c3"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a5", "a6"], "c4"))
        resp = await client.get(
            "/api/assets", params={"asset_type": "IMAGE", "size": 2, "page": 3}
        )
        data = resp.json()
        assert [i["id"] for i in data["items"]] == ["a5", "a6"]
        assert data["has_more"] is True
        assert _sent_cursors() == [None, "c2", "c3"]

    @responses.activate
    async def test_page_past_the_end_is_empty(self, client):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1"], None))
        resp = await client.get(
            "/api/assets", params={"asset_type": "IMAGE", "size": 2, "page": 4}
        )
        data = resp.json()
        assert data["items"] == []
        assert data["has_more"] is False
        assert len(responses.calls) == 1

    @responses.activate
    async def test_cursors_are_kept_per_query(self, client):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1"], "image-c2"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["v1"], "video-c2"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["v2"], None))
        await client.get("/api/assets", params={"asset_type": "IMAGE", "size": 1})
        # Page 2 of another filter must not start at the image cursor.
        resp = await client.get(
            "/api/assets", params={"asset_type": "VIDEO", "size": 1, "page": 2}
        )
        assert [i["id"] for i in resp.json()["items"]] == ["v2"]
        assert _sent_cursors() == [None, None, "video-c2"]

    @responses.activate
    async def test_cursors_are_kept_per_api_key(self, client):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1"], "key-a-c2"))
        await client.get("/api/assets", params={"asset_type": "IMAGE", "size": 1})
        # Same server, another account.
        await client.put("/api/settings", json={"immich_api_key": "other-key"})
        responses.add(responses.POST, SEARCH_URL, json=_page(["b1"], "key-b-c2"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["b2"], None))
        resp = await client.get(
            "/api/assets", params={"asset_type": "IMAGE", "size": 1, "page": 2}
        )
        assert [i["id"] for i in resp.json()["items"]] == ["b2"]
        # Page 2 of the other account walks from its own page 1.
        assert _sent_cursors() == [None, None, "key-b-c2"]

    async def test_cursor_cache_drops_oldest_query(self, monkeypatch):
        monkeypatch.setattr(assets_route, "_CURSOR_CACHE_QUERIES", 2)
        for n in range(3):
            assets_route._remember_cursor(("q", n), 2, f"c{n}")
        assert ("q", 0) not in assets_route._page_cursors
        assert assets_route._start_point(("q", 2), 5) == (2, "c2")
        assert assets_route._start_point(("q", 0), 5) == (1, None)

    def test_cursor_cache_caps_pages_per_query(self, monkeypatch):
        monkeypatch.setattr(assets_route, "_CURSOR_CACHE_PAGES", 2)
        for page in (2, 3, 4):
            assets_route._remember_cursor(("q",), page, f"c{page}")
        cursors = assets_route._page_cursors[("q",)]
        assert dict(cursors) == {3: "c3", 4: "c4"}
        assert assets_route._start_point(("q",), 4) == (4, "c4")
        assert assets_route._start_point(("q",), 2) == (1, None)

    @responses.activate
    async def test_refreshing_page_one_drops_stale_later_cursors(self, client):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1", "a2"], "c2-old"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3", "a4"], "c3"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a5", "a6"], "c4"))
        params = {"asset_type": "IMAGE", "size": 2}
        for page in (1, 2, 3):
            resp = await client.get("/api/assets", params={**params, "page": page})
            assert resp.status_code == 200

        responses.add(responses.POST, SEARCH_URL, json=_page(["a1", "a2"], "c2-new"))
        resp = await client.get("/api/assets", params={**params, "page": 1})
        assert resp.status_code == 200
        cursors = list(assets_route._page_cursors.values())
        assert len(cursors) == 1
        assert dict(cursors[0]) == {2: "c2-new"}

        # A direct page 3 request now rebuilds from the fresh page 2 cursor.
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3", "a4"], "c3-new"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a5"], None))
        resp = await client.get("/api/assets", params={**params, "page": 3})
        assert [i["id"] for i in resp.json()["items"]] == ["a5"]
        assert _sent_cursors()[-2:] == ["c2-new", "c3-new"]

    def test_forget_cursors_after_removes_empty_query(self):
        assets_route._remember_cursor(("q",), 2, "c2")
        assets_route._forget_cursors_after(("q",), 1)
        assert ("q",) not in assets_route._page_cursors

    async def test_page_above_limit_rejected(self, client):
        await _configure_connection(client)
        resp = await client.get(
            "/api/assets",
            params={"page": assets_route._MAX_BROWSE_PAGE + 1},
        )
        assert resp.status_code == 422

    @responses.activate
    async def test_walk_stops_on_repeating_cursor(self, client, caplog):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1"], "c1"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a2"], "c1"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3"], None))
        with caplog.at_level(logging.WARNING):
            resp = await client.get(
                "/api/assets",
                params={"asset_type": "IMAGE", "size": 1, "page": 3},
            )
        assert resp.status_code == 200
        assert resp.json()["items"] == []
        assert resp.json()["has_more"] is False
        assert len(responses.calls) == 2
        assert "cursor that did not advance" in caplog.text

    @responses.activate
    async def test_walk_stops_on_empty_page_with_cursor(self, client, caplog):
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1"], "c1"))
        responses.add(responses.POST, SEARCH_URL, json=_page([], "c2"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3"], None))
        with caplog.at_level(logging.WARNING):
            resp = await client.get(
                "/api/assets",
                params={"asset_type": "IMAGE", "size": 1, "page": 3},
            )
        assert resp.status_code == 200
        assert resp.json()["items"] == []
        assert resp.json()["has_more"] is False
        assert len(responses.calls) == 2
        assert "empty page with a next cursor" in caplog.text

    @responses.activate
    async def test_walk_stops_after_hop_limit(self, client, monkeypatch, caplog):
        monkeypatch.setattr(assets_route, "_MAX_BROWSE_HOPS", 1)
        await _configure_connection(client)
        responses.add(responses.POST, SEARCH_URL, json=_page(["a1"], "c1"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a2"], "c2"))
        responses.add(responses.POST, SEARCH_URL, json=_page(["a3"], None))
        with caplog.at_level(logging.WARNING):
            resp = await client.get(
                "/api/assets",
                params={"asset_type": "IMAGE", "size": 1, "page": 3},
            )
        assert resp.status_code == 200
        assert resp.json()["items"] == []
        assert resp.json()["has_more"] is False
        assert len(responses.calls) == 2
        assert "after 2 hops" in caplog.text

    @responses.activate
    async def test_upstream_error_returns_502(self, client, monkeypatch):
        monkeypatch.setattr("app.services.immich_client.time.sleep", lambda s: None)
        await _configure_connection(client)
        responses.add(
            responses.POST,
            "https://immich.example.com/api/search/metadata",
            status=500,
        )
        resp = await client.get("/api/assets")
        assert resp.status_code == 502


class TestThumbnail:
    @responses.activate
    async def test_proxies_image_bytes(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            body=b"fake-image-bytes",
            content_type="image/jpeg",
        )
        resp = await client.get("/api/assets/a1/thumbnail")
        assert resp.status_code == 200
        assert resp.content == b"fake-image-bytes"
        assert resp.headers["content-type"] == "image/jpeg"
        assert resp.headers["cache-control"] == "private, max-age=86400"
        assert resp.headers["x-content-type-options"] == "nosniff"

    @responses.activate
    async def test_second_request_served_from_cache(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            body=b"fake-image-bytes",
            content_type="image/jpeg",
        )
        first = await client.get("/api/assets/a1/thumbnail")
        assert first.status_code == 200
        assert len(responses.calls) == 1
        second = await client.get("/api/assets/a1/thumbnail")
        assert second.status_code == 200
        assert second.content == b"fake-image-bytes"
        assert len(responses.calls) == 1

    @responses.activate
    async def test_evicts_least_recently_used(self, client, monkeypatch):
        await _configure_connection(client)
        monkeypatch.setattr(assets_route, "_THUMBNAIL_CACHE_SIZE", 2)
        for asset_id in ("a1", "a2", "a3"):
            responses.add(
                responses.GET,
                f"https://immich.example.com/api/assets/{asset_id}/thumbnail",
                body=asset_id.encode(),
                content_type="image/jpeg",
            )
            resp = await client.get(f"/api/assets/{asset_id}/thumbnail")
            assert resp.status_code == 200
        assert {key[-1] for key in assets_route._thumbnail_cache} == {"a2", "a3"}

    @responses.activate
    async def test_missing_content_type_falls_back_to_octet_stream(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            body=b"fake-image-bytes",
            content_type="",
        )
        resp = await client.get("/api/assets/a1/thumbnail")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/octet-stream"
        assert resp.headers["x-content-type-options"] == "nosniff"

    @responses.activate
    async def test_unsafe_upstream_content_type_rejected(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            body=b"<script>alert(1)</script>",
            content_type="text/html",
        )
        resp = await client.get("/api/assets/a1/thumbnail")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/octet-stream"
        assert resp.headers["x-content-type-options"] == "nosniff"

    @responses.activate
    async def test_cache_is_scoped_to_the_configured_server(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            body=b"old-server",
            content_type="image/jpeg",
        )
        responses.add(
            responses.GET,
            "https://other.example.com/api/assets/a1/thumbnail",
            body=b"new-server",
            content_type="image/png",
        )
        first = await client.get("/api/assets/a1/thumbnail")
        assert first.content == b"old-server"

        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://other.example.com/api/",
                "immich_api_key": "key",
            },
        )
        second = await client.get("/api/assets/a1/thumbnail")
        assert second.content == b"new-server"
        assert second.headers["content-type"] == "image/png"
        assert len(responses.calls) == 2
        assert len(assets_route._thumbnail_cache) == 2

    @responses.activate
    @pytest.mark.parametrize(
        "asset_id_path",
        ["abc%3Fbar=1", "abc%23foo", "abc%2Fdef"],
    )
    async def test_invalid_asset_id_never_reaches_upstream(self, client, asset_id_path):
        await _configure_connection(client)
        resp = await client.get(f"/api/assets/{asset_id_path}/thumbnail")
        assert resp.status_code in (400, 404)
        assert len(responses.calls) == 0

    @responses.activate
    async def test_uuid_style_asset_id_is_proxied(self, client):
        await _configure_connection(client)
        asset_id = "a1b2c3d4-e5f6-4789-abcd-0123456789ab"
        responses.add(
            responses.GET,
            f"https://immich.example.com/api/assets/{asset_id}/thumbnail",
            body=b"fake-image-bytes",
            content_type="image/jpeg",
        )
        resp = await client.get(f"/api/assets/{asset_id}/thumbnail")
        assert resp.status_code == 200
        assert resp.content == b"fake-image-bytes"
        assert len(responses.calls) == 1
        assert responses.calls[0].request.url.startswith(
            f"https://immich.example.com/api/assets/{asset_id}/thumbnail?"
        )

    @responses.activate
    async def test_cache_is_scoped_to_the_configured_api_key(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            body=b"old-account",
            content_type="image/jpeg",
        )
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            body=b"new-account",
            content_type="image/png",
        )
        first = await client.get("/api/assets/a1/thumbnail")
        assert first.content == b"old-account"

        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://immich.example.com/api/",
                "immich_api_key": "other-key",
            },
        )
        second = await client.get("/api/assets/a1/thumbnail")
        assert second.content == b"new-account"
        assert second.headers["content-type"] == "image/png"
        assert len(responses.calls) == 2
        assert len(assets_route._thumbnail_cache) == 2

    @responses.activate
    async def test_upstream_failure_returns_502(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/assets/a1/thumbnail",
            status=404,
        )
        resp = await client.get("/api/assets/a1/thumbnail")
        assert resp.status_code == 502


class TestListAlbums:
    @responses.activate
    async def test_happy_path(self, client):
        await _configure_connection(client)
        responses.add(
            responses.GET,
            "https://immich.example.com/api/albums",
            json=[{"id": "album-1", "albumName": "Vacation", "assetCount": 12}],
        )
        resp = await client.get("/api/albums")
        assert resp.status_code == 200
        data = resp.json()
        assert data["items"] == [
            {"id": "album-1", "album_name": "Vacation", "asset_count": 12}
        ]

    async def test_returns_424_when_not_configured(self, client):
        resp = await client.get("/api/albums")
        assert resp.status_code == 424
