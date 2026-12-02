"""Google OAuth flow and token storage.

The app ships its own desktop OAuth client. Users only see
"Sign in with Google"; they never create a Cloud project.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from .. import config

# Gmail is strictly read-only. Sheets access is limited to spreadsheets the
# signed-in user opens/shares with the app. No Drive-wide scope is requested.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]


class GoogleAuthError(RuntimeError):
    """Raised when Google sign-in cannot be completed."""


def _load_client_config() -> dict[str, Any]:
    path = config.oauth_client_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GoogleAuthError(f"OAuth client config is missing or invalid: {path}") from exc
    installed = payload.get("installed") or payload.get("web")
    client_id = str(installed.get("client_id", "")).strip() if isinstance(installed, dict) else ""
    if not client_id or "REPLACE" in client_id.upper():
        raise GoogleAuthError(
            "The bundled OAuth desktop client is not configured by the publisher."
        )
    return payload


def _token_file() -> Path:
    config.ensure_dirs()
    return config.token_path()


def _load_token() -> Credentials | None:
    path = _token_file()
    if not path.exists():
        return None
    try:
        return Credentials.from_authorized_user_file(str(path), SCOPES)
    except Exception:
        return None


def _save_token(creds: Credentials) -> None:
    path = _token_file()
    path.write_text(creds.to_json(), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def get_credentials(*, interactive: bool = True) -> Credentials:
    """Return valid credentials, refreshing or prompting when allowed."""
    creds = _load_token()
    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_token(creds)
            return creds
        except Exception:
            creds = None

    if not interactive:
        raise GoogleAuthError("Google sign-in is required. Run `orderagg setup`.")

    flow = InstalledAppFlow.from_client_config(_load_client_config(), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    _save_token(creds)
    return creds


def sign_in() -> str:
    """Run the browser OAuth flow and return the signed-in email address."""
    creds = get_credentials(interactive=True)
    from googleapiclient.discovery import build

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    return str(profile.get("emailAddress", "unknown"))


def is_authenticated() -> bool:
    try:
        get_credentials(interactive=False)
        return True
    except Exception:
        return False


def authenticated_email() -> str:
    try:
        return sign_in() if not is_authenticated() else _email_from_token()
    except Exception:
        return "unknown"


def _email_from_token() -> str:
    from googleapiclient.discovery import build

    creds = get_credentials(interactive=False)
    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    profile = service.users().getProfile(userId="me").execute()
    return str(profile.get("emailAddress", "unknown"))


def sign_out() -> None:
    path = _token_file()
    if path.exists():
        path.unlink()
