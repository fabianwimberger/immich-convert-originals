"""Shared security helpers: URL validation and secret redaction."""

import re
from urllib.parse import urlunsplit

from urllib3.exceptions import LocationParseError
from urllib3.util import parse_url

# Placeholder stored in a Run's config_snapshot instead of the real API key.
# The key is read from the Settings row when the run executes, so run history
# never holds the credential.
REDACTED_API_KEY = "***"

_ORIGIN_SCHEMES = frozenset({"http", "https"})
_DEFAULT_PORTS = {"http": 80, "https": 443}

_SAFE_ASSET_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*$")


def validate_asset_id(asset_id: str) -> str:
    """Reject asset IDs that could alter a path, query or fragment."""
    if not isinstance(asset_id, str) or not _SAFE_ASSET_ID_RE.fullmatch(asset_id):
        raise ValueError(f"Unsafe asset ID: {asset_id!r}")
    return asset_id


def validate_immich_api_base(value: str) -> str:
    """Reject anything that is not a plain http(s) URL with a host.

    Parsing goes through urllib3, the same parser requests uses to send the
    request, so the validated host is the host a request would actually reach.
    Backslashes and userinfo are rejected outright because URL parsers
    disagree on where the host ends when those characters appear.

    Empty strings are allowed here so the value can be cleared; callers that
    need a connection check for emptiness themselves.
    """
    candidate = value.strip()
    if not candidate:
        return ""
    if any(ord(ch) < 0x20 or ch == 0x7F or ch.isspace() for ch in candidate):
        raise ValueError("must not contain whitespace or control characters")
    if "\\" in candidate:
        raise ValueError("must not contain backslashes")
    try:
        parts = parse_url(candidate)
    except LocationParseError as exc:
        raise ValueError("must be a valid http:// or https:// URL") from exc
    if (parts.scheme or "").lower() not in _ORIGIN_SCHEMES:
        raise ValueError("must be an http:// or https:// URL")
    if parts.auth is not None:
        raise ValueError(
            "must not include a username or password; remove them from the URL "
            "and use a reverse proxy or separate authentication if needed"
        )
    if not parts.host:
        raise ValueError("must include a host")
    if "%" in parts.host:
        raise ValueError("must not contain percent-encoded characters in the host")
    try:
        parts.port
    except LocationParseError as exc:
        raise ValueError("has an invalid port") from exc
    return candidate


def normalize_immich_api_base(value: str) -> str:
    """Canonical form for comparing two API base URLs.

    Uses urllib3's parser (the one requests sends with) instead of urlsplit,
    so two URLs only compare equal when requests would treat them as the same
    origin and path. Ignores trailing slashes, host case and default ports;
    scheme changes, userinfo and different hosts/ports/paths do count.
    """
    candidate = (value or "").strip()
    if not candidate:
        return ""
    try:
        parts = parse_url(candidate)
    except LocationParseError:
        return candidate.rstrip("/")
    scheme = (parts.scheme or "").lower()
    host = (parts.host or "").lower()
    if not scheme or not host:
        return candidate.rstrip("/")
    port = parts.port
    default_port = _DEFAULT_PORTS.get(scheme)
    if port == default_port:
        port = None
    netloc = f"{host}:{port}" if port is not None else host
    if parts.auth is not None:
        netloc = f"{parts.auth}@{netloc}"
    path = (parts.path or "").rstrip("/")
    query = parts.query or ""
    return urlunsplit((scheme, netloc, path, query, ""))


def effective_port(scheme: str, port: int | None) -> int | None:
    """Port with the scheme's default filled in (None for unknown schemes)."""
    return port if port is not None else _DEFAULT_PORTS.get(scheme.lower())
