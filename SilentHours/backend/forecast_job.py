"""
SilentHours AWS Lambda: Scheduled Forecast Update (Amazon EventBridge)
Python 3.12 | Self-contained for direct AWS Lambda Console paste.

Triggered on a schedule (for example: EventBridge rate(1 hour)).
Reads currently active (non-expired) reports from DynamoDB, computes an
estimated calm-status summary, and writes the latest SYSTEM_FORECAST item
into SilentHoursAllies so GET /zones can display it cheaply.

Environment variables:
  REPORTS_TABLE       (default: "SilentHoursReports")
  ALLIES_TABLE        (default: "SilentHoursAllies")
  REPORT_TTL_MINUTES  (default: "60")
  FORECAST_CITY       (default: "Thiruvananthapuram")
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

REPORTS_TABLE_NAME = os.environ.get("REPORTS_TABLE", "SilentHoursReports")
ALLIES_TABLE_NAME = os.environ.get("ALLIES_TABLE", "SilentHoursAllies")
REPORT_TTL_SECONDS = int(os.environ.get("REPORT_TTL_MINUTES", "60")) * 60
FORECAST_CITY = os.environ.get("FORECAST_CITY", "Thiruvananthapuram")
FORECAST_ITEM_ID = "SYSTEM_FORECAST"

dynamodb = boto3.resource("dynamodb")


def _scan_all(table: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {}
    while True:
        result = table.scan(**kwargs)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
        kwargs["ExclusiveStartKey"] = last_key
    return items


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _build_forecast(active_noises: list[float], now_ts: int) -> dict[str, Any]:
    count = len(active_noises)
    quiet_windows = [
        "06:00 - 09:00 (typically calmer morning window)",
        "13:30 - 16:00 (moderate mid-afternoon dip)",
        "22:00 - 06:00 (expected quieter overnight hours)",
    ]

    if count == 0:
        return {
            "ally_id": FORECAST_ITEM_ID,
            "city": FORECAST_CITY,
            "status": "no_live_reports",
            "active_report_count": 0,
            "avg_estimated_noise": None,
            "summary": (
                f"No live community reports in the past {REPORT_TTL_SECONDS // 60} min. "
                "Showing general festive calm-hour guidance (estimate only)."
            ),
            "quiet_windows": quiet_windows,
            "updated_at": now_ts,
            "is_active": False,  # Keeps it out of the Quiet Ally map pins
            "is_estimate": True,
        }

    avg_noise = sum(active_noises) / count
    if avg_noise >= 85:
        status = "high"
        summary = (
            f"Elevated estimated noise across {count} active report(s) "
            f"(avg ~{round(avg_noise)}, uncalibrated). Prefer Quiet Ally spaces."
        )
    elif avg_noise >= 60:
        status = "moderate"
        summary = (
            f"Moderate estimated activity across {count} active report(s) "
            f"(avg ~{round(avg_noise)}, uncalibrated)."
        )
    else:
        status = "calm"
        summary = (
            f"Mostly calm conditions across {count} active report(s) "
            f"(avg ~{round(avg_noise)}, uncalibrated)."
        )

    return {
        "ally_id": FORECAST_ITEM_ID,
        "city": FORECAST_CITY,
        "status": status,
        "active_report_count": count,
        "avg_estimated_noise": Decimal(f"{avg_noise:.1f}"),
        "summary": summary,
        "quiet_windows": quiet_windows,
        "updated_at": now_ts,
        "is_active": False,
        "is_estimate": True,
    }


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    now_ts = int(time.time())
    try:
        reports_table = dynamodb.Table(REPORTS_TABLE_NAME)
        allies_table = dynamodb.Table(ALLIES_TABLE_NAME)

        active_noises: list[float] = []
        for item in _scan_all(reports_table):
            expires_at = _to_int(item.get("expires_at"), 0)
            created_at = _to_int(item.get("created_at"), 0)
            if expires_at <= now_ts or created_at <= 0 or (now_ts - created_at) > REPORT_TTL_SECONDS:
                continue
            raw_noise = item.get("estimated_noise")
            if isinstance(raw_noise, bool) or raw_noise is None:
                continue
            try:
                noise_val = float(raw_noise)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(noise_val) or not (0.0 <= noise_val <= 130.0):
                continue
            active_noises.append(noise_val)

        forecast = _build_forecast(active_noises, now_ts)
        allies_table.put_item(Item=forecast)

        logger.info(
            "Updated forecast: status=%s active_report_count=%s",
            forecast["status"],
            forecast["active_report_count"],
        )
        return {
            "statusCode": 200,
            "body": json.dumps(
                {
                    "ok": True,
                    "status": forecast["status"],
                    "active_report_count": forecast["active_report_count"],
                    "updated_at": now_ts,
                }
            ),
        }
    except ClientError as exc:
        logger.exception("DynamoDB error in forecast_job: %s", exc)
        raise

