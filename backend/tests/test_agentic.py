import asyncio

from fastapi.testclient import TestClient

from app.agentic import FleetAgents, engine
from app.main import create_app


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


def test_monitor_uses_powertrain_labels_for_existing_flags():
    agents = FleetAgents()
    ev_monitored = agents.monitor({
        "vehicles": [vehicle("VT-318", "ev", flags={"engine_temp_c": "warning", "battery_voltage": "critical"})]
    })["monitored"][0]
    messages = " ".join(issue["message"] for issue in ev_monitored["issues"])
    assert "Inverter temperature" in messages
    assert "EV pack voltage" in messages
    assert "engine_temp_c" not in messages
    assert "battery_voltage" not in messages


def test_diagnose_includes_high_rpm_cause():
    agents = FleetAgents()
    monitored = agents.monitor({"vehicles": [vehicle(rpm=6200)]})["monitored"][0]
    diagnosis = agents.diagnose({"monitored": [monitored]})["diagnoses"][0]
    assert any("engine load" in cause.lower() for cause in diagnosis["likely_causes"])


def test_agentic_api_and_deterministic_chat_workflow(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    engine.last_analysis = None
    engine.tickets.clear()

    app = create_app()
    with TestClient(app) as client:
        status = client.get("/api/agentic/status")
        assert status.status_code == 200
        assert status.json()["agents"] == 5

        early_chat = client.post("/api/agentic/chat", json={"question": "Any issues?"})
        assert "Run fleet analysis first" in early_chat.json()["answer"]

        client.post("/api/telemetry", json={"readings": [{
            "vehicle_id": "VT-318",
            "timestamp": "2026-12-08T12:00:00.000Z",
            "speed_kmh": 60,
            "engine_temp_c": 42,
            "battery_voltage": 310,
            "fuel_level_pct": 55,
            "rpm": 3500,
            "brake_status": False,
            "odometer_km": 9400,
        }]})

        analysis = client.post("/api/agentic/analyze")
        assert analysis.status_code == 200
        body = analysis.json()
        assert body["fleet_summary"]["highest_priority_vehicle"] == "VT-318"

        ev_answer = client.post("/api/agentic/chat", json={"question": "How is VT-318?"}).json()["answer"]
        assert "VT-318" in ev_answer
        assert "critical" in ev_answer

        bad_ticket = client.post("/api/agentic/tickets", json={
            "vehicle_id": "UNKNOWN",
            "title": "Invalid ticket",
            "description": "Should be rejected by API.",
            "priority": "high",
        })
        assert bad_ticket.status_code == 404

        created = client.post("/api/agentic/tickets", json={
            "vehicle_id": "VT-318",
            "title": "Inspect pack voltage",
            "description": "Verify pack cells and inverter connections.",
            "priority": "critical",
        })
        assert created.status_code == 201
        ticket_id = created.json()["ticket_id"]

        ticket_chat = client.post("/api/agentic/chat", json={"question": "How many tickets are pending?"}).json()["answer"]
        assert "1 pending approval" in ticket_chat

        approved = client.post(f"/api/agentic/tickets/{ticket_id}/approve")
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved_by_manager"
        approved_at = approved.json()["approved_at"]

        approved_again = client.post(f"/api/agentic/tickets/{ticket_id}/approve")
        assert approved_again.status_code == 200
        assert approved_again.json()["approved_at"] == approved_at

        missing = client.post("/api/agentic/tickets/MT-MISSING/approve")
        assert missing.status_code == 404
        assert len(client.get("/api/agentic/tickets").json()["tickets"]) == 1
