---
icon: lucide/life-buoy
---

# Troubleshooting

| Symptom | Cause / fix |
|---------|-------------|
| Connection test fails with a 404 | The Immich URL must point at the API root and include the `/api` suffix, e.g. `http://immich:2283/api` or `https://photos.example.com/api`. |
| Connection test fails with "did not return a search cursor" | Immich is older than v3.2. Update Immich; older versions ignore the search filter this app sends. |
| Connection fails on a self-signed certificate | Enable **Allow insecure SSL certificates (self-signed)** under Settings → Connection. This disables TLS certificate verification. Only use it for a trusted server. |
| Connection test or uploads fail with 401/403 | The API key is missing a needed scope. Create it with asset read **and** asset upload permissions in Immich → Account Settings → API Keys; a read-only key authenticates but fails on upload. |
| Saving the Immich API base URL fails with 422 | API base URLs containing `user:pass@` credentials are rejected. Remove the username and password from the URL; use an Immich API key and configure authentication in your reverse proxy or service setup instead. |
| API key is cleared or missing after changing the Immich API base URL | The stored key belongs to the previous server and is cleared when the API base URL changes. Re-enter the key for the new URL and test the connection. Runs (including applying a dry run) read the key from Settings only while Settings points at that run's API base URL, so runs started against another server need a new run or the Settings URL changed back with a key entered. |
| Assets shared by a partner are skipped | They belong to another account, so the API key can't replace them in upload mode; they're skipped instead of failing. Local output mode can still convert them. |
| External library assets are skipped | An upload can't be written into an external library's folder. Use local output mode, or enable **Convert external library assets** under Settings → Output & safety: the converted file then moves into Immich's own storage and the original is deleted from the external folder when Immich empties its trash. |
| Duplicate filenames in local output | Files are never overwritten. A second asset with the same year/month and filename stem is saved with a `-2` (then `-3`, ...) suffix, together with its live photo video and kept original. |
| `Permission denied` writing to `/app/data` | The container runs as uid 1000, but a bind-mount source created by Docker is root-owned. Create the host `data/` directory yourself before the first run (`mkdir -p data`). |
| Transcode fails with a codec or delegate error | Local runs need `ffmpeg`, ImageMagick with the JXL/HEIC/AVIF delegates, `libjxl-tools`, and `exiftool` on the host. Use the Docker image to avoid host codec gaps. |
