#!/usr/bin/env python3
"""Unified entrypoint for standalone Windows PyInstaller single-file builds.

- Default invocation: starts the local web workbench (`studio.py`).
- `--internal-cli <args...>`: runs `steam_showcase.py` CLI subcommands inside the same frozen binary.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.dont_write_bytecode = True

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))


def main() -> int:
    try:
        from core.runtime_manager import ensure_runtime_paths

        ensure_runtime_paths()
    except Exception:
        pass
    try:
        from core.media import ensure_system_ca_bundle

        ensure_system_ca_bundle()
    except Exception:
        pass

    if len(sys.argv) >= 2 and sys.argv[1] == "--internal-cli":
        import steam_showcase

        return steam_showcase.main(sys.argv[2:])

    import studio

    return studio.main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
