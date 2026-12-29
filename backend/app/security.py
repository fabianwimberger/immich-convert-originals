"""Shared security helpers: URL validation, origin checks and secret redaction."""

from collections.abc import Iterable, Sequence
from urllib.parse import urlunsplit

from urllib3.exceptions import LocationParseError
from urllib3.util import parse_url

# Placeholder stored in a Run's config_snapshot instead of the real API key.
# The key is read from the Settings row when the run executes, so run history
# never holds the credential.
REDACTED_API_KEY = "***"

_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_ORIGIN_SCHEMES = frozenset({"http", "https"})
_DEFAULT_PORTS = {"http": 80, "https": 443}
_SCHEME_FROM_WEBSOCKET = {"ws": "http", "wss": "https"}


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
        raise ValueError("must not include a username or password")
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


def _parse_origin(origin: str) -> tuple[str, str, int | None] | None:
    if not origin or origin == "null" or "\\" in origin:
        return None
    try:
        parts = parse_url(origin)
    except LocationParseError:
        return None
    scheme = (parts.scheme or "").lower()
    if scheme not in _ORIGIN_SCHEMES:
        return None
    if parts.auth is not None or not parts.host:
        return None
    if parts.path not in (None, "", "/") or parts.query or parts.fragment:
        return None
    return scheme, parts.host.lower(), parts.port


def _parse_host_header(host_header: str, scheme: str) -> tuple[str, int | None] | None:
    if not host_header:
        return None
    if any(ch.isspace() or ch in "/\\@?#" for ch in host_header):
        return None
    try:
        parts = parse_url(f"{scheme}://{host_header}")
    except LocationParseError:
        return None
    if not parts.host or parts.auth is not None:
        return None
    if parts.path not in (None, ""):
        return None
    return parts.host.lower(), parts.port


def effective_port(scheme: str, port: int | None) -> int | None:
    """Port with the scheme's default filled in (None for unknown schemes)."""
    return port if port is not None else _DEFAULT_PORTS.get(scheme.lower())


def normalize_origin(origin: str) -> str | None:
    """Canonical serialisation of an http(s) origin, or None if invalid.

    Matches browser Origin serialisation: lowercase scheme/host, default ports
    dropped, IPv6 hosts bracketed and a trailing slash accepted in config.
    """
    parsed = _parse_origin(origin)
    if parsed is None:
        return None
    scheme, host, port = parsed
    host_part = f"[{host}]" if ":" in host and not host.startswith("[") else host
    if port is not None and port != _DEFAULT_PORTS.get(scheme):
        return f"{scheme}://{host_part}:{port}"
    return f"{scheme}://{host_part}"


def origin_allowed_by_cors(origin: str, allowed_origins: Sequence[str]) -> bool:
    """Whether an Origin matches an entry in CORS_ORIGINS.

    Compared by parsed scheme/host/effective port so common config spellings
    (trailing slash, uppercase host, explicit default port) behave the same
    for state-changing requests as for CORS preflight.
    """
    parsed = _parse_origin(origin)
    if parsed is None:
        return False
    origin_key = (
        parsed[0],
        parsed[1],
        effective_port(parsed[0], parsed[2]),
    )
    for allowed in allowed_origins:
        value = str(allowed).strip()
        if not value:
            continue
        if value == "*":
            return True
        parsed_allowed = _parse_origin(value)
        if parsed_allowed is None:
            continue
        if origin_key == (
            parsed_allowed[0],
            parsed_allowed[1],
            effective_port(parsed_allowed[0], parsed_allowed[2]),
        ):
            return True
    return False


def request_origin_schemes(
    request_scheme: str, forwarded_proto: str | None
) -> set[str]:
    """HTTP schemes an Origin header may use for this request.

    Behind a TLS-terminating reverse proxy the ASGI scheme can still be http
    even though the browser's Origin is https; X-Forwarded-Proto covers that
    without requiring a proxy-specific deployment setting. Proxies such as
    Traefik send wss/ws for WebSocket upgrades, which map to https/http.
    """
    normalized = _SCHEME_FROM_WEBSOCKET.get(
        request_scheme.lower(), request_scheme.lower()
    )
    schemes = {normalized} if normalized in _ORIGIN_SCHEMES else set()
    if forwarded_proto:
        first = forwarded_proto.split(",", 1)[0].strip().lower()
        mapped = _SCHEME_FROM_WEBSOCKET.get(first, first)
        if mapped in _ORIGIN_SCHEMES:
            schemes.add(mapped)
    return schemes


def origin_matches_request(
    origin: str, schemes: Iterable[str], host_header: str
) -> bool:
    """Whether an Origin header names the same origin as the request Host."""
    parsed = _parse_origin(origin)
    if parsed is None:
        return False
    origin_scheme, origin_host, origin_port = parsed
    origin_effective_port = effective_port(origin_scheme, origin_port)
    for scheme in schemes:
        if scheme not in _ORIGIN_SCHEMES or scheme != origin_scheme:
            continue
        expected = _parse_host_header(host_header, scheme)
        if expected is None:
            continue
        expected_host, expected_port = expected
        if origin_host != expected_host:
            continue
        if origin_effective_port == effective_port(scheme, expected_port):
            return True
    return False


def referer_matches_request(
    referer: str, schemes: Iterable[str], host_header: str
) -> bool:
    """Whether a Referer URL has the same origin as the request Host."""
    if not referer or "\\" in referer:
        return False
    try:
        parts = parse_url(referer)
    except LocationParseError:
        return False
    scheme = (parts.scheme or "").lower()
    if scheme not in _ORIGIN_SCHEMES or not parts.host or parts.auth is not None:
        return False
    origin = f"{scheme}://{parts.host}"
    if parts.port is not None:
        origin = f"{origin}:{parts.port}"
    return origin_matches_request(origin, schemes, host_header)


def is_state_changing_method(method: str) -> bool:
    return method.upper() in _STATE_CHANGING_METHODS


def _normalize_host_entry(host: str) -> str | None:
    stripped = str(host).strip()
    if not stripped:
        return None
    parsed = _parse_host_header(stripped, "http")
    if parsed is None:
        return None
    return parsed[0]


def host_is_allowed(host_header: str | None, trusted_hosts: Sequence[str]) -> bool:
    """Optional DNS-rebinding guard; an empty trusted_hosts list allows all."""
    if not trusted_hosts:
        return True
    if not host_header:
        return False
    normalized = _normalize_host_entry(host_header)
    if normalized is None:
        return False
    for entry in trusted_hosts:
        if _normalize_host_entry(entry) == normalized:
            return True
    return False
