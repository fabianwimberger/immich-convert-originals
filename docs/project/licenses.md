---
icon: lucide/scale
---

# Licenses

The project is licensed under the [MIT License](https://github.com/fabianwimberger/immich-convert-originals/blob/main/LICENSE). The [Third-Party Licenses table](https://github.com/fabianwimberger/immich-convert-originals/blob/main/README.md#third-party-licenses) in the README lists the main components.

The Docker image also ships codec libraries (x264, x265, libaom, dav1d, rav1e, SVT-AV1) with their own GPL/LGPL requirements: see [DOCKER_LICENSES.md](https://github.com/fabianwimberger/immich-convert-originals/blob/main/DOCKER_LICENSES.md) for the full breakdown and [NOTICE](https://github.com/fabianwimberger/immich-convert-originals/blob/main/NOTICE) for the image notice. The app invokes external tools as separate subprocesses and never links against them, so their licenses do not change this project's MIT license.
