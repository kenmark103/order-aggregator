"""Agent-skill entry point: one headless sync cycle."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from orderagg.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(["sync", "--once"]))
