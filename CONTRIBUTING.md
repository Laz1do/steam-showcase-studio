# Contributing to Steam Showcase Studio

Thank you for helping improve **Steam Showcase Studio**!

## Development Setup

```bash
git clone https://github.com/Laz1do/steam-showcase-studio.git
cd steam-showcase-studio
python -m pip install -r requirements.txt pytest ruff
```

> Please run Python with `-B` (or `PYTHONDONTWRITEBYTECODE=1`) so `__pycache__/` folders are never committed to the repository.

## Running Tests & Linting

```bash
# Static analysis
ruff check scripts tests

# Full unit + Playwright UI E2E suite
python -B -m pytest tests -v
```

> **Note on Steam session safety**: Never run tests against your personal `~/.steam-showcase/edge_profile`. Unit tests automatically override `STEAM_SHOWCASE_PROFILE` to temporary directories.

## Adding Custom Effects

Drop any Python script defining `apply(frames, ctx) -> list[PIL.Image]` (and optional `EFFECT_META = {"name": ..., "desc": ...}`) into `~/.steam-showcase/effects/` to test live hot-loading in the Web Workbench and CLI (`--custom-effect`), or contribute reusable procedural effects to `scripts/core/effects.py`.

## Pull Request Checklist

- All existing tests pass and new behavior includes targeted unit tests in `tests/`.
- `ruff check scripts tests` reports zero errors.
- No `__pycache__`, temporary outputs, or personal Steam credentials/profile files are committed.
- Keep `scripts/studio_ui.html` dependency-free (no external JS/CSS CDNs).
