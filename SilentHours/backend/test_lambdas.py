"""
Local unit tests for SilentHours AWS Lambda handlers.
Uses Python stdlib unittest + in-memory DynamoDB/SNS mocks (no AWS credentials needed).

Run:
  python backend/test_lambdas.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import time
import datetime
import types
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent


class FakeTable:
    def __init__(self, key_name: str):
        self.key_name = key_name
        self.items: dict[str, dict] = {}
        self.scan_calls = 0
        self.query_calls = 0

    def scan(self, **kwargs):
        self.scan_calls += 1
        return {"Items": list(self.items.values())}

    def query(self, **kwargs):
        self.query_calls += 1
        bucket = kwargs["ExpressionAttributeValues"][":bucket"]
        items = [item for item in self.items.values() if item.get("hour_bucket") == bucket]
        return {"Items": items}

    def get_item(self, Key):
        item = self.items.get(Key[self.key_name])
        return {"Item": dict(item)} if item else {}

    def put_item(self, Item):
        self.items[Item[self.key_name]] = dict(Item)
        return {}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ReturnValues="NONE"):
        pk = Key[self.key_name]
        item = self.items.get(pk, {self.key_name: pk})

        if "ADD request_count :inc" in UpdateExpression:
            item["request_count"] = int(item.get("request_count", 0)) + int(
                ExpressionAttributeValues[":inc"]
            )
            if "expires_at" not in item:
                item["expires_at"] = ExpressionAttributeValues[":ttl"]
        elif "SET is_active = :active" in UpdateExpression:
            item["is_active"] = ExpressionAttributeValues[":active"]
            item["updated_at"] = ExpressionAttributeValues[":ts"]

        self.items[pk] = item
        if ReturnValues == "UPDATED_NEW":
            return {"Attributes": dict(item)}
        return {}


class FakeDynamoDB:
    def __init__(self):
        self.tables = {
            "SilentHoursReports": FakeTable("report_id"),
            "SilentHoursAllies": FakeTable("ally_id"),
            "SilentHoursRateLimits": FakeTable("client_key"),
        }

    def Table(self, name: str):
        return self.tables[name]


class FakeSNS:
    def __init__(self):
        self.published = []

    def publish(self, **kwargs):
        self.published.append(kwargs)
        return {"MessageId": "fake-msg-id"}


def install_fake_boto3(fake_ddb: FakeDynamoDB, fake_sns: FakeSNS):
    botocore_mod = types.ModuleType("botocore")
    exceptions_mod = types.ModuleType("botocore.exceptions")

    class ClientError(Exception):
        pass

    exceptions_mod.ClientError = ClientError
    botocore_mod.exceptions = exceptions_mod

    boto3_mod = types.ModuleType("boto3")
    boto3_mod.resource = lambda service: fake_ddb
    boto3_mod.client = lambda service: fake_sns

    sys.modules["botocore"] = botocore_mod
    sys.modules["botocore.exceptions"] = exceptions_mod
    sys.modules["boto3"] = boto3_mod


def load_module(filename: str, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, BACKEND_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def make_event(method: str, body: dict | None = None, ip: str = "203.0.113.10"):
    ev = {
        "requestContext": {"http": {"method": method, "sourceIp": ip}},
    }
    if body is not None:
        ev["body"] = json.dumps(body)
    return ev


class SilentHoursLambdaTests(unittest.TestCase):
    def setUp(self):
        os.environ["SNS_TOPIC_ARN"] = "arn:aws:sns:ap-south-1:123456789012:SilentHoursAlerts"
        os.environ["RATE_LIMIT_MAX_REQUESTS"] = "3"
        os.environ["RATE_LIMIT_WINDOW_SECONDS"] = "300"
        os.environ["REPORT_TTL_MINUTES"] = "60"
        os.environ["HIGH_NOISE_THRESHOLD"] = "85"

        self.fake_ddb = FakeDynamoDB()
        self.fake_sns = FakeSNS()
        install_fake_boto3(self.fake_ddb, self.fake_sns)

        self.get_zones = load_module("get_zones.py", "sh_get_zones")
        self.post_report = load_module("post_report.py", "sh_post_report")
        self.post_ally_toggle = load_module("post_ally_toggle.py", "sh_post_ally_toggle")
        self.forecast_job = load_module("forecast_job.py", "sh_forecast_job")

    def test_post_report_validation_and_creation(self):
        # Missing coordinates
        res = self.post_report.lambda_handler(make_event("POST", {"estimated_noise": 70}), None)
        self.assertEqual(res["statusCode"], 400)

        # Out-of-range or invalid noise category
        res = self.post_report.lambda_handler(
            make_event("POST", {"lat": 8.5241, "lng": 76.9366, "noise_category": "invalid", "estimated_noise": 250}), None
        )
        self.assertEqual(res["statusCode"], 400)

        # Invalid latitude
        res = self.post_report.lambda_handler(
            make_event("POST", {"lat": 120.0, "lng": 76.9366, "noise_category": "moderate", "estimated_noise": 70}), None
        )
        self.assertEqual(res["statusCode"], 400)

        # Valid report (below threshold -> no SNS alert)
        res = self.post_report.lambda_handler(
            make_event(
                "POST",
                {
                    "lat": 8.5241,
                    "lng": 76.9366,
                    "noise_category": "moderate",
                    "estimated_noise": 68,
                    "note": "Evening drums nearby",
                    "personas": ["pet_safe", "invalid_tag"],
                },
            ),
            None,
        )
        self.assertEqual(res["statusCode"], 201)
        data = json.loads(res["body"])
        self.assertEqual(data["report"]["noise_category"], "moderate")
        self.assertEqual(data["report"]["source"], "live_user")
        self.assertEqual(data["report"]["expires_at"] - data["report"]["created_at"], 3600)
        self.assertNotIn("alert", data)
        self.assertEqual(len(self.fake_sns.published), 0)

    def test_report_submission_remains_available_without_rate_limit_feature(self):
        for i in range(3):
            res = self.post_report.lambda_handler(
                make_event("POST", {"lat": 8.52, "lng": 76.93, "noise_category": "quiet", "estimated_noise": 50}, ip="198.51.100.5"),
                None,
            )
            self.assertEqual(res["statusCode"], 201)

        res4 = self.post_report.lambda_handler(
            make_event("POST", {"lat": 8.52, "lng": 76.93, "noise_category": "quiet", "estimated_noise": 50}, ip="198.51.100.5"),
            None,
        )
        self.assertEqual(res4["statusCode"], 201)

        # Different IP still allowed
        other = self.post_report.lambda_handler(
            make_event("POST", {"lat": 8.52, "lng": 76.93, "noise_category": "quiet", "estimated_noise": 50}, ip="198.51.100.99"),
            None,
        )
        self.assertEqual(other["statusCode"], 201)

    def test_expired_reports_filtered_in_get_zones(self):
        now = int(time.time())
        reports_tbl = self.fake_ddb.tables["SilentHoursReports"]
        # Active report (5 min old)
        reports_tbl.put_item(
            {
                "report_id": "active-1",
                "lat": 8.5241,
                "lng": 76.9366,
                "noise_category": "moderate",
                "source": "live_user",
                "hour_bucket": datetime.datetime.fromtimestamp(now - 300, datetime.timezone.utc).strftime("%Y%m%d%H"),
                "estimated_noise": 72,
                "note": "Active",
                "personas": [],
                "created_at": now - 300,
                "expires_at": now + 3300,
            }
        )
        # Expired report (70 min old, even if DynamoDB TTL hasn't swept it yet)
        reports_tbl.put_item(
            {
                "report_id": "expired-1",
                "lat": 8.5200,
                "lng": 76.9330,
                "noise_category": "loud",
                "source": "live_user",
                "hour_bucket": datetime.datetime.fromtimestamp(now - 4200, datetime.timezone.utc).strftime("%Y%m%d%H"),
                "estimated_noise": 90,
                "note": "Old",
                "personas": [],
                "created_at": now - 4200,
                "expires_at": now - 600,
            }
        )

        res = self.get_zones.lambda_handler(make_event("GET"), None)
        self.assertEqual(res["statusCode"], 200)
        body = json.loads(res["body"])
        ids = [r["report_id"] for r in body["reports"]]
        self.assertEqual(ids, ["active-1"])
        self.assertEqual(body["reports"][0]["source"], "live_user")

    def test_ally_create_never_verified_and_toggle(self):
        # Attempt to spoof verified=True must be ignored
        create = self.post_ally_toggle.lambda_handler(
            make_event(
                "POST",
                {
                    "name": "Calm Corner Library",
                    "lat": 8.5241,
                    "lng": 76.9366,
                    "personas": ["sensory_safe", "senior"],
                    "hours": "09:00-19:00",
                    "verified": True,
                    "alerts_enabled": True,
                    "alert_radius_km": 1.5,
                },
            ),
            None,
        )
        self.assertEqual(create["statusCode"], 201)
        ally = json.loads(create["body"])["ally"]
        self.assertFalse(ally["verified"])
        ally_id = ally["ally_id"]

        # Should appear in GET /zones
        zones = json.loads(self.get_zones.lambda_handler(make_event("GET"), None)["body"])
        self.assertEqual(zones["reports"], [])

        # Toggle off
        toggle = self.post_ally_toggle.lambda_handler(
            make_event("POST", {"ally_id": ally_id, "is_active": False}),
            None,
        )
        self.assertEqual(toggle["statusCode"], 200)
        self.assertFalse(json.loads(toggle["body"])["is_active"])

        # Should no longer appear in GET /zones
        zones_after = json.loads(self.get_zones.lambda_handler(make_event("GET"), None)["body"])
        self.assertEqual(zones_after["reports"], [])

    def test_report_route_does_not_publish_sns(self):
        created = self.post_report.lambda_handler(
            make_event(
                "POST",
                {"lat": 8.5250, "lng": 76.9370, "noise_category": "loud", "estimated_noise": 92, "note": "Firecrackers"},
                ip="203.0.113.2",
            ),
            None,
        )
        self.assertEqual(created["statusCode"], 201)
        self.assertNotIn("alert", json.loads(created["body"]))
        self.assertEqual(len(self.fake_sns.published), 0)

    def test_forecast_job_and_get_zones(self):
        # Empty reports -> no_live_reports
        res0 = self.forecast_job.lambda_handler({}, None)
        self.assertEqual(res0["statusCode"], 200)
        zones0 = json.loads(self.get_zones.lambda_handler(make_event("GET"), None)["body"])
        self.assertEqual(zones0["reports"], [])

        # Add a live high-noise report and rerun forecast
        self.post_report.lambda_handler(
            make_event("POST", {"lat": 8.5241, "lng": 76.9366, "noise_category": "loud", "estimated_noise": 90}),
            None,
        )
        self.forecast_job.lambda_handler({}, None)
        zones1 = json.loads(self.get_zones.lambda_handler(make_event("GET"), None)["body"])
        self.assertEqual(len(zones1["reports"]), 1)
        self.assertEqual(zones1["reports"][0]["source"], "live_user")

    def test_source_is_server_owned_and_expiry_is_exactly_3600(self):
        now = int(time.time())
        result = self.post_report.lambda_handler(
            make_event(
                "POST",
                {
                    "lat": 8.5241,
                    "lng": 76.9366,
                    "noise_category": "moderate",
                    "source": "demo",
                },
            ),
            None,
        )
        self.assertEqual(result["statusCode"], 201)
        body = json.loads(result["body"])
        report = body["report"]
        self.assertEqual(report["source"], "live_user")
        self.assertGreaterEqual(report["created_at"], now)
        self.assertEqual(report["expires_at"] - report["created_at"], 3600)

    def test_get_zones_uses_hourly_queries_bounding_box_and_no_scans(self):
        now = int(time.time())
        bucket = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y%m%d%H")
        table = self.fake_ddb.tables["SilentHoursReports"]
        table.put_item({
            "report_id": "inside-bbox",
            "hour_bucket": bucket,
            "lat": 8.525,
            "lng": 76.937,
            "noise_category": "moderate",
            "source": "live_user",
            "created_at": now - 60,
            "expires_at": now + 3540,
        })
        table.put_item({
            "report_id": "outside-bbox",
            "hour_bucket": bucket,
            "lat": 9.000,
            "lng": 77.000,
            "noise_category": "quiet",
            "source": "live_user",
            "created_at": now - 30,
            "expires_at": now + 3570,
        })

        event = make_event("GET")
        event["queryStringParameters"] = {
            "min_lat": "8.520",
            "max_lat": "8.530",
            "min_lng": "76.930",
            "max_lng": "76.940",
        }
        result = self.get_zones.lambda_handler(event, None)
        self.assertEqual(result["statusCode"], 200)
        reports = json.loads(result["body"])["reports"]
        self.assertEqual([report["report_id"] for report in reports], ["inside-bbox"])
        self.assertGreater(table.query_calls, 0)
        self.assertEqual(table.scan_calls, 0)

    def test_options_cors_preflight(self):
        for mod in (self.get_zones, self.post_report, self.post_ally_toggle):
            res = mod.lambda_handler(make_event("OPTIONS"), None)
            self.assertEqual(res["statusCode"], 200)
            self.assertIn("Access-Control-Allow-Origin", res["headers"])

    def test_strict_validation_edge_cases(self):
        # Boolean coordinates / noise rejected
        self.assertEqual(
            self.post_report.lambda_handler(
                make_event("POST", {"lat": True, "lng": 76.93, "estimated_noise": 50}), None
            )["statusCode"],
            400,
        )
        self.assertEqual(
            self.post_report.lambda_handler(
                make_event("POST", {"lat": 8.52, "lng": 76.93, "estimated_noise": False}), None
            )["statusCode"],
            400,
        )
        # Non-finite noise / non-string note rejected
        self.assertEqual(
            self.post_report.lambda_handler(
                make_event("POST", {"lat": 8.52, "lng": 76.93, "estimated_noise": float("nan")}), None
            )["statusCode"],
            400,
        )
        self.assertEqual(
            self.post_report.lambda_handler(
                make_event("POST", {"lat": 8.52, "lng": 76.93, "estimated_noise": 50, "note": ["bad"]}), None
            )["statusCode"],
            400,
        )
        # Invalid base64 body returns 400 (not 500)
        bad_b64 = {"requestContext": {"http": {"method": "POST", "sourceIp": "198.51.100.7"}}, "body": "!!!bad!!!", "isBase64Encoded": True}
        self.assertEqual(self.post_report.lambda_handler(bad_b64, None)["statusCode"], 400)
        self.assertEqual(self.post_ally_toggle.lambda_handler(bad_b64, None)["statusCode"], 400)

        # String "false" for is_active rejected on ally create
        self.assertEqual(
            self.post_ally_toggle.lambda_handler(
                make_event(
                    "POST",
                    {
                        "name": "Bad Bool Ally",
                        "lat": 8.52,
                        "lng": 76.93,
                        "personas": ["senior"],
                        "is_active": "false",
                    },
                ),
                None,
            )["statusCode"],
            400,
        )

    def test_corrupted_records_skipped_safely(self):
        now = int(time.time())
        reports_tbl = self.fake_ddb.tables["SilentHoursReports"]
        reports_tbl.put_item(
            {
                "report_id": "corrupt-1",
                "lat": "not-a-number",
                "lng": 76.93,
                "source": "live_user",
                "hour_bucket": datetime.datetime.fromtimestamp(now - 60, datetime.timezone.utc).strftime("%Y%m%d%H"),
                "noise_category": "loud",
                "estimated_noise": 999,
                "created_at": now - 60,
                "expires_at": now + 3540,
            }
        )
        reports_tbl.put_item(
            {
                "report_id": "valid-1",
                "lat": 8.5241,
                "lng": 76.9366,
                "source": "live_user",
                "hour_bucket": datetime.datetime.fromtimestamp(now - 60, datetime.timezone.utc).strftime("%Y%m%d%H"),
                "noise_category": "quiet",
                "estimated_noise": 45,
                "note": "Calm",
                "personas": ["senior"],
                "created_at": now - 60,
                "expires_at": now + 3540,
            }
        )
        zones = json.loads(self.get_zones.lambda_handler(make_event("GET"), None)["body"])
        self.assertEqual([r["report_id"] for r in zones["reports"]], ["valid-1"])

        zones2 = json.loads(self.get_zones.lambda_handler(make_event("GET"), None)["body"])
        self.assertEqual([r["report_id"] for r in zones2["reports"]], ["valid-1"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

