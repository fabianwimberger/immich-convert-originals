# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v2.13.1] - 2026-12-30

The "Format guidance" link on the Settings page opens the right page again.

### Fixes

- "Format guidance" links to the image formats page of the documentation. The README section it pointed to no longer exists.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Documentation](https://fabianwimberger.github.io/immich-convert-originals/)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.13.0...v2.13.1)

## [v2.13.0] - 2026-12-29

The Settings page is redesigned, deployment security is hardened, and the documentation site is published.

### Security

- Responses now send a Content-Security-Policy that limits scripts to same-origin files, plus `X-Frame-Options: DENY`, so embedding the web UI in a frame or iframe is blocked. Inline styles and WebSocket connections to any `ws:`/`wss:` host stay allowed for the UI, and `/docs` and `/redoc` skip the header.
- Changing the Immich API base URL now clears the stored API key, so the key must be re-entered for the new server.
- Run snapshots no longer store the API key; existing snapshots are scrubbed at startup, and SQLite is vacuumed after scrubbing when possible. Older runs and previews only run while Settings points at the same server. If you upgrade from a version that stored keys in run snapshots, rotate that Immich API key. Retrying failed assets and applying a preview now return 424 when the key for the run's server is missing.
- Redirects from Immich to a different scheme, host or port are refused instead of forwarding the API key.
- Immich API base URLs containing a username or password (`user:pass@`) are rejected with 422; remove the credentials from the URL. Untrusted filenames, album names, errors and configured values are escaped in the UI, local output paths reject traversal from Immich-supplied names, and failure CSV exports neutralize spreadsheet formulas.
- The SQLite database file and its WAL/SHM files are restricted to mode 0600.

### Changed

- The Settings page is split into Connection, What to convert, Images, Videos and Output & safety tabs with a single sticky save bar, dirty tracking across tabs, inline validation and a Clear API key action. Saving sends only changed fields.

### Fixes

- Album searches now apply the archived, deleted, filename, asset type and date filters consistently with library searches, and locked assets stay excluded.
- Local output no longer overwrites duplicate filenames: collisions get a `-2`, `-3`, ... suffix shared by the converted file, its live-photo video and the kept original.
- Skipped or failed outcomes that did not replace an asset no longer add bytes to run totals or savings.
- Settings API validation rejects invalid output modes, non-absolute local output directories, unknown asset types, image formats or video codecs, and malformed audio bitrates.
- Narrow-screen checkbox rows keep their labels and defaults aligned; switching the video target codec preserves source-codec selections; the sticky save bar covers scrolled content; and the extra ffmpeg arguments hint covers both AV1 and HEVC options.
- Release checks update pinned base images in both Dockerfiles, and pull-request Docker builds run when `uv.lock` changes.

### Dependencies

- FastAPI 0.168.3 → 0.168.5.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Documentation](https://fabianwimberger.github.io/immich-convert-originals/)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.12.1...v2.13.0)

## [v2.12.1] - 2026-12-21

The web UI keeps the header and status bar compact on phones, and FastAPI and uvicorn are updated.

### Fixes

- On phones, the view header stays on one line and the status bar drops its cell borders and the connection status and savings already shown elsewhere. The tab bar in an installed app clears the gesture bar and side insets. Desktop is unchanged.

### Dependencies

- FastAPI 0.167.0 → 0.168.3, uvicorn 0.56.0 → 0.58.0.
- ruff 0.17.7 → 0.17.8, mypy 2.4.1 → 2.5.0.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.12.0...v2.12.1)

## [v2.12.0] - 2026-12-18

Completed dry runs can be applied as real runs, and Immich search uses cursor pagination instead of the deprecated `page` field.

### Features

- Completed dry runs have a Convert action in the History list, the run detail and the finished dry-run summary. It shows the target formats, output mode, retry setting and concurrency the dry run used, then starts a real run for the assets it proposed to convert with the same saved settings.

### Fixes

- Library search and Browse paging now use Immich's cursor-based search API instead of the deprecated `page` field. Immich v3.2 or newer is required.
- Refreshing page 1 drops stale cached pages, so later pages do not skip or repeat assets after the library changes.

### Testing

- Integration tests pass against Immich v3.3.6.

### Dependencies

- FastAPI 0.165.1 → 0.167.0, uvicorn 0.55.0 → 0.56.0, SQLAlchemy 2.1.9 → 2.1.10.
- ruff 0.17.6 → 0.17.7.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.11.1...v2.12.0)

