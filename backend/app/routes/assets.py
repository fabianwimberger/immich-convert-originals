"""Asset browsing: search/filter/paginate the Immich library, thumbnail proxy."""

import asyncio
import hashlib
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.dependencies import get_immich_client
from app.models.schemas import AssetItem, AssetListResponse
from app.security import validate_asset_id
from app.services.immich_client import Asset, ImmichClient

from collections import OrderedDict
from threading import Lock

logger = logging.getLogger(__name__)

router = APIRouter()


def _already_jxl(asset: Asset) -> bool:
    if asset.type != "IMAGE":
        return False
    mime = (asset.original_mime_type or "").lower()
    if mime == "image/jxl":
        return True
    return asset.original_file_name.lower().endswith(".jxl")


def _to_item(asset: Asset) -> AssetItem:
    return AssetItem(
        id=asset.id,
        original_file_name=asset.original_file_name,
        original_path=asset.original_path,
        original_mime_type=asset.original_mime_type,
        type=asset.type,
        file_created_at=asset.file_created_at,
        file_modified_at=asset.file_modified_at,
        already_jxl=_already_jxl(asset),
    )


# Thumbnails are stable per asset id and tiny (~4 KB): keep recent ones in
# memory so paging back or re-browsing never re-hits Immich. The cache key
# includes the server origin, TLS mode and API key so changing settings never
# serves a thumbnail from another Immich server or account.
_ThumbnailKey = tuple[str, str, bool, str]
_THUMBNAIL_CACHE_SIZE = 5000
_thumbnail_cache: OrderedDict[_ThumbnailKey, tuple[bytes, str]] = OrderedDict()
_thumbnail_cache_lock = Lock()

_SAFE_IMAGE_CONTENT_TYPES = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/gif",
        "image/avif",
        "image/heic",
        "image/heif",
        "image/jxl",
        "image/bmp",
        "image/tiff",
    }
)


