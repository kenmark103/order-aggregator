"""
sheets_writer.py — Write extracted orders to Google Sheets via gspread.

Sheet layout (one row per line item):
  Synced At | Order Date | Order # | Customer | Branch |
  Item Description | Quantity | Unit | Unit Price | Line Total |
  Email Subject | Attachment
"""
import logging
from datetime import datetime
from typing import Dict, List, Tuple, Optional

import gspread
from google.oauth2.credentials import Credentials

from backend.config import TOKEN_FILE, SCOPES, SPREADSHEET_ID, SHEET_NAME, SHEET_HEADERS

logger = logging.getLogger(__name__)


def _get_client() -> gspread.Client:
    creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    return gspread.authorize(creds)


def _get_or_create_worksheet(client: gspread.Client) -> gspread.Worksheet:
    """Open the target spreadsheet and worksheet, creating the sheet/headers if needed."""
    try:
        spreadsheet = client.open_by_key(SPREADSHEET_ID)
    except gspread.SpreadsheetNotFound:
        raise ValueError(
            f"Spreadsheet not found: {SPREADSHEET_ID}\n"
            "Make sure the Sheet ID is correct and the OAuth account has edit access."
        )

    try:
        ws = spreadsheet.worksheet(SHEET_NAME)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=SHEET_NAME, rows=1000, cols=len(SHEET_HEADERS))
        logger.info(f"Created new worksheet: {SHEET_NAME}")

    # Ensure header row exists
    existing = ws.row_values(1)
    if not existing:
        ws.append_row(SHEET_HEADERS, value_input_option="USER_ENTERED")
        logger.info("Header row written to sheet")

    return ws


def write_order(
    order: Dict,
    email_info: Dict,
    attachment_name: str,
) -> Tuple[int, int]:
    """
    Append all line items of an order to the sheet.
    Returns (first_row, last_row) of the written block (1-based).
    """
    client = _get_client()
    ws = _get_or_create_worksheet(client)

    synced_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    order_date = order.get("order_date") or ""
    order_num = order.get("order_number") or ""
    customer = order.get("customer_name") or ""
    branch = order.get("branch") or ""
    subject = email_info.get("subject") or ""

    rows: List[List] = []
    for item in order.get("items", []):
        row = [
            synced_at,
            order_date,
            order_num,
            customer,
            branch,
            item.get("description", ""),
            item.get("quantity") if item.get("quantity") is not None else "",
            item.get("unit", "PCS"),
            item.get("unit_price") if item.get("unit_price") is not None else "",
            item.get("total") if item.get("total") is not None else "",
            subject,
            attachment_name,
        ]
        rows.append(row)

    if not rows:
        raise ValueError("No items to write for this order")

    # Find next empty row
    all_values = ws.get_all_values()
    next_row = len(all_values) + 1

    ws.append_rows(rows, value_input_option="USER_ENTERED")

    first_row = next_row
    last_row = next_row + len(rows) - 1
    logger.info(
        f"Wrote {len(rows)} rows for order {order_num} "
        f"(rows {first_row}–{last_row})"
    )
    return first_row, last_row


def get_sheet_url() -> str:
    return f"https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}"


def test_connection() -> Tuple[bool, str]:
    """Test Sheets access and return (success, message)."""
    try:
        client = _get_client()
        spreadsheet = client.open_by_key(SPREADSHEET_ID)
        return True, f"Connected to: {spreadsheet.title}"
    except Exception as e:
        return False, str(e)
