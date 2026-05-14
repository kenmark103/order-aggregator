"""
gmail_client.py — Gmail OAuth2 + email/attachment fetching.

OAuth flow:
  First run  → opens browser → user consents → token saved to credentials/token.json
  Later runs → token auto-refreshed silently

Multi-user note:
  credentials.json (client_id/secret) is the same for all installations.
  Each user authenticates with THEIR own Google account and gets their own token.json.
  Works for any Google account — if your Cloud project is in 'Testing' mode, add
  each user's email in Google Cloud Console → OAuth consent → Test Users.
"""
import os
import base64
import json
import logging
from typing import List, Dict, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from backend.config import CREDENTIALS_FILE, TOKEN_FILE, SCOPES, GMAIL_SEARCH_QUERY
from backend.db import get_setting, set_setting

logger = logging.getLogger(__name__)

SUPPORTED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/octet-stream",   # some mail clients send with generic type
}
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc"}


def get_credentials() -> Credentials:
    """
    Load saved credentials or run browser-based OAuth consent.
    Saves token to TOKEN_FILE after first login.
    """
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:
                logger.warning(f"Token refresh failed ({e}), re-authenticating...")
                creds = None

        if not creds:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(
                    f"Google OAuth credentials not found at {CREDENTIALS_FILE}"
                )
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            # Opens browser for user consent
            creds = flow.run_local_server(port=0, prompt="consent")

        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return creds


def get_gmail_service():
    return build("gmail", "v1", credentials=get_credentials())


def _decode_base64(data: str) -> bytes:
    """Handle both standard and URL-safe base64."""
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _is_supported_attachment(filename: str, mime_type: str) -> bool:
    ext = os.path.splitext(filename.lower())[1]
    return ext in SUPPORTED_EXTENSIONS or mime_type in SUPPORTED_MIME_TYPES


def fetch_new_emails(save_dir: str) -> List[Dict]:
    """
    Fetch emails with attachments that haven't been processed yet.
    Uses a stored page token / last-message timestamp to avoid re-checking.
    Returns list of dicts: {message_id, subject, sender, received_at, attachments}
    """
    service = get_gmail_service()
    os.makedirs(save_dir, exist_ok=True)
    results = []

    # Build search query — add after: filter if we have a last-sync timestamp
    query = GMAIL_SEARCH_QUERY
    last_history_id = get_setting("last_gmail_history_id")

    try:
        if last_history_id:
            # Use Gmail history API — only fetches changes since last check
            new_messages = _fetch_via_history(service, last_history_id)
        else:
            # First run — search recent emails (last 30 days)
            query += " newer_than:30d"
            new_messages = _fetch_via_search(service, query)

        for msg_stub in new_messages:
            msg_id = msg_stub["id"]
            try:
                detail = service.users().messages().get(
                    userId="me", id=msg_id, format="full"
                ).execute()

                parsed = _parse_message(service, detail, save_dir)
                if parsed and parsed.get("attachments"):
                    results.append(parsed)

                # Update history ID after each message
                history_id = detail.get("historyId", "")
                if history_id:
                    set_setting("last_gmail_history_id", str(history_id))

            except HttpError as e:
                logger.error(f"Failed to fetch message {msg_id}: {e}")
                continue

    except HttpError as e:
        logger.error(f"Gmail API error: {e}")
        raise

    return results


def _fetch_via_history(service, start_history_id: str) -> List[Dict]:
    """Return message stubs added since start_history_id."""
    messages = []
    page_token = None
    try:
        while True:
            kwargs = {
                "userId": "me",
                "startHistoryId": start_history_id,
                "historyTypes": ["messageAdded"],
                "labelId": "INBOX",
            }
            if page_token:
                kwargs["pageToken"] = page_token
            response = service.users().history().list(**kwargs).execute()

            for record in response.get("history", []):
                for added in record.get("messagesAdded", []):
                    messages.append(added["message"])

            page_token = response.get("nextPageToken")
            if not page_token:
                break

    except HttpError as e:
        if "invalid" in str(e).lower() or "404" in str(e):
            # History ID expired — fall back to search
            logger.warning("History ID expired, falling back to search...")
            set_setting("last_gmail_history_id", "")
            return _fetch_via_search(service, GMAIL_SEARCH_QUERY + " newer_than:7d")
        raise

    return messages


def _fetch_via_search(service, query: str) -> List[Dict]:
    """Return message stubs matching the query."""
    messages = []
    page_token = None
    while True:
        kwargs = {"userId": "me", "q": query, "maxResults": 100}
        if page_token:
            kwargs["pageToken"] = page_token
        response = service.users().messages().list(**kwargs).execute()
        messages.extend(response.get("messages", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return messages


def _parse_message(service, detail: Dict, save_dir: str) -> Optional[Dict]:
    """Extract headers and download attachments from a full message."""
    headers = {h["name"]: h["value"] for h in detail["payload"].get("headers", [])}
    subject = headers.get("Subject", "(no subject)")
    sender = headers.get("From", "unknown")
    date = headers.get("Date", "")
    msg_id = detail["id"]

    attachments = []
    _walk_parts(service, msg_id, detail["payload"], save_dir, attachments)

    if not attachments:
        return None

    return {
        "message_id": msg_id,
        "subject": subject,
        "sender": sender,
        "received_at": date,
        "attachments": attachments,
    }


def _walk_parts(service, msg_id: str, part: Dict, save_dir: str, results: List):
    """Recursively walk MIME parts to find attachments."""
    filename = part.get("filename", "")
    mime_type = part.get("mimeType", "")
    body = part.get("body", {})
    attachment_id = body.get("attachmentId")

    if filename and _is_supported_attachment(filename, mime_type) and attachment_id:
        try:
            att = service.users().messages().attachments().get(
                userId="me", messageId=msg_id, id=attachment_id
            ).execute()
            file_data = _decode_base64(att["data"])
            safe_name = filename.replace("/", "_").replace("\\", "_")
            file_path = os.path.join(save_dir, f"{msg_id}_{safe_name}")
            with open(file_path, "wb") as f:
                f.write(file_data)
            results.append({
                "filename": filename,
                "file_path": file_path,
                "mime_type": mime_type,
            })
        except Exception as e:
            logger.error(f"Failed to download attachment {filename}: {e}")

    for sub_part in part.get("parts", []):
        _walk_parts(service, msg_id, sub_part, save_dir, results)


def is_authenticated() -> bool:
    """Check if we have a valid token without triggering OAuth flow."""
    if not os.path.exists(TOKEN_FILE):
        return False
    try:
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        if creds and creds.valid:
            return True
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            with open(TOKEN_FILE, "w") as f:
                f.write(creds.to_json())
            return True
    except Exception:
        pass
    return False


def get_authenticated_email() -> str:
    """Return the Gmail address of the authenticated user."""
    try:
        service = get_gmail_service()
        profile = service.users().getProfile(userId="me").execute()
        return profile.get("emailAddress", "unknown")
    except Exception:
        return "unknown"
