"""Repository-level checks that do not need this machine's shell or git."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    ".python",
    "dist",
    "build",
    "data",
    "credentials",
    "node_modules",
}
TEXT_SUFFIXES = {
    ".py",
    ".md",
    ".toml",
    ".txt",
    ".json",
    ".example",
    ".html",
    ".js",
    ".css",
    ".sh",
    ".bat",
    ".yml",
    ".yaml",
}

SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ya29\.[0-9A-Za-z_-]{20,}"),
    re.compile("-----BEGIN " + "PRIVATE KEY-----"),
    re.compile(r'"client_secret"\s*:\s*"[A-Za-z0-9_-]{10,}"'),
]


def _text_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        yield path


def test_no_legacy_client_or_currency_literals():
    banned = ["pro" + "masidor", "KE" + "S"]
    for path in _text_files():
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        for word in banned:
            assert word.lower() not in text, (
                f"legacy literal {word!r} found in {path.relative_to(ROOT)}"
            )


def test_no_common_secret_patterns():
    for path in _text_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in SECRET_PATTERNS:
            assert not pattern.search(text), (
                f"possible secret matching {pattern.pattern!r} in "
                f"{path.relative_to(ROOT)}"
            )
