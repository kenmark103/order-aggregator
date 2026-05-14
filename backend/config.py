"""Central configuration for the app."""
import os
import re

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(BASE_DIR, ".env")

CREDENTIALS_DIR = os.path.join(BASE_DIR, "credentials")
CREDENTIALS_FILE = os.path.join(CREDENTIALS_DIR, "credentials.json")
TOKEN_FILE = os.path.join(CREDENTIALS_DIR, "token.json")
DATA_DIR = os.path.join(BASE_DIR, "data")
TEMP_DIR = os.path.join(DATA_DIR, "temp")

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_MODEL = DEFAULT_GEMINI_MODEL
GEMINI_API_KEY = ""
SPREADSHEET_ID = ""
SHEET_NAME = "Orders"
SYNC_INTERVAL_MINUTES = 10
FLASK_PORT = 7432
GMAIL_SEARCH_QUERY = "has:attachment (filename:pdf OR filename:docx OR filename:doc)"

SHEET_HEADERS = [
    "Synced At",
    "Order Date",
    "Order #",
    "Customer",
    "Branch",
    "Item Description",
    "Quantity",
    "Unit",
    "Unit Price (KES)",
    "Line Total (KES)",
    "Email Subject",
    "Attachment",
]


def ensure_dirs():
    """Create runtime directories if missing."""
    for directory in (CREDENTIALS_DIR, DATA_DIR, TEMP_DIR):
        os.makedirs(directory, exist_ok=True)


def _as_int(value: str, default: int, minimum: int | None = None) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, number) if minimum is not None else number


def _spreadsheet_id(value: str) -> str:
    """Accept either a raw spreadsheet ID or a full Google Sheets URL."""
    value = value.strip()
    match = re.search(r"/spreadsheets/d/([^/]+)", value)
    return match.group(1) if match else value


def reload():
    """Reload environment-backed settings without restarting Python."""
    global GEMINI_API_KEY, GEMINI_MODEL, SPREADSHEET_ID, SHEET_NAME
    global SYNC_INTERVAL_MINUTES, FLASK_PORT

    load_dotenv(ENV_FILE, override=True)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    SPREADSHEET_ID = _spreadsheet_id(os.getenv("SPREADSHEET_ID", ""))
    SHEET_NAME = os.getenv("SHEET_NAME", "Orders").strip() or "Orders"
    SYNC_INTERVAL_MINUTES = _as_int(os.getenv("SYNC_INTERVAL_MINUTES", "10"), 10, 1)
    FLASK_PORT = _as_int(os.getenv("FLASK_PORT", "7432"), 7432, 1)


def is_configured() -> bool:
    """Return True only when all required sync configuration exists."""
    return bool(GEMINI_API_KEY and SPREADSHEET_ID and os.path.exists(CREDENTIALS_FILE))


reload()
