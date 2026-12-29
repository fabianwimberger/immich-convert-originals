"""Prepare a patch release when a rebuild fixes vulnerabilities in the latest one.

The weekly release check workflow scans the latest release image and a fresh
build of main with Trivy (high and critical, fixable only). This script compares
the two scans. If the rebuild removes at least one vulnerability, it bumps the
patch version, adds a CHANGELOG entry and writes the pull request description.
It prints key=value lines for $GITHUB_OUTPUT.
"""

import argparse
import json
import re
import tomllib
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1}
PACKAGE_KINDS = {"os-pkgs": "Alpine packages", "lang-pkgs": "Python packages"}
PROJECT = "immich-convert-originals"
VENV = "opt/venv/"
DOCKERFILES = (
    Path("Dockerfile"),
    Path("backend/tests/integration/Dockerfile.runner"),
)
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
IMAGE_REF = re.compile(
    r"(?P<ref>(?:[A-Za-z0-9][A-Za-z0-9._-]*(?::[0-9]+)?/)?"
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*"
    r":[A-Za-z0-9_][A-Za-z0-9._-]*)@(?P<digest>sha256:[0-9a-f]{64})"
)


@dataclass(frozen=True)
class Vulnerability:
    kind: str
    package: str
    identifier: str
    severity: str
    installed: str
    fixed_in: str
    url: str


def load_scan(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_scan(scan: dict, label: str) -> None:
    """Require packages from every ecosystem this project ships in, so an
    empty or partial Trivy report cannot look like a fix for everything."""
    seen = set()
    for result in scan.get("Results") or []:
        kind = result.get("Class", "")
        if kind in PACKAGE_KINDS and result.get("Packages"):
            seen.add(kind)
    missing = [kind for kind in PACKAGE_KINDS if kind not in seen]
    if missing:
        raise ValueError(
            f"{label} scan is missing packages for: {', '.join(missing)}"
        )


def _md_text(value: object) -> str:
    """Keep scanner/git data inside its Markdown table cell or list line."""
    text = str(value).replace("\\", "\\\\")
    for old, new in (
        ("|", "\\|"),
        ("\r", " "),
        ("\n", " "),
        ("<", "&lt;"),
        (">", "&gt;"),
        ("[", "\\["),
        ("]", "\\]"),
    ):
        text = text.replace(old, new)
    return text


def _safe_url(value: str | None, identifier: str) -> str:
    fallback = f"https://avd.aquasec.com/nvd/{identifier.lower()}"
    if value and re.fullmatch(r"https?://[^\s)\]<>\"']+", value):
        return value
    return fallback


def source_package(entry: dict, kind: str) -> tuple[str, str]:
    # Alpine splits one source package into many binary ones (ffmpeg,
    # ffmpeg-libavcodec, ...) that share version and vulnerabilities, so
    # everything is reported per source package. A Python package can exist
    # twice, in the app's venv and in the base image (pip vendors its own
    # copies), so those outside the venv are kept apart.
    name = entry.get("SrcName") or entry["Name"]
    if kind == "lang-pkgs" and not (entry.get("FilePath") or "").lstrip("/").startswith(
        VENV
    ):
        name = f"{name} (base image)"
    return name, entry.get("SrcVersion") or entry.get("Version", "")


def vulnerabilities(scan: dict) -> dict[tuple[str, str, str], Vulnerability]:
    found = {}
    for result in scan.get("Results") or []:
        kind = result.get("Class", "")
        sources: dict[str, list[tuple[str, str]]] = {}
        for entry in result.get("Packages") or []:
            package_id = entry.get("ID")
            if not package_id:
                continue
            source = source_package(entry, kind)
            bucket = sources.setdefault(package_id, [])
            if source not in bucket:
                bucket.append(source)
        for entry in result.get("Vulnerabilities") or []:
            package_sources = sources.get(entry.get("PkgID") or "") or [
                (entry["PkgName"], entry.get("InstalledVersion", ""))
            ]
            identifier = entry["VulnerabilityID"]
            for package, installed in package_sources:
                found[(kind, package, identifier)] = Vulnerability(
                    kind=kind,
                    package=package,
                    identifier=identifier,
                    severity=entry.get("Severity", "UNKNOWN"),
                    installed=installed,
                    fixed_in=entry.get("FixedVersion", ""),
                    url=_safe_url(entry.get("PrimaryURL"), identifier),
                )
    return found


def packages(scan: dict, app_only: bool = False) -> dict[tuple[str, str], str]:
    """Versions per source package; app_only keeps the app's own venv packages."""
    versions: dict[tuple[str, str], set[str]] = defaultdict(set)
    for result in scan.get("Results") or []:
        kind = result.get("Class", "")
        if kind not in PACKAGE_KINDS:
            continue
        for entry in result.get("Packages") or []:
            name, version = source_package(entry, kind)
            if name == PROJECT:
                continue
            if app_only and name.endswith(" (base image)"):
                continue
            versions[(kind, name)].add(version)
    return {key: ", ".join(sorted(found)) for key, found in versions.items()}


def package_changes(
    released: dict[tuple[str, str], str], rebuilt: dict[tuple[str, str], str]
) -> list[tuple[str, str, str, str]]:
    changes = []
    for key in sorted(released.keys() | rebuilt.keys()):
        before, after = released.get(key, ""), rebuilt.get(key, "")
        if before != after:
            changes.append((key[0], key[1], before or "—", after or "—"))
    return changes


def kind_order(kind: str) -> int:
    return list(PACKAGE_KINDS).index(kind) if kind in PACKAGE_KINDS else 9


def sort_key(vulnerability: Vulnerability) -> tuple[int, str, str]:
    return (
        SEVERITY_ORDER.get(vulnerability.severity, 9),
        vulnerability.package,
        vulnerability.identifier,
    )


def next_patch(tag: str) -> tuple[str, str]:
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tag)
    if not match:
        raise ValueError(f"Release tag {tag!r} is not vMAJOR.MINOR.PATCH")
    major, minor, patch = match.groups()
    return f"{major}.{minor}.{patch}", f"{major}.{minor}.{int(patch) + 1}"


