import boto3
import fakeredis
from moto import mock_aws

from app.aws_store import DynamoStore, RedisCache, S3Archive
from app.serialize import from_ddb, to_ddb


def test_decimal_roundtrip_preserves_bools_and_floats():
    stored = to_ddb({"brake_status": True, "speed_kmh": 48.5, "rpm": 2100, "note": "ok"})
    assert stored["brake_status"] is True
    restored = from_ddb(stored)
    assert restored == {"brake_status": True, "speed_kmh": 48.5, "rpm": 2100, "note": "ok"}


@mock_aws
def test_dynamodb_and_s3_roundtrip():
    resource = boto3.resource("dynamodb", region_name="us-east-1")
    store = DynamoStore(resource, "vehicle_telemetry", "vehicle_alerts")
    store.ensure()
    store.put_telemetry(
        {
            "vehicle_id": "VT-101",
            "timestamp": "2026-12-08T12:00:00.000Z",
            "speed_kmh": 44.5,
            "engine_temp_c": 90,
            "battery_voltage": 14.0,
            "fuel_level_pct": 50,
            "rpm": 1800,
            "brake_status": False,
            "odometer_km": 10,
            "health_score": 100,
        }
    )
    store.put_alert(
        {
            "vehicle_id": "VT-101",
            "alert_id": "abc123",
            "timestamp": "2026-12-08T12:00:01.000Z",
            "severity": "warning",
            "code": "fuel_low",
            "metric": "fuel_level_pct",
            "value": 10,
            "message": "Fuel level is 10.0%, below the 12% warning limit.",
        }
    )
    latest = store.latest("VT-101")
    assert latest["speed_kmh"] == 44.5
    assert "sk" not in latest
    assert store.recent_alerts("VT-101", 5)[0]["code"] == "fuel_low"
    assert store.list_alerts(5)[0]["vehicle_id"] == "VT-101"

    s3 = boto3.client("s3", region_name="us-east-1")
    archive = S3Archive(s3, "vehicle-telemetry", "us-east-1")
    archive.ensure()
    key = archive.put_batch([latest], [])
    body = s3.get_object(Bucket="vehicle-telemetry", Key=key)["Body"].read()
    assert b"VT-101" in body


def test_redis_cache_latest_and_archive_list():
    cache = RedisCache(fakeredis.FakeRedis(decode_responses=True))
    cache.ping()
    cache.set_latest("VT-204", {"speed_kmh": 12})
    assert cache.get_latest("VT-204")["speed_kmh"] == 12
    cache.remember_archive("raw/b.json")
    cache.remember_archive("raw/a.json")
    assert cache.recent_archive() == ["raw/a.json", "raw/b.json"]
    cache.publish('{"type":"telemetry"}')