## [v2.11.1] - 2026-12-13

Converted videos keep the metadata ffmpeg drops, such as the camera model.

### Features

- Converted videos keep source metadata that ffmpeg leaves behind, including the DJI camera model, Apple Keys tags (make, model, Live Photo content identifier and lens) and the Windows rating. If that metadata cannot be copied, the conversion fails and the original is kept, instead of replacing it with a copy that has less metadata.
- The release image lists every installed Alpine package in `/usr/share/licenses/APK_PACKAGES.txt`.

### Testing

- Integration tests pass against Immich v3.3.6.

### Dependencies

- FastAPI 0.165.0 → 0.165.1, uvicorn 0.54.0 → 0.55.0.
- httpx 0.28.1 → 0.29.0, ruff 0.17.5 → 0.17.6.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.11.0...v2.11.1)

## [v2.11.0] - 2026-11-22

Videos can be transcoded to HEVC as well as AV1, and a run converts only the source codecs you leave checked.

### Features

- Choose the video target codec on the Settings page: AV1 (default) or HEVC. HEVC is encoded with x265, tagged `hvc1` for Apple playback, and uses AAC audio (AV1 keeps Opus). Each codec has its own CRF, retry CRF and preset.
- A new "Source codecs to convert" list, like the image formats one, lets you leave some video codecs alone, for example AV1 sources when targeting HEVC. Videos already in the target codec are always skipped.
- Runs can override the video codec from the Convert view or the API (`video_target_codec`, `convert_video_codecs`). Live photo videos follow the same target and list.

### Testing

- Integration tests pass against Immich v3.3.6.

### Dependencies

- FastAPI 0.162.0 → 0.165.0, SQLAlchemy 2.1.8 → 2.1.9.
- pytest-asyncio 1.4.1.post1 → 1.5.0, ruff 0.17.4 → 0.17.5.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.10.0...v2.11.0)

## [v2.10.0] - 2026-11-13

Takes flags the settings do not cover, converts live photo videos by default, and lays the Settings page out in three columns.

### Features

- Custom encoder arguments for `cjxl`, ImageMagick and `ffmpeg`, set on the Settings page. They are appended to the built-in command, apply to retry passes and live photo videos, and can be overridden per run through the API.
- The Settings page stacks its six cards in three independent columns: a short card no longer leaves a hole beside a tall one, and the columns fall back to two and then one as the window narrows.
- Live photo videos are converted by default, so a live photo does not end up with a converted still next to an untouched video. The original video is kept when the re-encode comes out larger, and existing installs keep their stored value.

### Fixes

- A settings value that fails validation shows its message next to the Save button instead of `[object Object]`.
- A settings update that sends an explicit `null` field no longer fails with a server error; the field keeps its stored value, as an omitted field already did.

### Testing

- Integration tests pass against Immich v3.3.6.

### Dependencies

- SQLAlchemy 2.1.6 → 2.1.8, websockets 17.3 → 17.4.
- types-requests 2.33.0.20261006 → 2.33.0.20261030.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.9.0...v2.10.0)

## [v2.9.0] - 2026-11-06

Explains what each target format keeps, and lets a self-signed Immich instance be reached.

### Features

- The target-format selector carries a short note on what each format does to the pixels and which applications open the result outside Immich, with a matching README section.
- An opt-in setting skips TLS certificate verification for the Immich API and upload connections, for instances behind a self-signed certificate. Verification stays on by default, and a run keeps the value it started with.

## [v2.8.0] - 2026-10-26

Faster browsing and a Convert view that stays accurate when the live connection drops.

### Features

- Shift-click selects a whole range of assets in Browse, and the page size goes up to 1000.
- The Convert view re-syncs when its live-update connection drops: the summary refreshes on reconnect and on a timer, and the per-asset log rebuilds from stored outcomes.
- Thumbnails scroll faster: the server caches them in memory, the browser keeps them for a day, and offscreen tiles skip rendering.

### Fixes

- Clicking a tile's checkbox directly no longer leaves the tile highlighted with the box unchecked.

### Testing

- Integration tests pass against Immich v3.3.5.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.7.1...v2.8.0)

## [v2.7.1] - 2026-10-24

A failed checksum lookup no longer lets a conversion through unverified.

### Fixes

