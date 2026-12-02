"""Google Sheets adapter: ensure the header row once, then append line items."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Sequence

import gspread
from google.oauth2.credentials import Credentials

from ..config import Settings
from ..models import Attachment, EmailBatch, LineItem


def sheet_headers(settings: Settings) -> list[str]:
    currency = (settings.currency or "").strip()
    price = f"Unit Price ({currency})" if currency else "Unit Price"
    total = f"Line Total ({currency})" if currency else "Line Total"
    return [
        "Synced At",
        "Order Date",
        "Order #",
        "Customer",
        "Branch",
        "Item Description",
        "Quantity",
        "Unit",
        price,
        total,
        "Email Subject",
        "Attachment",
    ]


class SheetsWriter:
    def __init__(self, credentials: Credentials, settings: Settings):
        self.credentials = credentials
        self.settings = settings
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = gspread.authorize(self.credentials)
        return self._client

    def worksheet(self) -> Any:
        headers = sheet_headers(self.settings)
        spreadsheet = self.client.open_by_key(self.settings.spreadsheet_id)
        try:
            ws = spreadsheet.worksheet(self.settings.sheet_name)
        except gspread.WorksheetNotFound:
            ws = spreadsheet.add_worksheet(
                title=self.settings.sheet_name, rows=1000, cols=len(headers)
            )
        if not ws.row_values(1):
            ws.append_row(headers, value_input_option="USER_ENTERED")
        return ws

    def append_items(
        self,
        email: EmailBatch,
        attachment: Attachment,
        items: Sequence[LineItem],
        synced_at: datetime | None = None,
    ) -> tuple[int, int]:
        if not items:
            raise ValueError("No line items to append")

        ws = self.worksheet()
        stamp = (synced_at or datetime.now()).strftime("%Y-%m-%d %H:%M")
        rows = [
            [
                stamp,
                item.order_date or "",
                item.order_no or "",
                item.customer or "",
                item.branch or "",
                item.description,
                _number(item.quantity),
                item.unit or "",
                _number(item.unit_price),
                _number(item.line_total),
                email.subject or attachment.email_subject or "",
                attachment.filename,
            ]
            for item in items
        ]
        ws.append_rows(rows, value_input_option="USER_ENTERED")
        first = len(ws.get_all_values())
        return first, first + len(rows) - 1

    def test_access(self) -> tuple[bool, str]:
        try:
            spreadsheet = self.client.open_by_key(self.settings.spreadsheet_id)
            return True, f"Connected to: {spreadsheet.title}"
        except Exception as exc:
            return False, str(exc)

    def sheet_url(self) -> str:
        return (
            "https://docs.google.com/spreadsheets/d/"
            f"{self.settings.spreadsheet_id}"
        )


def _number(value: float | None) -> float | str:
    return value if value is not None else ""


def merge_common_fields(items: Iterable[LineItem], **common: str | None) -> list[LineItem]:
    """Fill missing LineItem metadata from attachment-level extraction fields."""
    result: list[LineItem] = []
    for item in items:
        values = item.__dict__.copy()
        for key, value in common.items():
            if value and not values.get(key):
                values[key] = value
        result.append(LineItem(**values))
    return result
