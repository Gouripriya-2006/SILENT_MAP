"""
SilentHours AWS Lambda: POST /report
Python 3.12 | Self-contained for direct AWS Lambda Console paste.

Accepts JSON:
  {
    "lat": 8.5241,
    "lng": 76.9366,
    "noise_category": "moderate"
  }

Server-owned fields:
  - source="live_user"
  - created_at is set to the server time
  - expires_at is set to created_at + 3600

Environment variables:
  REPORTS_TABLE (default: "SilentHoursReports")
  ALLOWED_ORIGIN (default: "*")
"""

from __future__ import annotations

import base64
import json
import logging
import math
import os
import re
import time
import datetime
import uuid
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REPORTS_TABLE_NAME = os.environ.get("TABLE_NAME") or os.environ.get("REPORTS_TABLE", "SilentHoursReports")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
MAX_REQUEST_BYTES = 4096

ALLOWED_PERSONAS = {"pet_safe", "sensory_safe", "senior"}
ALLOWED_NOISE_CATEGORIES = {"quiet", "calm", "low", "moderate", "medium", "loud", "high"}
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

dynamodb = boto3.resource("dynamodb")


def _cors_headers() -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
        "Access-Control-Allow-Headers": "Content-Type",
        "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    }


def _response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": _cors_headers(),
        "body": json.dumps(body),
    }


def _http_method(event: dict[str, Any]) -> str:
    rc = event.get("requestContext") or {}
    http = rc.get("http") or {}
    return str(http.get("method") or event.get("httpMethod") or "POST").upper()


def _source_ip(event: dict[str, Any]) -> str:
    rc = event.get("requestContext") or {}
    http = rc.get("http") or {}
    identity = rc.get("identity") or {}
    return str(http.get("sourceIp") or identity.get("sourceIp") or "unknown")


def _parse_body(event: dict[str, Any]) -> dict[str, Any] | None:
    raw = event.get("body")
    if raw is None:
        return None
    if isinstance(raw, dict):
        try:
            if len(json.dumps(raw).encode("utf-8")) > MAX_REQUEST_BYTES:
                return None
        except (TypeError, ValueError):
            return None
        return raw
    try:
        if event.get("isBase64Encoded"):
            decoded = base64.b64decode(raw, validate=True)
            if len(decoded) > MAX_REQUEST_BYTES:
                return None
            raw = decoded.decode("utf-8")
        else:
            if isinstance(raw, str) and len(raw.encode("utf-8")) > MAX_REQUEST_BYTES:
                return None
        parsed = json.loads(raw)
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _clean_text(value: Any, max_len: int) -> str:
    if value is None:
        return ""
    text = CONTROL_CHARS.sub(" ", str(value)).strip()
    return text[:max_len]


def _to_float_strict(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _validate_payload(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    lat = _to_float_strict(payload.get("lat"))
    lng = _to_float_strict(payload.get("lng"))
    if lat is None or lng is None:
        return None, "lat and lng are required finite numeric values."
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return None, "lat must be between -90 and 90, lng between -180 and 180."

    raw_category = payload.get("noise_category")
    if not isinstance(raw_category, str):
        return None, "noise_category is required and must be a string."
    noise_category = raw_category.strip().lower()
    if noise_category not in ALLOWED_NOISE_CATEGORIES:
        return None, "noise_category must be one of: quiet, moderate, loud."

    raw_note = payload.get("note", "")
    if raw_note is not None and not isinstance(raw_note, str):
        return None, "note must be a string."
    note = _clean_text(raw_note, 200)

    raw_personas = payload.get("personas", [])
    if not isinstance(raw_personas, list):
        return None, "personas must be an array of strings."
    if any(not isinstance(p, str) for p in raw_personas):
        return None, "personas entries must be strings."
    personas = sorted({p for p in raw_personas if p in ALLOWED_PERSONAS})

    return {
        "lat": lat,
        "lng": lng,
        "noise_category": noise_category,
        "note": note,
        "personas": personas,
    }, None


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if _http_method(event) == "OPTIONS":
        return _response(200, {"ok": True})

    payload = _parse_body(event)
    if payload is None:
        return _response(400, {"error": "Invalid JSON request body."})

    cleaned, error = _validate_payload(payload)
    if error or cleaned is None:
        return _response(400, {"error": error})

    now_ts = int(time.time())

    try:


        report_id = str(uuid.uuid4())
        created_at = now_ts
        expires_at = created_at + 3600
        hour_bucket = datetime.datetime.fromtimestamp(created_at, datetime.timezone.utc).strftime("%Y%m%d%H")

        item = {
            "report_id": report_id,
            "hour_bucket": hour_bucket,
            "lat": Decimal(f"{cleaned['lat']:.6f}"),
            "lng": Decimal(f"{cleaned['lng']:.6f}"),
            "noise_category": cleaned["noise_category"],
            "source": "live_user",
            "created_at": created_at,
            "expires_at": expires_at,
        }

        dynamodb.Table(REPORTS_TABLE_NAME).put_item(Item=item)

        return _response(
            201,
            {
                "report": {
                    "report_id": report_id,
                    "lat": cleaned["lat"],
                    "lng": cleaned["lng"],
                    "noise_category": cleaned["noise_category"],
                    "source": "live_user",
                    "created_at": created_at,
                    "expires_at": expires_at,
                },
                "disclaimer": "Saved as a live_user community report for 3600 seconds.",
            },
        )
    except ClientError as exc:
        logger.exception("DynamoDB error in post_report: %s", exc)
        return _response(500, {"error": "Database error while saving report."})
    except Exception as exc:
        logger.exception("Unexpected error in post_report: %s", exc)
        return _response(500, {"error": "Unexpected server error."})