- Fail closed when the asset checksum lookup fails: a non-200 response, timeout or connection error aborts the asset instead of treating it as "no checksum to verify" and deleting the original afterwards. External library assets still skip verification on purpose.

### Dependencies

- FastAPI 0.161.1 → 0.162.0.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.7.0...v2.7.1)

## [v2.7.0] - 2026-10-23

Ships a redesigned web UI.

### Features

- New web UI with a side rail for Browse, Convert, History and Settings, a thumbnail grid with format and size, and a live strip that follows download, transcode, upload and verify for the running conversion. It follows the system light or dark theme and becomes a bottom tab bar on phones.

### Testing

- Integration tests pass against Immich v3.3.5.

### Dependencies

- FastAPI 0.142.2 → 0.161.1, SQLAlchemy 2.1.2 → 2.1.6, websockets 17.1 → 17.3.
- Ruff 0.16.10 → 0.17.2, types-requests 2.33.0.20260906 → 2.33.0.20261006, setuptools ≥ 84.0.0 → ≥ 84.2.1.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.6.1...v2.7.0)

## [v2.6.1] - 2026-10-10

Stops rotated HEIC and AVIF photos from carrying a stale orientation tag after conversion.

### Fixes

- A rotated HEIC or AVIF converted to JPEG XL, AVIF, or HEIC no longer keeps its EXIF `Orientation` tag. The converted pixels are already upright, so viewers that trust the tag rotated the photo a second time or swapped its width and height. JPEG sources are unchanged.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.6.0...v2.6.1)

## [v2.6.0] - 2026-10-10

Keeps live and motion photos intact when their still is converted, and converts assets from Immich external libraries, which previously failed at download.

### Features

- Live and motion photos are supported: the converted still stays linked to its video, and the video is kept as it is by default. This covers stills with a separate video (iPhone) and motion photos with an embedded video (Google Pixel, Samsung, OnePlus).
- Motion photos are stored as the still alone, with the embedded video cut off before conversion. JPEG → JXL remains a bit-exact repack of the still, including an Ultra HDR gain map.
- Add a **Convert live photo videos** setting (Settings → Videos, off by default). When on, the video of a live or motion photo is re-encoded to AV1 with the video settings and replaces the old one, which Immich removes together with the original still. The existing video is kept if it is already AV1 or the result is not smaller.
- Local output mode saves a live photo's video next to the converted still.
- Add a **Convert external library assets** setting (Settings → Output, off by default) for upload mode. When on, the converted file is stored in Immich's own storage and the original is deleted from the external folder when Immich empties its trash.

### Fixes

- Converting a live or motion photo no longer loses its video: the converted asset was not linked to it, so Immich deleted the video together with the original once the trash was emptied.
- A converted motion photo no longer makes Immich attach a broken clip read from the end of the converted file.
- Live photo videos are no longer listed in Browse or converted on their own when archived assets are included.
- A motion photo whose video Immich has not extracted is skipped instead of converted.
- Retrying an asset after a failed attempt no longer ends with both the original and its replacement in the trash: Immich answers the repeated upload with the earlier copy, which the failed attempt had moved to the trash, and that copy is now restored before it is used.
- Video conversion encodes the first video stream. Clips with a second, larger stream, such as those in Google Pixel motion photos, failed to encode.
- External library assets no longer fail with `Checksum mismatch`: Immich reports a path hash instead of a content checksum for them, so the download check is skipped for these assets.
- External library assets are skipped in upload mode instead of failing, unless the new setting is on. Local output mode converts them without it.

### Testing

- Verified against Immich v3.0.3 with sample files from OnePlus 12, Google Pixel 6 to 8a, Samsung (JPEG and HEIC), and iPhone (HEIC and JPEG with MOV), for JXL, HEIC, and AVIF targets.
- Integration tests also pass against Immich v3.3.1. OnePlus 12, Google Pixel 8a, Samsung (JPEG and HEIC), and iPhone sample files were converted on a live Immich v3.3.1 library, with and without video conversion.

### Dependencies

- SQLAlchemy 2.1.0 → 2.1.2, Uvicorn 0.53.0 → 0.54.0, FastAPI 0.141.1 → 0.142.2.
- Ruff 0.16.9 → 0.16.10, mypy 2.3.1 → 2.4.0.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.5.2...v2.6.0)

## [v2.5.2] - 2026-10-03

