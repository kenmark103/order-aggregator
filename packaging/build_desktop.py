"""Build a one-file Windows desktop binary with PyInstaller."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEP = ";" if os.name == "nt" else ":"


def main() -> int:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "OrderAggregator",
        "--paths",
        str(ROOT / "src"),
        "--add-data",
        f"{ROOT / 'src' / 'orderagg' / 'ui' / 'static'}{SEP}orderagg/ui/static",
        "--add-data",
        f"{ROOT / 'src' / 'orderagg' / 'google' / 'oauth_client.json'}{SEP}orderagg/google",
        "--hidden-import",
        "google.generativeai",
        "--hidden-import",
        "gspread",
        "--hidden-import",
        "webview",
        "--hidden-import",
        "pdfplumber",
        "--hidden-import",
        "docx",
        str(ROOT / "src" / "orderagg" / "ui" / "app.py"),
    ]
    print("Running:", " ".join(cmd))
    return subprocess.run(cmd, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
