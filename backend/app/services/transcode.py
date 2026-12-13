"""Transcoding pipeline for image (JPEG XL/HEIC/AVIF) and video conversion."""

import json
import logging
import os
import shutil
import subprocess
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from typing import Any

from app.video_codecs import source_codec_bucket

logger = logging.getLogger(__name__)

# Subprocess timeouts (seconds)
IMAGE_TIMEOUT = 600  # 10 minutes for image transcoding (cjxl, magick)
VIDEO_TIMEOUT = 43200  # 12 hours for video transcoding (ffmpeg)
PROBE_TIMEOUT = 60  # 1 minute for ffprobe
METADATA_TIMEOUT = 120  # 2 minutes for exiftool
VIDEO_METADATA_TIMEOUT = 600  # 10 minutes for exiftool on a whole video file


@dataclass(frozen=True)
class Timeouts:
    image: int = IMAGE_TIMEOUT
    video: int = VIDEO_TIMEOUT
    probe: int = PROBE_TIMEOUT
    metadata: int = METADATA_TIMEOUT
    video_metadata: int = VIDEO_METADATA_TIMEOUT


DEFAULT_TIMEOUTS = Timeouts()

# Unambiguous magic byte signatures.
# Ambiguous formats (RIFF, ftyp-based) are resolved in detect_format().
MAGIC_BYTES = {
    b"\x00\x00\x00\x0c\x4a\x58\x4c\x20\x0d\x0a\x87\x0a": "jxl",  # ISOBMFF container
    b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a": "png",
    b"\xff\xd8\xff": "jpg",
    b"\xff\x0a": "jxl",  # Bare codestream
    b"\x49\x49\x2a\x00": "tiff",  # Little-endian TIFF
    b"\x4d\x4d\x00\x2a": "tiff",  # Big-endian TIFF
    b"\x47\x49\x46\x38": "gif",  # GIF87a or GIF89a
    b"\x42\x4d": "bmp",
}


@dataclass(frozen=True)
class TranscodeResult:
    success: bool
    input_path: str
    output_path: str
    input_bytes: int
    output_bytes: int
    input_format: str
    error: str | None = None


def detect_format(path: str) -> str | None:
    """Detect image or video format from magic bytes."""
    try:
        with open(path, "rb") as f:
            header = f.read(32)

        for magic, fmt in MAGIC_BYTES.items():
            if header.startswith(magic):
                return fmt

        # RIFF container: WebP or AVI
        if header.startswith(b"\x52\x49\x46\x46") and len(header) >= 12:
            if header[8:12] in (b"WEBP", b"WEBX"):
                return "webp"
            if header[8:12] == b"AVI ":
                return "avi"

        # Matroska / WebM
        if header.startswith(b"\x1a\x45\xdf\xa3"):
            return "mkv"

        # ftyp-based containers: HEIC, AVIF, or video (MP4/MOV)
        if len(header) >= 12 and header[4:8] == b"ftyp":
            brand = header[8:12].decode("ascii", errors="ignore").lower()
            if brand in ("heic", "heix", "mif1", "msf1"):
                return "heic"
            if brand in ("avif", "avis"):
                return "avif"
            return "mp4"

        # Older QuickTime without ftyp
        if len(header) >= 8:
            atom_type = header[4:8]
            if atom_type in (b"moov", b"mdat", b"wide", b"skip", b"free", b"pnot"):
                return "mp4"

        return None
    except OSError:
        return None