def project_version() -> str:
    try:
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        value = data["project"]["version"]
    except (tomllib.TOMLDecodeError, KeyError, TypeError) as exc:
        raise ValueError("pyproject.toml has no project version") from exc
    if not isinstance(value, str) or any(ord(ch) < 32 for ch in value):
        raise ValueError("pyproject.toml has an invalid project version")
    return value


def validate_digest(label: str, value: str) -> None:
    if not DIGEST.fullmatch(value):
        raise ValueError(f"Invalid {label} base image digest: {value!r}")


def dockerfile_pins(text: str) -> dict[str, str]:
    """Pinned base image refs (repository:tag) and their digests in a Dockerfile."""
    pins: dict[str, str] = {}
    for match in IMAGE_REF.finditer(text):
        ref, digest = match.group("ref"), match.group("digest")
        if ref in pins and pins[ref] != digest:
            raise ValueError(f"Dockerfile pins {ref} to more than one digest")
        pins[ref] = digest
    return pins


def dockerfile_paths() -> list[Path]:
    """Every Dockerfile whose base images the release check keeps in sync."""
    return [ROOT / path for path in DOCKERFILES]


def dockerfile_image_refs() -> list[str]:
    """Unique pinned base image refs (repository:tag) across all Dockerfiles."""
    refs: list[str] = []
    for path in dockerfile_paths():
        pins = dockerfile_pins(path.read_text(encoding="utf-8"))
        if not pins:
            raise ValueError(f"{path.relative_to(ROOT)} has no pinned base images")
        for ref in pins:
            if ref not in refs:
                refs.append(ref)
    return refs


def render_dockerfile_pins(text: str, image_digests: Mapping[str, str]) -> str:
    """Replace every pinned base image digest in text with the supplied digests."""
    pins = dockerfile_pins(text)
    if not pins:
        raise ValueError("Dockerfile has no pinned base images")
    missing = sorted(ref for ref in pins if ref not in image_digests)
    if missing:
        raise ValueError(f"No fresh digest for pinned image(s): {', '.join(missing)}")
    extra = sorted(ref for ref in image_digests if ref not in pins)
    if extra:
        raise ValueError(f"Dockerfile does not pin image(s): {', '.join(extra)}")
    for ref, digest in image_digests.items():
        validate_digest(ref, digest)
    updated = IMAGE_REF.sub(
        lambda match: (
            f"{match.group('ref')}@{image_digests[match.group('ref')]}"
        ),
        text,
    )
    for ref, digest in image_digests.items():
        if f"{ref}@{digest}" not in updated:
            raise ValueError(f"Dockerfile still does not pin {ref}@{digest}")
    return updated


