---
icon: lucide/sliders-horizontal
---

# Custom encoder arguments

Encoder-specific extra arguments live under Settings → Images → Advanced image settings (Extra cjxl arguments and Extra ImageMagick arguments) and Settings → Videos → Advanced video settings (Extra ffmpeg arguments). The text is split with shell-style quoting (`-set comment 'a b'`) and appended to the command the app builds, so the built-in flags always stay. It is never run through a shell.

| Setting | Tool | Placed |
|---------|------|--------|
| Extra cjxl arguments | `cjxl`, the lossless JPEG to JXL repack | just before the input file |
| Extra ImageMagick arguments | `magick`/`convert`, every other image conversion and the JPEG to JXL fallback when `cjxl` is missing or fails | just before the output file |
| Extra ffmpeg arguments | `ffmpeg`, all video conversion | just before the output file |

They apply to both the first pass and the retry pass, and to live photo videos when those are converted. A run started through the API can override each one with `image_cjxl_args`, `image_magick_args` or `video_ffmpeg_args`; an empty string means none for that run.

**You are responsible for what you enter.** Arguments are passed as typed, with no allowlist, and an invalid flag fails the conversion. Where a flag is given twice the tool decides which wins, and the app does not merge them: for example a custom `-svtav1-params` replaces the built-in HDR parameters, and a custom `-map` replaces the stream selection. The exact command is logged at `LOG_LEVEL=DEBUG`.
