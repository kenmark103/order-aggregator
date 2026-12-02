"""The only orchestration code for a sync run.

CLI and UI front-ends call run_sync(); they contain no pipeline logic.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .config import Settings, load_settings
from .extract.base import NotConfigured, QuotaExceeded
from .models import Attachment, EmailBatch, SyncSummary
from .store.db import Store, line_item_key


def run_sync(
    settings: Settings | None = None,
    *,
    store: Store | None = None,
    gmail: Any | None = None,
    sheets: Any | None = None,
    extractor: Any | None = None,
) -> SyncSummary:
    settings = settings or load_settings()
    store = store or Store()
    store.init()
    summary = SyncSummary()
    run_id = store.start_sync()

    try:
        if gmail is None:
            from .google.auth import get_credentials
            from .google.gmail import GmailClient

            gmail = GmailClient(get_credentials(interactive=True), settings)
        if sheets is None:
            from .google.auth import get_credentials
            from .google.sheets import SheetsWriter

            sheets = SheetsWriter(get_credentials(interactive=False), settings)
        if extractor is None:
            from .extract.chain import ChainExtractor

            extractor = ChainExtractor(settings)

        emails: list[EmailBatch] = gmail.fetch_po_attachments()
        summary.emails_scanned = len(emails)

        for email in emails:
            for att in email.attachments:
                att.email_subject = email.subject
                att.received_at = email.received_at
                _process_attachment(
                    att, settings, store, sheets, extractor, summary
                )

        status = "failed" if summary.errors else "completed"
    except Exception as exc:
        summary.errors += 1
        summary.details.append({"status": "error", "error": str(exc)})
        status = "failed"
    finally:
        store.finish_sync(run_id, summary, status=status)

    return summary


def _process_attachment(
    att: Attachment,
    settings: Settings,
    store: Store,
    sheets: Any,
    extractor: Any,
    summary: SyncSummary,
) -> None:
    if store.has_attachment(att.message_id, att.filename):
        summary.duplicates_skipped += 1
        summary.details.append(
            {
                "message_id": att.message_id,
                "filename": att.filename,
                "status": "duplicate",
            }
        )
        return

    summary.attachments_processed += 1
    try:
        result = extractor.extract(att)
        if not result.items:
            raise ValueError("No line items were extracted")

        fresh: list[Any] = []
        for item in result.items:
            key = line_item_key(att.message_id, att.filename, item)
            if store.has_row(key):
                summary.duplicates_skipped += 1
                continue
            fresh.append(item)

        if not fresh:
            store.mark_attachment(att, status="duplicate")
            summary.details.append(
                {
                    "message_id": att.message_id,
                    "filename": att.filename,
                    "status": "duplicate",
                }
            )
            return

        synced_at = datetime.now()
        sheets.append_items(_batch_from(att), att, fresh, synced_at)
        inserted = store.add_rows(_batch_from(att), att, fresh)
        summary.rows_added += inserted
        if inserted != len(fresh):
            summary.duplicates_skipped += len(fresh) - inserted

        store.mark_attachment(
            att,
            status="synced",
            extractor=result.extractor,
            confidence=result.confidence,
        )
        summary.details.append(
            {
                "message_id": att.message_id,
                "filename": att.filename,
                "status": "synced",
                "extractor": result.extractor,
                "rows": inserted,
            }
        )
    except (QuotaExceeded, NotConfigured) as exc:
        store.mark_attachment(
            att,
            status="needs_review",
            extractor=getattr(extractor, "name", None),
            error=str(exc),
        )
        summary.needs_review += 1
        summary.details.append(
            {
                "message_id": att.message_id,
                "filename": att.filename,
                "status": "needs_review",
                "error": str(exc),
            }
        )
    except Exception as exc:
        store.mark_attachment(
            att,
            status="error",
            extractor=getattr(extractor, "name", None),
            error=str(exc),
        )
        summary.errors += 1
        summary.details.append(
            {
                "message_id": att.message_id,
                "filename": att.filename,
                "status": "error",
                "error": str(exc),
            }
        )


def _batch_from(att: Attachment) -> EmailBatch:
    return EmailBatch(
        message_id=att.message_id,
        subject=att.email_subject,
        sender="",
        received_at=att.received_at,
        attachments=[att],
    )
