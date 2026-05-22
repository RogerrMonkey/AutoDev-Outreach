"""Lightweight tracking server for email open and click tracking.

Provides three endpoints:
  GET /open/<tracking_id>       â†’ 1x1 transparent pixel (records open)
  GET /click/<tracking_id>/<link_name>?url=<original> â†’ redirect (records click)
  GET /stats                    â†’ JSON tracking statistics

Run standalone:  python -m autodev_outreach.tracking_server --port 8321
"""

import json
import logging
import re
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

# 1x1 transparent GIF pixel (43 bytes)
TRACKING_PIXEL = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff"
    b"\x00\x00\x00!\xf9\x04\x00\x00\x00\x00\x00,"
    b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)

# Validate tracking IDs: alphanumeric + hyphens only
TRACKING_ID_PATTERN = re.compile(r'^[a-zA-Z0-9\-]{8,64}$')
LINK_NAME_PATTERN = re.compile(r'^[a-zA-Z0-9_\-]{1,50}$')


class TrackingHandler(BaseHTTPRequestHandler):
    """HTTP handler for open/click tracking."""

    db: OutreachDB  # Set by the server factory

    def log_message(self, format: str, *args) -> None:
        logger.debug(format, *args)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path_parts = parsed.path.strip("/").split("/")

        if path_parts[0] == "open" and len(path_parts) == 2:
            self._handle_open(path_parts[1])
        elif path_parts[0] == "click" and len(path_parts) == 3:
            params = parse_qs(parsed.query)
            url_list = params.get("url", [])
            url = url_list[0] if url_list else ""
            self._handle_click(path_parts[1], path_parts[2], url)
        elif path_parts[0] == "stats":
            self._handle_stats()
        else:
            self._respond(404, b"Not Found")

    def _handle_open(self, tracking_id: str) -> None:
        if not TRACKING_ID_PATTERN.match(tracking_id):
            self._respond(400, b"Invalid tracking ID")
            return
        try:
            self.db.record_email_open(tracking_id)
        except Exception:
            logger.debug("Failed to record open for %s", tracking_id)
        # Always return the pixel regardless
        self.send_response(200)
        self.send_header("Content-Type", "image/gif")
        self.send_header("Content-Length", str(len(TRACKING_PIXEL)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(TRACKING_PIXEL)

    def _handle_click(self, tracking_id: str, link_name: str, url: str) -> None:
        if not TRACKING_ID_PATTERN.match(tracking_id):
            self._respond(400, b"Invalid tracking ID")
            return
        if not LINK_NAME_PATTERN.match(link_name):
            self._respond(400, b"Invalid link name")
            return
        if not url or not url.startswith(("http://", "https://")):
            self._respond(400, b"Invalid URL")
            return

        try:
            self.db.record_link_click(tracking_id, link_name, url)
        except Exception:
            logger.debug("Failed to record click for %s", tracking_id)

        # Redirect to original URL
        self.send_response(302)
        self.send_header("Location", url)
        self.end_headers()

    def _handle_stats(self) -> None:
        try:
            stats = self.db.get_tracking_stats()
            body = json.dumps(stats, indent=2).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            self._respond(500, b"Error fetching stats")

    def _respond(self, code: int, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def create_tracking_server(db: OutreachDB, port: int = 8321) -> HTTPServer:
    """Create a tracking HTTP server."""
    TrackingHandler.db = db
    server = HTTPServer(("0.0.0.0", port), TrackingHandler)
    logger.info("Tracking server started on port %d", port)
    return server


def main() -> None:
    """Run the tracking server standalone."""
    import argparse

    parser = argparse.ArgumentParser(description="Email tracking server")
    parser.add_argument("--port", type=int, default=8321, help="Server port")
    parser.add_argument("--db", type=str, default="outreach.db", help="Database path")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    db = OutreachDB(args.db)
    server = create_tracking_server(db, args.port)
    logger.info("Tracking server running on http://localhost:%s", args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down tracking server")
        server.server_close()


if __name__ == "__main__":
    main()

