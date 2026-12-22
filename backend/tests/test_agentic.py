import asyncio

from app.agentic import FleetAgents


def vehicle(vehicle_id="VT-101", powertrain="ice", **latest):
    defaults = {
        "speed_kmh": 48,
        "engine_temp_c": 86 if powertrain == "ice" else 40,
        "battery_voltage": 14.1 if powertrain == "ice" else 390,
        "fuel_level_pct": 64,
        "rpm": 2100,
        "health_score": 96,
        "flags": {},
    }
    defaults.update(latest)
    return {
        "vehicle_id": vehicle_id,
        "name": "Test vehicle",
        "model": "Test model",
        "powertrain": powertrain,
        "latest": defaults,
    }


def test_ice_critical_temperature_creates_evidence_and_recommendation():
    agents = FleetAgents()
    monitored = agents.monitor({"vehicles": [vehicle(engine_temp_c=116)]})["monitored"][0]
    assert monitored["status"] == "critical"
    assert monitored["issues"][0]["metric"] == "engine_temp_c"

    diagnosis = agents.diagnose({"monitored": [monitored]})["diagnoses"][0]
    assert any("cooling" in cause.lower() for cause in diagnosis["likely_causes"])

    recommendations = agents.maintain({
        "monitored": [monitored],
        "diagnoses": [diagnosis],
    })["recommendations"]
    assert recommendations[0]["requires_human_approval"] is True
    assert recommendations[0]["priority"] == "critical"


def test_ev_uses_pack_voltage_and_inverter_thresholds():
    agents = FleetAgents()
    monitored = agents.monitor({
        "vehicles": [vehicle("VT-318", "ev", battery_voltage=315, engine_temp_c=78)]
    })["monitored"][0]
    metrics = {issue["metric"] for issue in monitored["issues"]}
    assert monitored["status"] == "critical"
    assert "battery_voltage" in metrics
    assert "engine_temp_c" in metrics
    assert all(issue["severity"] == "critical" for issue in monitored["issues"])


def test_healthy_fleet_has_no_maintenance_recommendations():
    agents = FleetAgents()
    monitored_state = agents.monitor({"vehicles": [vehicle()]})
    diagnosis_state = agents.diagnose(monitored_state)
    maintenance_state = agents.maintain({
        **monitored_state,
        **diagnosis_state,
    })
    assert monitored_state["monitored"][0]["status"] == "healthy"
    assert maintenance_state["recommendations"] == []


def test_full_langgraph_workflow_runs_all_five_agents_without_llm(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    agents = FleetAgents()
    result = asyncio.run(agents.analyze([
        vehicle("VT-101", engine_temp_c=118),
        vehicle("VT-204"),
        vehicle("VT-318", "ev", battery_voltage=315),
    ]))
    assert result["vehicle_count"] == 3
    assert result["fleet_summary"] == {
        "total": 3,
        "critical": 2,
        "warning": 0,
        "healthy": 1,
        "highest_priority_vehicle": "VT-101",
    }
    assert len(result["agent_trace"]) == 5
    assert result["llm_enabled"] is False
    assert result["recommendations"]


def test_monitor_handles_missing_and_non_numeric_telemetry():
    agents = FleetAgents()
    result = agents.monitor({"vehicles": [{
        "vehicle_id": "VT-UNKNOWN",
        "latest": {"engine_temp_c": "not-a-number", "battery_voltage": None},
    }]})
    assert result["monitored"][0]["status"] == "healthy"
