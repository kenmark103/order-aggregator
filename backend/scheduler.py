"""
scheduler.py — APScheduler-based background sync loop.

Runs every N minutes (default 10), checks Gmail for new order emails,
extracts items via Gemini, deduplicates via SQLite, writes to Google Sheets.
"""
import os
import logging
import threading
from datetime import datetime
from typing import Dict, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.events import EVENT_JOB_ERROR

from backend import config
from backend.db import (
    get_db, ProcessedOrder, SyncSession,
    is_already_processed, init_db
)
from backend.gmail_client import fetch_new_emails
from backend.extractor import extract_order
from backend.sheets_writer import write_order

logger = logging.getLogger(__name__)

# Global state — read by the Flask API for the dashboard
_state = {
    "service_running": False,
    "last_sync_at": None,
    "last_sync_status": "never",
    "last_sync_orders": 0,
    "last_sync_errors": 0,
    "current_sync_id": None,
    "recent_orders": [],        # last 20 processed orders for UI
}
_state_lock = threading.Lock()
_scheduler: Optional[BackgroundScheduler] = None


def get_state() -> Dict:
    with _state_lock:
        return dict(_state)


def update_state(**kwargs):
    with _state_lock:
        _state.update(kwargs)


# ── Main sync logic ────────────────────────────────────────────────────────────

def run_sync():
    """
    Full sync cycle:
      1. Fetch new emails with PDF/DOCX attachments
      2. For each attachment not in DB → extract → write to Sheets
      3. Log results to SQLite
    """
    if not config.is_configured():
        logger.warning("App not fully configured — skipping sync")
        return

    sync_session = None
    try:
        # Create sync log entry
        with get_db() as db:
            sync_session = SyncSession(status="running")
            db.add(sync_session)
            db.flush()
            session_id = sync_session.id
            update_state(current_sync_id=session_id)

        logger.info(f"=== Sync #{session_id} started ===")

        emails = fetch_new_emails(save_dir=config.TEMP_DIR)
        emails_checked = len(emails)

        new_att = 0
        synced = 0
        errors = 0
        recent = []

        for email_info in emails:
            for attachment in email_info.get("attachments", []):
                # Deduplication key = Gmail message ID + attachment filename
                dedup_key = f"{email_info['message_id']}_{attachment['filename']}"

                if is_already_processed(dedup_key):
                    logger.debug(f"Already processed: {dedup_key} — skipping")
                    continue

                new_att += 1
                result = _process_attachment(email_info, attachment, dedup_key)

                if result["status"] == "synced":
                    synced += 1
                else:
                    errors += 1

                recent.insert(0, result)

        # Update sync session
        with get_db() as db:
            sess = db.query(SyncSession).filter_by(id=session_id).first()
            if sess:
                sess.completed_at = datetime.utcnow()
                sess.emails_checked = emails_checked
                sess.new_attachments = new_att
                sess.orders_synced = synced
                sess.errors = errors
                sess.status = "completed"

        update_state(
            last_sync_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            last_sync_status="ok" if errors == 0 else "partial",
            last_sync_orders=synced,
            last_sync_errors=errors,
            current_sync_id=None,
            recent_orders=(recent + get_state()["recent_orders"])[:20],
        )
        logger.info(
            f"=== Sync #{session_id} done — "
            f"{emails_checked} emails, {synced} synced, {errors} errors ==="
        )

    except Exception as e:
        logger.error(f"Sync cycle crashed: {e}", exc_info=True)
        if sync_session:
            with get_db() as db:
                sess = db.query(SyncSession).filter_by(id=session_id).first()
                if sess:
                    sess.status = "failed"
                    sess.completed_at = datetime.utcnow()
                    sess.errors = 1
        update_state(
            last_sync_status="error",
            last_sync_errors=1,
            current_sync_id=None,
        )
    finally:
        _cleanup_temp_files()