Consolidates Python dependencies across local development, CI, the runtime image, and the integration runner.

### Fixes

- Keep runtime and development dependencies in one configuration with the existing pinned versions.
- Use virtual environments for local commands, CI, and container installations.

### Features

- Add multi-stage runtime and integration runner builds.
- Add a local type-check command alongside lint, format, and test commands.

### Dependencies

- SQLAlchemy 2.0.54 → 2.1.0, retaining the asyncio extra.
- Ruff 0.16.8 → 0.16.9, retaining the existing lint rules.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.5.1...v2.5.2)

## [v2.5.1] - 2026-10-01

Installs SQLAlchemy's asyncio dependencies explicitly and uses the latest release image in Docker instructions.

### Dependencies

- Install SQLAlchemy with the `asyncio` extra so greenlet is available.

### Fixes

- Use the `latest` container tag in Docker examples.
- Remove redundant comments and docstrings while retaining explanations of asset safety.

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Full changelog](https://github.com/fabianwimberger/immich-convert-originals/compare/v2.5.0...v2.5.1)

## [v2.5.0] - 2026-09-26

Sorts album dropdowns alphabetically and fixes timestamp display and partner-shared asset handling.

### Features

- Sort album dropdowns A-Z (thanks to @hirenshah)

### Fixes

- Store run and asset timestamps as timezone-aware UTC, so the run history shows the correct local time and the failure CSV exports ISO 8601 (thanks to @arjankapteijn)
- Skip assets owned by another account (partner shares and others' shared albums) in upload mode instead of failing with `no asset.copy.access` (thanks to @p0krawczyk)

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v2.4.2] - 2026-09-19

Reports the package version in the OpenAPI schema and tidies the lint tooling.

### Fixes

- Report the package version in the OpenAPI schema instead of the framework default

### CI

- Install lint tools from `requirements-dev.txt` and pin the ruff rule set
- Update the pinned lint tools to their latest versions

### Documentation

- Add a troubleshooting section to the README

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v2.4.1] - 2026-09-11

Fixes a large-upload timeout bug and an AV1 transcode failure on certain SDR sources.

### Fixes

- Fix large video uploads failing after ~10s regardless of file size, caused by reusing the short connect-timeout for the whole upload body instead of only the connection phase (thanks to @arjankapteijn)
- Fix AV1 transcode failing on SDR videos mistagged with gbr/rgb color metadata by older phone/WhatsApp encoders (thanks to @arjankapteijn)

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)

## [v2.4.0] - 2026-09-04

HDR sources now keep their color, and TIFF conversion is fixed.

### Features

- Encode HDR10/HLG video with 10-bit BT.2020 instead of flattening to SDR — HDR is detected via `color_transfer` and carried through to the AV1 output; SDR sources are unaffected

### Fixes

- Add the missing TIFF ImageMagick dependency to the Docker image, fixing TIFF conversion (thanks to @salvah22)

### Dependencies

- Bump fastapi, uvicorn, sqlalchemy, websockets, ruff, mypy, setuptools, and responses to their latest patch/minor versions

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)

## [v2.3.0] - 2026-08-15

Encoder effort now applies wherever a JPEG XL target does, not just the JPEG lossless repack.

### Features

- Apply JPEG XL encoder effort to every target format, not only the JPEG->JXL cjxl repack — PNG, HEIC, and other sources going through ImageMagick's encoder now respect it too
- Raise the effort range from 1-9 to 1-10 to match libjxl 0.11.x

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)

## [v2.2.0] - 2026-08-14

Adds control over JPEG XL repack compression effort, plus a URL-configuration fix and routine dependency maintenance.

### Features

- Configurable `cjxl --effort` (1-9, default 7) for the JPEG->JXL lossless repack, settable on the Settings page and as a per-run override -- existing installs upgrade automatically and default to 7

### Fixes

- Settings page and README now call out that the Immich API base URL needs the `/api` suffix, and a failed test-connection hints at it when a 404 looks like a missing suffix
- README now notes the Docker image is multi-arch (`linux/amd64`, `linux/arm64`) and pulls the right one automatically

### Dependencies

- Bumped fastapi, uvicorn, websockets, and ruff

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v2.1.0] - 2026-07-24

Adds control over which formats get converted and how they leave your library, plus routine dependency maintenance.

### Features