def detect_video_codec(path: str, timeouts: Timeouts = DEFAULT_TIMEOUTS) -> str | None:
    """Detect video codec using ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=timeouts.probe,
        )
        if result.returncode == 0:
            codec = result.stdout.strip().lower()
            return codec if codec else None
        return None
    except subprocess.TimeoutExpired:
        logger.warning("ffprobe timed out detecting codec for %s", path)
        return None
    except (subprocess.SubprocessError, FileNotFoundError):
        return None


# ffprobe color_transfer value -> SVT-AV1 transfer-characteristics code.
# Anything not in this map (including untagged/SDR streams) is treated as SDR.
HDR_TRANSFER_CHARACTERISTICS = {
    "smpte2084": "16",  # PQ (HDR10 / HDR10+)
    "arib-std-b67": "18",  # HLG
}


def detect_hdr_transfer(path: str, timeouts: Timeouts = DEFAULT_TIMEOUTS) -> str | None:
    """Detect HDR transfer characteristic using ffprobe.

    Returns the ffprobe color_transfer value ("smpte2084" or "arib-std-b67")
    when the stream is tagged HDR, otherwise None -- covers SDR and untagged
    sources the same way.
    """
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=color_transfer",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=timeouts.probe,
        )
        if result.returncode == 0:
            transfer = result.stdout.strip().lower()
            return transfer if transfer in HDR_TRANSFER_CHARACTERISTICS else None
        return None
    except subprocess.TimeoutExpired:
        logger.warning("ffprobe timed out detecting HDR transfer for %s", path)
        return None
    except (subprocess.SubprocessError, FileNotFoundError):
        return None


# ffprobe color_space values SVT-AV1 rejects outside 4:4:4 chroma.
# Ordinary SDR mistagged gbr/rgb (matrix_coefficients=0, "Identity").
IDENTITY_MATRIX_COLOR_SPACES = {"gbr", "rgb"}


def detect_color_space(path: str, timeouts: Timeouts = DEFAULT_TIMEOUTS) -> str | None:
    """Detect video color space (matrix coefficients) using ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=color_space",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=timeouts.probe,
        )
        if result.returncode == 0:
            color_space = result.stdout.strip().lower()
            return color_space if color_space else None
        return None
    except subprocess.TimeoutExpired:
        logger.warning("ffprobe timed out detecting color space for %s", path)
        return None
    except (subprocess.SubprocessError, FileNotFoundError):
        return None


def validate_output(path: str, expected_format: str) -> bool:
    """Validate output file exists, is non-zero, and has correct magic bytes."""
    if not os.path.exists(path):
        return False
    if os.path.getsize(path) == 0:
        return False
    return detect_format(path) == expected_format


def copy_metadata(
    source_path: str,
    dest_path: str,
    timeouts: Timeouts = DEFAULT_TIMEOUTS,
    drop_orientation: bool = False,
) -> tuple[bool, str | None]:
    """Copy EXIF/XMP metadata from source to dest using exiftool.

    Strips any existing metadata from the destination first so that malformed
    tags (e.g. bogus IFD0 dimensions or StripOffsets from camera JPEGs) are
    not carried over by cjxl or ImageMagick.

    -m ignores exiftool's "minor errors", e.g. wrapping a bare JXL codestream
    (ImageMagick's default JXL output) in an ISO BMFF container so it has
    somewhere to hold the EXIF/XMP boxes being written -- exactly what we
    want here, but exiftool refuses to do it unless told the restructuring
    is acceptable.

    drop_orientation leaves the Orientation tag out, for a destination whose
    pixels were already rotated while decoding the source: with the tag kept,
    readers that trust it turn the image a second time or swap its width and
    height.
    """
    try:
        subprocess.run(
            [
                "exiftool",
                "-m",
                "-overwrite_original",
                "-all=",
                "-tagsFromFile",
                source_path,
                *(["-Orientation="] if drop_orientation else []),
                dest_path,
            ],
            capture_output=True,
            check=True,
            timeout=timeouts.metadata,
        )
        return True, None
    except subprocess.TimeoutExpired:
        return False, f"exiftool timed out after {timeouts.metadata}s"
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode(errors="replace") if e.stderr else ""
        return False, f"exiftool failed: {stderr}"
    except FileNotFoundError:
        return False, "exiftool not found"


def copy_video_metadata(
    source_path: str,
    dest_path: str,
    timeouts: Timeouts = DEFAULT_TIMEOUTS,
) -> tuple[bool, str | None]:
    """Copy the source's writable metadata onto the encoded video via exiftool.

    ffmpeg's -map_metadata only carries tags it knows, so atoms such as DJI's
    camera model (UserData ©mdl), which Immich shows as the camera, Apple's
    Keys or the Windows rating (Microsoft Xtra) would be lost.

    -all:all is exiftool's documented way to copy video metadata. It writes
    only tags exiftool can write, each to its original group, and leaves what
    describes the new encode alone: codec, duration, dimensions and the
    rotation matrix (ffmpeg already turned the pixels).
    """
    try:
        subprocess.run(
            [
                "exiftool",
                "-m",
                "-overwrite_original",
                "-tagsFromFile",
                source_path,
                "-all:all",
                dest_path,
            ],
            capture_output=True,
            check=True,
            timeout=timeouts.video_metadata,
        )
        return True, None
    except subprocess.TimeoutExpired:
        return False, f"exiftool timed out after {timeouts.video_metadata}s"
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode(errors="replace") if e.stderr else ""
        return False, f"exiftool failed: {stderr}"
    except FileNotFoundError:
        return False, "exiftool not found"


