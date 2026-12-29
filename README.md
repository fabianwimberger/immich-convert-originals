# Immich Library Converter

[![CI](https://github.com/fabianwimberger/immich-convert-originals/actions/workflows/ci.yml/badge.svg)](https://github.com/fabianwimberger/immich-convert-originals/actions)
[![codecov](https://codecov.io/gh/fabianwimberger/immich-convert-originals/branch/main/graph/badge.svg)](https://codecov.io/gh/fabianwimberger/immich-convert-originals)
[![Docker](https://github.com/fabianwimberger/immich-convert-originals/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Self-hosted web app that batch-transcodes your Immich library to modern, space-efficient formats — JPEG XL, HEIC, or AVIF for images and AV1 or HEVC for videos — with a browser UI to select assets, run dry runs, and watch live progress.

> **Disclaimer**: This is an independent, community-created project. It is **not affiliated with, endorsed by, or sponsored by Immich**. "Immich" and its associated logos are trademarks of their respective owners. Use of the name is solely for identification and compatibility purposes. Use at your own risk.

**Documentation:** [https://fabianwimberger.github.io/immich-convert-originals/](https://fabianwimberger.github.io/immich-convert-originals/) — built with Zensical from [`docs/`](docs/) and deployed to GitHub Pages from `main`.

> **Safety:** In upload mode the app deletes originals after conversion (recoverable from Immich's trash for 30 days) — back up first and test on a small selection. The web UI has no built-in authentication: any device or web page that can reach it can change settings or start runs, so run it on a trusted network or behind an authenticating reverse proxy and never expose it directly to the internet. Responses send a `Content-Security-Policy` and `X-Frame-Options: DENY`. See [Security and safety](docs/guide/safety.md).

## Background

JPEG XL shrinks photos by 20-40% and AV1 shrinks videos by 30-50% with no visible quality loss. On a multi-TB Immich library that adds up fast.

| Desktop | Mobile |
|---------|--------|
| <img src="assets/screenshot-desktop.png" alt="Desktop web UI — asset browser" width="480"> | <img src="assets/screenshot-mobile.png" alt="Mobile web UI" width="220"> |

## Features

- **Asset browser** — filter by type, album, archived or deleted state; thumbnails are proxied through the backend, so the API key never reaches the browser
- **Image and video conversion** — common image and video formats to JPEG XL, HEIC, AVIF, or AV1/HEVC (MP4), with source format and codec filters; JPEG to JXL is a lossless bit-exact repack
- **Local-only mode** — writes to `<year>/<month>` folders on disk without touching Immich
- **Metadata and live photos** — copies EXIF, GPS, favorite state, rating, and albums; live photo videos are re-encoded to the target codec by default (lossy)
- **Dry runs, history, and resume** — preview runs before applying them, retry failures, skip already converted assets, and export outcomes as CSV
- **UI settings** — Connection, What to convert, Images, Videos, and Output & safety tabs; no restart or `.env` file

## Image formats

JPEG XL repacks JPEG sources losslessly and re-encodes every other source; HEIC and AVIF always re-encode lossily. See [Image formats](docs/guide/formats.md) for the compatibility table and how each target opens outside Immich.

## Quick Start

Requires Immich v3.2 or newer and Docker. The prebuilt image is multi-arch (`linux/amd64`, `linux/arm64`).

```bash
mkdir -p immich-converter/data && cd immich-converter
docker run -d \
  --name immich-library-converter \
  --restart unless-stopped \
  -p 8000:8000 \
  -v ./data:/app/data \
  ghcr.io/fabianwimberger/immich-convert-originals:latest
```

Create `data/` yourself as shown: Docker creates a missing bind-mount source as root, and the container runs as uid 1000.

Open `http://localhost:8000` and enter the Immich URL (including `/api`) and API key under **Settings → Connection**. See [Installation](docs/getting-started/install.md) for Docker Compose, local development, port changes, and first-run details.

## How It Works

```text
Browse/filter -> Download -> Transcode -> Validate -> Upload -> Copy metadata -> Delete original
                                     \-> Local mode: write to <year>/<month>, Immich untouched
```

Outputs larger than the original are retried with stronger compression; a failed output is cleaned up and the original is preserved. See [How it works](docs/guide/how-it-works.md) for the full pipeline.

## Configuration

All behavioral settings live on the **Settings** page in the web UI (Connection, What to convert, Images, Videos, Output & safety); no restart or `.env` file is needed. The only environment variables are infrastructure:

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_PATH` | `/app/data/app.db` | Path to the SQLite database (settings and run history) |
| `TEMP_DIR` | `/app/temp` | Scratch directory for in-flight downloads and transcodes |
| `LOG_LEVEL` | `INFO` | Log verbosity |
| `CORS_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Comma-separated origins allowed to call the API |

See [Configuration](docs/getting-started/configuration.md) for details and [Custom encoder arguments](docs/guide/custom-arguments.md) for extra encoder flags.

## License

MIT License — see the [LICENSE](LICENSE) file.

### Third-Party Licenses

| Component | License | Source |
|-----------|---------|--------|
| libjxl | [BSD-3-Clause](https://github.com/libjxl/libjxl/blob/main/LICENSE) | https://github.com/libjxl/libjxl |
| FFmpeg | [GPL-2.0+](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html) (Alpine build links x264/x265) | https://ffmpeg.org/ |
| libheif | [LGPL-3.0+](https://github.com/strukturag/libheif/blob/master/COPYING) | https://github.com/strukturag/libheif |
| ImageMagick | [Apache-2.0](https://imagemagick.org/script/license.php) | https://imagemagick.org/ |
| ExifTool | [Artistic/GPL](https://exiftool.org/#license) | https://exiftool.org/ |
| FastAPI | [MIT](https://github.com/fastapi/fastapi/blob/master/LICENSE) | https://fastapi.tiangolo.com/ |
| SQLAlchemy | [MIT](https://github.com/sqlalchemy/sqlalchemy/blob/main/LICENSE) | https://www.sqlalchemy.org/ |

These components run as separate subprocesses and do not change this project's MIT license. See [DOCKER_LICENSES.md](DOCKER_LICENSES.md) for the full codec library breakdown and [NOTICE](NOTICE) for the image notice.
