"""Shared security helpers: Immich URL validation and secret redaction."""

from urllib.parse import urlsplit, urlunsplit

# Placeholder stored in a Run's config_snapshot instead of the real API key.
# The key is read from the Settings row when the run executes, so run history
# never holds the credential.
REDACTED_API_KEY = "***"


def validate_immich_api_base(value: str) -> str:
    """Reject anything that is not an http(s) URL with a host.

    Empty strings are allowed here so the value can be cleared; callers that
    need a connection check for emptiness themselves.
    """
    if value == "":
        return value
    if any(ord(ch) < 0x20 or ch == " " for ch in value.strip()):
        raise ValueError("must not contain whitespace or control characters")
    candidate = value.strip()
    if not candidate:
        return ""
    parts = urlsplit(candidate)
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("must be an http:// or https:// URL")
    if not parts.hostname:
        raise ValueError("must include a host")
    try:
        parts.port
    except ValueError as exc:
        raise ValueError("has an invalid port") from exc
    return value


def normalize_immich_api_base(value: str) -> str:
    """Canonical form for comparing two API base URLs.

    Ignores trailing slashes, host case and default ports, so saving the same
    URL with trivial formatting changes does not count as a server change.
    Scheme changes and different hosts/ports/paths do count.
    """
    candidate = (value or "").strip()
    if not candidate:
        return ""
    parts = urlsplit(candidate)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parts.port
    except ValueError:
        port = None
    default_port = 443 if scheme == "https" else 80 if scheme == "http" else None
    if port == default_port:
        port = None
    netloc = f"{host}:{port}" if port is not None else host
    path = parts.path.rstrip("/")
    return urlunsplit((scheme, netloc, path, parts.query, ""))