def update_dockerfile_pins(image_digests: Mapping[str, str]) -> None:
    """Rewrite every pinned Dockerfile's base images to the fresh digests the
    weekly scan just built, so the next tag build and test runner include the
    same base as the scan."""
    rendered = []
    for path in dockerfile_paths():
        text = path.read_text(encoding="utf-8")
        rendered.append((path, render_dockerfile_pins(text, image_digests)))
    for path, updated in rendered:
        path.write_text(updated, encoding="utf-8")


def write_dockerfile_fresh(
    image_digests: Iterable[tuple[str, str]], destination: Path
) -> None:
    """Write the production Dockerfile with fresh base digests for the
    workflow build."""
    pairs = list(image_digests)
    mapping = dict(pairs)
    if len(mapping) != len(pairs):
        raise ValueError("Duplicate image in fresh base digests")
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    destination.write_text(render_dockerfile_pins(text, mapping), encoding="utf-8")


def replace_once(path: Path, pattern: str, replacement: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(pattern, replacement, text, flags=re.M)
    if count != 1:
        raise ValueError(f"Expected one match for {pattern!r} in {path}, got {count}")
    path.write_text(updated, encoding="utf-8")


def bump_version(old: str, new: str) -> None:
    escaped = re.escape(old)
    replace_once(
        ROOT / "pyproject.toml", rf'^version = "{escaped}"$', f'version = "{new}"'
    )
    replace_once(
        ROOT / "backend" / "app" / "__init__.py",
        rf'^__version__ = "{escaped}"$',
        f'__version__ = "{new}"',
    )
    replace_once(
        ROOT / "uv.lock",
        rf'^(name = "immich-convert-originals"\n)version = "{escaped}"$',
        rf'\g<1>version = "{new}"',
    )
    replace_once(
        ROOT / "DOCKER_LICENSES.md",
        rf"\[{escaped} source and notices\]\((\S+?)/download/v{escaped}/(\S+?)-v{escaped}-source-notices\.md\)",
        rf"[{new} source and notices](\g<1>/download/v{new}/\g<2>-v{new}-source-notices.md)",
    )


def fixed_summary(fixed: list[Vulnerability]) -> str:
    counts = defaultdict(int)
    for vulnerability in fixed:
        counts[vulnerability.severity.lower()] += 1
    parts = [
        f"{counts[level]} {level}" for level in ("critical", "high") if counts[level]
    ]
    noun = "vulnerability" if len(fixed) == 1 else "vulnerabilities"
    return f"{' and '.join(parts)} {noun}"


def changelog_entry(
    released: str,
    version: str,
    date: str,
    repository: str,
    fixed: list[Vulnerability],
    rebuilt_packages: dict[tuple[str, str], str],
    dependency_changes: list[tuple[str, str, str, str]],
) -> str:
    by_package: dict[tuple[str, str], list[Vulnerability]] = defaultdict(list)
    for vulnerability in fixed:
        by_package[(vulnerability.kind, vulnerability.package)].append(vulnerability)

    lines = [
        f"## [v{version}] - {date}",
        "",
        f"Rebuilt on current packages, which fixes {fixed_summary(fixed)}.",
        "",
        "### Security",
        "",
    ]
    for key in sorted(by_package, key=lambda k: (kind_order(k[0]), k[1])):
        found = sorted(by_package[key], key=sort_key)
        identifiers = ", ".join(
            _md_text(f"{v.identifier} ({v.severity.lower()})") for v in found[:3]
        )
        if len(found) > 3:
            identifiers += f" and {len(found) - 3} more"
        before = ", ".join(sorted({v.installed for v in found}))
        after = rebuilt_packages.get(key, "removed")
        lines.append(
            f"- {_md_text(key[1])} {_md_text(before)} → {_md_text(after)}: "
            f"{identifiers}."
        )

    if dependency_changes:
        listed = ", ".join(
            f"{_md_text(name)} {_md_text(before)} → {_md_text(after)}"
            for _, name, before, after in dependency_changes
        )
        lines += ["", "### Dependencies", "", f"- {listed}."]

    lines += [
        "",
        "### Documentation & Links",
        "",
        f"- [README](https://github.com/{repository}#readme)",
        f"- [Full changelog](https://github.com/{repository}/compare/v{released}...v{version})",
        "",
        "",
    ]
    return "\n".join(lines)


def _split_changelog_sections(
    fragment: str,
) -> tuple[list[str], list[tuple[str, list[str]]]]:
    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    current_title: str | None = None
    current_lines: list[str] = []
    for line in fragment.splitlines():
        if line.startswith("### "):
            if current_title is not None:
                sections.append((current_title, current_lines))
            current_title = line[4:].strip()
            current_lines = []
        elif current_title is None:
            preamble.append(line)
        else:
            current_lines.append(line)
    if current_title is not None:
        sections.append((current_title, current_lines))
    return preamble, sections


def merge_changelog_notes(entry: str, notes: str) -> str:
    """Fold Unreleased notes into a new release entry.

    Sections with the same heading (for example Security) are merged so the
    release does not end up with duplicate headings. The Unreleased body is
    consumed, never left behind under the empty heading.
    """
    notes = notes.strip()
    if not notes:
        return entry
    entry_preamble, entry_sections = _split_changelog_sections(entry)
    notes_preamble, notes_sections = _split_changelog_sections(notes)
    preamble = "\n".join(entry_preamble).strip("\n")
    note_text = "\n".join(notes_preamble).strip()
    if note_text:
        preamble = f"{preamble}\n\n{note_text}" if preamble else note_text
    sections: list[tuple[str, str]] = []
    index: dict[str, int] = {}

    def add_section(title: str, content: str, *, after: bool) -> None:
        content = content.strip("\n")
        if title in index:
            i = index[title]
            old_title, old_content = sections[i]
            if not content:
                return
            if after:
                combined = f"{old_content}\n\n{content}" if old_content else content
            else:
                combined = f"{content}\n\n{old_content}" if old_content else content
            sections[i] = (old_title, combined)
        else:
            index[title] = len(sections)
            sections.append((title, content))

    for title, lines in notes_sections:
        add_section(title, "\n".join(lines), after=False)
    for title, lines in entry_sections:
        add_section(title, "\n".join(lines), after=True)
    parts = [preamble] if preamble else []
    for title, content in sections:
        parts.append(f"### {title}")
        if content:
            parts.append(content)
    return "\n\n".join(parts) + "\n\n"


def add_changelog_entry(entry: str) -> None:
    path = ROOT / "CHANGELOG.md"
    text = path.read_text(encoding="utf-8")
    position = text.find("\n## [")
    if position == -1:
        raise ValueError("CHANGELOG.md has no release heading")
    heading_start = position + 1
    line_end = text.find("\n", heading_start)
    if line_end == -1:
        line_end = len(text)
    if text.startswith("## [Unreleased]", heading_start):
        next_position = text.find("\n## [", line_end)
        if next_position == -1:
            notes = text[line_end + 1 :]
            remaining = ""
        else:
            notes = text[line_end + 1 : next_position + 1]
            remaining = text[next_position + 1 :]
        merged = merge_changelog_notes(entry, notes)
        path.write_text(
            text[:heading_start] + "## [Unreleased]\n\n" + merged + remaining,
            encoding="utf-8",
        )
        return
    path.write_text(
        text[: position + 1] + entry + text[position + 1 :], encoding="utf-8"
    )


def vulnerability_table(
    found: list[Vulnerability], rebuilt: dict[tuple[str, str], str] | None = None
) -> list[str]:
    """Rows for vulnerabilities of the release, or of the rebuild without rebuilt."""
    if rebuilt is None:
        lines = [
            "| Vulnerability | Severity | Package | Rebuild | Fixed in |",
            "| --- | --- | --- | --- | --- |",
        ]
    else:
        lines = [
            "| Vulnerability | Severity | Package | Released | Rebuild | Fixed in |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    for v in sorted(found, key=sort_key):
        columns = [
            f"[{_md_text(v.identifier)}]({v.url})",
            _md_text(v.severity),
            _md_text(v.package),
            _md_text(v.installed),
        ]
        if rebuilt is not None:
            columns.append(_md_text(rebuilt.get((v.kind, v.package), "removed")))
        columns.append(_md_text(v.fixed_in))
        lines.append(f"| {' | '.join(columns)} |")
    return lines


def pull_request_body(
    released: str,
    version: str,
    image: str,
    fixed: list[Vulnerability],
    remaining: list[Vulnerability],
    changes: list[tuple[str, str, str, str]],
    rebuilt_packages: dict[tuple[str, str], str],
    commits: list[str],
    scanner: str,
) -> str:
    lines = [
        f"The weekly release check found {fixed_summary(fixed)} in `{image}` "
        f"that a rebuild of `main` fixes. This PR prepares v{version} for that rebuild.",
        "",
        "## Fixed by the rebuild",
        "",
        *vulnerability_table(fixed, rebuilt_packages),
    ]
    if remaining:
        lines += [
            "",
            "## Still open after the rebuild",
            "",
            "These have a fix, but a rebuild of main does not pick it up yet: the base image or Alpine has not shipped it, or the package is pinned.",
            "",
            *vulnerability_table(remaining),
        ]
    for kind, title in PACKAGE_KINDS.items():
        rows = [c for c in changes if c[0] == kind]
        if not rows:
            continue
        lines += [
            "",
            f"<details><summary>{title} that change ({len(rows)})</summary>",
            "",
            f"| Package | v{released} | Rebuild |",
            "| --- | --- | --- |",
            *(
                f"| {_md_text(name)} | {_md_text(before)} | {_md_text(after)} |"
                for _, name, before, after in rows
            ),
            "",
            "</details>",
        ]
    lines += ["", f"## Commits on main since v{released}", ""]
    lines += [f"- {_md_text(commit)}" for commit in commits] or ["- None"]
    lines += [
        "",
        "## Before merging",
        "",
        "- Check the CHANGELOG entry, especially when main carries other changes since the last release.",
        f"- After merging, tag `v{version}` on main as usual. The tag build publishes the image and the source notices.",
        "",
        f"Scanned with {_md_text(scanner)} on linux/amd64, high and critical vulnerabilities that have a fix only. "
        "The workflow updates this open PR each week and opens a new one if it was closed while a fix is still available.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("released_tag", help="latest release tag, such as v2.11.1")
    parser.add_argument(
        "released_scan", type=Path, help="Trivy JSON of the release image"
    )
    parser.add_argument(
        "rebuilt_scan", type=Path, help="Trivy JSON of the rebuilt image"
    )
    parser.add_argument("--date", required=True)
    parser.add_argument("--repository", required=True, help="owner/name")
    parser.add_argument("--image", required=True, help="scanned release image")
    parser.add_argument("--scanner", default="Trivy")
    parser.add_argument("--commits", type=Path, help="git log --oneline since the tag")
    parser.add_argument(
        "--body", type=Path, required=True, help="where to write the PR body"
    )
    parser.add_argument(
        "--image-digest",
        action="append",
        default=[],
        metavar="IMAGE=sha256:...",
        help="fresh digest for a base image pinned in a Dockerfile (repeatable)",
    )
    args = parser.parse_args()
    image_digests: dict[str, str] = {}
    for value in args.image_digest:
        ref, separator, digest = value.partition("=")
        if not separator or not ref or "@" in ref or not DIGEST.fullmatch(digest):
            parser.error(
                f"--image-digest expects IMAGE=sha256:<64 hex>, got {value!r}"
            )
        if ref in image_digests:
            parser.error(f"Duplicate --image-digest for {ref}")
        image_digests[ref] = digest

    released_scan, rebuilt_scan = (
        load_scan(args.released_scan),
        load_scan(args.rebuilt_scan),
    )
    validate_scan(released_scan, "released")
    validate_scan(rebuilt_scan, "rebuilt")
    released_vulnerabilities = vulnerabilities(released_scan)
    rebuilt_vulnerabilities = vulnerabilities(rebuilt_scan)
    fixed = [
        v
        for key, v in released_vulnerabilities.items()
        if key not in rebuilt_vulnerabilities
    ]
    remaining = list(rebuilt_vulnerabilities.values())
    print(f"fixed={len(fixed)}")
    print(f"remaining={len(remaining)}")
    if not fixed:
        print("status=up-to-date")
        return

    released, version = next_patch(args.released_tag)
    current = project_version()
    if current != released:
        # main already carries another version: a release is being prepared by hand.
        print("status=release-in-progress")
        print(f"version={current}")
        return

    rebuilt_packages = packages(rebuilt_scan)
    changes = package_changes(packages(released_scan), rebuilt_packages)
    dependency_changes = [
        change
        for change in package_changes(
            packages(released_scan, app_only=True),
            packages(rebuilt_scan, app_only=True),
        )
        if change[0] == "lang-pkgs"
    ]
    commits = (
        args.commits.read_text(encoding="utf-8").splitlines() if args.commits else []
    )
    if image_digests:
        update_dockerfile_pins(image_digests)
    bump_version(released, version)
    add_changelog_entry(
        changelog_entry(
            released,
            version,
            args.date,
            args.repository,
            fixed,
            rebuilt_packages,
            dependency_changes,
        )
    )
    args.body.write_text(
        pull_request_body(
            released,
            version,
            args.image,
            fixed,
            remaining,
            changes,
            rebuilt_packages,
            [c for c in commits if c.strip()],
            args.scanner,
        ),
        encoding="utf-8",
    )
    print("status=prepared")
    print(f"version={version}")


if __name__ == "__main__":
    main()
