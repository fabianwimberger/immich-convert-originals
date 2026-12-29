import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release_check

REPOSITORY = "fabianwimberger/immich-convert-originals"
NOTICE = (
    "The [{v} source and notices](https://github.com/{r}/releases/download/"
    "v{v}/immich-convert-originals-v{v}-source-notices.md) list the packages.\n"
)


def os_package(name, version, source=None):
    return {
        "ID": f"{name}@{version}",
        "Name": name,
        "Version": version,
        "SrcName": source or name,
        "SrcVersion": version,
    }


def python_package(name, version, path):
    return {"ID": f"{name}@{version}", "Name": name, "Version": version, "FilePath": path}


def vulnerability(identifier, package, installed, fixed, severity):
    return {
        "VulnerabilityID": identifier,
        "PkgID": f"{package}@{installed}",
        "PkgName": package,
        "InstalledVersion": installed,
        "FixedVersion": fixed,
        "Severity": severity,
    }


def scan(ffmpeg, exiftool, busybox, fastapi, pip_urllib3, vulnerabilities):
    venv = "opt/venv/lib/python3.15/site-packages/"
    return {
        "Results": [
            {
                "Class": "os-pkgs",
                "Type": "alpine",
                "Packages": [
                    os_package("ffmpeg", ffmpeg),
                    os_package("ffmpeg-libavcodec", ffmpeg, source="ffmpeg"),
                    os_package("exiftool", exiftool),
                    os_package("busybox", busybox),
                ],
                "Vulnerabilities": [
                    vulnerability(*entry) for entry in vulnerabilities if entry[0] != "py"
                ]
                or None,
            },
            {
                "Class": "lang-pkgs",
                "Type": "python-pkg",
                "Packages": [
                    python_package(
                        "immich-convert-originals", "2.11.1", venv + "immich.dist-info"
                    ),
                    python_package("fastapi", fastapi, venv + "fastapi.dist-info"),
                    # Vendored by pip in the base image, not an app dependency.
                    python_package("urllib3", pip_urllib3, None),
                ],
                "Vulnerabilities": [
                    vulnerability(*entry[1:]) for entry in vulnerabilities if entry[0] == "py"
                ],
            },
        ]
    }


RELEASED = scan(
    "9.1-r0",
    "13.55-r0",
    "1.38-r0",
    "0.165.1",
    "2.7.0",
    [
        ("CVE-2026-0001", "ffmpeg", "9.1-r0", "9.1-r1", "HIGH"),
        ("CVE-2026-0001", "ffmpeg-libavcodec", "9.1-r0", "9.1-r1", "HIGH"),
        ("CVE-2026-0002", "exiftool", "13.55-r0", "13.68-r0", "CRITICAL"),
        ("CVE-2026-0003", "busybox", "1.38-r0", "1.38-r2", "HIGH"),
        ("py", "CVE-2026-0004", "urllib3", "2.7.0", "2.8.0", "HIGH"),
    ],
)
REBUILT = scan(
    "9.1-r1",
    "13.68-r0",
    "1.38-r1",
    "0.166.0",
    "2.8.0",
    [("CVE-2026-0003", "busybox", "1.38-r1", "1.38-r2", "HIGH")],
)


class ReleaseCheckTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        (self.root / "backend" / "app").mkdir(parents=True)
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "immich-convert-originals"\nversion = "2.11.1"\n\n'
            '[tool.ruff]\ntarget-version = "py313"\n'
        )
        (self.root / "backend" / "app" / "__init__.py").write_text(
            '"""Package."""\n\n__version__ = "2.11.1"\n'
        )
        (self.root / "uv.lock").write_text(
            '[[package]]\nname = "httpx"\nversion = "2.11.1"\n\n'
            '[[package]]\nname = "immich-convert-originals"\nversion = "2.11.1"\n'
        )
        (self.root / "DOCKER_LICENSES.md").write_text(
            NOTICE.format(v="2.11.1", r=REPOSITORY)
        )
        self.python_digest = "sha256:" + "a" * 64
        self.uv_digest = "sha256:" + "b" * 64
        (self.root / "Dockerfile").write_text(
            f"FROM python:3.15-alpine@sha256:{'0' * 64} AS builder\n"
            f"COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:{'1' * 64} /uv /bin/uv\n"
            f"FROM python:3.15-alpine@sha256:{'0' * 64}\n"
        )
        (self.root / "CHANGELOG.md").write_text(
            "# Changelog\n\nIntro.\n\n## [v2.11.1] - 2026-12-13\n\nOld entry.\n"
        )
        (self.root / "released.json").write_text(json.dumps(RELEASED))
        (self.root / "rebuilt.json").write_text(json.dumps(REBUILT))
        (self.root / "commits.txt").write_text("c19f648 deps: bump (#263)\n")

    def tearDown(self):
        self.directory.cleanup()

    def run_check(
        self, rebuilt="rebuilt.json", python_digest=None, uv_digest=None
    ):
        argv = [
            "release_check.py",
            "v2.11.1",
            str(self.root / "released.json"),
            str(self.root / rebuilt),
            "--date",
            "2026-12-21",
            "--repository",
            REPOSITORY,
            "--image",
            "ghcr.io/fabianwimberger/immich-convert-originals:2.11.1",
            "--scanner",
            "Trivy 0.77.0",
            "--commits",
            str(self.root / "commits.txt"),
            "--body",
            str(self.root / "body.md"),
        ]
        if python_digest:
            argv += ["--python-digest", python_digest, "--uv-digest", uv_digest]
        output = io.StringIO()
        with (
            patch.object(release_check, "ROOT", self.root),
            patch("sys.argv", argv),
            contextlib.redirect_stdout(output),
        ):
            release_check.main()
        return dict(line.split("=", 1) for line in output.getvalue().splitlines())

    def test_prepares_a_patch_release_for_fixed_vulnerabilities(self):
        outputs = self.run_check()

        self.assertEqual(
            outputs,
            {"fixed": "3", "remaining": "1", "status": "prepared", "version": "2.11.2"},
        )
        self.assertIn('version = "2.11.2"', (self.root / "pyproject.toml").read_text())
        self.assertIn(
            '__version__ = "2.11.2"',
            (self.root / "backend" / "app" / "__init__.py").read_text(),
        )
        lock = (self.root / "uv.lock").read_text()
        self.assertIn('name = "httpx"\nversion = "2.11.1"', lock)
        self.assertIn('name = "immich-convert-originals"\nversion = "2.11.2"', lock)
        self.assertEqual(
            (self.root / "DOCKER_LICENSES.md").read_text(),
            NOTICE.format(v="2.11.2", r=REPOSITORY),
        )

        changelog = (self.root / "CHANGELOG.md").read_text()
        self.assertLess(
            changelog.index("## [v2.11.2]"), changelog.index("## [v2.11.1]")
        )
        self.assertIn("fixes 1 critical and 2 high vulnerabilities.", changelog)
        security = changelog[changelog.index("### Security") : changelog.index("### Dep")]
        self.assertEqual(
            security.strip().splitlines()[2:],
            [
                "- exiftool 13.55-r0 → 13.68-r0: CVE-2026-0002 (critical).",
                "- ffmpeg 9.1-r0 → 9.1-r1: CVE-2026-0001 (high).",
                "- urllib3 (base image) 2.7.0 → 2.8.0: CVE-2026-0004 (high).",
            ],
        )
        # Only the app's own dependencies; pip's vendored urllib3 and the
        # project itself are left out.
        self.assertIn("### Dependencies\n\n- fastapi 0.165.1 → 0.166.0.\n", changelog)
        self.assertIn("/compare/v2.11.1...v2.11.2)", changelog)
        self.assertNotIn("CVE-2026-0003", changelog)

        body = (self.root / "body.md").read_text()
        fixed, remaining = body.split("## Still open after the rebuild")
        self.assertLess(fixed.index("CVE-2026-0002"), fixed.index("CVE-2026-0001"))
        self.assertIn("| exiftool | 13.55-r0 | 13.68-r0 |", fixed)
        self.assertEqual(fixed.count("CVE-2026-0001"), 1)
        self.assertNotIn("ffmpeg-libavcodec", body)
        self.assertIn("CVE-2026-0003", remaining)
        # The still-open table describes the rebuild only.
        self.assertIn("| Package | Rebuild | Fixed in |", remaining)
        self.assertIn("| busybox | 1.38-r1 | 1.38-r2 |", remaining)
        self.assertIn("- c19f648 deps: bump (#263)", remaining)
        self.assertIn("updates this open PR each week", remaining)

    def test_updates_pinned_base_images_in_dockerfile(self):
        outputs = self.run_check(
            python_digest=self.python_digest, uv_digest=self.uv_digest
        )

        self.assertEqual(outputs["status"], "prepared")
        dockerfile = (self.root / "Dockerfile").read_text()
        self.assertIn(
            f"FROM python:3.15-alpine@{self.python_digest} AS builder", dockerfile
        )
        self.assertIn(f"FROM python:3.15-alpine@{self.python_digest}\n", dockerfile)
        self.assertIn(
            f"COPY --from=ghcr.io/astral-sh/uv:0.13.5@{self.uv_digest} /uv /bin/uv",
            dockerfile,
        )
        self.assertNotIn("0" * 64, dockerfile)
        self.assertNotIn("1" * 64, dockerfile)

    def test_rejects_invalid_base_image_digest(self):
        with self.assertRaises(ValueError):
            release_check.update_dockerfile_pins("sha256:short", self.uv_digest)
        self.assertEqual(
            (self.root / "Dockerfile").read_text().count("0" * 64), 2
        )

    def test_inserts_release_below_unreleased_heading(self):
        changelog = self.root / "CHANGELOG.md"
        changelog.write_text(
            "# Changelog\n\nIntro.\n\n## [Unreleased]\n\n"
            "### Security\n\n- note.\n\n## [v2.11.1] - 2026-12-13\n\nOld entry.\n"
        )
        with patch.object(release_check, "ROOT", self.root):
            release_check.add_changelog_entry("## [v2.11.2] - 2026-12-21\n\nNew.\n\n")
        text = changelog.read_text()
        self.assertLess(text.index("## [Unreleased]"), text.index("## [v2.11.2]"))
        self.assertLess(text.index("## [v2.11.2]"), text.index("## [v2.11.1]"))
        self.assertIn("- note.", text)

    def test_does_nothing_when_the_rebuild_fixes_nothing(self):
        outputs = self.run_check(rebuilt="released.json")

        self.assertEqual(
            outputs, {"fixed": "0", "remaining": "4", "status": "up-to-date"}
        )
        self.assertIn('version = "2.11.1"', (self.root / "pyproject.toml").read_text())
        self.assertFalse((self.root / "body.md").exists())

    def test_leaves_main_alone_when_a_release_is_in_progress(self):
        pyproject = self.root / "pyproject.toml"
        pyproject.write_text(pyproject.read_text().replace("2.11.1", "2.12.0"))

        outputs = self.run_check()

        self.assertEqual(outputs["status"], "release-in-progress")
        self.assertEqual(outputs["version"], "2.12.0")
        self.assertNotIn("v2.11.2", (self.root / "CHANGELOG.md").read_text())

    def test_keeps_venv_and_base_image_copies_of_a_python_package_apart(self):
        venv = "opt/venv/lib/python3.15/site-packages/urllib3.dist-info"

        def python_scan(app_version, vulnerable):
            packages = [
                python_package("urllib3", app_version, venv),
                python_package("urllib3", "2.7.0", None),
            ]
            return {
                "Results": [
                    {
                        "Class": "lang-pkgs",
                        "Packages": packages,
                        "Vulnerabilities": [
                            vulnerability("CVE-2026-0005", "urllib3", v, "2.8.0", "HIGH")
                            for v in vulnerable
                        ],
                    }
                ]
            }

        released = release_check.vulnerabilities(python_scan("2.7.1", ["2.7.1", "2.7.0"]))
        rebuilt = release_check.vulnerabilities(python_scan("2.8.0", ["2.7.0"]))

        fixed = [v for key, v in released.items() if key not in rebuilt]
        self.assertEqual([(v.package, v.installed) for v in fixed], [("urllib3", "2.7.1")])
        self.assertEqual(
            [v.package for v in rebuilt.values()], ["urllib3 (base image)"]
        )

    def test_same_version_in_venv_and_base_image_keeps_both_copies(self):
        venv = "opt/venv/lib/python3.15/site-packages/urllib3.dist-info"
        scan_data = {
            "Results": [
                {
                    "Class": "lang-pkgs",
                    "Packages": [
                        python_package("urllib3", "2.7.0", venv),
                        python_package("urllib3", "2.7.0", None),
                    ],
                    "Vulnerabilities": [
                        vulnerability(
                            "CVE-2026-0005", "urllib3", "2.7.0", "2.8.0", "HIGH"
                        )
                    ],
                }
            ]
        }

        found = release_check.vulnerabilities(scan_data)

        self.assertEqual(
            sorted(v.package for v in found.values()),
            ["urllib3", "urllib3 (base image)"],
        )
        self.assertEqual({v.installed for v in found.values()}, {"2.7.0"})

    def test_leading_slash_venv_path_is_an_app_package(self):
        entry = python_package(
            "urllib3",
            "2.7.0",
            "/opt/venv/lib/python3.15/site-packages/urllib3.dist-info",
        )
        self.assertEqual(
            release_check.source_package(entry, "lang-pkgs"), ("urllib3", "2.7.0")
        )

    def test_markdown_and_url_helpers_reject_injection(self):
        self.assertEqual(
            release_check._md_text("pkg|<x>\nnext"),
            "pkg\\|&lt;x&gt; next",
        )
        self.assertEqual(
            release_check._safe_url("javascript:alert(1)", "CVE-2026-0001"),
            "https://avd.aquasec.com/nvd/cve-2026-0001",
        )
        self.assertEqual(
            release_check._safe_url("https://example.org/advisory", "CVE-2026-0001"),
            "https://example.org/advisory",
        )

    def test_rejects_empty_scan(self):
        empty = self.root / "empty.json"
        empty.write_text(json.dumps({"Results": []}), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.run_check(rebuilt="empty.json")

    def test_rejects_invalid_pyproject_version(self):
        pyproject = self.root / "pyproject.toml"
        pyproject.write_text(
            '[project]\nname = "immich-convert-originals"\nversion = "2.11.1\nx"\n',
            encoding="utf-8",
        )
        with patch.object(release_check, "ROOT", self.root):
            with self.assertRaises(ValueError):
                release_check.project_version()

    def test_rejects_a_tag_that_is_not_semver(self):
        with self.assertRaises(ValueError):
            release_check.next_patch("latest")


if __name__ == "__main__":
    unittest.main()
