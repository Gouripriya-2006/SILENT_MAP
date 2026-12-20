"""Run the tested Lambda handlers locally with the existing in-memory table."""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from test_lambdas import FakeDynamoDB, FakeSNS, install_fake_boto3


os.environ["ALLOWED_ORIGIN"] = "http://localhost:8000"
os.environ.setdefault("REPORT_TTL_MINUTES", "60")
FAKE_DYNAMODB = FakeDynamoDB()
install_fake_boto3(FAKE_DYNAMODB, FakeSNS())

import get_zones
import post_report


ALLOWED_ORIGIN = "http://localhost:8000"


class LocalApiHandler(BaseHTTPRequestHandler):
    def do_OPTIONS(self) -> None:
        path = urlsplit(self.path).path
        if path not in ("/report", "/zones"):
            self._send_json(404, {"error": "Not found."})
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", ALLOWED_ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Access-Control-Request-Headers")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed_url = urlsplit(self.path)
        if parsed_url.path != "/zones":
            self._send_json(404, {"error": "Not found."})
            return

        params = {key: values[-1] for key, values in parse_qs(parsed_url.query).items()}
        if "lat" in params or "lng" in params:
            lat = params.pop("lat", None)
            lng = params.pop("lng", None)
            params.update({"min_lat": lat, "max_lat": lat, "min_lng": lng, "max_lng": lng})

        event = {
            "requestContext": {"http": {"method": "GET", "sourceIp": self.client_address[0]}},
            "queryStringParameters": params,
        }
        self._invoke(get_zones.lambda_handler, event)

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/report":
            self._send_json(404, {"error": "Not found."})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length < 0 or content_length > 8192:
                raise ValueError("Invalid request size.")
            body = self.rfile.read(content_length).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"error": "Invalid JSON request body."})
            return

        event = {
            "requestContext": {"http": {"method": "POST", "sourceIp": self.client_address[0]}},
            "headers": {"content-type": self.headers.get("Content-Type", "")},
            "body": body,
        }
        self._invoke(post_report.lambda_handler, event)

    def _invoke(self, handler, event: dict) -> None:
        response = handler(event, None)
        status = int(response.get("statusCode", 500))
        body = response.get("body", "{}")
        encoded = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
        self.send_response(status)
        for name, value in response.get("headers", {}).items():
            if name.lower() != "access-control-allow-origin":
                self.send_header(name, str(value))
        self._cors_headers()
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _send_json(self, status: int, body: dict) -> None:
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self._cors_headers()
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _cors_headers(self) -> None:
        if self.headers.get("Origin") == ALLOWED_ORIGIN:
            self.send_header("Access-Control-Allow-Origin", ALLOWED_ORIGIN)
            self.send_header("Vary", "Origin")

    def log_message(self, format: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 3000), LocalApiHandler)
    print(
        "SilentHours local API (Lambda handlers + in-memory store) on "
        "http://127.0.0.1:3000 — AWS cloud deploy not active",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()