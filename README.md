# Immich Library Converter

[![CI](https://github.com/fabianwimberger/immich-convert-originals/actions/workflows/ci.yml/badge.svg)](https://github.com/fabianwimberger/immich-convert-originals/actions)
[![codecov](https://codecov.io/gh/fabianwimberger/immich-convert-originals/branch/main/graph/badge.svg)](https://codecov.io/gh/fabianwimberger/immich-convert-originals)
[![Docker](https://github.com/fabianwimberger/immich-convert-originals/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Self-hosted web app that converts the originals in your Immich library to smaller formats: JPEG XL, HEIC or AVIF for photos, AV1 or HEVC for videos.

**[Documentation](https://fabianwimberger.github.io/immich-convert-originals/)** · [Releases](https://github.com/fabianwimberger/immich-convert-originals/releases)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/demo-dark.gif">
  <img alt="The converter is started with Docker Compose, four photos are selected in the web app, a dry run lists their size before and after, and they are converted to AVIF" src="assets/demo-light.gif" width="960">
</picture>

> [!WARNING]
> Upload mode deletes originals after conversion. They stay in Immich's trash for 30 days by default, so back up first and test on a small selection. The web UI has no login: keep it on a trusted network or behind an authenticating reverse proxy.

## Quick Start

You need Docker and Immich v3.2 or newer. The image runs on AMD64 and ARM64.

```bash
mkdir -p immich-converter/data && cd immich-converter
docker run -d \
  --name immich-library-converter \
  --restart unless-stopped \
  -p 8000:8000 \
  -v ./data:/app/data \
  ghcr.io/fabianwimberger/immich-convert-originals:latest
```

Open `http://localhost:8000` and enter the Immich URL (including `/api`) and an API key under **Settings → Connection**. The [installation guide](https://fabianwimberger.github.io/immich-convert-originals/getting-started/install/) lists the key permissions.

## How It Works

```mermaid
flowchart LR
    A([your library<br/>in Immich]):::ext --> B[download<br/>one original]
    B --> C[convert<br/>and check]
    C --> D[upload and<br/>copy metadata]
    D --> E([original<br/>to trash]):::out
    classDef default fill:#868d8614,stroke:#868d86
    classDef ext stroke:#868d86,stroke-dasharray:4 3
    classDef out fill:#c9663f66,stroke:#c9663f
```

A dry run shows what would happen and writes nothing to Immich. Local mode saves the converted files to disk instead and leaves Immich untouched.

## License

MIT, see [LICENSE](LICENSE). The Docker image contains third-party software under other licenses, listed in [DOCKER_LICENSES.md](DOCKER_LICENSES.md).

Independent project, not affiliated with, endorsed by or sponsored by Immich. "Immich" is a trademark of its owner, used only to say what the tool works with. Use at your own risk.
