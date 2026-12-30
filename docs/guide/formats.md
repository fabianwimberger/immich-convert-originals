---
icon: lucide/image
---

# Image Formats

The target format decides whether pixels stay untouched and how easily a converted original opens outside Immich.

| Target | Source pixels | Opens outside Immich |
|---|---|---|
| JPEG XL (JXL) | JPEG sources are repacked losslessly; every other source is re-encoded lossily | Browsers and desktop viewers handle JXL; iOS and most Android apps do not, so a downloaded original needs another app or a converter |
| HEIC | Always re-encoded lossily | Apple devices and Windows 10+ with the HEIF codec; many Android apps and desktop viewers cannot read it |
| AVIF | Always re-encoded lossily | Current browsers and Windows 11; older viewers and some phones cannot |

Inside Immich you see its generated previews, so the format matters only when you download or share an original. Videos are AV1 or HEVC in MP4, depending on the target codec.
