#!/usr/bin/env python3
"""Start the real Flask app with the isolated, synthetic screenshot config.

This is a demo launcher only: it imports the project's own ``load_settings`` +
``create_app`` (no template, route, or logic changes) and points them at
``docs/demo/config.demo.yaml``. That config has an empty Cookie, demo-only data
directories, and binds to 127.0.0.1:18765.

Run: python -B docs/demo/serve_demo.py
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from bili_crawler.config.settings import load_settings  # noqa: E402
from bili_crawler.web.app import create_app  # noqa: E402

CONFIG = os.path.join(ROOT, "docs", "demo", "config.demo.yaml")


def main() -> None:
    settings = load_settings(CONFIG)
    host = settings.web.get("host", "127.0.0.1")
    port = int(settings.web.get("port", 18765))
    app = create_app(settings)
    print(f"demo server on http://{host}:{port}", flush=True)
    app.run(host=host, port=port, debug=False, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
