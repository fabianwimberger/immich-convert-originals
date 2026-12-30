---
icon: lucide/workflow
---

# How it works

## From selection to result

```mermaid
flowchart TB
    A[Pick assets<br/>library, album, dates, selection] --> B[Download<br/>checksum checked]
    B --> C[Convert<br/>and validate]
    C --> D{Smaller than<br/>the original?}
    D -->|no| E[Retry<br/>stronger compression]
    E -->|still larger| F([Skipped<br/>original kept]):::out
    D -->|yes| G{Run type}
    E -->|smaller| G
    G -->|dry run| H([Report only]):::out
    G -->|local| I([Folder on disk<br/>Immich untouched]):::out
    G -->|upload| J([Replace in Immich]):::out
    classDef out fill:#c9663f66,stroke:#c9663f
```

1. **Pick.** Choose the whole library, an album, a date range or a selection from Browse. The asset browser filters by type, album, archived and deleted state.
2. **Download.** Each asset goes to a temporary directory of the run. Its checksum is verified, except for external library assets.
3. **Convert and validate.** A failed conversion leaves the original as it is.
4. **Compare sizes.** A larger output is retried with stronger compression. If it is still larger, the asset is skipped. Both rules can be changed under Settings → Output & safety.
5. **Finish.** What happens next depends on the run type.

A dry run downloads and converts but writes nothing to Immich. **Apply this dry run** on a finished dry run converts the proposed assets with the settings saved in that dry run.

## Replacing the original in upload mode

```mermaid
sequenceDiagram
    participant C as Converter
    participant I as Immich
    C->>I: upload the new file
    C->>I: copy metadata, albums, stack
    C->>I: is the new asset there?
    I-->>C: yes
    C->>I: delete the original (to trash)
    Note over C,I: a failure before the delete removes the upload
```

The original is deleted only after the new asset is uploaded, has its metadata and is found again in Immich. If the delete itself fails, both assets remain and the run shows a partial success. Deleted originals go to Immich's trash.

The same photo in Immich before and after a run with AVIF as the target:

<div class="grid" markdown>

![Immich info panel before conversion: a 2.1 MiB JPEG in the album Lake trip](../assets/immich-before-light.webp#only-light){ width="330" }
![Immich info panel before conversion: a 2.1 MiB JPEG in the album Lake trip](../assets/immich-before-dark.webp#only-dark){ width="330" }

![Immich info panel after conversion: a 908 KiB AVIF with the same date and camera data, still in Lake trip](../assets/immich-after-light.webp#only-light){ width="330" }
![Immich info panel after conversion: a 908 KiB AVIF with the same date and camera data, still in Lake trip](../assets/immich-after-dark.webp#only-dark){ width="330" }

</div>

## Local mode

Files are written to `<local output dir>/<year>/<month>/`, optionally with the original alongside. Existing files are never overwritten: a colliding name gets a `-2`, `-3`, ... suffix, shared by the converted file, its live photo video and the kept original.

## What gets converted

| Type | Input | Output |
|---|---|---|
| Images | JPEG, PNG, WebP, HEIC, AVIF, TIFF, GIF, BMP | JPEG XL, HEIC or AVIF |
| Videos | MP4, MOV, MKV | AV1 or HEVC in MP4 |

- JPEG to JPEG XL is a lossless, bit-exact repack.
- You can exclude input formats and choose which source video codecs to convert, for example leave AV1 alone when targeting HEVC.
- Assets already in the target format or codec are skipped, and a later run skips assets already converted.

## Live and motion photos

The still is converted and stays linked to its video. Motion photos with an embedded video (Google, Samsung, OnePlus) are stored as the still alone. Re-encoding the live photo video is on by default and lossy; turn off **Convert live photo videos** under Settings → Videos. Local mode saves the video next to the still.

## Progress and history

Progress arrives over WebSocket. History keeps a result and error for every asset; you can retry only the failures or export them as CSV.

<figure markdown="span">
  ![Finished dry run with the size before and after for each file](../assets/dry-run-light.webp#only-light)
  ![Finished dry run with the size before and after for each file](../assets/dry-run-dark.webp#only-dark)
  <figcaption>A finished dry run</figcaption>
</figure>
