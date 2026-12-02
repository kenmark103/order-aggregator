"""Local Flask API consumed by the desktop webview.

Every action delegates to the core library. No business logic lives here.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request, send_from_directory

from .. import config
from ..config import Settings
from ..store.db import Store

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app() -> Flask:
    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")
    sync_lock = threading.Lock()
    syncing = {"value": False}

    @app.get("/")
    def index() -> Any:
        return send_from_directory(STATIC_DIR, "index.html")

    def store() -> Store:
        result = Store()
        result.init()
        return result

    def settings_body() -> Settings:
        data = request.get_json(silent=True) or {}
        current = config.load_settings()
        updates: dict[str, Any] = {}
        for key in (
            "spreadsheet_id",
            "sheet_name",
            "llm_provider",
            "llm_model",
            "currency",
            "gmail_label_or_query",
        ):
            if key in data:
                updates[key] = str(data[key])
        if "sync_interval_minutes" in data:
            try:
                updates["sync_interval_minutes"] = int(data["sync_interval_minutes"])
            except (TypeError, ValueError):
                pass
        return config.normalize({**current.public_dict(), **updates})

    @app.get("/api/status")
    def api_status() -> Any:
        settings = config.load_settings()
        db = store()
        last = db.last_sync()
        authenticated = _auth_status()
        return jsonify(
            {
                "configured": config.is_configured(settings),
                "authenticated": authenticated,
                "setup": {
                    "sign_in": authenticated,
                    "sheet": bool(settings.spreadsheet_id),
                    "llm_optional": bool(
                        settings.llm_provider and settings.llm_model
                    ),
                },
                "settings": settings.public_dict(),
                "has_api_key": bool(config.get_llm_api_key(settings)),
                "last_sync": last,
                "needs_review": db.needs_review_count(),
                "quota_reached": db.quota_reached(),
                "is_syncing": syncing["value"],
            }
        )

    @app.get("/api/settings")
    def api_get_settings() -> Any:
        settings = config.load_settings()
        return jsonify(
            {
                **settings.public_dict(),
                "has_api_key": bool(config.get_llm_api_key(settings)),
            }
        )

    @app.post("/api/settings")
    def api_save_settings() -> Any:
        settings = config.save_settings(settings_body())
        data = request.get_json(silent=True) or {}
        api_key = str(data.get("api_key", "")).strip()
        if api_key:
            try:
                config.set_llm_api_key(api_key)
            except Exception as exc:
                return (
                    jsonify(
                        {
                            "ok": False,
                            "error": f"Settings saved but keyring failed: {exc}",
                        }
                    ),
                    500,
                )
        return jsonify({"ok": True, "settings": settings.public_dict()})

    @app.post("/api/auth/start")
    def api_auth_start() -> Any:
        try:
            from ..google.auth import sign_in

            return jsonify({"ok": True, "email": sign_in()})
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.get("/api/auth/status")
    def api_auth_status() -> Any:
        return jsonify({"authenticated": _auth_status()})

    @app.post("/api/sheets/validate")
    def api_sheets_validate() -> Any:
        data = request.get_json(silent=True) or {}
        test_settings = Settings(
            spreadsheet_id=str(data.get("spreadsheet_id", "")),
            sheet_name=str(data.get("sheet_name", "Orders") or "Orders"),
        )
        try:
            from ..google.auth import get_credentials
            from ..google.sheets import SheetsWriter

            ok, message = SheetsWriter(
                get_credentials(interactive=False), test_settings
            ).test_access()
        except Exception as exc:
            ok, message = False, str(exc)
        return jsonify({"ok": ok, "message": message})

    @app.post("/api/llm/validate")
    def api_llm_validate() -> Any:
        data = request.get_json(silent=True) or {}
        try:
            from ..extract.chain import validate_llm_connection

            validate_llm_connection(
                str(data.get("llm_provider", "")).strip().lower(),
                str(data.get("llm_model", "")).strip(),
                str(data.get("api_key", "")).strip(),
                base=config.load_settings(),
            )
            return jsonify({"ok": True, "message": "Provider validated."})
        except Exception as exc:
            return jsonify({"ok": False, "message": str(exc)}), 400

    @app.get("/api/models")
    def api_models() -> Any:
        return jsonify({"providers": ["none", "gemini", "openai"], "models": []})

    @app.post("/api/sync")
    def api_sync() -> Any:
        if not config.is_configured():
            return jsonify({"ok": False, "message": "Complete setup first."}), 400
        with sync_lock:
            if syncing["value"]:
                return jsonify({"ok": False, "message": "Sync already running."}), 409
            syncing["value"] = True

        def worker() -> None:
            try:
                from ..pipeline import run_sync

                run_sync()
            finally:
                syncing["value"] = False

        threading.Thread(target=worker, daemon=True, name="orderagg-sync").start()
        return jsonify({"ok": True, "message": "Sync started."})

    @app.get("/api/review")
    def api_review() -> Any:
        return jsonify({"items": store().needs_review()})

    @app.post("/api/review/reset")
    def api_review_reset() -> Any:
        data = request.get_json(silent=True) or {}
        ok = store().reset_review(
            str(data.get("message_id", "")), str(data.get("filename", ""))
        )
        return jsonify({"ok": ok})

    return app


def _auth_status() -> bool:
    try:
        from ..google.auth import is_authenticated

        return is_authenticated()
    except Exception:
        return False
