"""
api.py — Flask REST API consumed by the PyWebView frontend.
Runs on localhost:7432 (not exposed to the network).
"""
import os
import logging
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from backend import config
from backend.db import get_db, ProcessedOrder, SyncSession
from backend.gmail_client import is_authenticated, get_credentials, get_authenticated_email
from backend.sheets_writer import test_connection, get_sheet_url
from backend import scheduler as sched

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI_DIR = os.path.join(BASE_DIR, "ui")

app = Flask(__name__, static_folder=UI_DIR)
CORS(app)


# ── UI serving ─────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(UI_DIR, "index.html")

@app.route("/<path:filename>")
def static_files(filename):
    return send_from_directory(UI_DIR, filename)


# ── Status & dashboard ─────────────────────────────────────────────────────────

@app.route("/api/status")
def api_status():
    state = sched.get_state()
    return jsonify({
        "service_running": state["service_running"],
        "last_sync_at": state["last_sync_at"],
        "last_sync_status": state["last_sync_status"],
        "last_sync_orders": state["last_sync_orders"],
        "last_sync_errors": state["last_sync_errors"],
        "is_syncing": state["current_sync_id"] is not None,
        "authenticated": is_authenticated(),
        "configured": config.is_configured(),
        "sync_interval": config.SYNC_INTERVAL_MINUTES,
        "sheet_url": get_sheet_url() if config.SPREADSHEET_ID else None,
    })


@app.route("/api/orders")
def api_orders():
    """Return recent processed orders for the dashboard table."""
    page = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 30))
    offset = (page - 1) * per_page

    with get_db() as db:
        total = db.query(ProcessedOrder).count()
        orders = (
            db.query(ProcessedOrder)
            .order_by(ProcessedOrder.processed_at.desc())
            .offset(offset)
            .limit(per_page)
            .all()
        )
        rows = [
            {
                "id": o.id,
                "order_number": o.order_number,
                "customer_name": o.customer_name,
                "branch": o.branch,
                "order_date": o.order_date,
                "items_count": o.items_count,
                "order_total": o.order_total,
                "attachment": o.attachment_name,
                "status": o.status,
                "error": o.error_message,
                "synced_at": o.synced_at.strftime("%Y-%m-%d %H:%M") if o.synced_at else None,
                "processed_at": o.processed_at.strftime("%Y-%m-%d %H:%M") if o.processed_at else None,
            }
            for o in orders
        ]

    return jsonify({"orders": rows, "total": total, "page": page, "per_page": per_page})


@app.route("/api/stats")
def api_stats():
    with get_db() as db:
        total = db.query(ProcessedOrder).count()
        synced = db.query(ProcessedOrder).filter_by(status="synced").count()
        errors = db.query(ProcessedOrder).filter_by(status="error").count()
        last_session = (
            db.query(SyncSession)
            .order_by(SyncSession.started_at.desc())
            .first()
        )
        last_session_data = None
        if last_session:
            last_session_data = {
                "emails_checked": last_session.emails_checked,
                "orders_synced": last_session.orders_synced,
                "status": last_session.status,
                "started_at": last_session.started_at.strftime("%Y-%m-%d %H:%M"),
            }
    return jsonify({
        "total_orders": total,
        "synced": synced,
        "errors": errors,
        "last_session": last_session_data,
    })


# ── Actions ────────────────────────────────────────────────────────────────────

@app.route("/api/sync", methods=["POST"])
def api_sync_now():
    """Trigger an immediate sync."""
    config.reload()
    if not config.is_configured():
        return jsonify({
            "ok": False,
            "message": "Complete Settings first: Gemini API key, Sheet ID, and credentials.json are required.",
        }), 400
    state = sched.get_state()
    if state["current_sync_id"] is not None:
        return jsonify({"ok": False, "message": "Sync already in progress"}), 409
    sched.trigger_manual_sync()
    return jsonify({"ok": True, "message": "Sync triggered"})


@app.route("/api/auth/start", methods=["POST"])
def api_auth_start():
    """Trigger Google OAuth browser flow."""
    try:
        get_credentials()   # opens browser
        email = get_authenticated_email()
        return jsonify({"ok": True, "email": email})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/auth/status")
def api_auth_status():
    if is_authenticated():
        email = get_authenticated_email()
        return jsonify({"authenticated": True, "email": email})
    return jsonify({"authenticated": False})


@app.route("/api/sheets/test")
def api_sheets_test():
    ok, msg = test_connection()
    return jsonify({"ok": ok, "message": msg})


@app.route("/api/settings", methods=["GET"])
def api_get_settings():
    config.reload()
    return jsonify({
        "gemini_api_key": "***" if config.GEMINI_API_KEY else "",
        "spreadsheet_id": config.SPREADSHEET_ID,
        "sheet_name": config.SHEET_NAME,
        "sync_interval": config.SYNC_INTERVAL_MINUTES,
        "configured": config.is_configured(),
    })


@app.route("/api/settings", methods=["POST"])
def api_save_settings():
    """
    Write settings to .env file so they persist across restarts.
    NOTE: restart required for some changes (interval, sheet ID).
    """
    data = request.get_json() or {}
    env_path = config.ENV_FILE

    lines = []
    if os.path.exists(env_path):
        with open(env_path, encoding="utf-8") as f:
            lines = f.readlines()

    def set_env_line(key, value):
        nonlocal lines
        for i, line in enumerate(lines):
            if line.startswith(f"{key}="):
                lines[i] = f"{key}={value}\n"
                return
        lines.append(f"{key}={value}\n")

    if "gemini_api_key" in data and data["gemini_api_key"] != "***":
        set_env_line("GEMINI_API_KEY", data["gemini_api_key"])
    if "spreadsheet_id" in data:
        set_env_line("SPREADSHEET_ID", data["spreadsheet_id"])
    if "sheet_name" in data:
        set_env_line("SHEET_NAME", data["sheet_name"])
    if "sync_interval" in data:
        try:
            interval = max(1, int(data["sync_interval"]))
        except (TypeError, ValueError):
            interval = 10
        set_env_line("SYNC_INTERVAL_MINUTES", str(interval))

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    config.reload()
    sched.reschedule()

    return jsonify({"ok": True, "message": "Settings saved."})


@app.route("/api/order/<int:order_id>/retry", methods=["POST"])
def api_retry_order(order_id):
    """Re-queue a failed order for processing."""
    with get_db() as db:
        order = db.query(ProcessedOrder).filter_by(id=order_id).first()
        if not order:
            return jsonify({"ok": False, "error": "Order not found"}), 404
        order.status = "pending"
        order.error_message = None
    return jsonify({"ok": True})
