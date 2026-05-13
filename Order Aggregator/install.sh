#!/usr/bin/env bash
set -euo pipefail

echo ""
echo "Order Aggregator - Installer"
echo "============================"
echo ""

if command -v python3.12 >/dev/null 2>&1; then
  PY_CMD=python3.12
elif command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)'; then
  PY_CMD=python3
else
  echo "[ERROR] Python 3.12 is required for this pinned desktop build."
  echo "Install Python 3.12, then rerun ./install.sh."
  exit 1
fi

echo "Using: $($PY_CMD --version)"

echo ""
echo "[1/5] Creating virtual environment..."
rm -rf venv
"$PY_CMD" -m venv venv
source venv/bin/activate

echo ""
echo "[2/5] Installing dependencies..."
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

echo ""
echo "[3/5] Creating folders..."
mkdir -p credentials data/temp

echo ""
echo "[4/5] Preparing .env..."
if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example."
else
  echo ".env already exists."
fi

echo ""
echo "[5/5] Creating launcher..."
cat > launch.sh << 'EOF'
#!/usr/bin/env bash
cd "$(dirname "$0")"
source venv/bin/activate
python run.py
EOF
chmod +x launch.sh

echo ""
echo "Done."
echo ""
echo "Next:"
echo "  1. Edit .env with GEMINI_API_KEY and SPREADSHEET_ID."
echo "  2. Put Google OAuth credentials at credentials/credentials.json."
echo "  3. Run ./launch.sh."
