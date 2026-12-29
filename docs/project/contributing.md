---
icon: lucide/git-pull-request
---

# Contributing

Contributions are welcome. The repository files are authoritative: [CONTRIBUTING.md](https://github.com/fabianwimberger/immich-convert-originals/blob/main/CONTRIBUTING.md) covers bug and feature issues, branches, PR conventions, and licensing, and [CODE_OF_CONDUCT.md](https://github.com/fabianwimberger/immich-convert-originals/blob/main/CODE_OF_CONDUCT.md) covers expected behavior and how to report incidents.

## Local checks

Run the checks from the repository root:

```bash
uv sync --frozen --extra dev
make lint
.venv/bin/python -m ruff format --check backend/
make typecheck
make test
make frontend-test
```

For documentation changes, build the site with strict warnings as errors:

```bash
uv sync --frozen --extra docs
uv run zensical build --clean --strict
```

## Documentation site

The site is built with Zensical from `docs/` and configured in `zensical.toml`. CI builds it with strict warnings as errors on pushes and pull requests. The [Documentation workflow](https://github.com/fabianwimberger/immich-convert-originals/blob/main/.github/workflows/docs.yml) builds the site and deploys it to GitHub Pages from `main`.
