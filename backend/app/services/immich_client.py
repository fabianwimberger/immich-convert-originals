"""Immich API client."""

import base64
import hashlib
import logging
import os
import random
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urljoin

import requests
from urllib3.exceptions import LocationParseError
from urllib3.util import parse_url

from app.security import effective_port, validate_asset_id

logger = logging.getLogger(__name__)

_REDIRECT_STATUSES = (301, 302, 303, 307, 308)
_MAX_REDIRECTS = 10


def _is_same_host_redirect(source_url: str, target_url: str) -> bool:
    """Redirects may stay on the same scheme/host/port, or upgrade the same
    host from http to https. Anything else would hand x-api-key to another
    origin.

    Parse with urllib3 (what requests actually sends with) and reject
    backslashes/userinfo, so the checked host is the host that gets the key.
    """
    if "\\" in source_url or "\\" in target_url:
        return False
    try:
        source = parse_url(source_url)
        target = parse_url(target_url)
    except LocationParseError:
        return False
    if source.auth is not None or target.auth is not None:
        return False
    if not target.host or (target.scheme or "").lower() not in ("http", "https"):
        return False
    if not source.host or source.host.lower() != target.host.lower():
        return False
    source_scheme = (source.scheme or "").lower()
    target_scheme = (target.scheme or "").lower()
    if source_scheme == target_scheme:
        return effective_port(source_scheme, source.port) == effective_port(
            target_scheme, target.port
        )
    if source_scheme == "http" and target_scheme == "https":
        return effective_port(source_scheme, source.port) == effective_port(
            target_scheme, target.port
        ) or (source.port is None and target.port is None)
    return False


@dataclass(frozen=True)
class Asset:
    """An Immich asset from search results."""

    id: str
    original_file_name: str
    original_path: str
    original_mime_type: str | None
    type: str
    file_created_at: str
    file_modified_at: str
    owner_id: str | None = None
    library_id: str | None = None
    visibility: str | None = None
    live_photo_video_id: str | None = None
    is_trashed: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Asset":
        return cls(
            id=data["id"],
            original_file_name=data["originalFileName"],
            original_path=data["originalPath"],
            original_mime_type=data.get("originalMimeType"),
            type=data["type"],
            file_created_at=data["fileCreatedAt"],
            file_modified_at=data["fileModifiedAt"],
            owner_id=data.get("ownerId"),
            library_id=data.get("libraryId"),
            visibility=data.get("visibility"),
            live_photo_video_id=data.get("livePhotoVideoId"),
            is_trashed=bool(data.get("isTrashed", False)),
        )


# The structured search shape (filter/orderBy/cursor) arrived in Immich v3.2;
# the page-numbered flat fields it replaces are on their way out in v4.
MIN_IMMICH_VERSION = "v3.2.0"

# Immich allows up to 1000 per page.
SEARCH_PAGE_SIZE = 500

SEARCH_ORDER = {"field": "fileCreatedAt", "direction": "desc"}


@dataclass(frozen=True)
class SearchPage:
    """One page of search results and the cursor for the next one (None on
    the last page)."""

    items: list[Asset]
    next_cursor: str | None


