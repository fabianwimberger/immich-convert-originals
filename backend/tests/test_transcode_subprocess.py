"""Tests for transcode subprocess paths using mocked subprocess.run."""

from unittest.mock import patch

import json
import os
import subprocess

import pytest

from app.services.transcode import (
    VIDEO_METADATA_TIMEOUT,
    Timeouts,
    copy_metadata,
    copy_video_metadata,
    detect_color_space,
    detect_hdr_transfer,
    detect_video_codec,
    has_motion_photo_tags,
    strip_motion_photo_tags,
    transcode,
    transcode_video,
    validate_video_output,
)


class FakeCompletedProcess:
    def __init__(self, returncode=0, stdout="", stderr=b""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _ffmpeg_args(mock_run):
    """Arguments of the ffmpeg call (exiftool runs after it)."""
    return next(
        (c[0][0] for c in reversed(mock_run.call_args_list) if c[0][0][0] == "ffmpeg"),
        None,
    )


class TestTranscodeImage:
    def test_jpeg_calls_cjxl(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is True
        # cjxl only — EXIF is preserved natively by lossless repack
        assert mock_run.call_count == 1
        assert mock_run.call_args_list[0][0][0][0] == "cjxl"

    def test_jpeg_cjxl_defaults_to_effort_7(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert "--effort=7" in mock_run.call_args_list[0][0][0]

    def test_jpeg_cjxl_uses_configured_effort(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(str(input_path), str(output_path), "jxl", 1.0, jxl_effort=3)

        assert "--effort=3" in mock_run.call_args_list[0][0][0]

    def test_jpeg_cjxl_not_found_falls_back_to_magick(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FileNotFoundError("cjxl not found"),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),
            ]
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is True
        assert mock_run.call_count == 3
        assert mock_run.call_args_list[1][0][0][0] == "magick"

    def test_jpeg_cjxl_nonzero_exit_falls_back_to_magick(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(returncode=1),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),
            ]
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is True
        assert mock_run.call_count == 3
        assert mock_run.call_args_list[1][0][0][0] == "magick"

    def test_non_jpeg_goes_straight_to_magick(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),
            ]
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is True
        assert mock_run.call_count >= 1
        assert mock_run.call_args_list[0][0][0][0] == "magick"

    def test_non_jpeg_to_jxl_uses_configured_effort(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(str(input_path), str(output_path), "jxl", 1.0, jxl_effort=9)

        args = mock_run.call_args_list[0][0][0]
        assert "-define" in args
        assert "jxl:effort=9" in args
        assert "jxl:distance=1.0" in args

    def test_cjxl_args_go_before_the_input_path(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(
                str(input_path),
                str(output_path),
                "jxl",
                1.0,
                cjxl_args=["--faster_decoding=1", "--num_threads=2"],
                magick_args=["-strip"],
            )

        args = mock_run.call_args_list[0][0][0]
        assert args[-4:] == [
            "--faster_decoding=1",
            "--num_threads=2",
            str(input_path),
            str(output_path),
        ]
        assert "-strip" not in args

    def test_magick_args_go_before_the_output_path(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(
                str(input_path),
                str(output_path),
                "jxl",
                1.0,
                cjxl_args=["--faster_decoding=1"],
                magick_args=["-strip", "-resize", "4000x4000>"],
            )

        args = mock_run.call_args_list[0][0][0]
        assert args[-4:] == ["-strip", "-resize", "4000x4000>", str(output_path)]
        assert "--faster_decoding=1" not in args

    def test_cjxl_fallback_uses_only_magick_args(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(returncode=1),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),
            ]
            transcode(
                str(input_path),
                str(output_path),
                "jxl",
                1.0,
                cjxl_args=["--faster_decoding=1"],
                magick_args=["-strip"],
            )

        magick_cmd = mock_run.call_args_list[1][0][0]
        assert magick_cmd[0] == "magick"
        assert magick_cmd[-2:] == ["-strip", str(output_path)]
        assert "--faster_decoding=1" not in magick_cmd

    def test_no_custom_args_leaves_commands_unchanged(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.heic"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(str(input_path), str(output_path), "heic", 80)

        assert mock_run.call_args_list[0][0][0] == [
            "magick",
            str(input_path),
            "-quality",
            "80",
            str(output_path),
        ]

    def test_refuses_jxl_input(self, tmp_path):
        input_path = tmp_path / "input.jxl"
        input_path.write_bytes(b"\xff\x0a" + b"\x00" * 30)
        output_path = tmp_path / "output.jxl"

        result = transcode(str(input_path), str(output_path), "jxl", 1.0)
        assert result.success is False
        assert "Already JXL" in result.error

    def test_unknown_format(self, tmp_path):
        input_path = tmp_path / "input.xyz"
        input_path.write_bytes(b"UNKNOWN")
        output_path = tmp_path / "output.jxl"

        result = transcode(str(input_path), str(output_path), "jxl", 1.0)
        assert result.success is False
        assert "Could not detect input format" in result.error

    def test_custom_timeouts_passed_through(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        timeouts = Timeouts(image=42)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(str(input_path), str(output_path), "jxl", 1.0, timeouts=timeouts)

        # cjxl call uses the image timeout.
        assert mock_run.call_args_list[0][1]["timeout"] == 42

    def test_jpeg_cjxl_timeout_returns_error(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="cjxl", timeout=5)
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is False
        assert "cjxl timed out" in result.error

    def test_magick_timeout_returns_error(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="magick", timeout=5)
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is False
        assert "ImageMagick timed out" in result.error

    def test_magick_called_process_error(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(
                returncode=1, cmd="magick", stderr=b"bad input"
            )
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is False
        assert "ImageMagick failed" in result.error
        assert "bad input" in result.error

    def test_magick_missing_returns_not_found_error(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.jxl"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("nope")
            result = transcode(str(input_path), str(output_path), "jxl", 1.0)

        assert result.success is False
        assert "ImageMagick not found" in result.error

    def test_heic_target_uses_quality_not_distance(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.heic"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            result = transcode(str(input_path), str(output_path), "heic", 80)

        assert result.success is True
        args = mock_run.call_args_list[0][0][0]
        assert "-quality" in args
        assert args[args.index("-quality") + 1] == "80"
        assert "-define" not in args

    def test_avif_target_uses_quality(self, tmp_path):
        input_path = tmp_path / "input.png"
        input_path.write_bytes(b"\x89\x50\x4e\x47\x0d\x0a\x1a\x0a" + b"\x00" * 24)
        output_path = tmp_path / "output.avif"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            result = transcode(str(input_path), str(output_path), "avif", 75)

        assert result.success is True
        args = mock_run.call_args_list[0][0][0]
        assert "-quality" in args
        assert args[args.index("-quality") + 1] == "75"

    def test_jpeg_to_heic_skips_cjxl_lossless_path(self, tmp_path):
        """JPEG->HEIC has no lossless-repack equivalent to JPEG->JXL -- it
        must go straight to ImageMagick instead of trying cjxl first."""
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.heic"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            result = transcode(str(input_path), str(output_path), "heic", 80)

        assert result.success is True
        assert mock_run.call_args_list[0][0][0][0] == "magick"

    def test_refuses_heic_input_targeting_heic(self, tmp_path):
        input_path = tmp_path / "input.heic"
        input_path.write_bytes(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 20)
        output_path = tmp_path / "output.heic"

        result = transcode(str(input_path), str(output_path), "heic", 80)
        assert result.success is False
        assert "Already HEIC" in result.error

    def test_refuses_avif_input_targeting_avif(self, tmp_path):
        input_path = tmp_path / "input.avif"
        input_path.write_bytes(b"\x00\x00\x00\x18ftypavif" + b"\x00" * 20)
        output_path = tmp_path / "output.avif"

        result = transcode(str(input_path), str(output_path), "avif", 75)
        assert result.success is False
        assert "Already AVIF" in result.error


class TestTranscodeVideo:
    def test_skips_av1_input(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="av1")
            result = transcode_video(
                str(input_path), str(output_path), 36, "4", 0, "64k"
            )

        assert result.success is False
        assert "Already AV1" in result.error

    def test_builds_correct_ffmpeg_args_without_scaling(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="h264")
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 0, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert "ffmpeg" in args
        assert "-crf" in args
        assert args[args.index("-crf") + 1] == "30"
        assert [args[i + 1] for i, a in enumerate(args) if a == "-map"] == [
            "0:v:0",
            "0:a:0?",
        ]
        assert "-preset" in args
        assert args[args.index("-preset") + 1] == "4"
        assert "-b:a" in args
        assert args[args.index("-b:a") + 1] == "128k"
        assert "-vf" not in args

    def test_builds_correct_ffmpeg_args_with_scaling(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="h264")
            result = transcode_video(
                str(input_path), str(output_path), 36, "4", 1080, "64k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert "-vf" in args
        scale_idx = args.index("-vf") + 1
        assert "1080" in args[scale_idx]

    def test_extra_args_go_before_the_output_path(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="h264")
            transcode_video(
                str(input_path),
                str(output_path),
                36,
                "4",
                0,
                "64k",
                extra_args=["-svtav1-params", "film-grain=8"],
            )

        args = _ffmpeg_args(mock_run)
        assert args[-3:] == ["-svtav1-params", "film-grain=8", str(output_path)]

    def test_extra_args_follow_hdr_params(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="hevc"),
                FakeCompletedProcess(stdout="smpte2084"),
                FakeCompletedProcess(stdout="bt2020nc"),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            transcode_video(
                str(input_path),
                str(output_path),
                36,
                "4",
                0,
                "64k",
                extra_args=["-svtav1-params", "film-grain=8"],
            )

        args = _ffmpeg_args(mock_run)
        assert args.count("-svtav1-params") == 2
        assert args[-3:] == ["-svtav1-params", "film-grain=8", str(output_path)]

    def test_wires_retry_crf(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="h264")
            result = transcode_video(
                str(input_path), str(output_path), 40, "6", 0, "64k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert args[args.index("-crf") + 1] == "40"
        assert args[args.index("-preset") + 1] == "6"

    def test_cannot_detect_codec(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=1)
            result = transcode_video(
                str(input_path), str(output_path), 36, "4", 0, "64k"
            )

        assert result.success is False
        assert "Could not detect video codec" in result.error

    def test_ffmpeg_not_found(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout=""),
                FileNotFoundError("ffmpeg not found"),
            ]
            result = transcode_video(
                str(input_path), str(output_path), 36, "4", 0, "64k"
            )

        assert result.success is False
        assert "ffmpeg not found" in result.error

    def test_ffmpeg_timeout(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout=""),
                subprocess.TimeoutExpired("ffmpeg", 43200),
            ]
            result = transcode_video(
                str(input_path), str(output_path), 36, "4", 0, "64k"
            )

        assert result.success is False
        assert "timed out" in result.error

    def test_custom_timeouts(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        timeouts = Timeouts(video=99, probe=11, video_metadata=77)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            transcode_video(
                str(input_path),
                str(output_path),
                36,
                "4",
                0,
                "64k",
                timeouts=timeouts,
            )

        codec_probe_call = mock_run.call_args_list[0]
        hdr_probe_call = mock_run.call_args_list[1]
        color_space_probe_call = mock_run.call_args_list[2]
        video_call = mock_run.call_args_list[3]
        metadata_call = mock_run.call_args_list[4]
        assert codec_probe_call[1]["timeout"] == 11
        assert hdr_probe_call[1]["timeout"] == 11
        assert color_space_probe_call[1]["timeout"] == 11
        assert video_call[1]["timeout"] == 99
        assert metadata_call[0][0][0] == "exiftool"
        assert metadata_call[1]["timeout"] == timeouts.video_metadata

    def test_hdr_pq_uses_10bit_and_bt2020(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="hevc"),
                FakeCompletedProcess(stdout="smpte2084"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 0, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert args[args.index("-pix_fmt") + 1] == "yuv420p10le"
        assert args[args.index("-color_primaries") + 1] == "bt2020"
        assert args[args.index("-color_trc") + 1] == "smpte2084"
        assert args[args.index("-colorspace") + 1] == "bt2020nc"
        svtav1_params = args[args.index("-svtav1-params") + 1]
        assert "enable-hdr=1" in svtav1_params
        assert "transfer-characteristics=16" in svtav1_params

    def test_hdr_hlg_uses_correct_transfer_characteristics(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="hevc"),
                FakeCompletedProcess(stdout="arib-std-b67"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 0, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert args[args.index("-color_trc") + 1] == "arib-std-b67"
        svtav1_params = args[args.index("-svtav1-params") + 1]
        assert "transfer-characteristics=18" in svtav1_params

    def test_sdr_video_stays_8bit(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout="bt709"),
                FakeCompletedProcess(stdout="bt709"),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 0, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert args[args.index("-pix_fmt") + 1] == "yuv420p"
        assert "-svtav1-params" not in args
        assert "-color_primaries" not in args
        assert "-vf" not in args

    def test_gbr_sdr_source_remaps_colorspace(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout="gbr"),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 0, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert "-vf" in args
        assert args[args.index("-vf") + 1] == "setparams=colorspace=bt709"

    def test_rgb_sdr_source_remaps_colorspace(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout="rgb"),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 0, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert "-vf" in args
        assert args[args.index("-vf") + 1] == "setparams=colorspace=bt709"

    def test_gbr_sdr_source_combines_with_scale_filter(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout="gbr"),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 1080, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        vf_value = args[args.index("-vf") + 1]
        assert "scale=" in vf_value
        assert vf_value.endswith(",setparams=colorspace=bt709")

    def test_gbr_hdr_source_is_not_remapped(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="hevc"),
                FakeCompletedProcess(stdout="smpte2084"),
                FakeCompletedProcess(stdout="gbr"),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path), str(output_path), 30, "4", 0, "128k"
            )

        assert result.success is True
        args = _ffmpeg_args(mock_run)
        assert "-vf" not in args
        assert args[args.index("-colorspace") + 1] == "bt2020nc"

    def test_metadata_copy_failure_fails_the_transcode(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(returncode=0),
                subprocess.CalledProcessError(1, "exiftool", stderr=b"bad atom"),
            ]
            result = transcode_video(
                str(input_path), str(output_path), 36, "4", 0, "64k"
            )

        assert result.success is False
        assert result.output_bytes == 0
        assert result.error == "exiftool failed: bad atom"


class TestTranscodeVideoHevc:
    def _run(self, tmp_path, probes, **kwargs):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        output_path = tmp_path / "output.mp4"
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [FakeCompletedProcess(stdout=p) for p in probes] + [
                FakeCompletedProcess(returncode=0),  # ffmpeg
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            result = transcode_video(
                str(input_path),
                str(output_path),
                26,
                "slow",
                0,
                "96k",
                codec="hevc",
                **kwargs,
            )
        return result, _ffmpeg_args(mock_run)

    def test_sdr_uses_x265_aac_and_hvc1_tag(self, tmp_path):
        result, args = self._run(tmp_path, ["h264", "bt709", "bt709"])

        assert result.success is True
        assert args[args.index("-c:v") + 1] == "libx265"
        assert args[args.index("-crf") + 1] == "26"
        assert args[args.index("-preset") + 1] == "slow"
        assert args[args.index("-tag:v") + 1] == "hvc1"
        assert args[args.index("-pix_fmt") + 1] == "yuv420p"
        assert args[args.index("-c:a") + 1] == "aac"
        assert args[args.index("-b:a") + 1] == "96k"
        assert "-x265-params" not in args
        assert "-svtav1-params" not in args

    def test_av1_target_keeps_opus_and_has_no_hvc1_tag(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = [
                FakeCompletedProcess(stdout="h264"),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(stdout=""),
                FakeCompletedProcess(returncode=0),
                FakeCompletedProcess(returncode=0),  # exiftool
            ]
            transcode_video(str(input_path), str(tmp_path / "o.mp4"), 30, "4", 0, "64k")
        args = _ffmpeg_args(mock_run)
        assert args[args.index("-c:v") + 1] == "libsvtav1"
        assert args[args.index("-c:a") + 1] == "libopus"
        assert "-tag:v" not in args

    def test_hdr_pq_uses_main10_and_hdr10_params(self, tmp_path):
        result, args = self._run(tmp_path, ["h264", "smpte2084", ""])

        assert args[args.index("-pix_fmt") + 1] == "yuv420p10le"
        assert args[args.index("-color_primaries") + 1] == "bt2020"
        assert args[args.index("-color_trc") + 1] == "smpte2084"
        assert args[args.index("-colorspace") + 1] == "bt2020nc"
        params = args[args.index("-x265-params") + 1]
        assert "hdr10=1" in params
        assert "colorprim=bt2020" in params
        assert "transfer=smpte2084" in params
        assert "colormatrix=bt2020nc" in params
        assert "range=limited" in params
        assert "-svtav1-params" not in args

    def test_hdr_hlg_has_no_hdr10_flag(self, tmp_path):
        result, args = self._run(tmp_path, ["h264", "arib-std-b67", ""])

        params = args[args.index("-x265-params") + 1]
        assert "transfer=arib-std-b67" in params
        assert "hdr10=1" not in params
        assert args[args.index("-pix_fmt") + 1] == "yuv420p10le"

    def test_gbr_sdr_is_relabeled_to_bt709(self, tmp_path):
        result, args = self._run(tmp_path, ["h264", "", "gbr"])

        assert "setparams=colorspace=bt709" in args[args.index("-vf") + 1]

    def test_skips_hevc_input_when_target_is_hevc(self, tmp_path):
        result, args = self._run(tmp_path, ["hevc"])

        assert result.success is False
        assert result.error == "Already HEVC"

    def test_av1_input_is_skipped_only_for_av1_target(self, tmp_path):
        # AV1 source, HEVC target: not "already" -- it gets converted.
        result, _ = self._run(tmp_path, ["av1", "", ""])
        assert result.success is True

    def test_excluded_source_codec_is_skipped(self, tmp_path):
        result, _ = self._run(tmp_path, ["vp9"], allowed_source_codecs={"h264", "hevc"})

        assert result.success is False
        assert result.error == "Codec excluded by settings (vp9)"

    def test_unlisted_codec_falls_in_other_bucket(self, tmp_path):
        result, _ = self._run(tmp_path, ["theora"], allowed_source_codecs={"h264"})
        assert result.error == "Codec excluded by settings (theora)"

        result, _ = self._run(
            tmp_path, ["theora", "", ""], allowed_source_codecs={"h264", "other"}
        )
        assert result.success is True

    def test_av1_target_skips_av1_input(self, tmp_path):
        input_path = tmp_path / "input.mp4"
        input_path.write_bytes(b"\x00" * 100)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="av1")
            result = transcode_video(
                str(input_path),
                str(tmp_path / "o.mp4"),
                30,
                "4",
                0,
                "64k",
                codec="av1",
                allowed_source_codecs={"h264"},
            )
        assert result.error == "Already AV1"


class TestDetectVideoCodec:
    def test_returns_codec_on_success(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="h264")
            codec = detect_video_codec(str(video))

        assert codec == "h264"

    def test_returns_none_on_timeout(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("ffprobe", 60)
            codec = detect_video_codec(str(video))

        assert codec is None

    def test_returns_none_on_missing_binary(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("ffprobe not found")
            codec = detect_video_codec(str(video))

        assert codec is None

    def test_custom_probe_timeout(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        timeouts = Timeouts(probe=7)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="hevc")
            detect_video_codec(str(video), timeouts=timeouts)

        assert mock_run.call_args[1]["timeout"] == 7


class TestDetectHdrTransfer:
    def test_returns_transfer_for_pq(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="smpte2084")
            transfer = detect_hdr_transfer(str(video))

        assert transfer == "smpte2084"

    def test_returns_transfer_for_hlg(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="arib-std-b67")
            transfer = detect_hdr_transfer(str(video))

        assert transfer == "arib-std-b67"

    def test_returns_none_for_sdr(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="bt709")
            transfer = detect_hdr_transfer(str(video))

        assert transfer is None

    def test_returns_none_for_untagged_stream(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="")
            transfer = detect_hdr_transfer(str(video))

        assert transfer is None

    def test_returns_none_on_nonzero_exit(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(
                returncode=1, stdout="smpte2084"
            )
            transfer = detect_hdr_transfer(str(video))

        assert transfer is None

    def test_returns_none_on_timeout(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("ffprobe", 60)
            transfer = detect_hdr_transfer(str(video))

        assert transfer is None

    def test_returns_none_on_missing_binary(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("ffprobe not found")
            transfer = detect_hdr_transfer(str(video))

        assert transfer is None

    def test_custom_probe_timeout(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        timeouts = Timeouts(probe=7)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="smpte2084")
            detect_hdr_transfer(str(video), timeouts=timeouts)

        assert mock_run.call_args[1]["timeout"] == 7


class TestDetectColorSpace:
    def test_returns_gbr_for_identity_matrix_stream(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="gbr")
            color_space = detect_color_space(str(video))

        assert color_space == "gbr"

    def test_returns_bt709_for_normal_stream(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="bt709")
            color_space = detect_color_space(str(video))

        assert color_space == "bt709"

    def test_returns_none_for_untagged_stream(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="")
            color_space = detect_color_space(str(video))

        assert color_space is None

    def test_returns_none_on_nonzero_exit(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=1, stdout="gbr")
            color_space = detect_color_space(str(video))

        assert color_space is None

    def test_returns_none_on_timeout(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("ffprobe", 60)
            color_space = detect_color_space(str(video))

        assert color_space is None

    def test_returns_none_on_missing_binary(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("ffprobe not found")
            color_space = detect_color_space(str(video))

        assert color_space is None

    def test_custom_probe_timeout(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        timeouts = Timeouts(probe=7)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="gbr")
            detect_color_space(str(video), timeouts=timeouts)

        assert mock_run.call_args[1]["timeout"] == 7


class TestMotionPhotoTags:
    def _run(self, **kwargs):
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(**kwargs)
            return has_motion_photo_tags("photo.jpg")

    def test_detects_motion_photo(self):
        assert self._run(stdout=b"1\n") is True

    def test_plain_still(self):
        assert self._run(stdout=b"") is False

    def test_zero_flag_is_a_plain_still(self):
        assert self._run(stdout=b"0\n") is False

    def test_exiftool_failure_raises(self):
        with pytest.raises(RuntimeError, match="exiftool failed: boom"):
            self._run(returncode=1, stderr=b"boom")

    def test_missing_exiftool_raises(self):
        with patch(
            "app.services.transcode.subprocess.run", side_effect=FileNotFoundError
        ):
            with pytest.raises(RuntimeError, match="exiftool not found"):
                has_motion_photo_tags("photo.jpg")

    def test_strip_reports_exiftool_errors(self):
        error = subprocess.CalledProcessError(1, "exiftool", stderr=b"boom")
        with patch("app.services.transcode.subprocess.run", side_effect=error):
            assert strip_motion_photo_tags("photo.jpg", []) == "exiftool failed: boom"

    def test_strip_reports_timeout_and_missing_exiftool(self):
        timeout = subprocess.TimeoutExpired("exiftool", 120)
        with patch("app.services.transcode.subprocess.run", side_effect=timeout):
            assert "timed out" in strip_motion_photo_tags("photo.jpg", [])
        with patch(
            "app.services.transcode.subprocess.run", side_effect=FileNotFoundError
        ):
            assert strip_motion_photo_tags("photo.jpg", []) == "exiftool not found"

    def test_tag_check_timeout_raises(self):
        timeout = subprocess.TimeoutExpired("exiftool", 120)
        with patch("app.services.transcode.subprocess.run", side_effect=timeout):
            with pytest.raises(RuntimeError, match="timed out"):
                has_motion_photo_tags("photo.jpg")

    @pytest.mark.parametrize(
        ("failure", "message"),
        [
            (subprocess.TimeoutExpired("exiftool", 120), "timed out"),
            (subprocess.CalledProcessError(1, "exiftool"), "exiftool failed"),
            (FakeCompletedProcess(stdout=b"not json"), "exiftool failed"),
        ],
    )
    def test_unreadable_layout_fails_the_transcode(self, tmp_path, failure, message):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        side_effect = failure if isinstance(failure, Exception) else None

        with patch(
            "app.services.transcode.subprocess.run",
            side_effect=side_effect,
            return_value=failure,
        ):
            result = transcode(
                str(input_path), str(tmp_path / "o.jxl"), "jxl", 1.0, motion_photo=True
            )

        assert result.success is False
        assert message in result.error
        assert os.listdir(tmp_path) == ["input.jpg"]

    def test_strip_failure_fails_the_transcode_before_encoding(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        commands = []

        def fake_run(cmd, **kwargs):
            commands.append(cmd[0])
            if "-overwrite_original" in cmd:
                raise subprocess.CalledProcessError(1, "exiftool", stderr=b"boom")
            return FakeCompletedProcess(stdout=b"[{}]")

        with patch("app.services.transcode.subprocess.run", side_effect=fake_run):
            result = transcode(
                str(input_path), str(tmp_path / "o.jxl"), "jxl", 1.0, motion_photo=True
            )

        assert result.success is False
        assert result.error == "exiftool failed: boom"
        assert "cjxl" not in commands

    def _transcode_motion_photo(self, tmp_path, tags, tags_left=b""):
        """Runs transcode() on a 32-byte fake JPEG with the tools faked.
        Returns the result and what each tool was handed."""
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)
        output_path = tmp_path / "output.jxl"
        seen: dict = {}

        def fake_run(cmd, **kwargs):
            if cmd[0] == "cjxl":
                seen["cjxl"] = cmd
                seen["still_bytes"] = os.path.getsize(cmd[-2])
                output_path.write_bytes(b"x" * 10)
            elif "-j" in cmd:
                return FakeCompletedProcess(stdout=json.dumps([tags]).encode())
            elif "-overwrite_original" in cmd:
                seen["strip"] = cmd
                imports = [a for a in cmd if a.startswith("-json=")]
                if imports:
                    with open(imports[0].removeprefix("-json=")) as f:
                        seen["directory"] = json.load(f)[0][
                            "XMP-GContainer:ContainerDirectory"
                        ]
            else:
                return FakeCompletedProcess(stdout=tags_left)
            return FakeCompletedProcess()

        with patch("app.services.transcode.subprocess.run", side_effect=fake_run):
            result = transcode(
                str(input_path), str(output_path), "jxl", 1.0, motion_photo=True
            )
        leftovers = set(os.listdir(tmp_path)) - {"input.jpg", "output.jxl"}
        assert not leftovers
        return result, seen

    def test_video_is_cut_off_and_gain_map_entry_kept(self, tmp_path):
        primary = {"Item": {"Semantic": "Primary", "Length": 0}}
        gain_map = {"Item": {"Semantic": "GainMap", "Length": 4}}
        video = {"Item": {"Semantic": "MotionPhoto", "Length": 10, "Padding": 2}}

        result, seen = self._transcode_motion_photo(
            tmp_path, {"ContainerDirectory": [primary, gain_map, video]}
        )

        assert result.success is True
        assert (result.input_bytes, result.output_bytes) == (32, 10)
        assert result.input_path.endswith("input.jpg")
        assert seen["still_bytes"] == 20
        assert seen["directory"] == [primary, gain_map]
        assert "-MotionPhoto*=" in seen["strip"]
        assert "--allow_jpeg_reconstruction=0" not in seen["cjxl"]

    def test_microvideo_offset_is_cut_off(self, tmp_path):
        result, seen = self._transcode_motion_photo(tmp_path, {"MicroVideoOffset": 8})

        assert result.success is True
        assert seen["still_bytes"] == 24
        assert "-ContainerDirectory=" in seen["strip"]

    def test_unlocatable_video_is_dropped_by_the_repack(self, tmp_path):
        result, seen = self._transcode_motion_photo(tmp_path, {})

        assert result.success is True
        assert seen["still_bytes"] == 32
        assert "--allow_jpeg_reconstruction=0" in seen["cjxl"]

    def test_fails_when_tags_survive(self, tmp_path):
        result, _ = self._transcode_motion_photo(tmp_path, {}, tags_left=b"1\n")

        assert result.success is False
        assert "still present" in result.error

    def test_fails_when_layout_cannot_be_read(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)

        with patch(
            "app.services.transcode.subprocess.run", side_effect=FileNotFoundError
        ):
            result = transcode(
                str(input_path), str(tmp_path / "o.jxl"), "jxl", 1.0, motion_photo=True
            )

        assert result.success is False
        assert result.error == "exiftool not found"

    def test_plain_still_keeps_jpeg_reconstruction(self, tmp_path):
        input_path = tmp_path / "input.jpg"
        input_path.write_bytes(b"\xff\xd8\xff" + b"\x00" * 29)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(str(input_path), str(tmp_path / "out.jxl"), "jxl", 1.0)

        assert mock_run.call_count == 1
        assert "--allow_jpeg_reconstruction=0" not in mock_run.call_args[0][0]


class TestCopyMetadata:
    def test_returns_true_on_success(self, tmp_path):
        src = tmp_path / "src.jpg"
        dst = tmp_path / "dst.jxl"
        src.write_bytes(b"a")
        dst.write_bytes(b"b")

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            assert copy_metadata(str(src), str(dst)) == (True, None)

    def test_returns_false_on_called_process_error(self, tmp_path):
        src = tmp_path / "src.jpg"
        dst = tmp_path / "dst.jxl"
        src.write_bytes(b"a")
        dst.write_bytes(b"b")

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(
                1, "exiftool", stderr=b"Error: Unknown file type"
            )
            ok, error = copy_metadata(str(src), str(dst))
            assert ok is False
            assert "Unknown file type" in error

    def test_returns_false_on_timeout(self, tmp_path):
        src = tmp_path / "src.jpg"
        dst = tmp_path / "dst.jxl"
        src.write_bytes(b"a")
        dst.write_bytes(b"b")

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("exiftool", 120)
            ok, error = copy_metadata(str(src), str(dst))
            assert ok is False
            assert "timed out" in error

    def test_returns_false_on_missing_binary(self, tmp_path):
        src = tmp_path / "src.jpg"
        dst = tmp_path / "dst.jxl"
        src.write_bytes(b"a")
        dst.write_bytes(b"b")

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("exiftool not found")
            ok, error = copy_metadata(str(src), str(dst))
            assert ok is False
            assert "not found" in error

    def test_custom_metadata_timeout(self, tmp_path):
        src = tmp_path / "src.jpg"
        dst = tmp_path / "dst.jxl"
        src.write_bytes(b"a")
        dst.write_bytes(b"b")

        timeouts = Timeouts(metadata=13)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            copy_metadata(str(src), str(dst), timeouts=timeouts)

        assert mock_run.call_args[1]["timeout"] == 13

    @pytest.mark.parametrize(
        ("magic", "dropped"),
        [
            (b"\x00\x00\x00\x18ftypheic", True),
            (b"\x00\x00\x00\x18ftypavif", True),
            (b"\x89PNG\r\n\x1a\n", False),
        ],
    )
    def test_orientation_is_dropped_for_sources_decoded_upright(
        self, tmp_path, magic, dropped
    ):
        src = tmp_path / "src.bin"
        src.write_bytes(magic + b"\x00" * 32)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            transcode(str(src), str(tmp_path / "out.jxl"), "jxl", 1.0)

        exiftool_cmd = mock_run.call_args_list[-1][0][0]
        assert exiftool_cmd[0] == "exiftool"
        assert ("-Orientation=" in exiftool_cmd) is dropped


class TestCopyVideoMetadata:
    def test_copies_all_writable_tags(self, tmp_path):
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(returncode=0)
            ok, error = copy_video_metadata("src.mp4", "dst.mp4")

        assert (ok, error) == (True, None)
        cmd = mock_run.call_args[0][0]
        assert cmd[0] == "exiftool"
        assert cmd[cmd.index("-tagsFromFile") + 1] == "src.mp4"
        assert "-all:all" in cmd
        # Nothing is deleted first: the output keeps what ffmpeg wrote.
        assert "-all=" not in cmd
        assert cmd[-1] == "dst.mp4"
        assert mock_run.call_args[1]["timeout"] == VIDEO_METADATA_TIMEOUT

    def test_timeout(self):
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(
                "exiftool", VIDEO_METADATA_TIMEOUT
            )
            ok, error = copy_video_metadata("src.mp4", "dst.mp4")
        assert ok is False
        assert "timed out" in error

    def test_exiftool_missing(self):
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("exiftool")
            assert copy_video_metadata("src.mp4", "dst.mp4") == (
                False,
                "exiftool not found",
            )


class TestValidateVideoOutput:
    def test_valid_video(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="12.5")
            assert validate_video_output(str(video)) is True

    def test_empty_file(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"")
        assert validate_video_output(str(video)) is False

    def test_nonexistent_file(self, tmp_path):
        assert validate_video_output(str(tmp_path / "missing.mp4")) is False

    def test_invalid_duration(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="N/A")
            assert validate_video_output(str(video)) is False

    def test_custom_timeout(self, tmp_path):
        video = tmp_path / "video.mp4"
        video.write_bytes(b"\x00" * 10)

        timeouts = Timeouts(probe=5)
        with patch("app.services.transcode.subprocess.run") as mock_run:
            mock_run.return_value = FakeCompletedProcess(stdout="1.0")
            validate_video_output(str(video), timeouts=timeouts)

        assert mock_run.call_args[1]["timeout"] == 5
