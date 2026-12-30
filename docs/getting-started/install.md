---
icon: lucide/download
---

# Installation

You need Docker and Immich v3.2 or newer. The app uses the cursor-based search API that Immich added in v3.2.

## 1. Create an API key

In Immich, open **Account Settings → API Keys** and give the key these permissions:

| Permission | |
|---|---|
| `asset.read` | `asset.view` |
| `asset.download` | `asset.upload` |
| `asset.update` | `asset.copy` |
| `asset.delete` | `album.read` |
| `user.read` | |

## 2. Start the app

=== "Docker run"

    ```bash
    mkdir -p immich-converter/data && cd immich-converter # (1)!
    docker run -d \
      --name immich-library-converter \
      --restart unless-stopped \
      -p 8000:8000 \ # (2)!
      -v ./data:/app/data \
      ghcr.io/fabianwimberger/immich-convert-originals:latest
    ```

    1.  Create `data/` yourself. Docker creates a missing folder as root, and the container runs as uid 1000.
    2.  If port 8000 is taken, change the first number, for example `8050:8000`.

=== "Docker Compose"

    Builds the image from source.

    ```bash
    git clone https://github.com/fabianwimberger/immich-convert-originals.git
    cd immich-convert-originals
    mkdir -p data
    docker compose up -d
    ```

=== "Local development"

    Needs `ffmpeg`, ImageMagick with the JXL and HEIC/AVIF delegates, `libjxl-tools` and `exiftool` on the host.

    ```bash
    uv sync --extra dev

    FRONTEND_DIR=./frontend \
    DATABASE_PATH=./data/app.db \
    TEMP_DIR=./data/temp \
    .venv/bin/uvicorn app.main:app --app-dir backend --reload --port 8000
    ```

## 3. Connect to Immich

Open `http://localhost:8000`, go to **Settings → Connection** and enter the URL and the key. The URL must include `/api`, for example `https://photos.example.com/api`.

<figure markdown="span">
  ![Connection settings with URL and stored API key](../assets/settings-light.webp#only-light)
  ![Connection settings with URL and stored API key](../assets/settings-dark.webp#only-dark)
  <figcaption>Connection settings</figcaption>
</figure>

## 4. Try a dry run

Select a few assets on **Browse**, press **Convert**. Keep **Dry run, preview only** checked and press **Start dry run**. Nothing in Immich changes.
