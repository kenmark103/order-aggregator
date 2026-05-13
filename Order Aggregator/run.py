"""
run.py — Application entry point.

Starts:
  1. Flask API server (thread)
  2. APScheduler background sync (thread)
  3. PyWebView desktop window (main thread — must be last)
"""
import os
import sys
import time
import logging
import threading

# ── Logging setup (before any imports that log) ───────────────────────────────
LOG_DIR = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(LOG_DIR, "app.log"), encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

# ── Imports ───────────────────────────────────────────────────────────────────
from backend.db import init_db
from backend import config
from backend.api import app as flask_app
from backend import scheduler


def start_flask(port: int):
    flask_app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


def main():
    logger.info("=== Order Aggregator starting ===")

    # Initialise DB and directories
    init_db()
    config.ensure_dirs()

    # Start Flask in background thread
    flask_thread = threading.Thread(
        target=start_flask,
        args=(config.FLASK_PORT,),
        daemon=True,
        name="FlaskThread",
    )
    flask_thread.start()
    logger.info(f"Flask API started on port {config.FLASK_PORT}")

    # Give Flask a moment to bind
    time.sleep(1.2)

    # Start background scheduler (runs sync loop)
    if config.is_configured():
        scheduler.start_scheduler()
    else:
        logger.warning(
            "App not fully configured — scheduler not started. "
            "Open the app and complete setup in Settings."
        )

    # Start PyWebView window (must run on main thread)
    try:
        import webview
        url = f"http://127.0.0.1:{config.FLASK_PORT}"
        logger.info(f"Opening PyWebView window at {url}")
        webview.create_window(
            title="Order Aggregator — Promasidor",
            url=url,
            width=1100,
            height=720,
            min_size=(800, 560),
        )
        webview.start(debug=False)
    except ImportError:
        # Headless mode — useful for running as a pure service / during development
        logger.warning("pywebview not installed — running in headless mode")
        logger.info(f"Open your browser at http://127.0.0.1:{config.FLASK_PORT}")
        try:
            while True:
                time.sleep(60)
        except KeyboardInterrupt:
            pass
    finally:
        scheduler.stop_scheduler()
        logger.info("=== Order Aggregator stopped ===")


if __name__ == "__main__":
    main()
