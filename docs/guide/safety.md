---
icon: lucide/shield-alert
---

# Security and Safety

**USE AT YOUR OWN RISK.** In upload mode this tool deletes originals after conversion (recoverable via Immich trash for 30 days) — always back up first and test on a small selection before converting a whole library. The web UI has no built-in authentication — it's intended for a trusted home network or behind your own reverse-proxy auth; don't expose it directly to the internet.

Because there is no authentication, any device or web page that can reach the service can change settings or start runs. Keep it on a trusted network or behind an authenticating reverse proxy.

Responses send a `Content-Security-Policy` that limits scripts to same-origin files and `X-Frame-Options: DENY`, so the UI cannot be embedded in a frame (`/docs` and `/redoc` are exempt from the CSP and remain usable).

For vulnerability reporting and supported versions, see the [security policy](https://github.com/fabianwimberger/immich-convert-originals/blob/main/SECURITY.md).
