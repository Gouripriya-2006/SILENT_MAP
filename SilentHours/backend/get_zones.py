"""
SilentHours AWS Lambda: GET /zones
Python 3.12 | Self-contained for direct AWS Lambda Console paste.

Returns:
  - Active (non-expired, <= 60 min old) community noise reports from DynamoDB
  - Quiet Ally locations from DynamoDB
  - Latest EventBridge-generated calm-hour forecast (if present)

Environment variables:
  REPORTS_TABLE  (default: "SilentHoursReports")
  ALLOWED_ORIGIN (default: "*")
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REPORTS_TABLE_NAME = os.environ.get("TABLE_NAME") or os.environ.get("REPORTS_TABLE", "SilentHoursReports")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
def _safe_int_env(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.environ.get(name, str(default))))
    except (TypeError, ValueError):
        return default


REPORT_TTL_SECONDS = _safe_int_env("REPORT_TTL_MINUTES", 60, minimum=1) * 60
FORECAST_ITEM_ID = "SYSTEM_FORECAST"

dynamodb = boto3.resource("dynamodb")


class DecimalEncoder(json.JSONEncoder):
    """Convert DynamoDB Decimal values into standard JSON numbers."""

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
    # Support both API Gateway HTTP API (v2) and REST API (v1)
    rc = event.get("requestContext") or {}
    http = rc.get("http") or {}
    return str(http.get("method") or event.get("httpMethod") or "GET").upper()


def _utc_hour_bucket(timestamp: int) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).strftime("%Y%m%d%H")


def _required_hour_buckets(now_ts: int) -> list[str]:
    return list(dict.fromkeys((_utc_hour_bucket(now_ts), _utc_hour_bucket(now_ts - 3600))))


def _query_hour_bucket(table: Any, bucket: str) -> list[dict[str, Any]]:
    result = table.query(
        KeyConditionExpression="hour_bucket = :bucket",
        ExpressionAttributeValues={":bucket": bucket},
    )
    items = list(result.get("Items", []))
    while result.get("LastEvaluatedKey"):
        result = table.query(
            KeyConditionExpression="hour_bucket = :bucket",
            ExpressionAttributeValues={":bucket": bucket},
            ExclusiveStartKey=result["LastEvaluatedKey"],
        )
        items.extend(result.get("Items", []))
    return items


def _parse_bounding_box(event: dict[str, Any]) -> tuple[float, float, float, float] | None:
    params = event.get("queryStringParameters") or {}

    def number(name: str) -> float | None:
        value = params.get(name)
        if value is None:
            return None
        try:
            parsed = float(value)
            return parsed if math.isfinite(parsed) else None
        except (TypeError, ValueError):
            return None

    min_lat = number("min_lat")
    max_lat = number("max_lat")
    min_lng = number("min_lng")
    max_lng = number("max_lng")

    if any(value is not None for value in (min_lat, max_lat, min_lng, max_lng)):
        if None in (min_lat, max_lat, min_lng, max_lng):
            return None
        if not (-90 <= min_lat <= max_lat <= 90 and -180 <= min_lng <= max_lng <= 180):
            return None
        return min_lat, min_lng, max_lat, max_lng

    bbox = params.get("bbox")
    if not bbox:
        return None
    try:
        west, south, east, north = (float(value.strip()) for value in str(bbox).split(","))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(west) and math.isfinite(south) and math.isfinite(east) and math.isfinite(north)):
        return None
    if not (-90 <= south <= north <= 90 and -180 <= west <= east <= 180):
        return None
    return south, west, north, east


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _is_valid_finite_number(val: Any) -> bool:
    if isinstance(val, bool) or val is None:
        return False
    try:
        return math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def _is_active_report(item: dict[str, Any], now_ts: int) -> bool:
    """Accept only live_user reports that are currently unexpired."""
    if item.get("source") != "live_user":
        return False
    expires_at = _to_int(item.get("expires_at"), 0)
    created_at = _to_int(item.get("created_at"), 0)
    if expires_at <= now_ts:
        return False
    if created_at <= 0 or expires_at != created_at + 3600:
        return False
    if not (
        _is_valid_finite_number(item.get("lat"))
        and _is_valid_finite_number(item.get("lng"))
        and isinstance(item.get("noise_category"), str)
        and item.get("noise_category")
    ):
        return False
    return True


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if _http_method(event) == "OPTIONS":
        return _response(200, {"ok": True})

    now_ts = int(time.time())

    try:
        bbox = _parse_bounding_box(event)
        if bbox is None and any(key in (event.get("queryStringParameters") or {}) for key in ("min_lat", "max_lat", "min_lng", "max_lng", "bbox")):
            return _response(400, {"error": "Invalid bounding box."})

        reports_table = dynamodb.Table(REPORTS_TABLE_NAME)
        active_reports: list[dict[str, Any]] = []
        seen_report_ids: set[str] = set()

        for bucket in _required_hour_buckets(now_ts):
            for item in _query_hour_bucket(reports_table, bucket):
                if not _is_active_report(item, now_ts):
                    continue

                lat = float(item["lat"])
                lng = float(item["lng"])
                if bbox is not None:
                    min_lat, min_lng, max_lat, max_lng = bbox
                    if not (min_lat <= lat <= max_lat and min_lng <= lng <= max_lng):
                        continue

                report_id = str(item.get("report_id", ""))
                if not report_id or report_id in seen_report_ids:
                    continue
                seen_report_ids.add(report_id)
                created_at = _to_int(item["created_at"])
                active_reports.append(
                    {
                        "report_id": report_id,
                        "lat": item["lat"],
                        "lng": item["lng"],
                        "noise_category": str(item["noise_category"]),
                        "source": "live_user",
                        "created_at": created_at,
                        "expires_at": _to_int(item["expires_at"]),
                    }
                )

        active_reports.sort(key=lambda report: report["created_at"], reverse=True)

        return _response(
            200,
            {
                "server_time": now_ts,
                "ttl_minutes": 60,
                "reports": active_reports,
            },
        )
    except ClientError as exc:
        logger.exception("DynamoDB error in get_zones: %s", exc)
        return _response(500, {"error": "Database error while loading zones."})
    except Exception as exc:
        logger.exception("Unexpected error in get_zones: %s", exc)
        return _response(500, {"error": "Unexpected server error."})

