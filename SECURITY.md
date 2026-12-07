# Security Policy

## Local-First Security Architecture

Steam Showcase Studio is designed to run 100% locally on your machine:

- **Localhost-only Web Workbench**: `scripts/studio.py` binds strictly to `127.0.0.1` and validates `Host` and `Origin` headers on every request.
- **Per-session CSRF protection**: Every state-changing `POST` endpoint requires a cryptographically random per-launch `X-Studio-Token` header verified with constant-time `hmac.compare_digest`.
- **Strict media path allowlist**: `/api/media` and `/api/open-path` only serve or open files explicitly imported by the user or generated inside the active session's output directory.
- **No silent remote downloads**: The optional 176 MB `isnet-anime.onnx` model is never downloaded without explicit user confirmation (`--download-ai-model` or modal confirmation) and is verified against its expected MD5 checksum.
- **Local-only Steam session**: Steam login cookies live strictly inside your local `~/.steam-showcase/edge_profile` directory and are never transmitted to any third-party server. You can delete them at any time via the workbench "Sign Out" button or `python -B scripts/steam_showcase.py logout`.

## Reporting a Vulnerability

If you discover a security issue (such as a path traversal, CSRF bypass, or unsafe subprocess/script handling), please open a private security advisory on GitHub or report it responsibly at:

https://github.com/Laz1do/steam-showcase-studio/security/advisories
