"""
SilentHours AWS Lambda: POST /ally-toggle
Python 3.12 | Self-contained for direct AWS Lambda Console paste.

Modes:
  1. Create a new Quiet Ally listing (omit "ally_id"):
     {
       "name": "Community Reading Room",
       "lat": 8.5250,
       "lng": 76.9380,
       "personas": ["sensory_safe", "senior"],
       "hours": "09:00 - 20:00",
       "note": "Calm indoor seating available",
       "is_active": true,
       "alerts_enabled": false,
       "alert_radius_km": 1.0
     }

  2. Toggle an existing Quiet Ally listing (include "ally_id"):
     {
       "ally_id": "<existing-id>",
       "is_active": false
     }

Security & Reliability:
  - Client cannot set "verified": true (always stored as false).
  - Validates coordinates, persona tags, text lengths, and alert radius (0.1 - 25 km).
  - Atomic DynamoDB rate limiting keyed by salted SHA-256 hash of source IP.

Environment variables:
  ALLIES_TABLE               (default: "SilentHoursAllies")
  RATE_LIMIT_TABLE           (default: "SilentHoursRateLimits")
  ALLOWED_ORIGIN             (default: "*")
  RATE_LIMIT_MAX_REQUESTS    (default: "10")
  RATE_LIMIT_WINDOW_SECONDS  (default: "300")
  IP_HASH_SALT               (default: "silenthours-change-me")
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import re
import time
import uuid
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

ALLIES_TABLE_NAME = os.environ.get("ALLIES_TABLE", "SilentHoursAllies")
RATE_LIMIT_TABLE_NAME = os.environ.get("RATE_LIMIT_TABLE", "SilentHoursRateLimits")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
RATE_LIMIT_MAX = int(os.environ.get("RATE_LIMIT_MAX_REQUESTS", "10"))
RATE_LIMIT_WINDOW = int(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", "300"))
IP_HASH_SALT = os.environ.get("IP_HASH_SALT", "silenthours-change-me")

ALLOWED_PERSONAS = {"pet_safe", "sensory_safe", "senior"}
FORECAST_ITEM_ID = "SYSTEM_FORECAST"
ALLY_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{6,64}$")
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

dynamodb = boto3.resource("dynamodb")


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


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
        "body": json.dumps(body, cls=DecimalEncoder),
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
        return raw
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw, validate=True).decode("utf-8")
        parsed = json.loads(raw)
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _to_float_strict(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _clean_text(value: Any, max_len: int) -> str:
    if value is None:
        return ""
    text = CONTROL_CHARS.sub(" ", str(value)).strip()
    return text[:max_len]


def _check_rate_limit(client_ip: str, now_ts: int) -> bool:
    bucket = now_ts // max(1, RATE_LIMIT_WINDOW)
    digest = hashlib.sha256(f"{IP_HASH_SALT}:{client_ip}".encode("utf-8")).hexdigest()[:24]
    client_key = f"ally#{digest}#{bucket}"
    ttl_ts = (bucket + 2) * max(1, RATE_LIMIT_WINDOW)

    table = dynamodb.Table(RATE_LIMIT_TABLE_NAME)
    res = table.update_item(
        Key={"client_key": client_key},
        UpdateExpression="ADD request_count :inc SET expires_at = if_not_exists(expires_at, :ttl)",
        ExpressionAttributeValues={
            ":inc": 1,
            ":ttl": ttl_ts,
        },
        ReturnValues="UPDATED_NEW",
    )
    return int(res["Attributes"]["request_count"]) <= RATE_LIMIT_MAX


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if _http_method(event) == "OPTIONS":
        return _response(200, {"ok": True})

    payload = _parse_body(event)
    if payload is None:
        return _response(400, {"error": "Invalid JSON request body."})

    now_ts = int(time.time())

    try:
        if not _check_rate_limit(_source_ip(event), now_ts):
            return _response(
                429,
                {
                    "error": (
                        f"Rate limit exceeded. Maximum {RATE_LIMIT_MAX} requests per "
                        f"{RATE_LIMIT_WINDOW // 60} minutes."
                    )
                },
            )

        table = dynamodb.Table(ALLIES_TABLE_NAME)
        ally_id_raw = payload.get("ally_id")

        # Mode 2: Toggle an existing Quiet Ally listing
        if ally_id_raw:
            ally_id = str(ally_id_raw).strip()
            if ally_id == FORECAST_ITEM_ID or not ALLY_ID_RE.match(ally_id):
                return _response(400, {"error": "Invalid ally_id format."})

            if not isinstance(payload.get("is_active"), bool):
                return _response(400, {"error": "is_active must be a boolean."})
            is_active = payload["is_active"]

            existing = table.get_item(Key={"ally_id": ally_id}).get("Item")
            if not existing:
                return _response(404, {"error": "Quiet Ally listing not found."})

            table.update_item(
                Key={"ally_id": ally_id},
                UpdateExpression="SET is_active = :active, updated_at = :ts",
                ExpressionAttributeValues={
                    ":active": is_active,
                    ":ts": now_ts,
                },
            )

            return _response(
                200,
                {
                    "ally_id": ally_id,
                    "is_active": is_active,
                    "verified": bool(existing.get("verified", False)),
                    "updated_at": now_ts,
                },
            )

        # Mode 1: Register a new Quiet Ally listing
        raw_name = payload.get("name")
        if not isinstance(raw_name, str):
            return _response(400, {"error": "name must be a string (2-120 characters)."})
        name = _clean_text(raw_name, 120)
        if len(name) < 2:
            return _response(400, {"error": "name is required (2-120 characters)."})

        lat = _to_float_strict(payload.get("lat"))
        lng = _to_float_strict(payload.get("lng"))
        if lat is None or lng is None:
            return _response(400, {"error": "lat and lng are required finite numeric values."})
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
            return _response(400, {"error": "lat must be between -90 and 90, lng between -180 and 180."})

        raw_personas = payload.get("personas", [])
        if not isinstance(raw_personas, list) or any(not isinstance(p, str) for p in raw_personas):
            return _response(400, {"error": "personas must be an array of strings."})
        personas = sorted({p for p in raw_personas if p in ALLOWED_PERSONAS})
        if not personas:
            return _response(
                400,
                {"error": "Select at least one persona tag: pet_safe, sensory_safe, or senior."},
            )

        raw_hours = payload.get("hours", "")
        raw_note = payload.get("note", "")
        if (raw_hours is not None and not isinstance(raw_hours, str)) or (
            raw_note is not None and not isinstance(raw_note, str)
        ):
            return _response(400, {"error": "hours and note must be strings."})
        hours = _clean_text(raw_hours, 80)
        note = _clean_text(raw_note, 200)

        raw_active = payload.get("is_active", True)
        if not isinstance(raw_active, bool):
            return _response(400, {"error": "is_active must be a boolean."})
        is_active = raw_active

        raw_alerts = payload.get("alerts_enabled", False)
        if not isinstance(raw_alerts, bool):
            return _response(400, {"error": "alerts_enabled must be a boolean."})
        alerts_enabled = raw_alerts

        alert_radius_km = 0.0
        if alerts_enabled:
            parsed_radius = _to_float_strict(payload.get("alert_radius_km", 1.0))
            if parsed_radius is None:
                return _response(400, {"error": "alert_radius_km must be a finite number."})
            alert_radius_km = parsed_radius
            if not (0.1 <= alert_radius_km <= 25.0):
                return _response(400, {"error": "alert_radius_km must be between 0.1 and 25."})

        ally_id = str(uuid.uuid4())
        item: dict[str, Any] = {
            "ally_id": ally_id,
            "name": name,
            "lat": Decimal(f"{lat:.6f}"),
            "lng": Decimal(f"{lng:.6f}"),
            "personas": personas,
            "hours": hours,
            "note": note,
            "is_active": is_active,
            # Always false for self-submitted listings; real verification requires manual/admin review.
            "verified": False,
            "alerts_enabled": alerts_enabled,
            "alert_lat": Decimal(f"{lat:.6f}"),
            "alert_lng": Decimal(f"{lng:.6f}"),
            "alert_radius_km": Decimal(f"{alert_radius_km:.2f}"),
            "created_at": now_ts,
            "updated_at": now_ts,
            "data_type": "quiet_ally",
        }

        table.put_item(Item=item)

        return _response(
            201,
            {
                "ally": {
                    "ally_id": ally_id,
                    "name": name,
                    "lat": lat,
                    "lng": lng,
                    "personas": personas,
                    "hours": hours,
                    "note": note,
                    "is_active": is_active,
                    "verified": False,
                    "alerts_enabled": alerts_enabled,
                    "alert_radius_km": alert_radius_km,
                    "updated_at": now_ts,
                    "data_type": "quiet_ally",
                },
                "disclaimer": (
                    "Listed as an unverified community Quiet Ally. "
                    "Do not represent as officially verified without manual review."
                ),
            },
        )
    except ClientError as exc:
        logger.exception("DynamoDB error in post_ally_toggle: %s", exc)
        return _response(500, {"error": "Database error while updating Quiet Ally."})
    except Exception as exc:
        logger.exception("Unexpected error in post_ally_toggle: %s", exc)
        return _response(500, {"error": "Unexpected server error."})