# What Immich's metadata extraction looks at to decide that an image carries
# an embedded video (Google MicroVideo and MotionPhoto, Samsung trailer and
# HEIC variants).
_MOTION_PHOTO_READ_TAGS = (
    "-MotionPhoto",
    "-MicroVideo",
    "-MotionPhotoVideo",
    "-EmbeddedVideoFile",
)


def has_motion_photo_tags(path: str, timeouts: Timeouts = DEFAULT_TIMEOUTS) -> bool:
    """Whether Immich would treat the file as a motion photo.

    Raises RuntimeError if exiftool can't answer: guessing "no" for a file
    that does embed a video is what loses the video.
    """
    try:
        result = subprocess.run(
            ["exiftool", "-m", "-s3", *_MOTION_PHOTO_READ_TAGS, path],
            capture_output=True,
            timeout=timeouts.metadata,
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"exiftool timed out after {timeouts.metadata}s") from e
    except FileNotFoundError as e:
        raise RuntimeError("exiftool not found") from e
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace")
        raise RuntimeError(f"exiftool failed: {stderr}")
    # Some cameras write MotionPhoto=0 on plain stills.
    values = result.stdout.decode(errors="replace").split("\n")
    return any(value.strip() not in ("", "0") for value in values)


def _embedded_video(
    path: str, timeouts: Timeouts = DEFAULT_TIMEOUTS
) -> tuple[int, list[dict[str, Any]]]:
    """Where a motion photo keeps its video, from the tags Immich locates it
    by: its length in bytes, counted from the end of the file, and the
    container directory without its entry. The length is 0 when the tags
    don't say (Samsung trailer, HEIC video box).

    Raises RuntimeError if exiftool can't answer.
    """
    try:
        result = subprocess.run(
            [
                "exiftool",
                "-m",
                "-j",
                "-struct",
                "-MicroVideoOffset",
                "-XMP-GContainer:ContainerDirectory",
                path,
            ],
            capture_output=True,
            check=True,
            timeout=timeouts.metadata,
        )
        tags = json.loads(result.stdout)[0]
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"exiftool timed out after {timeouts.metadata}s") from e
    except (subprocess.CalledProcessError, ValueError, LookupError) as e:
        raise RuntimeError(f"exiftool failed: {e}") from e
    except FileNotFoundError as e:
        raise RuntimeError("exiftool not found") from e

    length = tags.get("MicroVideoOffset") or 0
    directory = []
    for entry in tags.get("ContainerDirectory") or []:
        item = entry.get("Item") or {}
        if item.get("Semantic") == "MotionPhoto":
            length = (item.get("Length") or 0) + (item.get("Padding") or 0)
        else:
            directory.append(entry)
    return int(length), directory


def strip_motion_photo_tags(
    path: str,
    directory: list[dict[str, Any]],
    timeouts: Timeouts = DEFAULT_TIMEOUTS,
) -> str | None:
    """Remove the tags announcing an embedded video and replace the container
    directory with the given one. Returns an error message, or None on
    success.

    The directory can't simply go: on an Ultra HDR photo it also lists the
    gain map.
    """
    directory_path = f"{path}.json"
    if len(directory) > 1:
        with open(directory_path, "w") as f:
            json.dump(
                [{"SourceFile": "*", "XMP-GContainer:ContainerDirectory": directory}],
                f,
            )
        directory_args = [f"-json={directory_path}"]
    else:
        directory_args = ["-ContainerDirectory="]
    try:
        subprocess.run(
            [
                "exiftool",
                "-m",
                "-overwrite_original",
                "-MotionPhoto*=",
                "-MicroVideo*=",
                *directory_args,
                path,
            ],
            capture_output=True,
            check=True,
            timeout=timeouts.metadata,
        )
        return None
    except subprocess.TimeoutExpired:
        return f"exiftool timed out after {timeouts.metadata}s"
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode(errors="replace") if e.stderr else ""
        return f"exiftool failed: {stderr}"
    except FileNotFoundError:
        return "exiftool not found"
    finally:
        if os.path.exists(directory_path):
            os.remove(directory_path)


