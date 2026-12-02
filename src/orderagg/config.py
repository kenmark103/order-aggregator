"""Settings load/save, API-key storage, and local paths."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import platformdirs

APP_NAME = "orderagg"
KEYRING_SERVICE = "orderagg"
KEYRING_USER = "llm_api_key"
DEFAULT_QUERY = (
    "has:attachment (filename:pdf OR filename:docx OR filename:doc) "
    "newer_than:30d"
)


@dataclass
class Settings:
    spreadsheet_id: str = ""
    sheet_name: str = "Orders"
    llm_provider: str = ""
    llm_model: str = ""
    currency: str = ""
    sync_interval_minutes: int = 10
    gmail_label_or_query: str = DEFAULT_QUERY

    def public_dict(self) -> dict[str, object]:
        return asdict(self)


def config_dir() -> Path:
    return Path(platformdirs.user_config_dir(APP_NAME, appauthor=False, roaming=True))


def data_dir() -> Path:
    return Path(platformdirs.user_data_dir(APP_NAME, appauthor=False, roaming=True))


def settings_path() -> Path:
    return config_dir() / "settings.json"


def token_path() -> Path:
    return data_dir() / "token.json"


def db_path() -> Path:
    return data_dir() / "orders.db"


def oauth_client_path() -> Path:
    override = os.getenv("ORDERAGG_OAUTH_CLIENT_FILE", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parent / "google" / "oauth_client.json"


def ensure_dirs() -> None:
    config_dir().mkdir(parents=True, exist_ok=True)
    data_dir().mkdir(parents=True, exist_ok=True)


def _clean_spreadsheet_id(value: str) -> str:
    value = (value or "").strip()
    match = re.search(r"/spreadsheets/d/([^/]+)", value)
    return match.group(1) if match else value


def _as_int(value: object, default: int, minimum: int = 1) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, number)


def _as_text(value: object, default: str = "") -> str:
    return str(value).strip() if value is not None else default


def normalize(data: dict[str, object] | None) -> Settings:
    data = data or {}
    known = {item.name for item in fields(Settings)}
    cleaned = {key: value for key, value in data.items() if key in known}
    settings = Settings(
        spreadsheet_id=_clean_spreadsheet_id(_as_text(cleaned.get("spreadsheet_id"))),
        sheet_name=_as_text(cleaned.get("sheet_name"), "Orders") or "Orders",
        llm_provider=_as_text(cleaned.get("llm_provider")).lower(),
        llm_model=_as_text(cleaned.get("llm_model")),
        currency=_as_text(cleaned.get("currency")),
        sync_interval_minutes=_as_int(
            cleaned.get("sync_interval_minutes"), 10
        ),
        gmail_label_or_query=(
            _as_text(cleaned.get("gmail_label_or_query"), DEFAULT_QUERY)
            or DEFAULT_QUERY
        ),
    )
    return settings


def load_settings() -> Settings:
    path = settings_path()
    if not path.exists():
        return Settings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Settings()
    return normalize(raw if isinstance(raw, dict) else None)


def save_settings(settings: Settings) -> Settings:
    ensure_dirs()
    clean = normalize(asdict(settings))
    path = settings_path()
    path.write_text(
        json.dumps(clean.public_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return clean


def get_llm_api_key(settings: Settings | None = None) -> str:
    """Return the LLM key from the OS keyring, then env fallback."""
    try:
        import keyring

        stored = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
        if stored:
            return stored.strip()
    except Exception:
        pass
    # Explicit fallback for CI/headless use. This is not written to settings.
    return os.getenv("GEMINI_API_KEY", "").strip()


def set_llm_api_key(api_key: str) -> None:
    """Store the LLM key in the OS keyring. Never writes it to settings.json."""
    import keyring

    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, api_key.strip())


def delete_llm_api_key() -> None:
    try:
        import keyring

        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:
        pass


def is_configured(settings: Settings | None = None) -> bool:
    settings = settings or load_settings()
    client = oauth_client_path()
    return (
        bool(settings.spreadsheet_id)
        and token_path().exists()
        and client.exists()
        and bool(_client_has_id(client))
    )


def _client_has_id(path: Path) -> bool:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    installed = payload.get("installed", payload)
    client_id = str(installed.get("client_id", "")).strip()
    return bool(client_id) and "REPLACE" not in client_id.upper()


def validate_settings(
    settings: Settings, *, require_llm: bool = False
) -> list[str]:
    errors: list[str] = []
    if not settings.spreadsheet_id:
        errors.append("spreadsheet_id is required")
    if not settings.sheet_name:
        errors.append("sheet_name is required")
    if not token_path().exists():
        errors.append("Google sign-in is required")
    if not _client_has_id(oauth_client_path()):
        errors.append("OAuth desktop client is not configured by the publisher")
    if (
        settings.llm_provider not in {"", "none", "gemini", "openai"}
    ):
        errors.append("llm_provider must be empty, none, gemini, or openai")
    if settings.llm_provider in {"gemini", "openai"}:
        if not settings.llm_model:
            errors.append("llm_model is required when an LLM provider is selected")
        if require_llm and not get_llm_api_key(settings):
            errors.append("LLM API key is required")
    return errors
