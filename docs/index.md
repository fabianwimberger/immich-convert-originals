---
icon: lucide/house
---

# Immich Library Converter

> **Disclaimer**: This is an independent, community-created project. It is **not affiliated with, endorsed by, or sponsored by Immich**. "Immich" and its associated logos are trademarks of their respective owners. Use of the name is solely for identification and compatibility purposes. Use at your own risk.

A self-hosted, web-based tool that batch-transcodes your Immich library to modern, space-efficient formats:

- **Images** → JPEG XL, HEIC, or AVIF (chosen under Settings → Images)
- **Videos** → AV1 or HEVC (MP4 container), chosen under Settings → Videos

Browse your library, pick what to convert, and watch live progress in the browser — download, transcode, upload (or save locally instead), and remove the original only once the upload is verified.

!!! warning "Use at your own risk"

    In upload mode this tool deletes originals after conversion (recoverable via Immich trash for 30 days). Always back up first and test on a small selection before converting a whole library. The web UI has no built-in authentication: any device or web page that can reach it can change settings or start runs, so keep it on a trusted network or behind reverse-proxy auth. See [Security and safety](guide/safety.md).

## Background

JPEG XL shrinks photos by 20-40% and AV1 shrinks videos by 30-50% with no visible quality loss. On a multi-TB Immich library that adds up fast.

| Desktop | Mobile |
|---------|--------|
| <img src="assets/screenshot-desktop.png" alt="Desktop web UI — asset browser" width="480"> | <img src="assets/screenshot-mobile.png" alt="Mobile web UI" width="220"> |

## Features

- **Asset browser** — filter by type, album, archived/deleted state; thumbnails are proxied through the backend, so the API key never reaches the browser
- **Run scoping** — whole library, one album, a date range, or a selection from Browse
- **Image conversion** — JPEG, PNG, WebP, HEIC, AVIF, TIFF, GIF, BMP → JPEG XL, HEIC, or AVIF; JPEG → JXL is a lossless bit-exact repack; input formats can be excluded from a run
- **Video conversion** — MP4, MOV, MKV → AV1 or HEVC (MP4); videos already in the target codec are skipped, and you can pick which source codecs to convert (e.g. leave AV1 sources alone when targeting HEVC)
- **Local-only mode** — writes to `<year>/<month>` folders on disk instead of uploading, optionally keeping the original alongside; Immich is never touched
- **Metadata preservation** — EXIF, GPS, favorite state, rating, and albums are copied to the replacement asset
- **Live and motion photos** — the still is converted and stays linked to its video; motion photos with an embedded video (Google, Samsung, OnePlus) are stored as the still alone; re-encoding the video to the target codec is on by default and lossy (turn off **Convert live photo videos** under Settings → Videos); local-only mode saves the video next to the still
- **Retry and resume** — retries with more compression if the output is larger than the original; a later run skips assets already converted
- **Run history** — per-asset outcomes for every run; retry only the failures or export them as CSV
- **Dry-run and live progress** — preview what a run would do, then apply a completed dry run to convert the proposed assets with the settings saved in that dry run; progress arrives over WebSocket
- **Settings in the UI** — tabs for Connection, What to convert, Images, Videos, and Output & safety; no restart or `.env` file

## Documentation

- [Installation](getting-started/install.md)
- [Configuration](getting-started/configuration.md)
- [How it works](guide/how-it-works.md)
- [Image formats](guide/formats.md)
- [Custom encoder arguments](guide/custom-arguments.md)
- [Troubleshooting](help/troubleshooting.md)
- [Contributing](project/contributing.md)
- [Security](project/security.md)
- [Licenses](project/licenses.md)
