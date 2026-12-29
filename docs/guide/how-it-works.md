---
icon: lucide/workflow
---

# How It Works

```mermaid
flowchart LR
    A[Browse / filter library] --> B[Start a run]
    B -->|download| C[Original asset]
    C --> D{Type}
    D -->|Image| E[Image encode<br/>JXL / HEIC / AVIF]
    D -->|Video| F[AV1 or HEVC encode]
    E --> K{Output mode}
    F --> K
    K -->|Upload| G[Upload new asset]
    K -->|Local| L[Write to local disk]
    G --> H[Copy metadata<br/>EXIF, GPS, albums]
    H --> I[Delete original]
    I -.->|live progress| J[Browser via WebSocket]
    L -.->|live progress| J
```

Each asset is downloaded to a per-run temporary directory, transcoded (skipped if it is already in the target format), and validated; an output larger than the input is retried with more compression.

In upload mode the new asset is uploaded, its metadata is copied, and the upload is verified. Only then is the original deleted, which moves it to Immich's trash for 30 days. In local mode the file is written to `<local output dir>/<year>/<month>/` and nothing in Immich changes. Existing files are never overwritten: a colliding name gets a `-2`, `-3`, ... suffix shared by the converted file, its live photo video and the kept original.

If any step fails, the new asset is cleaned up and the original is preserved. The outcome is recorded either way, so a failed run shows up in History with the exact error.
