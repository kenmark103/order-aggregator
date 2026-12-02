"""Read-only Gmail adapter: list messages and fetch PO attachments."""

from __future__ import annotations

import base64
import mimetypes
import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials

from ..config import Settings
from ..models import Attachment, EmailBatch

SUPPORTED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/octet-stream",
}
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc"}
IMAGE_MIME_PREFIX = "image/"


class GmailClient:
    """Only calls Gmail list/get APIs. It never sends, deletes, or modifies mail."""

    def __init__(self, credentials: Credentials, settings: Settings):
        self.credentials = credentials
        self.settings = settings
        self._service: Any | None = None

    @property
    def service(self) -> Any:
        if self._service is None:
            self._service = build(
                "gmail", "v1", credentials=self.credentials, cache_discovery=False
            )
        return self._service

    def fetch_po_attachments(self) -> list[EmailBatch]:
        batches: list[EmailBatch] = []
        page_token: str | None = None
        query = self.settings.gmail_label_or_query

        while True:
            kwargs: dict[str, Any] = {
                "userId": "me",
                "q": query,
                "maxResults": 100,
            }
            if page_token:
                kwargs["pageToken"] = page_token

            response = self.service.users().messages().list(**kwargs).execute()
            for stub in response.get("messages", []):
                batch = self._fetch_message(str(stub["id"]))
                if batch is not None:
                    batches.append(batch)

            page_token = response.get("nextPageToken")
            if not page_token:
                break

        return batches

    def _fetch_message(self, message_id: str) -> EmailBatch | None:
        detail = (
            self.service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        headers = {
            str(item.get("name", "")): str(item.get("value", ""))
            for item in detail.get("payload", {}).get("headers", [])
        }
        attachments: list[Attachment] = []
        self._walk_parts(message_id, detail.get("payload", {}), attachments)
        if not attachments:
            return None

        return EmailBatch(
            message_id=message_id,
            subject=headers.get("Subject", "(no subject)"),
            sender=headers.get("From", "unknown"),
            received_at=_parse_date(headers.get("Date", "")),
            attachments=attachments,
        )

    def _walk_parts(
        self, message_id: str, part: dict[str, Any], results: list[Attachment]
    ) -> None:
        filename = str(part.get("filename", ""))
        mime_type = str(part.get("mimeType", ""))
        body = part.get("body", {}) or {}
        attachment_id = body.get("attachmentId")

        if filename and attachment_id and _supported(filename, mime_type):
            try:
                payload = (
                    self.service.users()
                    .messages()
                    .attachments()
                    .get(
                        userId="me",
                        messageId=message_id,
                        id=str(attachment_id),
                    )
                    .execute()
                )
                data = base64.urlsafe_b64decode(
                    str(payload.get("data", "")) + "=" * (-len(str(payload.get("data", ""))) % 4)
                )
                results.append(
                    Attachment(
                        message_id=message_id,
                        filename=os.path.basename(filename.replace("\\", "/")),
                        mime_type=mime_type or _guess_mime(filename),
                        data=data,
                        email_subject="",  # set by caller/batch
                        received_at=datetime.now(timezone.utc),
                    )
                )
            except Exception:
                # A single unreadable attachment must not abort the sync.
                continue

        for child in part.get("parts", []) or []:
            self._walk_parts(message_id, child, results)


def _supported(filename: str, mime_type: str) -> bool:
    ext = os.path.splitext(filename.lower())[1]
    return (
        ext in SUPPORTED_EXTENSIONS
        or mime_type in SUPPORTED_MIME_TYPES
        or mime_type.startswith(IMAGE_MIME_PREFIX)
    )


def _guess_mime(filename: str) -> str:
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "application/octet-stream"


def _parse_date(value: str) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        parsed = parsedate_to_datetime(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)
