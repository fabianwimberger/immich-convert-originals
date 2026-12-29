---
icon: lucide/shield
---

# Security Policy

The repository's [SECURITY.md](https://github.com/fabianwimberger/immich-convert-originals/blob/main/SECURITY.md) is the authoritative policy for supported versions and private vulnerability reporting. Please report vulnerabilities privately as described there, not in a public issue.

## Deployment security

See [Security and safety](../guide/safety.md) for the operational risks. In short: the web UI has no built-in authentication, so any device or web page that can reach it can change settings or start runs. Keep it on a trusted network or behind your own reverse-proxy authentication and never expose it directly to the internet. Upload mode deletes originals after conversion (recoverable from Immich's trash for 30 days), so keep backups and test on a small selection first.
