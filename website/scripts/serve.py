"""Serve dist/ for looking at the site while working on it. Browsers must not keep old copies, so a reload always shows the last build."""

import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "dist"


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "4173"))
    print(f"http://{host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), partial(Handler, directory=str(DIST))).serve_forever()
