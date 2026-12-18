import unittest
from unittest.mock import patch

from source_notices import render_notice


class _Response:
    def __init__(self, body: bytes):
        self.body = body

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args) -> bool:
        return False


class SourceNoticesTest(unittest.TestCase):
    def test_installed_packages_are_listed_for_their_own_architectures(self):
        commit = "a" * 40
        common = f"P:ffmpeg\nV:8.1-r0\nL:GPL-2.0-or-later\no:ffmpeg\nc:{commit}\n"
        arm_only = f"P:libavcodec\nV:8.1-r0\nL:GPL-2.0-or-later\no:ffmpeg\nc:{commit}\n"
        permissive = "P:musl\nL:MIT\no:musl\n"
        with patch(
            "source_notices.packaging_url", return_value="https://example.org/ffmpeg"
        ) as url:
            notice = render_notice(
                "image@index",
                "v2.9.0",
                {"amd64": "amd64-digest", "arm64": "arm64-digest"},
                {
                    "amd64": common + "\n" + permissive,
                    "arm64": common + "\n" + arm_only,
                },
            )
        url.assert_called_once_with(("ffmpeg", commit))
        self.assertIn("| ffmpeg | GPL-2.0-or-later | amd64, arm64 |", notice)
        self.assertIn("| libavcodec | GPL-2.0-or-later | arm64 |", notice)
        self.assertNotIn("musl", notice)

    def test_svt_notices_use_a_fence_longer_than_the_content(self):
        with patch(
            "source_notices.urlopen",
            side_effect=[
                _Response(b"License with ``` inside"),
                _Response(b"Patents text"),
            ],
        ):
            from source_notices import svt_notices

            notice = "\n".join(svt_notices("1.2.3-r0"))
        self.assertIn("````text\nLicense with ``` inside\n````", notice)
        self.assertIn("```text\nPatents text\n```", notice)
