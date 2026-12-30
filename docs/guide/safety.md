---
icon: lucide/shield-alert
---

# Safety and security

## Originals

In upload mode the app deletes originals after conversion. They can be restored from Immich's trash for 30 days by default. Back up first and test on a small selection before converting a whole library. See [when an original is deleted](how-it-works.md#replacing-the-original-in-upload-mode).

## No login

The web UI has no built-in authentication. Any device or web page that can reach it can change settings or start runs. Keep it on a trusted network or behind an authenticating reverse proxy, and never expose it directly to the internet.

Responses send a `Content-Security-Policy` that limits scripts to same-origin files and `X-Frame-Options: DENY`, so the UI cannot be embedded in a frame (`/docs` and `/redoc` are exempt from the CSP and remain usable).

## Reporting a vulnerability

The [security policy](https://github.com/fabianwimberger/immich-convert-originals/blob/main/SECURITY.md) lists supported versions and how to report privately. Please do not open a public issue.