def _transcode_with_magick(
    input_path: str,
    output_path: str,
    target_format: str,
    quality: float,
    jxl_effort: int = 7,
    timeouts: Timeouts = DEFAULT_TIMEOUTS,
    magick_args: Sequence[str] = (),
) -> TranscodeResult:
    """Transcode using ImageMagick.

    `quality` is JXL distance (0-25) when target_format == "jxl", otherwise
    a 0-100 ImageMagick -quality value (HEIC/AVIF). Output container is
    whatever output_path's extension is -- ImageMagick picks the delegate
    from it, same as it always has. `jxl_effort` is passed through to
    libjxl's encoder via ImageMagick's jxl:effort define for any JXL target,
    not just the cjxl lossless repack.
    """
    input_bytes = os.path.getsize(input_path)
    input_format = detect_format(input_path)

    quality_args = (
        [
            "-define",
            f"jxl:distance={quality}",
            "-define",
            f"jxl:effort={jxl_effort}",
        ]
        if target_format == "jxl"
        else ["-quality", str(quality)]
    )

    for magick_cmd in ("magick", "convert"):
        cmd = [magick_cmd, input_path, *quality_args, *magick_args, output_path]
        logger.debug("Running: %s", cmd)
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=timeouts.image)
            # HEIC and AVIF store rotation as a transform that the decoder
            # applies, so the output is upright. Other sources keep their
            # pixels as stored and ImageMagick carries the orientation over.
            metadata_ok, metadata_error = copy_metadata(
                input_path,
                output_path,
                timeouts=timeouts,
                drop_orientation=input_format in ("heic", "avif"),
            )
            if not metadata_ok:
                return TranscodeResult(
                    success=False,
                    input_path=input_path,
                    output_path=output_path,
                    input_bytes=input_bytes,
                    output_bytes=0,
                    input_format=input_format or "unknown",
                    error=metadata_error or f"Metadata copy failed for {input_path}",
                )

            output_bytes = (
                os.path.getsize(output_path) if os.path.exists(output_path) else 0
            )
            return TranscodeResult(
                success=True,
                input_path=input_path,
                output_path=output_path,
                input_bytes=input_bytes,
                output_bytes=output_bytes,
                input_format=input_format or "unknown",
            )
        except subprocess.TimeoutExpired:
            return TranscodeResult(
                success=False,
                input_path=input_path,
                output_path=output_path,
                input_bytes=input_bytes,
                output_bytes=0,
                input_format=input_format or "unknown",
                error=f"ImageMagick timed out after {timeouts.image}s",
            )
        except subprocess.CalledProcessError as e:
            stderr = e.stderr.decode(errors="replace") if e.stderr else ""
            return TranscodeResult(
                success=False,
                input_path=input_path,
                output_path=output_path,
                input_bytes=input_bytes,
                output_bytes=0,
                input_format=input_format or "unknown",
                error=f"ImageMagick failed: {stderr}",
            )
        except FileNotFoundError:
            continue

    return TranscodeResult(
        success=False,
        input_path=input_path,
        output_path=output_path,
        input_bytes=input_bytes,
        output_bytes=0,
        input_format=input_format or "unknown",
        error="ImageMagick not found (tried magick, convert)",
    )


