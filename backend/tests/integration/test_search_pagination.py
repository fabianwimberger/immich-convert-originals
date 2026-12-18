"""Cursor-based search against a real Immich instance: paging with a tiny
page size has to return exactly what a single large page returns, through
the client, the album lookup and the Browse route alike."""

import struct
import uuid
import zlib
from pathlib import Path

import pytest
import requests

from app.services import immich_client as immich_client_mod

from .conftest import ADMIN_EMAIL, ADMIN_PASSWORD
from .seeder import _update_assets
from .test_end_to_end import _get_asset_detail

pytestmark = pytest.mark.integration


def _unique_png(path: Path) -> None:
    """A 1x1 PNG whose pixel differs per call, so Immich's checksum
    deduplication never folds it into an existing asset."""
    pixel = uuid.uuid4().bytes[:3]

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" + pixel)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def _ids(assets) -> list[str]:
    return [a.id for a in assets]


def _upload_unique(admin_client, tmp_path: Path, name: str, created_at: str) -> str:
    png = tmp_path / name
    _unique_png(png)
    asset_id, error = admin_client.upload_asset(
        file_path=str(png),
        file_created_at=created_at,
        file_modified_at=created_at,
        filename=name,
    )
    assert error is None and asset_id
    return asset_id


def _day(date: str) -> dict[str, str]:
    """Search filters for one day, so each test only sees its own asset."""
    return {
        "asset_type": "IMAGE",
        "taken_after": f"{date}T00:00:00.000Z",
        "taken_before": f"{date}T23:59:59.999Z",
    }


def _elevated_session(api_base: str) -> dict[str, str]:
    """Log in as the admin and unlock the session with a PIN, which Immich
    requires before it lets anyone move assets into the locked folder."""
    login = requests.post(
        f"{api_base}auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        timeout=10,
    )
    login.raise_for_status()
    headers = {"Authorization": f"Bearer {login.json()['accessToken']}"}
    pin = {"pinCode": "123456"}
    # 400 when a previous session in this stack already set the PIN.
    setup = requests.post(
        f"{api_base}auth/pin-code", json=pin, headers=headers, timeout=10
    )
    assert setup.status_code in (200, 201, 204, 400), setup.text
    unlock = requests.post(
        f"{api_base}auth/session/unlock", json=pin, headers=headers, timeout=10
    )
    assert unlock.status_code in (200, 201, 204), unlock.text
    return headers


class TestSearchPagination:
    def test_small_pages_match_one_large_page(
        self, admin_client, seeded_library, monkeypatch
    ):
        for asset_type in ("IMAGE", "VIDEO"):
            for with_archived in (False, True):
                filters = {"asset_type": asset_type, "with_archived": with_archived}
                monkeypatch.setattr(immich_client_mod, "SEARCH_PAGE_SIZE", 1000)
                single = admin_client.search_all_assets(**filters)
                monkeypatch.setattr(immich_client_mod, "SEARCH_PAGE_SIZE", 2)
                paged = admin_client.search_all_assets(**filters)

                assert _ids(paged) == _ids(single), filters
                assert len(paged) > 2, f"need several pages for {filters}"
                assert len(set(_ids(paged))) == len(paged)
                assert all(a.type == asset_type for a in paged)

    def test_archived_only_with_archived(self, admin_client, seeded_library, tmp_path):
        asset_id = _upload_unique(
            admin_client, tmp_path, "archive-me.png", "2001-04-05T06:07:08.000Z"
        )
        _update_assets(
            admin_client.api_base,
            admin_client.api_key,
            [asset_id],
            visibility="archive",
        )
        day = _day("2001-04-05")
        assert asset_id not in _ids(admin_client.search_all_assets(**day))
        assert asset_id in _ids(
            admin_client.search_all_assets(**day, with_archived=True)
        )

    def test_locked_never_returned(self, admin_client, seeded_library, tmp_path):
        asset_id = _upload_unique(
            admin_client, tmp_path, "lock-me.png", "2001-05-06T07:08:09.000Z"
        )
        headers = _elevated_session(admin_client.api_base)
        moved = requests.put(
            f"{admin_client.api_base}assets",
            json={"ids": [asset_id], "visibility": "locked"},
            headers=headers,
            timeout=10,
        )
        assert moved.status_code in (200, 204), moved.text
        detail = requests.get(
            f"{admin_client.api_base}assets/{asset_id}", headers=headers, timeout=10
        )
        assert detail.json()["visibility"] == "locked"

        day = _day("2001-05-06")
        for options in (
            {},
            {"with_archived": True},
            {"with_archived": True, "with_deleted": True},
        ):
            found = _ids(admin_client.search_all_assets(**day, **options))
            assert asset_id not in found, options

    def test_trashed_only_with_deleted(self, admin_client, seeded_library, tmp_path):
        asset_id = _upload_unique(
            admin_client, tmp_path, "trash-me.png", "2001-02-03T04:05:06.000Z"
        )
        ok, error = admin_client.delete_assets([asset_id])
        assert ok, error
        assert _get_asset_detail(admin_client, asset_id)["isTrashed"] is True

        day = _day("2001-02-03")
        assert asset_id not in _ids(admin_client.search_all_assets(**day))
        assert asset_id in _ids(
            admin_client.search_all_assets(**day, with_deleted=True)
        )

    def test_filename_filter_is_substring(self, admin_client, tmp_path):
        target_id = _upload_unique(
            admin_client,
            tmp_path,
            "middle-substring-check.png",
            "2002-03-04T05:06:07.000Z",
        )
        # "le-sub" is in the middle of the filename, not at the start.
        found = admin_client.search_all_assets(
            original_filename="le-sub", **_day("2002-03-04")
        )
        assert _ids(found) == [target_id]

    def test_album_assets_across_pages(self, admin_client, seeded_library, monkeypatch):
        album_id = seeded_library["albums"]["vacation"]
        monkeypatch.setattr(immich_client_mod, "SEARCH_PAGE_SIZE", 1000)
        single = admin_client.get_album_assets(album_id)
        monkeypatch.setattr(immich_client_mod, "SEARCH_PAGE_SIZE", 1)
        paged = admin_client.get_album_assets(album_id)
        assert len(single) >= 2
        assert _ids(paged) == _ids(single)

    async def test_browse_pages_cover_the_library(
        self, gui_client, admin_client, seeded_library
    ):
        expected = _ids(
            admin_client.search_all_assets(asset_type="IMAGE", with_archived=True)
        )
        params = {"asset_type": "IMAGE", "size": 2, "include_archived": True}

        seen: list[str] = []
        page = 1
        while True:
            resp = await gui_client.get("/api/assets", params={**params, "page": page})
            assert resp.status_code == 200
            data = resp.json()
            assert data["page"] == page
            seen.extend(item["id"] for item in data["items"])
            if not data["has_more"]:
                break
            page += 1
            assert page < 100, "Browse paging did not end"

        assert page > 1
        assert seen == expected

        # Going back a page returns the same assets as before.
        back = await gui_client.get("/api/assets", params={**params, "page": 1})
        assert [i["id"] for i in back.json()["items"]] == expected[:2]
