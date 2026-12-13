"""Real ffmpeg: H.264 fixture -> HEVC/AV1, checked with ffprobe."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.services.transcode import transcode_video, validate_video_output

# transcode_video copies the source's metadata with exiftool after encoding.
pytestmark = pytest.mark.skipif(
    shutil.which("exiftool") is None, reason="exiftool not installed"
)

FIXTURE = Path(__file__).parent / "integration" / "fixtures" / "sample-h264.mp4"


def _encoders() -> str:
    if not shutil.which("ffmpeg"):
        return ""
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True
    ).stdout


def _streams(path: Path) -> dict[str, dict]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


@pytest.mark.skipif("libx265" not in _encoders(), reason="ffmpeg without libx265")
def test_h264_to_hevc_is_tagged_hvc1_with_aac_audio(tmp_path):
    out = tmp_path / "out.mp4"

    result = transcode_video(
        str(FIXTURE), str(out), 28, "ultrafast", 0, "96k", codec="hevc"
    )

    assert result.success, result.error
    assert validate_video_output(str(out))
    streams = _streams(out)
    assert streams["video"]["codec_name"] == "hevc"
    assert streams["video"]["codec_tag_string"] == "hvc1"
    assert streams["video"]["pix_fmt"] == "yuv420p"
    assert streams["audio"]["codec_name"] == "aac"


@pytest.mark.skipif("libx265" not in _encoders(), reason="ffmpeg without libx265")
def test_hevc_output_is_skipped_on_a_second_pass(tmp_path):
    first = tmp_path / "first.mp4"
    transcode_video(str(FIXTURE), str(first), 28, "ultrafast", 0, "96k", codec="hevc")

    again = transcode_video(
        str(first), str(tmp_path / "again.mp4"), 28, "ultrafast", 0, "96k", codec="hevc"
    )

    assert again.success is False
    assert again.error == "Already HEVC"


@pytest.mark.skipif("libsvtav1" not in _encoders(), reason="ffmpeg without libsvtav1")
def test_h264_to_av1_still_uses_opus(tmp_path):
    out = tmp_path / "out.mp4"

    result = transcode_video(str(FIXTURE), str(out), 40, "10", 0, "64k")

    assert result.success, result.error
    streams = _streams(out)
    assert streams["video"]["codec_name"] == "av1"
    assert streams["audio"]["codec_name"] == "opus"


def _exif(path: Path, *tags: str) -> dict[str, str]:
    out = subprocess.run(
        ["exiftool", "-j", "-G1", *[f"-{t}" for t in tags], str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return json.loads(out)[0]


@pytest.mark.skipif("libsvtav1" not in _encoders(), reason="ffmpeg without libsvtav1")
def test_metadata_ffmpeg_drops_is_copied_back(tmp_path):
    # ffmpeg's -map_metadata drops all of these: DJI's camera model (a
    # UserData atom), Apple Keys, the Windows rating (Microsoft Xtra) and XMP.
    src = tmp_path / "drone.mp4"
    shutil.copy(FIXTURE, src)
    subprocess.run(
        [
            "exiftool",
            "-q",
            "-overwrite_original",
            "-UserData:Model=FC7203",
            "-Keys:Make=Apple",
            "-Microsoft:SharedUserRating=80",
            "-XMP:Subject=drone",
            str(src),
        ],
        check=True,
    )
    out = tmp_path / "out.mp4"

    result = transcode_video(str(src), str(out), 50, "12", 0, "64k")

    assert result.success, result.error
    assert result.output_bytes == out.stat().st_size
    tags = _exif(out, "Model", "Keys:Make", "SharedUserRating", "Subject")
    assert tags["UserData:Model"] == "FC7203"
    assert tags["Keys:Make"] == "Apple"
    assert tags["Microsoft:SharedUserRating"] == 80
    assert tags["XMP-dc:Subject"] == "drone"
    streams = _streams(out)
    assert streams["video"]["codec_name"] == "av1"
    assert float(streams["video"]["duration"]) > 0


@pytest.mark.skipif("libsvtav1" not in _encoders(), reason="ffmpeg without libsvtav1")
def test_rotation_is_not_copied_back(tmp_path):
    # ffmpeg rotates the pixels; copying the source's rotation matrix back
    # as well would turn the video a second time.
    src = tmp_path / "phone.mp4"
    shutil.copy(FIXTURE, src)
    subprocess.run(
        [
            "exiftool",
            "-q",
            "-overwrite_original",
            "-Rotation=90",
            "-Keys:Model=Phone",
            str(src),
        ],
        check=True,
    )
    out = tmp_path / "out.mp4"

    result = transcode_video(str(src), str(out), 50, "12", 0, "64k")

    assert result.success, result.error
    source = _streams(FIXTURE)["video"]
    video = _streams(out)["video"]
    assert (video["width"], video["height"]) == (source["height"], source["width"])
    tags = _exif(out, "Rotation", "Keys:Model")
    assert tags["Composite:Rotation"] == 0
    assert tags["Keys:Model"] == "Phone"