def transcode(
    input_path: str,
    output_path: str,
    target_format: str,
    quality: float,
    jxl_effort: int = 7,
    timeouts: Timeouts = DEFAULT_TIMEOUTS,
    motion_photo: bool = False,
    cjxl_args: Sequence[str] = (),
    magick_args: Sequence[str] = (),
) -> TranscodeResult:
    """Transcode an image, see _transcode_image for the per-format routing.

    motion_photo: the source is a motion photo (a still with an embedded
    video). The still is converted on its own: the video is cut off and the
    tags announcing it are removed first, since Immich would otherwise read
    the end of the converted file as the video and replace the real one.
    """
    if not motion_photo:
        return _transcode_image(
            input_path,
            output_path,
            target_format,
            quality,
            jxl_effort=jxl_effort,
            timeouts=timeouts,
            cjxl_args=cjxl_args,
            magick_args=magick_args,
        )

    input_bytes = os.path.getsize(input_path)
    input_format = detect_format(input_path)
    still_path = f"{input_path}.still"
    result = None
    try:
        video_length, directory = _embedded_video(input_path, timeouts=timeouts)
        shutil.copyfile(input_path, still_path)
        # Only a JPEG is known to end with the video; where it can't be cut
        # off, the JXL repack has to drop everything after the image instead.
        video_cut_off = input_format == "jpg" and 0 < video_length < input_bytes
        if video_cut_off:
            os.truncate(still_path, input_bytes - video_length)
        error = strip_motion_photo_tags(still_path, directory, timeouts=timeouts)
        if error is None:
            result = _transcode_image(
                still_path,
                output_path,
                target_format,
                quality,
                jxl_effort=jxl_effort,
                timeouts=timeouts,
                keep_jpeg_reconstruction=video_cut_off,
                cjxl_args=cjxl_args,
                magick_args=magick_args,
            )
            if result.success and has_motion_photo_tags(output_path, timeouts):
                error = "Motion photo tags are still present in the output"
    except RuntimeError as e:
        error = str(e)
    finally:
        if os.path.exists(still_path):
            os.remove(still_path)

    if result is None or error:
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=0,
            input_format=input_format or "unknown",
            error=error,
        )
    return replace(result, input_path=input_path, input_bytes=input_bytes)


def _transcode_image(
    input_path: str,
    output_path: str,
    target_format: str,
    quality: float,
    jxl_effort: int = 7,
    timeouts: Timeouts = DEFAULT_TIMEOUTS,
    keep_jpeg_reconstruction: bool = True,
    cjxl_args: Sequence[str] = (),
    magick_args: Sequence[str] = (),
) -> TranscodeResult:
    """Transcode an image to the given target format.

    JPEG source + JXL target: cjxl lossless repack (quality ignored - always
    lossless). This is JXL's unique ability to bit-exactly re-house a JPEG
    codestream; HEIC/AVIF have no equivalent, so a JPEG source targeting
    those falls through to the normal ImageMagick re-encode below.
    Everything else: ImageMagick with the given quality (JXL distance 0-25,
    or HEIC/AVIF -quality 0-100).

    jxl_effort (1-10) applies to every JXL target, via cjxl's --effort above
    or ImageMagick's jxl:effort define otherwise. It trades encode time for
    smaller output, independent of quality/distance or the lossless
    bit-exactness of the cjxl repack. Ignored for non-JXL targets.

    keep_jpeg_reconstruction=False leaves out the data cjxl stores to rebuild
    the source JPEG byte for byte. That data includes everything after the
    image, so this drops a trailing motion video that couldn't be cut off
    beforehand; the pixels are still repacked losslessly.
    """
    input_bytes = os.path.getsize(input_path)
    input_format = detect_format(input_path)

    if not input_format:
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=0,
            input_format="unknown",
            error="Could not detect input format",
        )

    if input_format == target_format:
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=input_bytes,
            input_format=input_format,
            error=f"Already {target_format.upper()}",
        )

    is_jpeg_to_jxl = input_format == "jpg" and target_format == "jxl"

    if is_jpeg_to_jxl:
        # JPEG->JXL: Use cjxl for lossless repack (no quality parameter).
        # cjxl preserves EXIF APP markers natively; running exiftool afterwards
        # is unnecessary and can accidentally downgrade metadata.
        try:
            cjxl_cmd = [
                "cjxl",
                "--compress_boxes=0",
                f"--effort={jxl_effort}",
                *(
                    []
                    if keep_jpeg_reconstruction
                    else ["--allow_jpeg_reconstruction=0"]
                ),
                *cjxl_args,
                input_path,
                output_path,
            ]
            logger.debug("Running: %s", cjxl_cmd)
            result = subprocess.run(
                cjxl_cmd,
                capture_output=True,
                timeout=timeouts.image,
            )
        except subprocess.TimeoutExpired:
            return TranscodeResult(
                success=False,
                input_path=input_path,
                output_path=output_path,
                input_bytes=input_bytes,
                output_bytes=0,
                input_format=input_format,
                error=f"cjxl timed out after {timeouts.image}s",
            )
        except FileNotFoundError:
            # cjxl not installed - fall back to ImageMagick
            return _transcode_with_magick(
                input_path,
                output_path,
                target_format,
                quality,
                jxl_effort=jxl_effort,
                timeouts=timeouts,
                magick_args=magick_args,
            )

        if result.returncode == 0:
            output_bytes = (
                os.path.getsize(output_path) if os.path.exists(output_path) else 0
            )
            return TranscodeResult(
                success=True,
                input_path=input_path,
                output_path=output_path,
                input_bytes=input_bytes,
                output_bytes=output_bytes,
                input_format=input_format,
            )
        else:
            # cjxl failed (e.g., progressive JPEG) - fall back to ImageMagick
            return _transcode_with_magick(
                input_path,
                output_path,
                target_format,
                quality,
                jxl_effort=jxl_effort,
                timeouts=timeouts,
                magick_args=magick_args,
            )
    else:
        return _transcode_with_magick(
            input_path,
            output_path,
            target_format,
            quality,
            jxl_effort=jxl_effort,
            timeouts=timeouts,
            magick_args=magick_args,
        )


