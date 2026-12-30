---
icon: lucide/tags
---

# Docker image tags

Images are published to `ghcr.io/fabianwimberger/immich-convert-originals` as multi-arch images for `linux/amd64` and `linux/arm64`, built with Buildx attestations.

## Release tags

Each GitHub release tag (`vX.Y.Z`) publishes these tags without the `v` prefix:

| Tag | Example (`v2.12.1`) | Meaning |
|-----|---------------------|---------|
| `latest` | `latest` | Newest release tag |
| `X.Y.Z` | `2.12.1` | Exact release |
| `X.Y` | `2.12` | Latest patch in that minor series |
| `X` | `2` | Latest minor and patch in that major series |
| short SHA | `90dd603` | Commit the release tag points to |

`latest`, `X.Y`, and `X` move when a newer release is published. Pin the exact `X.Y.Z` tag, or a digest, for reproducible deployments:

```bash
docker pull ghcr.io/fabianwimberger/immich-convert-originals:2.12.1
```

The build log prints the image digest; pins of the form `ghcr.io/fabianwimberger/immich-convert-originals@sha256:...` are immutable.

## Branch and commit builds

Pushes to `main` publish a `main` tag and a short commit SHA tag (for example `90dd603`) for that commit. The `main` tag follows the tip of the branch and can contain unreleased changes, so prefer a release tag for deployments. Pull requests build the image but do not push it.

## Source notices

Release images have a source-notices file attached to the matching GitHub release. See [Licenses](../project/licenses.md) for the third-party license breakdown.
