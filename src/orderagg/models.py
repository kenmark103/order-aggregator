"""Shared data models for the Order Aggregator pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Attachment:
    message_id: str
    filename: str
    mime_type: str
    data: bytes
    email_subject: str
    received_at: datetime


@dataclass
class LineItem:
    order_date: str | None = None
    order_no: str | None = None
    customer: str | None = None
    branch: str | None = None
    description: str = ""
    quantity: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    line_total: float | None = None


@dataclass
class ExtractionResult:
    items: list[LineItem]
    extractor: str
    confidence: float


@dataclass
class EmailBatch:
    """One Gmail message and its supported PO attachments."""

    message_id: str
    subject: str
    sender: str
    received_at: datetime
    attachments: list[Attachment] = field(default_factory=list)


@dataclass
class SyncSummary:
    emails_scanned: int = 0
    attachments_processed: int = 0
    rows_added: int = 0
    duplicates_skipped: int = 0
    needs_review: int = 0
    errors: int = 0
    details: list[dict[str, Any]] = field(default_factory=list)

    def as_lines(self) -> list[str]:
        return [
            f"emails scanned: {self.emails_scanned}",
            f"attachments processed: {self.attachments_processed}",
            f"rows added: {self.rows_added}",
            f"duplicates skipped: {self.duplicates_skipped}",
            f"needs_review: {self.needs_review}",
            f"errors: {self.errors}",
        ]

    def as_dict(self) -> dict[str, Any]:
        return {
            "emails_scanned": self.emails_scanned,
            "attachments_processed": self.attachments_processed,
            "rows_added": self.rows_added,
            "duplicates_skipped": self.duplicates_skipped,
            "needs_review": self.needs_review,
            "errors": self.errors,
        }