def _api_key_hash(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


def _thumbnail_cache_key(client: ImmichClient, asset_id: str) -> _ThumbnailKey:
    return (
        client.api_base,
        _api_key_hash(client.api_key),
        client.verify_ssl,
        asset_id,
    )


def _safe_image_content_type(content_type: str | None) -> str:
    base_type = (content_type or "").split(";", 1)[0].strip().lower()
    if base_type in _SAFE_IMAGE_CONTENT_TYPES:
        return base_type
    return "application/octet-stream"


def _cached_thumbnail(key: _ThumbnailKey) -> tuple[bytes, str] | None:
    with _thumbnail_cache_lock:
        entry = _thumbnail_cache.get(key)
        if entry is not None:
            _thumbnail_cache.move_to_end(key)
        return entry


def _store_thumbnail(key: _ThumbnailKey, content: bytes, content_type: str) -> None:
    with _thumbnail_cache_lock:
        _thumbnail_cache[key] = (content, content_type)
        _thumbnail_cache.move_to_end(key)
        while len(_thumbnail_cache) > _THUMBNAIL_CACHE_SIZE:
            _thumbnail_cache.popitem(last=False)


# The Browse UI pages by number, Immich by cursor. Remember where each page
# starts so Next/Previous cost one search call. On Immich v4 a cursor is a
# keyset position (taken date + asset id); on v3.2-v3.3 it is an encoded
# offset. A cached cursor can shift a page boundary when the library changes
# between requests, so fetching page 1 drops cached pages after page 2.
# Keyed per query; the oldest queries and each query's oldest pages are
# dropped first.
_CURSOR_CACHE_QUERIES = 64
_CURSOR_CACHE_PAGES = 64
_MAX_BROWSE_PAGE = 1000
_MAX_BROWSE_HOPS = 200
_page_cursors: OrderedDict[tuple, OrderedDict[int, str]] = OrderedDict()
_page_cursors_lock = Lock()


def _start_point(query_key: tuple, page: int) -> tuple[int, str | None]:
    """The nearest page at or before ``page`` whose start cursor is known.
    Page 1 needs no cursor."""
    with _page_cursors_lock:
        cursors = _page_cursors.get(query_key)
        if cursors is not None:
            _page_cursors.move_to_end(query_key)
            known = [p for p in cursors if p <= page]
            if known:
                start = max(known)
                cursors.move_to_end(start)
                return start, cursors[start]
    return 1, None


def _remember_cursor(query_key: tuple, page: int, cursor: str) -> None:
    with _page_cursors_lock:
        cursors = _page_cursors.get(query_key)
        if cursors is None:
            cursors = OrderedDict()
            _page_cursors[query_key] = cursors
        else:
            _page_cursors.move_to_end(query_key)
        cursors[page] = cursor
        cursors.move_to_end(page)
        while len(cursors) > _CURSOR_CACHE_PAGES:
            cursors.popitem(last=False)
        while len(_page_cursors) > _CURSOR_CACHE_QUERIES:
            _page_cursors.popitem(last=False)


def _forget_cursors_after(query_key: tuple, page: int) -> None:
    """Drop cached page starts after ``page`` so a fresh chain rebuilds them."""
    with _page_cursors_lock:
        cursors = _page_cursors.get(query_key)
        if not cursors:
            return
        for p in [p for p in cursors if p > page]:
            del cursors[p]
        if not cursors:
            _page_cursors.pop(query_key, None)


def _search_page(
    client: ImmichClient,
    query_key: tuple,
    page: int,
    size: int,
    filters: dict,
) -> tuple[list[Asset], bool]:
    """Return the assets on ``page`` and whether a next page exists, walking
    forward from the nearest known page when needed."""
    current, cursor = _start_point(query_key, page)
    hops = 0
    while True:
        if hops > _MAX_BROWSE_HOPS:
            logger.warning(
                "Browse paging stopped walking to page %d after %d hops; "
                "the Immich search API may have changed.",
                page,
                hops,
            )
            return [], False
        result = client.search_assets(size=size, cursor=cursor, **filters)
        if current == 1:
            # A fresh chain may have moved; later cached starts are stale.
            _forget_cursors_after(query_key, 2 if result.next_cursor else 1)
        if result.next_cursor:
            _remember_cursor(query_key, current + 1, result.next_cursor)
        if current == page:
            return result.items, result.next_cursor is not None
        if result.next_cursor is None:
            # The library has fewer pages than requested.
            return [], False
        if not result.items:
            logger.warning(
                "Browse paging stopped on an empty page with a next cursor "
                "while walking to page %d; the Immich search API may have "
                "changed.",
                page,
            )
            return [], False
        if result.next_cursor == cursor:
            logger.warning(
                "Browse paging stopped on a cursor that did not advance "
                "while walking to page %d; the Immich search API may have "
                "changed.",
                page,
            )
            return [], False
        cursor = result.next_cursor
        current += 1
        hops += 1


@router.get("", response_model=AssetListResponse)
async def list_assets(
    asset_type: str = Query("IMAGE", pattern="^(IMAGE|VIDEO)$"),
    page: int = Query(1, ge=1, le=_MAX_BROWSE_PAGE),
    size: int = Query(50, ge=1, le=1000),
    include_archived: bool = False,
    include_deleted: bool = False,
    album_id: str | None = None,
    original_filename: str | None = None,
    taken_after: str | None = None,
    taken_before: str | None = None,
    client: ImmichClient = Depends(get_immich_client),
):
    try:
        if album_id:
            all_assets = await asyncio.to_thread(
                client.get_album_assets,
                album_id,
                asset_type=asset_type,
                with_archived=include_archived,
                with_deleted=include_deleted,
                original_filename=original_filename,
                taken_after=taken_after,
                taken_before=taken_before,
            )
            filtered = [a for a in all_assets if a.type == asset_type]
            if taken_after:
                filtered = [a for a in filtered if a.file_created_at >= taken_after]
            if taken_before:
                filtered = [a for a in filtered if a.file_created_at <= taken_before]
            start = (page - 1) * size
            page_assets = filtered[start : start + size]
            has_more = start + size < len(filtered)
        else:
            filters = {
                "asset_type": asset_type,
                "with_archived": include_archived,
                "with_deleted": include_deleted,
                "original_filename": original_filename,
                "taken_after": taken_after,
                "taken_before": taken_before,
            }
            # Cursors are positions in one account's library: keep them per
            # server and API key, so switching accounts never reuses another
            # account's page boundaries.
            query_key = (
                client.api_base,
                _api_key_hash(client.api_key),
                size,
                *sorted(filters.items()),
            )
            page_assets, has_more = await asyncio.to_thread(
                _search_page, client, query_key, page, size, filters
            )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

    return AssetListResponse(
        # Hidden assets are live photo videos, which runs never convert.
        items=[_to_item(a) for a in page_assets if a.visibility != "hidden"],
        page=page,
        size=size,
        has_more=has_more,
    )


@router.get("/{asset_id}/thumbnail")
async def get_thumbnail(
    asset_id: str, client: ImmichClient = Depends(get_immich_client)
):
    try:
        validate_asset_id(asset_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    cache_key = _thumbnail_cache_key(client, asset_id)
    cached = _cached_thumbnail(cache_key)
    if cached is None:
        content, content_type, error = await asyncio.to_thread(
            client.get_thumbnail, asset_id
        )
        if error or content is None:
            raise HTTPException(
                status_code=502, detail=error or "Thumbnail unavailable"
            )
        safe_content_type = _safe_image_content_type(content_type)
        _store_thumbnail(cache_key, content, safe_content_type)
    else:
        content, safe_content_type = cached
    return Response(
        content=content,
        media_type=safe_content_type,
        # Private because the proxy serves the configured user's library, but
        # cacheable for a day so the browser prefetcher actually warms it.
        # Cache keys include server origin, TLS mode, API key and asset UUID.
        headers={"Cache-Control": "private, max-age=86400"},
    )