def _search_filter(
    asset_type: str | None = None,
    album_id: str | None = None,
    with_archived: bool = False,
    with_deleted: bool = False,
    original_filename: str | None = None,
    original_path: str | None = None,
    taken_after: str | None = None,
    taken_before: str | None = None,
) -> dict[str, Any]:
    """Build a structured search filter that matches what the deprecated
    flat fields used to select."""
    search_filter: dict[str, Any] = {}
    if asset_type:
        search_filter["type"] = {"eq": asset_type}
    if album_id:
        search_filter["albumIds"] = {"any": [album_id]}

    # Immich has no "exclude archived" flag; restrict to timeline visibility
    # instead. Otherwise everything except locked (pin-protected) assets,
    # which this tool must never touch. Immich already leaves locked assets
    # out for API keys, but say it explicitly.
    if with_archived:
        search_filter["visibility"] = {"ne": "locked"}
    else:
        search_filter["visibility"] = {"eq": "timeline"}

    # Unlike the old withDeleted flag, the structured filter includes trashed
    # assets unless told otherwise.
    if not with_deleted:
        search_filter["trashedAt"] = {"eq": None}

    # The flat fields matched these as case-insensitive substrings; "like"
    # does the same.
    if original_filename and original_filename.strip():
        search_filter["originalFileName"] = {"like": original_filename.strip()}
    if original_path:
        search_filter["originalPath"] = {"like": original_path}

    taken_at: dict[str, str] = {}
    if taken_after:
        taken_at["gte"] = taken_after
    if taken_before:
        taken_at["lte"] = taken_before
    if taken_at:
        search_filter["takenAt"] = taken_at

    return search_filter


