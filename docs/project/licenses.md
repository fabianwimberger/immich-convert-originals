---
icon: lucide/scale
---

# Licenses

The project is licensed under the [MIT License](https://github.com/fabianwimberger/immich-convert-originals/blob/main/LICENSE).

## Third-party components

| Component | License | Source |
|-----------|---------|--------|
| libjxl | [BSD-3-Clause](https://github.com/libjxl/libjxl/blob/main/LICENSE) | https://github.com/libjxl/libjxl |
| FFmpeg | [GPL-2.0+](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html) (Alpine build links x264/x265) | https://ffmpeg.org/ |
| libheif | [LGPL-3.0+](https://github.com/strukturag/libheif/blob/master/COPYING) | https://github.com/strukturag/libheif |
| ImageMagick | [Apache-2.0](https://imagemagick.org/script/license.php) | https://imagemagick.org/ |
| ExifTool | [Artistic/GPL](https://exiftool.org/#license) | https://exiftool.org/ |
| FastAPI | [MIT](https://github.com/fastapi/fastapi/blob/master/LICENSE) | https://fastapi.tiangolo.com/ |
| SQLAlchemy | [MIT](https://github.com/sqlalchemy/sqlalchemy/blob/main/LICENSE) | https://www.sqlalchemy.org/ |

These components run as separate subprocesses and do not change this project's
MIT license. The Docker image also ships codec libraries (x264, x265, libaom,
dav1d, rav1e, SVT-AV1) with their own GPL/LGPL requirements: see
[DOCKER_LICENSES.md](https://github.com/fabianwimberger/immich-convert-originals/blob/main/DOCKER_LICENSES.md)
for the full breakdown and [NOTICE](https://github.com/fabianwimberger/immich-convert-originals/blob/main/NOTICE)
for the image notice.
