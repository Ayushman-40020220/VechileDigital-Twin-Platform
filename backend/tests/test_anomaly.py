from datetime import datetime, timezone

from app.anomaly import detect, health_and_flags


def reading(**overrides):
    base = {
        "vehicle_id": "VT-101",
        "timestamp": "2026-12-08T12:00:00.000Z",
        "speed_kmh": 48,
        "engine_temp_c": 86,
        "battery_voltage": 14.1,
        "fuel_level_pct": 64,
        "rpm": 2100,
        "brake_status": False,
        "odometer_km": 1200,
    }
    base.update(overrides)
    return base


def flat_history(temp=80.0, volts=14.1, count=20):
    return [reading(engine_temp_c=temp, battery_voltage=volts, timestamp=f"2026-12-08T11:00:{index:02d}.000Z") for index in range(count)]


def codes(powertrain, sample, history=None):
    return [alert["code"] for alert in detect(powertrain, sample, history or [])]


def test_ice_temperature_thresholds():
    assert codes("ice", reading(engine_temp_c=104)) == []
    warning = detect("ice", reading(engine_temp_c=105))
    assert warning[0]["severity"] == "warning"
    assert warning[0]["code"] == "engine_temp_high"
    critical = detect("ice", reading(engine_temp_c=115))
    assert critical[0]["severity"] == "critical"


def test_voltage_limits_follow_powertrain():
    assert codes("ice", reading(battery_voltage=12.3)) == []
    assert codes("ice", reading(battery_voltage=12.2)) == ["battery_voltage_low"]
    assert detect("ice", reading(battery_voltage=11.6))[0]["severity"] == "critical"
    assert codes("ev", reading(vehicle_id="VT-318", battery_voltage=360, engine_temp_c=40)) == []
    assert detect("ev", reading(vehicle_id="VT-318", battery_voltage=320, engine_temp_c=40))[0]["severity"] == "critical"
    assert "Pack voltage" in detect("ev", reading(vehicle_id="VT-318", battery_voltage=320, engine_temp_c=40))[0]["message"]


def test_fuel_and_state_of_charge_names():
    ice = detect("ice", reading(fuel_level_pct=8))
    assert ice[0]["code"] == "fuel_low"
    assert ice[0]["message"].startswith("Fuel level")
    ev = detect("ev", reading(vehicle_id="VT-318", fuel_level_pct=15, engine_temp_c=40, battery_voltage=390))
    assert ev[0]["message"].startswith("State of charge")


def test_flat_signal_spike_is_anomaly_without_threshold():
    history = flat_history()
    alerts = detect("ice", reading(engine_temp_c=90), history)
    assert [alert["code"] for alert in alerts] == ["engine_temp_anomaly"]


def test_short_history_skips_anomaly_detector():
    assert codes("ice", reading(engine_temp_c=90), flat_history(count=10)) == []


def test_threshold_suppresses_duplicate_anomaly_code():
    alerts = detect("ice", reading(engine_temp_c=120), flat_history(temp=86))
    assert [alert["code"] for alert in alerts] == ["engine_temp_high"]


def test_health_uses_one_penalty_per_metric_and_decays():
    now = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    fresh = {
        "metric": "engine_temp_c",
        "severity": "critical",
        "timestamp": "2026-12-08T12:00:00.000Z",
    }
    score, flags = health_and_flags([fresh], now, 180)
    assert score == 72
    assert flags["engine_temp_c"] == "critical"

    aged = dict(fresh, timestamp="2026-12-08T11:58:00.000Z")
    older_score, _ = health_and_flags([aged], now, 180)
    assert older_score > score

    expired = dict(fresh, timestamp="2026-12-08T11:50:00.000Z")
    clear, empty = health_and_flags([expired], now, 180)
    assert clear == 100
    assert empty == {}