- Choose HEIC or AVIF as the output format instead of JPEG XL, each with its own quality setting
- Exclude specific input formats from a run entirely (e.g. leave HEIC untouched, only convert JPEG)
- Local-only output mode: write converted files to disk under `<year>/<month>` instead of uploading, with an option to keep the original alongside -- nothing in Immich is touched
- Settings page redesigned with a description, default, and example under every field, regrouped by concern

### Fixes

- Settings no longer seed from `.env` files -- the database is now the single source of truth, with an automatic upgrade path for existing installs
- Corrected third-party license documentation: FFmpeg is GPL-2.0-or-later as built by Alpine (not LGPL-only, since libavcodec links x264/x265), and added the previously-undocumented libheif/libde265/x265/x264/libaom/dav1d/rav1e/SVT-AV1 entries

### Dependencies

- Bumped fastapi, mypy, ruff, types-requests, and websockets
- Bumped actions/setup-python to v7
- Pinned CI's ruff/mypy versions to stop lint from breaking on upstream rule changes

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v2.0.2] - 2026-07-18

Follow-up fixes from further real-world testing of run stability and live progress reporting.

### Fixes

- Cancelling a run now actually ends with status "cancelled" instead of silently reporting "completed"
- Progress counters can no longer be broadcast out of order, and the aggregate counter update is throttled instead of sent once per asset, keeping the live view responsive on very large runs
- exiftool metadata-copy failures keep their real error message instead of a generic one, and the JXL container rewrap exiftool needs to hold EXIF/XMP data is now accepted instead of rejected
- Skipped and failed-transcode outcomes no longer show a false "100% saved" when no output was actually produced
- Video max dimension and audio bitrate settings fields now spell out the expected units/format
- `.env.example`'s Immich connection fields are blank instead of a placeholder that gets silently treated as "configured" after a database reset

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v2.0.1] - 2026-07-18

Fixes the app freezing during runs with many fast skips, along with the underlying database and crash-recovery issues that caused it.

### Fixes

- Live run log no longer rebuilds its entire table on every progress message — this froze the browser tab once fast, high-volume skips piled up
- SQLite writes are now batched into one transaction per asset and use WAL mode instead of the default rollback journal, removing the lock contention that serialized writers and blocked reads during a run
- A failure in one asset's pipeline is now recorded and skipped over instead of aborting the whole run and deleting other in-flight assets' working files
- A run interrupted by a crash or restart is now marked failed on startup instead of staying stuck "running" forever, which previously blocked retrying it

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v2.0.0] - 2026-07-18

Replaces the command-line tool with a self-hosted web GUI for browsing and converting your Immich library.

### Features

- Browse assets by album or date range with thumbnails, then start a conversion run from the browser
- Live per-asset progress log during a run — filename, format, size before/after, and savings as each asset resolves
- Run history with retry-failed and CSV export of failures
- Dry runs preview real converted sizes (download + transcode, no upload) instead of a no-op
- Settings page for the Immich connection, transcode parameters, and default asset-type/archived/deleted filters

### Fixes

- Asset browsing sorts newest-first instead of oldest-first
- Browse page recovers automatically after connecting Immich, no manual reload needed
- New-run defaults now respect the saved asset-type/archived/deleted settings instead of always selecting images and videos

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v1.2.0] - 2026-07-17

Restores compatibility with Immich v3, which broke this tool by removing several fields and endpoints this project depended on.

### Fixes

- Remove `deviceAssetId`/`deviceId`, both dropped from the v3 asset schema and upload payload — this was causing a `KeyError` on every asset for anyone running Immich v3
- Replace `withArchived` with the new `visibility` enum in `search/metadata`, restoring `INCLUDE_ARCHIVED` filtering
- Replace `isArchived`/`isTrashed` with `visibility` in `copy_asset_data`'s bulk update; clamp out-of-range ratings (0, -1) to null
- Use `PUT /assets/copy` for album and stack association copying instead of a manual per-album loop
- Rebuild `get_album_assets` on `POST /search/metadata` with `albumIds`, since `GET /albums/{id}` no longer returns an `assets` array — fixes a silent data-loss bug where `FILTER_ALBUM_ID` returned zero assets on v3 instead of erroring

### Compatibility

- Verified against a live Immich v3.0.3 instance end to end (full convert/upload/copy/delete pipeline and upload-failure rollback)
- Verified backward-compatible with Immich v2.7.5 by diffing both OpenAPI specs — no version branching needed
- CI now pins integration tests to Immich v3.0.3

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v1.1.1] - 2026-05-09

