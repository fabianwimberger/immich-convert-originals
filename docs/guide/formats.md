---
icon: lucide/image
---

# Image Formats

Target format decides two things: whether the pixels survive untouched, and how easily the converted original opens outside Immich once it is downloaded or shared.

| Target | Source pixels | Opens outside Immich |
|--------|---------------|----------------------|
| JPEG XL (JXL) | JPEG sources are repacked losslessly; every other source is re-encoded lossily | Browsers and desktop viewers handle JXL; iOS and most Android apps do not, so a downloaded original needs another app or a converter |
| HEIC | Always re-encoded lossily | Apple devices and Windows 10+ with the HEIF codec; many Android apps and desktop viewers cannot read it |
| AVIF | Always re-encoded lossily | Current browsers and Windows 11; older viewers and some phones cannot |

Within Immich all three are served through the browser's own transcoding, so the choice only shows up when an original leaves the library. Videos are AV1 or HEVC in MP4, depending on the target codec.
