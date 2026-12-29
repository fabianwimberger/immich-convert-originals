# Immich Library Converter

[![CI](https://github.com/fabianwimberger/immich-convert-originals/actions/workflows/ci.yml/badge.svg)](https://github.com/fabianwimberger/immich-convert-originals/actions)
[![codecov](https://codecov.io/gh/fabianwimberger/immich-convert-originals/branch/main/graph/badge.svg)](https://codecov.io/gh/fabianwimberger/immich-convert-originals)
[![Docker](https://github.com/fabianwimberger/immich-convert-originals/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Self-hosted web app that batch-transcodes your Immich library to JPEG XL, HEIC,
or AVIF for images and AV1 or HEVC for videos — with a browser UI to select
assets, run dry runs, save locally, and watch live progress. See the
[documentation](https://fabianwimberger.github.io/immich-convert-originals/) for
installation, formats, custom encoder arguments and troubleshooting.

> **Disclaimer**: This is an independent, community-created project. It is **not affiliated with, endorsed by, or sponsored by Immich**. "Immich" and its associated logos are trademarks of their respective owners. Use of the name is solely for identification and compatibility purposes. Use at your own risk.

> **Safety**: Upload mode deletes originals after conversion (recoverable from Immich's trash for 30 days) — back up first and test on a small selection. The web UI has no built-in authentication: keep it on a trusted network or behind an authenticating reverse proxy and never expose it directly to the internet. See [Security and safety](https://fabianwimberger.github.io/immich-convert-originals/guide/safety/).

| Desktop | Mobile |
|---------|--------|
| <img src="assets/screenshot-desktop.png" alt="Desktop web UI — asset browser" width="480"> | <img src="assets/screenshot-mobile.png" alt="Mobile web UI" width="220"> |

## Quick Start

Requires Immich v3.2 or newer and Docker. The prebuilt image is multi-arch
(`linux/amd64`, `linux/arm64`).

```bash
mkdir -p immich-converter/data && cd immich-converter
docker run -d \
  --name immich-library-converter \
  --restart unless-stopped \
  -p 8000:8000 \
  -v ./data:/app/data \
  ghcr.io/fabianwimberger/immich-convert-originals:latest
```

Create `data/` yourself as shown: Docker creates a missing bind-mount source as
root, and the container runs as uid 1000. Open `http://localhost:8000` and enter
the Immich URL (including `/api`) and API key under **Settings → Connection**.
See [Installation](https://fabianwimberger.github.io/immich-convert-originals/getting-started/install/)
for Docker Compose, local development and first-run details.

## How It Works

```text
Browse/filter -> Download -> Transcode -> Validate -> Upload -> Copy metadata -> Delete original
                                     \-> Local mode: write to <year>/<month>, Immich untouched
```

Outputs larger than the original are retried with stronger compression; a failed
output is cleaned up and the original is preserved. Behavioural settings live on
the **Settings** page with no `.env` file; deployment environment variables are
listed in [Configuration](https://fabianwimberger.github.io/immich-convert-originals/getting-started/configuration/).

## License

MIT License — see [LICENSE](LICENSE),
[Licenses](https://fabianwimberger.github.io/immich-convert-originals/project/licenses/)
and [DOCKER_LICENSES.md](DOCKER_LICENSES.md).
