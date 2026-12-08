from datetime import timedelta

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.memory import MemoryArchive, MemoryCache, MemoryStore
from app.service import TwinService, UnknownVehicle
from app.timeutil import dump_ts, parse_ts
import pytest


def reading(**overrides):
    base = {
        "vehicle_id": "VT-101",
        "timestamp": "2026-12-08T12:00:00.000Z",
        "speed_kmh": 48.2,
        "engine_temp_c": 86,
        "battery_voltage": 14.1,
        "fuel_level_pct": 64,
        "rpm": 2100,
        "brake_status": False,
        "odometer_km": 1200,
    }
    base.update(overrides)
    return base


def service():
    settings = Settings(alert_cooldown_seconds=30, health_window_seconds=180)
    twin = TwinService(settings, MemoryStore(), MemoryCache(), MemoryArchive())
    return twin


def test_ingest_stores_history_archive_and_snapshot():
    twin = service()
    published = []
    result = twin.ingest([reading()], published.append)
    assert result["accepted"] == 1
    assert result["archive_key"].startswith("raw/")
    assert twin.history("VT-101", 10)[0]["speed_kmh"] == 48.2
    assert published[0]["snapshot"]["name"] == "Apex Sedan"
    assert twin.cache.recent_archive() == [result["archive_key"]]


def test_cooldown_keeps_health_without_repeating_the_alert():
    twin = service()
    first = twin.ingest([reading(engine_temp_c=120)], lambda event: None)
    assert len(first["alerts"]) == 1
    later = dump_ts(parse_ts("2026-12-08T12:00:00.000Z") + timedelta(seconds=5))
    second = twin.ingest([reading(engine_temp_c=121, timestamp=later)], lambda event: None)
    assert second["alerts"] == []
    assert twin.cache.get_latest("VT-101")["health_score"] < 90
    cooled = dump_ts(parse_ts("2026-12-08T12:00:00.000Z") + timedelta(seconds=31))
    third = twin.ingest([reading(engine_temp_c=121, timestamp=cooled)], lambda event: None)
    assert len(third["alerts"]) == 1


def test_unknown_vehicle_is_rejected():
    twin = service()
    with pytest.raises(UnknownVehicle):
        twin.ingest([reading(vehicle_id="NOPE")], lambda event: None)


def test_api_fleet_history_and_live_socket():
    app = create_app()
    with TestClient(app) as client:
        assert client.get("/health").json()["store"] == "memory"
        empty = client.post("/api/telemetry", json={"readings": []})
        assert empty.status_code == 422
        with client.websocket_connect("/ws") as socket:
            snapshot = socket.receive_json()
            assert snapshot["type"] == "snapshot"
            assert len(snapshot["vehicles"]) == 4
            posted = client.post("/api/telemetry", json={"readings": [reading(engine_temp_c=116)]})
            assert posted.status_code == 202
            assert posted.json()["alerts"][0]["code"] == "engine_temp_high"
            live = socket.receive_json()
            assert live["type"] == "telemetry"
            assert live["snapshot"]["health_score"] < 100
        fleet = client.get("/api/vehicles").json()["vehicles"]
        apex = next(vehicle for vehicle in fleet if vehicle["vehicle_id"] == "VT-101")
        assert apex["latest"]["engine_temp_c"] == 116
        history = client.get("/api/vehicles/VT-101/history").json()["readings"]
        assert len(history) == 1
        alerts = client.get("/api/alerts").json()["alerts"]
        assert alerts[0]["vehicle_id"] == "VT-101"
        assert client.get("/api/archive").json()["objects"]
        missing = client.post("/api/telemetry", json={"readings": [reading(vehicle_id="NOPE")]})
        assert missing.status_code == 422
