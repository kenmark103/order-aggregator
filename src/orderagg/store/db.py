"""SQLite store for dedupe keys, review flags, and sync history."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence

from ..config import db_path
from ..models import Attachment, EmailBatch, LineItem, SyncSummary

SCHEMA = """
CREATE TABLE IF NOT EXISTS attachments (
    dedupe_key TEXT PRIMARY KEY,
    message_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    email_subject TEXT,
    status TEXT NOT NULL,
    extractor TEXT,
    confidence REAL,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rows (
    row_key TEXT PRIMARY KEY,
    attachment_key TEXT NOT NULL,
    message_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    order_no TEXT,
    description TEXT NOT NULL,
    quantity REAL,
    unit TEXT,
    unit_price REAL,
    line_total REAL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    emails_scanned INTEGER NOT NULL DEFAULT 0,
    attachments_processed INTEGER NOT NULL DEFAULT 0,
    rows_added INTEGER NOT NULL DEFAULT 0,
    duplicates_skipped INTEGER NOT NULL DEFAULT 0,
    needs_review INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'running'
);
CREATE INDEX IF NOT EXISTS idx_attachments_status ON attachments(status);
CREATE INDEX IF NOT EXISTS idx_rows_attachment ON rows(attachment_key);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def attachment_key(message_id: str, filename: str) -> str:
    return _sha256([message_id, filename])


def line_item_key(
    message_id: str, filename: str, item: LineItem
) -> str:
    """Key = hash of (message_id, filename, order_no, description, quantity, unit_price)."""
    return _sha256(
        [
            message_id,
            filename,
            item.order_no or "",
            item.description or "",
            _canon_number(item.quantity),
            _canon_number(item.unit_price),
        ]
    )


def _canon_number(value: float | None) -> str:
    if value is None:
        return ""
    return format(float(value), ".10g")


def _sha256(values: Sequence[str]) -> str:
    payload = json.dumps(list(values), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else db_path()
        self._lock = threading.RLock()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def init(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def has_attachment(self, message_id: str, filename: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM attachments WHERE dedupe_key = ?",
                (attachment_key(message_id, filename),),
            ).fetchone()
            return row is not None

    def mark_attachment(
        self,
        att: Attachment,
        *,
        status: str,
        extractor: str | None = None,
        confidence: float | None = None,
        error: str | None = None,
    ) -> None:
        stamp = now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO attachments (
                    dedupe_key, message_id, filename, email_subject, status,
                    extractor, confidence, error, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dedupe_key) DO UPDATE SET
                    status = excluded.status,
                    extractor = excluded.extractor,
                    confidence = excluded.confidence,
                    error = excluded.error,
                    updated_at = excluded.updated_at
                """,
                (
                    attachment_key(att.message_id, att.filename),
                    att.message_id,
                    att.filename,
                    att.email_subject,
                    status,
                    extractor,
                    confidence,
                    error[:2000] if error else None,
                    stamp,
                    stamp,
                ),
            )

    def has_row(self, row_key: str) -> bool:
        with self.connect() as conn:
            return (
                conn.execute(
                    "SELECT 1 FROM rows WHERE row_key = ?", (row_key,)
                ).fetchone()
                is not None
            )

    def add_rows(
        self,
        email: EmailBatch,
        att: Attachment,
        items: Sequence[LineItem],
    ) -> int:
        key = attachment_key(att.message_id, att.filename)
        stamp = now_iso()
        inserted = 0
        with self.connect() as conn:
            for item in items:
                row_key = line_item_key(att.message_id, att.filename, item)
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO rows (
                        row_key, attachment_key, message_id, filename,
                        order_no, description, quantity, unit, unit_price,
                        line_total, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row_key,
                        key,
                        att.message_id,
                        att.filename,
                        item.order_no,
                        item.description,
                        item.quantity,
                        item.unit,
                        item.unit_price,
                        item.line_total,
                        stamp,
                    ),
                )
                inserted += cursor.rowcount
        return inserted

    def start_sync(self) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO sync_runs (started_at) VALUES (?)", (now_iso(),)
            )
            return int(cursor.lastrowid or 0)

    def finish_sync(
        self, run_id: int, summary: SyncSummary, *, status: str = "completed"
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE sync_runs SET
                    completed_at = ?, emails_scanned = ?, attachments_processed = ?,
                    rows_added = ?, duplicates_skipped = ?, needs_review = ?,
                    errors = ?, status = ?
                WHERE id = ?
                """,
                (
                    now_iso(),
                    summary.emails_scanned,
                    summary.attachments_processed,
                    summary.rows_added,
                    summary.duplicates_skipped,
                    summary.needs_review,
                    summary.errors,
                    status,
                    run_id,
                ),
            )

    def last_sync(self) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sync_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row else None

    def needs_review(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT message_id, filename, email_subject, extractor, error, updated_at
                FROM attachments WHERE status = 'needs_review'
                ORDER BY updated_at DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def needs_review_count(self) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM attachments WHERE status = 'needs_review'"
            ).fetchone()
            return int(row["count"]) if row else 0

    def quota_reached(self) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM attachments
                WHERE status = 'needs_review'
                  AND (
                    LOWER(COALESCE(error, '')) LIKE '%quota%'
                    OR LOWER(COALESCE(error, '')) LIKE '%rate limit%'
                  )
                LIMIT 1
                """
            ).fetchone()
            return row is not None

    def reset_review(self, message_id: str, filename: str) -> bool:
        with self.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM attachments WHERE dedupe_key = ? AND status = 'needs_review'",
                (attachment_key(message_id, filename),),
            )
            return cursor.rowcount > 0
