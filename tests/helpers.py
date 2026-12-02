from __future__ import annotations

from datetime import datetime, timezone

from orderagg.models import Attachment, EmailBatch, ExtractionResult, LineItem


def make_attachment(filename: str = "po.pdf", message_id: str = "msg-1") -> Attachment:
    return Attachment(
        message_id=message_id,
        filename=filename,
        mime_type="application/pdf",
        data=b"%PDF-1.4 test",
        email_subject="PO email",
        received_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def make_batch(*attachments: Attachment) -> EmailBatch:
    return EmailBatch(
        message_id="msg-1",
        subject="PO email",
        sender="supplier@example.com",
        received_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        attachments=list(attachments),
    )


class FakeGmail:
    def __init__(self, batches: list[EmailBatch]):
        self.batches = batches

    def fetch_po_attachments(self) -> list[EmailBatch]:
        return self.batches


class FakeSheets:
    def __init__(self):
        self.calls: list[tuple[str, list[LineItem]]] = []

    def append_items(self, email, attachment, items, synced_at=None):
        self.calls.append((attachment.filename, list(items)))
        return 1, len(items)


class FakeExtractor:
    name = "fake"

    def __init__(self, result: ExtractionResult):
        self.result = result
        self.calls = 0

    def extract(self, att: Attachment) -> ExtractionResult:
        self.calls += 1
        return self.result
