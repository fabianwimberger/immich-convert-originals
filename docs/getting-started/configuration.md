---
icon: lucide/settings
---

# Configuration

Everything behavioral — Immich connection, encoding defaults, filters, output mode — is configured from the **Settings** page in the web UI, no restart required. Settings are grouped into tabs:

| Tab | Contents |
|-----|----------|
| Connection | Immich API base URL and API key, and optional insecure TLS for a trusted self-signed certificate |
| What to convert | Asset types, archived/deleted inclusion, source image formats and video codecs |
| Images | Target image format and quality/distance; **Advanced image settings** holds retry values, JXL effort, and extra cjxl/ImageMagick arguments |
| Videos | Target video codec, CRF, dimension, audio bitrate, and the top-level **Convert live photo videos** checkbox (on by default, lossy); **Advanced video settings** holds presets, retry values, and extra ffmpeg arguments |
| Output & safety | Upload vs local output, local output directory, keep-originals, external library assets, larger-output retry behavior, and concurrency |

The only environment variables the app reads are infrastructure that has to exist before the database is reachable, and none of them need to be set for a normal install:

| Variable | Description | Default |
|----------|-------------|---------|
| `DATABASE_PATH` | Path to the app's SQLite database (settings + run history) | `/app/data/app.db` |
| `TEMP_DIR` | Scratch directory for in-flight downloads/transcodes | `/app/temp` |
| `LOG_LEVEL` | Log verbosity | `INFO` |
| `CORS_ORIGINS` | Comma-separated origins allowed to call the API | `http://localhost:8000,http://127.0.0.1:8000` |

See [Custom encoder arguments](../guide/custom-arguments.md) for the extra-arguments fields under Settings → Images → Advanced image settings and Settings → Videos → Advanced video settings.