class ImmichClient:
    """Client for Immich HTTP API."""

    # One pooled session for the process: every thumbnail used to pay a fresh
    # TCP+TLS handshake through here (~20 ms on LAN). Reusing connections
    # drops that to a couple of ms. Sessions are safe to share across the
    # worker threads; only GET-style calls below use it.
    _session: requests.Session | None = None
    _session_lock = threading.Lock()

    def __init__(
        self,
        api_base: str,
        api_key: str,
        retry_max: int = 3,
        retry_backoff: int = 2,
        timeout: tuple[int, int] = (10, 300),
        upload_timeout: tuple[int, int] = (60, 300),
        verify_ssl: bool = True,
    ):
        self.api_base = api_base
        self.api_key = api_key
        self.retry_max = retry_max
        self.retry_backoff = retry_backoff
        self._default_headers = {"x-api-key": api_key}
        self._timeout = timeout  # (connect_timeout, read_timeout)
        self._upload_timeout = upload_timeout
        self._verify_ssl = verify_ssl
        # urllib3 prints an InsecureRequestWarning on every request; one line at
        # construction says the same and stays scoped to this connection.
        if not verify_ssl:
            logger.warning("TLS certificate verification disabled for %s", api_base)
        self._current_user_id: str | None = None

    @property
    def verify_ssl(self) -> bool:
        return self._verify_ssl

    @classmethod
    def _shared_session(cls) -> requests.Session:
        with cls._session_lock:
            if cls._session is None:
                session = requests.Session()
                adapter = requests.adapters.HTTPAdapter(
                    pool_connections=10, pool_maxsize=32
                )
                session.mount("http://", adapter)
                session.mount("https://", adapter)
                cls._session = session
            return cls._session

    @staticmethod
    def _send_with_redirects(
        send, method: str, url: str, *, headers, timeout, verify, body=None
    ) -> requests.Response:
        """Follow redirects manually so the API key never crosses origins.

        requests keeps custom headers on redirects, so a redirect to another
        host would leak x-api-key. Same-host redirects (trailing slash, path
        changes, http->https upgrade) still work.
        """
        current_method = method
        current_url = url
        current_body = dict(body or {})
        for _ in range(_MAX_REDIRECTS + 1):
            response = send(
                current_method,
                current_url,
                headers=headers,
                timeout=timeout,
                verify=verify,
                allow_redirects=False,
                **current_body,
            )
            if response.status_code not in _REDIRECT_STATUSES:
                return response
            location = response.headers.get("location")
            if not location:
                return response
            target_url = urljoin(current_url, location)
            if not _is_same_host_redirect(current_url, target_url):
                response.close()
                raise RuntimeError(
                    "Refusing to follow redirect to a different origin "
                    f"(scheme, host or port): {target_url}"
                )
            if response.status_code == 303 or (
                response.status_code in (301, 302)
                and current_method not in ("GET", "HEAD")
            ):
                current_method = "GET"
                for key in ("json", "data", "files"):
                    current_body.pop(key, None)
            response.close()
            current_url = target_url
            # requests only applies params to the original URL; keeping them
            # on later hops duplicates query parameters (for example
            # ?size=thumbnail&size=thumbnail) and can change the redirect target.
            current_body.pop("params", None)
        raise RuntimeError("Too many redirects")

    def _request_with_retry(self, method: str, url: str, **kwargs) -> requests.Response:
        last_error = None
        extra_headers = kwargs.pop("headers", {})
        merged_headers = {**self._default_headers, **extra_headers}
        session = self._shared_session()

        for attempt in range(self.retry_max + 1):
            response = None
            try:
                response = self._send_with_redirects(
                    session.request,
                    method,
                    url,
                    headers=merged_headers,
                    timeout=self._timeout,
                    verify=self._verify_ssl,
                    body=kwargs,
                )

                if response.status_code == 401:
                    raise RuntimeError(
                        "Authentication failed - check IMMICH_API_KEY"
                    ) from None
                if response.status_code == 403:
                    raise RuntimeError(
                        "Forbidden - API key lacks required permissions"
                    ) from None
                if response.status_code == 404:
                    return response

                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < self.retry_max:
                        if response is not None:
                            response.close()
                        time.sleep(
                            self.retry_backoff * (2**attempt) * random.uniform(0.5, 1.5)
                        )
                        continue

                return response

            except requests.RequestException as e:
                last_error = e
                if attempt < self.retry_max:
                    if response is not None:
                        response.close()
                    time.sleep(
                        self.retry_backoff * (2**attempt) * random.uniform(0.5, 1.5)
                    )
                    continue
                raise RuntimeError(f"Request failed: {e}") from e
            finally:
                # If we're retrying, ensure the response body is consumed/closed
                # to prevent connection-pool leaks on streamed requests.
                if response is not None and response.status_code in (
                    429,
                    500,
                    502,
                    503,
                    504,
                ):
                    response.close()

        if last_error:
            raise RuntimeError(f"Request failed: {last_error}")
        # Unreachable — kept only to satisfy type checker.
        raise RuntimeError("Request failed after exhausting all retries")

    def search_assets(
        self,
        size: int,
        asset_type: str,
        cursor: str | None = None,
        with_archived: bool = False,
        with_deleted: bool = False,
        original_filename: str | None = None,
        original_path: str | None = None,
        taken_after: str | None = None,
        taken_before: str | None = None,
    ) -> SearchPage:
        """Fetch one page of search results. Pass the previous page's
        ``next_cursor`` as ``cursor`` to get the page after it."""
        search_filter = _search_filter(
            asset_type=asset_type,
            with_archived=with_archived,
            with_deleted=with_deleted,
            original_filename=original_filename,
            original_path=original_path,
            taken_after=taken_after,
            taken_before=taken_before,
        )
        return self._search_page(search_filter, size, cursor, "Search failed")

    def search_all_assets(
        self,
        asset_type: str,
        with_archived: bool = False,
        with_deleted: bool = False,
        original_filename: str | None = None,
        original_path: str | None = None,
        taken_after: str | None = None,
        taken_before: str | None = None,
    ) -> list[Asset]:
        """Fetch every asset that matches the filters, following the cursor
        until Immich reports there is no next page."""
        search_filter = _search_filter(
            asset_type=asset_type,
            with_archived=with_archived,
            with_deleted=with_deleted,
            original_filename=original_filename,
            original_path=original_path,
            taken_after=taken_after,
            taken_before=taken_before,
        )
        return self._search_all(search_filter, "Search failed")

    def _search_page(
        self,
        search_filter: dict[str, Any],
        size: int,
        cursor: str | None,
        error_prefix: str,
    ) -> SearchPage:
        """POST /search/metadata in the structured shape (Immich v3.2+).

        The structured shape (``filter``/``orderBy``/``cursor``) cannot be
        mixed with the deprecated flat fields such as ``type``, ``page`` or
        ``withDeleted``: Immich answers 400 when they are combined.
        """
        url = urljoin(self.api_base, "search/metadata")
        body: dict[str, Any] = {
            "filter": search_filter,
            "orderBy": SEARCH_ORDER,
            "size": size,
        }
        if cursor:
            body["cursor"] = cursor

        response = self._request_with_retry("POST", url, json=body)
        if response.status_code != 200:
            raise RuntimeError(f"{error_prefix}: HTTP {response.status_code}")

        result = response.json().get("assets") or {}
        if "nextCursor" not in result:
            # Immich before v3.2 ignores the structured filter and returns
            # an unfiltered first page without a cursor. Acting on that
            # would mean converting assets nobody selected.
            raise RuntimeError(
                f"{error_prefix}: Immich did not return a search cursor. "
                f"This app needs Immich {MIN_IMMICH_VERSION} or newer."
            )
        items = [Asset.from_dict(item) for item in result.get("items", [])]
        return SearchPage(items=items, next_cursor=result.get("nextCursor"))

    def _search_all(
        self, search_filter: dict[str, Any], error_prefix: str
    ) -> list[Asset]:
        """Follow ``nextCursor`` until it is null.

        ``nextCursor`` alone decides whether there is more: a page shorter
        than the page size does not end the loop while Immich still returns
        a cursor, so a lower page-size cap on the server cannot silently
        truncate a run. As a safety net the loop also stops on an empty page,
        on a cursor that does not advance, and on a page that brings no
        asset that was not already seen: a future API change that ignores
        the cursor and keeps returning the first page must end the loop
        instead of appending the same assets forever. Each safety-net stop
        logs a warning.
        """
        assets: list[Asset] = []
        seen: set[str] = set()
        cursor: str | None = None
        while True:
            page = self._search_page(
                search_filter, SEARCH_PAGE_SIZE, cursor, error_prefix
            )
            new_items = [a for a in page.items if a.id not in seen]
            if page.items and not new_items:
                logger.warning(
                    "Search returned a page of assets that were all seen "
                    "before; stopping after %d assets. The Immich search API "
                    "may have changed.",
                    len(assets),
                )
                break
            assets.extend(new_items)
            seen.update(a.id for a in new_items)
            if page.next_cursor is None:
                break
            if not page.items:
                logger.warning(
                    "Search returned an empty page with a next cursor; "
                    "stopping after %d assets. The Immich search API may "
                    "have changed.",
                    len(assets),
                )
                break
            if page.next_cursor == cursor:
                logger.warning(
                    "Search returned the same cursor twice; stopping after "
                    "%d assets. The Immich search API may have changed.",
                    len(assets),
                )
                break
            cursor = page.next_cursor
        return assets

    def get_thumbnail(
        self, asset_id: str, size: str = "thumbnail"
    ) -> tuple[bytes | None, str | None, str | None]:
        """Fetch a thumbnail image. Returns (content, content_type, error)."""
        safe_id = quote(validate_asset_id(asset_id), safe="")
        url = urljoin(self.api_base, f"assets/{safe_id}/thumbnail")
        try:
            response = self._request_with_retry("GET", url, params={"size": size})
            if response.status_code != 200:
                return None, None, f"Thumbnail failed: HTTP {response.status_code}"
            return (
                response.content,
                response.headers.get("content-type"),
                None,
            )
        except Exception as e:
            return None, None, str(e)

    def download_original(
        self, asset_id: str, output_path: str
    ) -> tuple[int, str | None]:
        """Download original asset binary to file.

        After download, verifies the file size is non-zero and the SHA1
        checksum matches the value reported by Immich (external library
        assets have no content checksum to compare against).
        """
        url = urljoin(self.api_base, f"assets/{asset_id}/original")

        expected_checksum, error = self._get_asset_checksum(asset_id)
        if error:
            return 0, error

        try:
            response = self._request_with_retry("GET", url, stream=True)
            if response.status_code != 200:
                response.close()
                return 0, f"Download failed: HTTP {response.status_code}"

            with open(output_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            response.close()

            size = os.path.getsize(output_path)
            if size == 0:
                return 0, "Downloaded file is empty"

            if expected_checksum:
                actual_checksum = self._sha1_file(output_path)
                expected_hex = base64.b64decode(expected_checksum).hex()
                if actual_checksum.lower() != expected_hex.lower():
                    return (
                        0,
                        f"Checksum mismatch: expected {expected_checksum}, "
                        f"got {actual_checksum}",
                    )

            return size, None
        except Exception as e:
            return 0, f"Download failed: {e}"

    def _get_asset_checksum(self, asset_id: str) -> tuple[str | None, str | None]:
        """Return (checksum, error). The checksum is the SHA1 content checksum
        reported by Immich, or None if there is none to verify against. A
        failed lookup is an error, not a skipped check: the original gets
        deleted after conversion."""
        url = urljoin(self.api_base, f"assets/{asset_id}")
        try:
            response = self._request_with_retry("GET", url)
            if response.status_code != 200:
                return None, f"Asset lookup failed: HTTP {response.status_code}"
            data = response.json()
            # Immich doesn't hash external library files: their checksum
            # is the SHA1 of "path:<file path>", which never matches the
            # file's content.
            if data.get("libraryId"):
                return None, None
            return data.get("checksum"), None
        except Exception as e:
            return None, f"Asset lookup failed: {e}"

    @staticmethod
    def _sha1_file(path: str) -> str:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def test_connection(self) -> tuple[bool, str | None]:
        """Test API connection and permissions."""
        try:
            self.search_assets(size=1, asset_type="IMAGE")
            return True, None
        except Exception as e:
            return False, str(e)

    def get_asset(self, asset_id: str) -> tuple[bool, str | None]:
        """Verify an asset exists by ID."""
        url = urljoin(self.api_base, f"assets/{asset_id}")
        try:
            response = self._request_with_retry("GET", url)
            if response.status_code == 200:
                return True, None
            return False, f"Asset not found: HTTP {response.status_code}"
        except Exception as e:
            return False, str(e)

    def get_asset_full(self, asset_id: str) -> Asset | None:
        """Fetch full asset metadata by ID, or None if it can't be found."""
        url = urljoin(self.api_base, f"assets/{asset_id}")
        try:
            response = self._request_with_retry("GET", url)
            if response.status_code != 200:
                return None
            return Asset.from_dict(response.json())
        except Exception:
            return None

    def get_current_user_id(self) -> str | None:
        """ID of the user the API key belongs to, memoized for the client's
        lifetime. Used to tell apart assets this key owns from ones merely
        shared with it (partners, shared albums). None if it can't be read."""
        if self._current_user_id is not None:
            return self._current_user_id
        url = urljoin(self.api_base, "users/me")
        try:
            response = self._request_with_retry("GET", url)
            if response.status_code == 200:
                self._current_user_id = response.json().get("id")
        except Exception:
            pass
        return self._current_user_id

    def upload_asset(
        self,
        file_path: str,
        file_created_at: str,
        file_modified_at: str,
        filename: str | None = None,
    ) -> tuple[str | None, str | None]:
        """Upload a new asset. Returns (asset_id, error)."""
        url = urljoin(self.api_base, "assets")

        data = {
            "fileCreatedAt": file_created_at,
            "fileModifiedAt": file_modified_at,
        }
        if filename:
            data["filename"] = filename

        upload_filename = filename or os.path.basename(file_path)
        last_error = None

        def send(method: str, request_url: str, **kwargs):
            if method == "POST":
                with open(file_path, "rb") as f:
                    kwargs["files"] = {"assetData": (upload_filename, f)}
                    return requests.request(method, request_url, **kwargs)
            return requests.request(method, request_url, **kwargs)

        for attempt in range(self.retry_max + 1):
            try:
                response = self._send_with_redirects(
                    send,
                    "POST",
                    url,
                    headers=self._default_headers,
                    timeout=self._upload_timeout,
                    verify=self._verify_ssl,
                    body={"data": data},
                )

                if response.status_code == 401:
                    return None, "Authentication failed - check IMMICH_API_KEY"
                if response.status_code == 403:
                    return None, "Forbidden - API key lacks required permissions"

                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < self.retry_max:
                        time.sleep(
                            self.retry_backoff * (2**attempt) * random.uniform(0.5, 1.5)
                        )
                        continue

                if response.status_code in (200, 201):
                    result = response.json()
                    asset_id = result.get("id")
                    if asset_id and result.get("status") == "duplicate":
                        error = self._restore_if_trashed(asset_id)
                        if error:
                            return None, error
                    return asset_id, None
                else:
                    try:
                        error_detail = response.json()
                        error_msg = error_detail.get("message", str(error_detail))
                    except Exception:
                        error_msg = response.text or "Unknown error"
                    return (
                        None,
                        f"Upload failed: HTTP {response.status_code} - {error_msg}",
                    )
            except requests.RequestException as e:
                last_error = e
                if attempt < self.retry_max:
                    time.sleep(
                        self.retry_backoff * (2**attempt) * random.uniform(0.5, 1.5)
                    )
                    continue
            except Exception as e:
                return None, str(e)

        return None, f"Upload failed after retries: {last_error}"

    def copy_asset_data(
        self,
        from_asset_id: str,
        to_asset_id: str,
        live_photo_video_id: str | None = None,
    ) -> tuple[bool, str | None]:
        """Copy asset metadata (favorite, visibility, rating, live photo
        video, albums, stack) from one asset to another.

        live_photo_video_id links the target to that video instead of the
        source's own.
        """
        source_url = urljoin(self.api_base, f"assets/{from_asset_id}")
        try:
            source_resp = self._request_with_retry("GET", source_url)
            if source_resp.status_code != 200:
                return False, (
                    f"Source asset not found: HTTP {source_resp.status_code}"
                )
            source_data = source_resp.json()
        except Exception as e:
            return False, str(e)

        # Omitted source fields must not reset the target's state.
        update_url = urljoin(self.api_base, "assets")
        update_body: dict[str, Any] = {"ids": [to_asset_id]}
        for key in ("isFavorite", "visibility"):
            if key in source_data:
                update_body[key] = source_data[key]
        if "rating" in source_data:
            rating = source_data["rating"]
            # 0 and -1 are no longer valid rating values; unrated is null.
            update_body["rating"] = rating if rating and 1 <= rating <= 5 else None

        if len(update_body) > 1:  # ids is always present
            try:
                update_resp = self._request_with_retry(
                    "PUT", update_url, json=update_body
                )
                if update_resp.status_code not in (200, 204):
                    try:
                        error_detail = update_resp.json()
                        error_msg = error_detail.get("message", str(error_detail))
                    except Exception:
                        error_msg = update_resp.text or "Unknown error"
                    return False, (
                        f"Update failed: HTTP {update_resp.status_code} - {error_msg}"
                    )
            except Exception as e:
                return False, str(e)

        # Immich deletes a live photo's video together with the last asset
        # linking to it, so the target has to link to it before the source
        # is removed. Only the single-asset endpoint accepts this field.
        live_photo_video_id = live_photo_video_id or source_data.get("livePhotoVideoId")
        if live_photo_video_id:
            link_url = urljoin(self.api_base, f"assets/{to_asset_id}")
            try:
                link_resp = self._request_with_retry(
                    "PUT", link_url, json={"livePhotoVideoId": live_photo_video_id}
                )
                if link_resp.status_code != 200:
                    return False, (
                        f"Live photo link failed: HTTP {link_resp.status_code}"
                    )
            except Exception as e:
                return False, f"Live photo link failed: {e}"

        copy_url = urljoin(self.api_base, "assets/copy")
        copy_body = {
            "sourceId": from_asset_id,
            "targetId": to_asset_id,
            "albums": True,
            "stack": True,
            "favorite": False,
            "sharedLinks": False,
            "sidecar": False,
        }
        try:
            copy_resp = self._request_with_retry("PUT", copy_url, json=copy_body)
            if copy_resp.status_code not in (200, 204):
                try:
                    error_detail = copy_resp.json()
                    error_msg = error_detail.get("message", str(error_detail))
                except Exception:
                    error_msg = copy_resp.text or "Unknown error"
                return False, (
                    f"Album copy failed: HTTP {copy_resp.status_code} - {error_msg}"
                )
        except Exception as e:
            return False, f"Album copy failed: {e}"

        return True, None

    def _restore_if_trashed(self, asset_id: str) -> str | None:
        """Take an asset out of the trash. Returns an error message, or None
        if it is not, or no longer, trashed.

        Immich answers an upload of bytes it already holds with the existing
        asset, even one in the trash, which a rolled-back earlier attempt
        leaves there. Used as the replacement while still trashed, it would
        be purged with the original.
        """
        url = urljoin(self.api_base, f"assets/{asset_id}")
        try:
            response = self._request_with_retry("GET", url)
            if response.status_code != 200:
                return f"Duplicate asset check failed: HTTP {response.status_code}"
            if not response.json().get("isTrashed"):
                return None
            restore_url = urljoin(self.api_base, "trash/restore/assets")
            response = self._request_with_retry(
                "POST", restore_url, json={"ids": [asset_id]}
            )
            if response.status_code != 200:
                return f"Restore from trash failed: HTTP {response.status_code}"
            return None
        except Exception as e:
            return f"Duplicate asset check failed: {e}"

    def delete_assets(self, asset_ids: list[str]) -> tuple[bool, str | None]:
        url = urljoin(self.api_base, "assets")
        body = {"ids": asset_ids}
        try:
            response = self._request_with_retry("DELETE", url, json=body)
            if response.status_code == 204:
                return True, None
            return False, f"Delete failed: HTTP {response.status_code}"
        except Exception as e:
            return False, str(e)

    def server_info(self) -> dict[str, Any] | None:
        url = urljoin(self.api_base, "server/version")
        try:
            response = self._request_with_retry("GET", url)
            if response.status_code == 200:
                return response.json()
            return None
        except Exception:
            return None

    def list_albums(self) -> list[dict[str, Any]]:
        """List all albums with id, name, and asset count."""
        url = urljoin(self.api_base, "albums")
        response = self._request_with_retry("GET", url)
        if response.status_code != 200:
            raise RuntimeError(f"Failed to list albums: HTTP {response.status_code}")
        data = response.json()
        albums = []
        for item in data:
            albums.append(
                {
                    "id": item.get("id", ""),
                    "album_name": item.get("albumName", "Unnamed"),
                    "asset_count": item.get("assetCount", 0),
                }
            )
        return albums

    def get_album_assets(
        self,
        album_id: str,
        asset_type: str | None = None,
        with_archived: bool = False,
        with_deleted: bool = False,
        original_filename: str | None = None,
        taken_after: str | None = None,
        taken_before: str | None = None,
    ) -> list[Asset]:
        """Get assets from a specific album, honoring the same filters as
        library searches.

        Immich no longer returns an `assets` array from GET /albums/{id};
        the album's assets must be fetched via search instead.
        """
        return self._search_all(
            _search_filter(
                asset_type=asset_type,
                album_id=album_id,
                with_archived=with_archived,
                with_deleted=with_deleted,
                original_filename=original_filename,
                taken_after=taken_after,
                taken_before=taken_before,
            ),
            "Failed to get album",
        )
