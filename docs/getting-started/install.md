---
icon: lucide/download
---

# Installation

Requires Immich v3.2 or newer: the app pages through search results with the cursor-based search API that Immich added in v3.2.

## Option 1: Prebuilt Docker Image (Recommended)

Multi-arch image (`linux/amd64`, `linux/arm64`).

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

## Option 2: Docker Compose (Build Locally)

```bash
git clone https://github.com/fabianwimberger/immich-convert-originals.git
cd immich-convert-originals
mkdir -p data
docker compose up -d
```

## Option 3: Local Development

Needs `ffmpeg`, ImageMagick with the JXL and HEIC/AVIF delegates, `libjxl-tools`, and `exiftool` on the host.

```bash
uv sync --extra dev

FRONTEND_DIR=./frontend \
DATABASE_PATH=./data/app.db \
TEMP_DIR=./data/temp \
.venv/bin/uvicorn app.main:app --app-dir backend --reload --port 8000
```

## First start

Open `http://localhost:8000` afterwards and enter the Immich URL and API key under Settings → Connection. The URL must include the `/api` suffix, e.g. `https://photos.example.com/api`.

If port `8000` is already in use, change the host side of the mapping, for example `-p 8050:8000`, and open `http://localhost:8050`. The container listens on port `8000`.