def _process_attachment(email_info: Dict, attachment: Dict, dedup_key: str) -> Dict:
    """Extract and write one attachment. Returns a status dict."""
    file_path = attachment["file_path"]
    filename = attachment["filename"]
    msg_id = email_info["message_id"]

    order_record = ProcessedOrder(
        email_message_id=dedup_key,
        email_subject=email_info.get("subject", ""),
        email_sender=email_info.get("sender", ""),
        attachment_name=filename,
        status="pending",
    )

    try:
        logger.info(f"Extracting: {filename}")
        order = extract_order(file_path)

        if not order or not order.get("items"):
            raise ValueError("No items extracted from document")

        order_record.order_number = order.get("order_number")
        order_record.customer_name = order.get("customer_name")
        order_record.branch = order.get("branch")
        order_record.order_date = order.get("order_date")
        order_record.items_count = len(order["items"])
        order_record.order_total = order.get("order_total")

        import json
        order_record.raw_json = json.dumps(order)

        first_row, last_row = write_order(order, email_info, filename)
        order_record.sheet_row_start = first_row
        order_record.sheet_row_end = last_row
        order_record.status = "synced"
        order_record.synced_at = datetime.utcnow()

        with get_db() as db:
            db.add(order_record)

        return {
            "message_id": msg_id,
            "filename": filename,
            "order_number": order.get("order_number"),
            "customer": order.get("customer_name"),
            "branch": order.get("branch"),
            "items_count": len(order["items"]),
            "status": "synced",
            "synced_at": datetime.now().strftime("%H:%M:%S"),
        }

    except Exception as e:
        logger.error(f"Failed to process {filename}: {e}", exc_info=True)
        order_record.status = "error"
        order_record.error_message = str(e)
        with get_db() as db:
            db.add(order_record)
        return {
            "message_id": msg_id,
            "filename": filename,
            "status": "error",
            "error": str(e),
            "synced_at": datetime.now().strftime("%H:%M:%S"),
        }


def _cleanup_temp_files():
    """Remove processed attachment files from temp dir."""
    try:
        for fname in os.listdir(config.TEMP_DIR):
            fpath = os.path.join(config.TEMP_DIR, fname)
            if os.path.isfile(fpath):
                os.remove(fpath)
    except Exception as e:
        logger.warning(f"Temp cleanup failed: {e}")


# ── Scheduler lifecycle ────────────────────────────────────────────────────────

def start_scheduler():
    global _scheduler
    init_db()
    config.ensure_dirs()

    if _scheduler and _scheduler.running:
        return

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_listener(
        lambda event: logger.error(f"Scheduler job error: {event.exception}"),
        EVENT_JOB_ERROR,
    )
    _scheduler.add_job(
        run_sync,
        trigger="interval",
        minutes=config.SYNC_INTERVAL_MINUTES,
        id="gmail_sync",
        next_run_time=datetime.now(),   # run immediately on start
    )
    _scheduler.start()
    update_state(service_running=True)
    logger.info(f"Scheduler started — syncing every {config.SYNC_INTERVAL_MINUTES} min")


def stop_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
    update_state(service_running=False)
    logger.info("Scheduler stopped")


def reschedule():
    """Apply changed interval/config after Settings are saved."""
    config.reload()
    if not config.is_configured():
        return
    if not _scheduler or not _scheduler.running:
        start_scheduler()
        return
    _scheduler.reschedule_job(
        "gmail_sync",
        trigger="interval",
        minutes=config.SYNC_INTERVAL_MINUTES,
    )
    logger.info("Scheduler interval updated to %s min", config.SYNC_INTERVAL_MINUTES)


def trigger_manual_sync():
    """Fire a sync immediately (used by 'Sync Now' button in UI)."""
    if _scheduler and _scheduler.running:
        _scheduler.modify_job("gmail_sync", next_run_time=datetime.now())
    else:
        threading.Thread(target=run_sync, daemon=True).start()
