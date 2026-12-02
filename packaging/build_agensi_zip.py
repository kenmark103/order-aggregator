"""Build the small Agensi.io zip with SKILL.md at the root."""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "orderagg-agensi.zip"
MAX_BYTES = 50 * 1024 * 1024

ROOT_FILES = [
    "SKILL.md",
    "README.md",
    "requirements.txt",
    ".env.example",
    "pyproject.toml",
]
TREE_DIRS = ["src", "scripts"]
EXCLUDE_PARTS = {
    ".git",
    "__pycache__",
    "tests",
    "packaging",
    "ui",            # desktop UI assets are not needed by the agent skill
    "data",
    "credentials",
    "dist",
    "build",
    "venv",
    ".venv",
    ".python",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".db", ".sqlite", ".log", ".env"}
EXCLUDE_NAMES = {"token.json", "credentials.json", "client_secret.json"}


def safe(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    if any(part in {"__pycache__", ".git"} for part in relative.parts):
        return False
    # Top-level exclusions only. Nested source folders such as
    # src/orderagg/ui/ are part of the core package and stay included.
    if relative.parts and relative.parts[0] in EXCLUDE_PARTS:
        return False
    if path.name in EXCLUDE_NAMES or path.name.endswith(".env"):
        return False
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    return True


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()

    files: list[Path] = []
    for name in ROOT_FILES:
        path = ROOT / name
        if path.exists():
            files.append(path)
    for dirname in TREE_DIRS:
        for path in (ROOT / dirname).rglob("*"):
            if path.is_file() and safe(path):
                files.append(path)

    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.write(path, path.relative_to(ROOT).as_posix())

    size = OUT.stat().st_size
    print(f"Created {OUT} ({size / 1024 / 1024:.2f} MB, {len(files)} files)")
    if size > MAX_BYTES:
        print("ERROR: zip exceeds 50 MB")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