Immich Library Converter now documents metadata preservation behavior more accurately.

### Fixes

- Clarify that replacement assets preserve EXIF/GPS data, favorite/archive/rating state, and album membership
- Align package version metadata with the release version
- Remove warning symbols from README safety text

### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)

## [v1.1.0] - 2026-05-09

CI compatibility and robustness fixes for album date filtering and download integrity verification.

### Fixes
- Album date filter now parses ISO strings to datetime before comparing — eliminates reliance on lexicographic string ordering
- Base64-decode Immich checksum before hex comparison — fixes download checksum verification that always failed
- copy_asset_data now reports album-add failures instead of silently swallowing them
- copy_asset_data only sends metadata fields explicitly present in the source asset response
- download_original fetches and verifies asset checksum from Immich before returning success
- transcode no longer runs exiftool for JPEG→JXL via cjxl (lossless repack already preserves EXIF)
- Removed dead _parse_date from config.py and dead assignment in interactive.py last_month preset
- Dockerfile ENTRYPOINT changed from python main.py to python -m app

### Documentation & Links
- https://github.com/fabianwimberger/immich-convert-originals

## [v1.0.1] - 2026-04-25

Robustness fix for malformed EXIF metadata and routine dependency updates.

### Fixes

- Handle malformed EXIF gracefully instead of aborting the run

### CI

- Bump actions/cache from 4 to 5

### Dependencies

- Bump tqdm from 4.67.1 to 4.67.3
- Bump responses from 0.25.0 to 0.26.0
- Update mypy requirement to >=1.20.1
- Update setuptools requirement to >=82.0.1
- Update types-requests requirement

### Chores

- Added community health files


### Documentation & Links

- [README](https://github.com/fabianwimberger/immich-convert-originals#readme)
- [Container image](https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals)

## [v1.0.0] - 2026-04-19

**The first official release of a batch-transcoder that shrinks an Immich library to JPEG XL and AV1 in place — preserving EXIF, GPS, albums, and faces.**

Walks every asset in your Immich library, transcodes images to JPEG XL and videos to AV1, uploads the new version, copies all metadata, and removes the original. Typically reclaims 20–40% on photos and 30–50% on videos with no visible quality loss.

---

### Features

- **Image conversion** — JPEG, PNG, WebP, HEIC → JPEG XL (lossless JPEG repack via cjxl)
- **Video conversion** — MP4, MOV, MKV → AV1 in MP4 (SVT-AV1, Opus audio)
- **Metadata preservation** — EXIF, GPS, tags, albums, faces
- **Smart retry** — re-encodes with more compression if output is larger than input
- **Resumable runs** — SQLite state DB; interrupted runs skip already-converted assets, SIGINT handled gracefully
- **Dry-run mode** — preview every change before executing
- **Interactive wizard** — `--interactive` guided setup
- **Filters** — by date range, album, or asset type
- **Concurrency control** — configurable parallel workers

---

### Encoding Defaults

| Kind  | Tool     | Parameters                            |
|-------|----------|---------------------------------------|
| Image | cjxl     | distance=1.0 (visually lossless)      |
| Video | SVT-AV1  | CRF 36, preset 4, 1080p max dimension |
| Audio | Opus     | 64 kbps                               |

---

### Quick Start

```bash
mkdir immich-converter && cd immich-converter
curl -O https://raw.githubusercontent.com/fabianwimberger/immich-convert-originals/main/.env.example
mv .env.example .env
# edit .env with your Immich URL + API key, then:
mkdir -p work
docker run --rm --env-file .env -v ./work:/work \
  ghcr.io/fabianwimberger/immich-convert-originals:1.0.0
```

Defaults to dry run. Once happy, set `DRY_RUN=false` in `.env` and re-run. See the [README](https://github.com/fabianwimberger/immich-convert-originals#readme) for Docker Compose and local Python options.

**Use at your own risk.** This tool deletes originals after conversion (recoverable via Immich trash for 30 days). Always back up first and test on a small batch with `MAX_ASSETS`.

---

### Documentation & Links

- Docs: https://github.com/fabianwimberger/immich-convert-originals#readme
- Docker image: https://github.com/fabianwimberger/immich-convert-originals/pkgs/container/immich-convert-originals
