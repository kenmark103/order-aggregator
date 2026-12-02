#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
python3.12 -m PyInstaller \
  --noconfirm --clean --onefile --windowed --name OrderAggregator \
  --paths src \
  --add-data "src/orderagg/ui/static:orderagg/ui/static" \
  --add-data "src/orderagg/google/oauth_client.json:orderagg/google" \
  --hidden-import google.generativeai \
  --hidden-import gspread \
  --hidden-import webview \
  --hidden-import pdfplumber \
  --hidden-import docx \
  src/orderagg/ui/app.py
