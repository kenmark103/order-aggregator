"""Desktop launcher: local Flask UI inside a pywebview window."""

from __future__ import annotations

import os
import time

from .api import create_app


def main() -> int:
    port = int(os.getenv("ORDERAGG_UI_PORT", "7432"))
    url = f"http://127.0.0.1:{port}"
    app = create_app()

    import threading

    thread = threading.Thread(
        target=lambda: app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False),
        daemon=True,
        name="orderagg-ui",
    )
    thread.start()
    time.sleep(0.5)

    try:
        import webview

        webview.create_window(
            title="Order Aggregator",
            url=url,
            width=1120,
            height=760,
            min_size=(860, 620),
        )
        webview.start(debug=False)
    except ImportError:
        print(f"pywebview is unavailable. Open {url} in your browser.")
        try:
            while True:
                time.sleep(60)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
