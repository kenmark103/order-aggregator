"""
build.py — Package the app into a standalone executable using PyInstaller.

Usage:
    python build.py

Output:
    dist/OrderAggregator/   ← folder with executable + assets
    dist/OrderAggregator.zip ← ready to distribute / install on another PC

Requirements:
    pip install pyinstaller
"""
import os
import sys
import shutil
import subprocess

APP_NAME = "OrderAggregator"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(BASE_DIR, "dist", APP_NAME)


def run(cmd):
    print(f"  $ {' '.join(cmd)}")
    result = subprocess.run(cmd, check=True)
    return result


def main():
    print("\n=== Order Aggregator — PyInstaller Build ===\n")

    # Ensure PyInstaller is available
    try:
        import PyInstaller
    except ImportError:
        print("[!] PyInstaller not installed. Running: pip install pyinstaller")
        subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], check=True)

    # Clean previous build
    for d in ["build", "dist"]:
        if os.path.exists(d):
            shutil.rmtree(d)
            print(f"[+] Cleaned {d}/")

    # PyInstaller command
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--name", APP_NAME,
        "--onedir",                          # folder build (faster startup than --onefile)
        "--windowed",                        # no console window on Windows
        "--noconfirm",
        "--clean",
        "--add-data", f"ui{os.pathsep}ui",   # bundle ui/ folder
        "--add-data", f".env.example{os.pathsep}.",
        "--hidden-import", "pdfplumber",
        "--hidden-import", "google.generativeai",
        "--hidden-import", "gspread",
        "--hidden-import", "flask",
        "--hidden-import", "webview",
        "--hidden-import", "apscheduler.schedulers.background",
        "--hidden-import", "apscheduler.triggers.interval",
        "--hidden-import", "sqlalchemy.dialects.sqlite",
        "run.py",
    ]
    run(cmd)

    # Copy required empty dirs into dist
    for folder in ["credentials", "data/temp"]:
        dest = os.path.join(DIST_DIR, folder)
        os.makedirs(dest, exist_ok=True)
        # Add .gitkeep so folder is not empty in zip
        open(os.path.join(dest, ".gitkeep"), "w").close()

    # Copy installer and README
    for f in ["install.bat", "install.sh", "README.md", ".env.example"]:
        src = os.path.join(BASE_DIR, f)
        if os.path.exists(src):
            shutil.copy(src, DIST_DIR)

    # Create zip
    zip_path = os.path.join(BASE_DIR, "dist", APP_NAME)
    shutil.make_archive(zip_path, "zip", os.path.join(BASE_DIR, "dist"), APP_NAME)
    print(f"\n[✓] ZIP created: dist/{APP_NAME}.zip")

    print(f"""
=== Build Complete ===

  Output folder : dist/{APP_NAME}/
  Distributable : dist/{APP_NAME}.zip

  To install on another PC:
    1. Extract the ZIP
    2. Place credentials.json in the credentials/ folder
    3. Copy .env.example → .env and fill in values
    4. Run: {APP_NAME}.exe   (Windows)
            ./{APP_NAME}    (Linux/Mac)
""")


if __name__ == "__main__":
    main()
