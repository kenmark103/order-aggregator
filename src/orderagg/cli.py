"""Headless `orderagg` command-line front-end."""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import Sequence

from . import config
from .config import Settings
from .pipeline import run_sync
from .store.db import Store


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orderagg")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("setup", help="Sign in and save local settings")
    sync_parser = sub.add_parser("sync", help="Run a sync")
    sync_parser.add_argument(
        "--once", action="store_true", required=True, help="Run exactly one sync cycle"
    )
    sub.add_parser("status", help="Show setup state and last sync")
    sub.add_parser("review", help="List attachments needing review")

    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "setup":
        return _setup()
    if args.command == "sync":
        return _sync_once()
    if args.command == "status":
        return _status()
    if args.command == "review":
        return _review()
    return 2


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or default


def _setup() -> int:
    print("Order Aggregator setup")
    print("1. Sign in with Google")
    try:
        from .google.auth import sign_in

        email = sign_in()
        print(f"   Signed in as {email}")
    except Exception as exc:
        print(f"   Sign-in failed: {exc}", file=sys.stderr)
        return 1

    print("2. Google Sheet")
    sheet_input = _prompt("   Sheet URL or ID")
    settings = config.load_settings()
    settings = config.normalize(
        {**settings.public_dict(), "spreadsheet_id": sheet_input}
    )
    settings.sheet_name = _prompt("   Worksheet name", settings.sheet_name or "Orders")

    try:
        from .google.auth import get_credentials
        from .google.sheets import SheetsWriter

        writer = SheetsWriter(get_credentials(interactive=False), settings)
        ok, message = writer.test_access()
    except Exception as exc:
        ok, message = False, str(exc)
    if not ok:
        print(f"   Sheet validation failed: {message}", file=sys.stderr)
        return 1
    print(f"   {message}")

    print("3. AI extraction (optional)")
    provider = _prompt("   Provider (enter for none: gemini/openai)", settings.llm_provider)
    provider = provider.lower()
    model = ""
    if provider in {"gemini", "openai"}:
        model = _prompt("   Model name", settings.llm_model)
        if not model:
            print("   Model name is required when a provider is selected.", file=sys.stderr)
            return 1
        api_key = getpass.getpass("   API key (input hidden): ").strip()
        if api_key:
            try:
                config.set_llm_api_key(api_key)
            except Exception as exc:
                print(
                    f"   Keyring unavailable ({exc}); set GEMINI_API_KEY in your environment instead."
                )
            try:
                from .extract.chain import validate_llm_connection

                validate_llm_connection(provider, model, api_key)
                print("   AI provider validated.")
            except Exception as exc:
                print(f"   AI validation failed: {exc}", file=sys.stderr)
                return 1
        else:
            print("   No key entered; script extraction only.")
    settings.llm_provider = provider if provider in {"gemini", "openai"} else ""
    settings.llm_model = model if settings.llm_provider else ""

    settings.currency = _prompt("   Currency label (enter for none)", settings.currency)
    interval_text = _prompt(
        "   Sync interval in minutes", str(settings.sync_interval_minutes)
    )
    try:
        settings.sync_interval_minutes = max(1, int(interval_text))
    except ValueError:
        print("   Invalid interval; keeping the existing value.", file=sys.stderr)
    settings.gmail_label_or_query = _prompt(
        "   Gmail label/query", settings.gmail_label_or_query
    )

    saved = config.save_settings(settings)
    print(f"Settings saved to {config.settings_path()}")
    print(f"Configured: {config.is_configured(saved)}")
    return 0


def _sync_once() -> int:
    try:
        summary = run_sync()
    except Exception as exc:
        print(f"Sync failed: {exc}", file=sys.stderr)
        return 1

    for line in summary.as_lines():
        print(line)
    if summary.needs_review:
        print("Run `orderagg review` to inspect attachments needing review.")
    return 0 if summary.errors == 0 else 1


def _status() -> int:
    settings = config.load_settings()
    store = Store()
    store.init()
    last = store.last_sync()
    print(f"settings: {config.settings_path()}")
    print(f"configured: {config.is_configured(settings)}")
    print(f"google signed in: {_auth_status()}")
    print(f"llm provider: {settings.llm_provider or 'none'}")
    print(f"llm model: {settings.llm_model or 'not set'}")
    print(f"llm key present: {bool(config.get_llm_api_key(settings))}")
    print(f"last run: {last['completed_at'] if last and last['completed_at'] else 'never'}")
    print(f"needs_review: {store.needs_review_count()}")
    return 0


def _auth_status() -> bool:
    try:
        from .google.auth import is_authenticated

        return is_authenticated()
    except Exception:
        return False


def _review() -> int:
    store = Store()
    store.init()
    rows = store.needs_review()
    if not rows:
        print("No attachments need review.")
        return 0
    for row in rows:
        print(
            f"{row['message_id']}  {row['filename']}  "
            f"({row['extractor'] or 'unknown'}): {row['error'] or 'needs review'}"
        )
    return 0