# Video targets: name -> ffprobe codec_name of a stream already in that codec.
_TARGET_CODEC_FFPROBE_NAMES = {"av1": "av1", "hevc": "hevc"}


def _hdr_encoder_args(codec: str, hdr_transfer: str) -> list[str]:
    """10-bit BT.2020 encoder args carrying the HDR transfer through."""
    common = [
        "-pix_fmt",
        "yuv420p10le",
        "-color_primaries",
        "bt2020",
        "-color_trc",
        hdr_transfer,
        "-colorspace",
        "bt2020nc",
    ]
    if codec == "hevc":
        params = [
            "colorprim=bt2020",
            f"transfer={hdr_transfer}",
            "colormatrix=bt2020nc",
            "range=limited",
        ]
        if hdr_transfer == "smpte2084":
            params.insert(0, "hdr10=1")
        return [*common, "-x265-params", ":".join(params)]
    params = [
        "enable-hdr=1",
        "color-primaries=9",  # BT.2020
        f"transfer-characteristics={HDR_TRANSFER_CHARACTERISTICS[hdr_transfer]}",
        "matrix-coefficients=9",  # BT.2020 non-constant luminance
        "color-range=0",  # Limited/TV range
    ]
    return [*common, "-svtav1-params", ":".join(params)]


def transcode_video(
    input_path: str,
    output_path: str,
    crf: int,
    preset: str,
    max_dimension: int,
    audio_bitrate: str,
    timeouts: Timeouts = DEFAULT_TIMEOUTS,
    extra_args: Sequence[str] = (),
    codec: str = "av1",
    allowed_source_codecs: Collection[str] | None = None,
) -> TranscodeResult:
    """Transcode a video to MP4 as AV1 (SVT-AV1 + Opus) or HEVC (x265 + AAC).

    A source already in the target codec is skipped ("Already AV1/HEVC").
    allowed_source_codecs, when given, is the set of source codecs to convert
    (names from video_codecs.SOURCE_VIDEO_CODECS, where "other" covers any codec
    not listed);
    anything else is skipped as "Codec excluded by settings (<codec>)".

    HDR10/HDR10+ (PQ) and HLG sources are detected via ffprobe's
    color_transfer tag and re-encoded 10-bit with BT.2020 primaries and
    matching transfer characteristics carried through to the AV1 stream,
    instead of being flattened to 8-bit SDR. Everything else is unaffected.

    SDR sources mistagged gbr/rgb (matrix_coefficients=0, "Identity") are
    relabeled to bt709, which SVT-AV1 accepts outside 4:4:4 chroma.

    Args:
        crf: Quality (AV1: 0-63, HEVC: 0-51, lower=better)
        preset: Speed preset (AV1: 0-13 lower=slower/better; HEVC: x265 preset name)
        max_dimension: Maximum dimension for the shorter side (width or height).
                       Set to 0 to disable scaling. Portrait videos will have their
                       width limited to this value, landscape videos will have their
                       height limited. Aspect ratio is always preserved.
        audio_bitrate: Audio bitrate for the Opus (AV1) or AAC (HEVC) encoder
    """
    input_bytes = os.path.getsize(input_path)

    current_codec = detect_video_codec(input_path, timeouts=timeouts)
    if current_codec is None:
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=0,
            input_format="unknown",
            error="Could not detect video codec",
        )

    skip_reason = None
    if current_codec == _TARGET_CODEC_FFPROBE_NAMES[codec]:
        skip_reason = f"Already {codec.upper()}"
    elif allowed_source_codecs is not None:
        bucket = source_codec_bucket(current_codec)
        if bucket not in allowed_source_codecs:
            skip_reason = f"Codec excluded by settings ({current_codec})"
    if skip_reason:
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=input_bytes,
            input_format=current_codec,
            error=skip_reason,
        )

    hdr_transfer = detect_hdr_transfer(input_path, timeouts=timeouts)
    color_space = detect_color_space(input_path, timeouts=timeouts)

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        input_path,
        # Encode the stream the probes above looked at. Left to itself ffmpeg
        # picks the largest video stream, which in a Pixel motion photo is a
        # second, frameless one that the encoder rejects.
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-c:v",
        "libx265" if codec == "hevc" else "libsvtav1",
        "-crf",
        str(crf),
        "-preset",
        preset,
    ]

    filters = []

    if max_dimension > 0:
        # Scale based on the shorter side (min of width/height)
        # This ensures portrait videos get proper resolution (e.g., 1080x1920 instead of 607x1080)
        filters.append(
            f"scale='trunc(if(gt(min(iw,ih),{max_dimension}),iw*{max_dimension}/min(iw,ih),iw)/2)*2':"
            f"'trunc(if(gt(min(iw,ih),{max_dimension}),ih*{max_dimension}/min(iw,ih),ih)/2)*2'"
        )

    # Mistagged gbr/rgb SDR: relabel metadata to bt709 (HDR sets its own
    # -colorspace below).
    if not hdr_transfer and color_space in IDENTITY_MATRIX_COLOR_SPACES:
        filters.append("setparams=colorspace=bt709")

    if filters:
        cmd.extend(["-vf", ",".join(filters)])

    if hdr_transfer:
        cmd.extend(_hdr_encoder_args(codec, hdr_transfer))
    else:
        cmd.extend(["-pix_fmt", "yuv420p"])

    if codec == "hevc":
        # Apple players only recognise HEVC in MP4 under the hvc1 tag.
        cmd.extend(["-tag:v", "hvc1"])

    cmd.extend(
        [
            "-c:a",
            "aac" if codec == "hevc" else "libopus",
            "-b:a",
            audio_bitrate,
            "-map_metadata",
            "0",
            "-movflags",
            "+faststart",
            *extra_args,
            output_path,
        ]
    )

    logger.debug("Running: %s", cmd)
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=timeouts.video)
        metadata_ok, metadata_error = copy_video_metadata(
            input_path, output_path, timeouts=timeouts
        )
        if not metadata_ok:
            return TranscodeResult(
                success=False,
                input_path=input_path,
                output_path=output_path,
                input_bytes=input_bytes,
                output_bytes=0,
                input_format=current_codec,
                error=metadata_error or f"Metadata copy failed for {input_path}",
            )
        output_bytes = (
            os.path.getsize(output_path) if os.path.exists(output_path) else 0
        )
        return TranscodeResult(
            success=True,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=output_bytes,
            input_format=current_codec,
        )
    except subprocess.TimeoutExpired:
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=0,
            input_format=current_codec,
            error=f"ffmpeg timed out after {timeouts.video}s",
        )
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode(errors="replace") if e.stderr else ""
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=0,
            input_format=current_codec,
            error=f"ffmpeg failed: {stderr}",
        )
    except FileNotFoundError:
        return TranscodeResult(
            success=False,
            input_path=input_path,
            output_path=output_path,
            input_bytes=input_bytes,
            output_bytes=0,
            input_format=current_codec,
            error="ffmpeg not found",
        )


def validate_video_output(path: str, timeouts: Timeouts = DEFAULT_TIMEOUTS) -> bool:
    """Validate output video using ffprobe."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=timeouts.probe,
        )
        duration = result.stdout.strip()
        return duration != "N/A" and float(duration) > 0
    except subprocess.TimeoutExpired:
        logger.warning("ffprobe timed out validating %s", path)
        return False
    except (subprocess.SubprocessError, FileNotFoundError, ValueError):
        return False
