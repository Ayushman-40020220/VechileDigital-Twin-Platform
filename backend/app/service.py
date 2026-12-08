import logging
from datetime import datetime, timezone

from app.anomaly import detect, health_and_flags
from app.catalog import CATALOG, by_id
from app.timeutil import parse_ts

logger = logging.getLogger("twin.service")


class UnknownVehicle(Exception):
    def __init__(self, vehicle_id: str):
        super().__init__(f"Unknown vehicle '{vehicle_id}'. Register it in the vehicle catalog.")
        self.vehicle_id = vehicle_id


def build_snapshot(meta: dict, reading: dict, health: int, flags: dict) -> dict:
    return {
        "vehicle_id": meta["vehicle_id"],
        "name": meta["name"],
        "model": meta["model"],
        "powertrain": meta["powertrain"],
        "timestamp": reading["timestamp"],
        "speed_kmh": reading["speed_kmh"],
        "engine_temp_c": reading["engine_temp_c"],
        "battery_voltage": reading["battery_voltage"],
        "fuel_level_pct": reading["fuel_level_pct"],
        "rpm": reading["rpm"],
        "brake_status": reading["brake_status"],
        "odometer_km": reading["odometer_km"],
        "health_score": health,
        "flags": flags,
    }


class TwinService:
    def __init__(self, settings, store, cache, archive):
        self.settings = settings
        self.store = store
        self.cache = cache
        self.archive = archive
        self.archive_ok = True

    def ingest(self, readings: list[dict], publish) -> dict:
        stored = []
        created = []
        events = []
        for sample in readings:
            meta = by_id(sample["vehicle_id"])
            if meta is None:
                raise UnknownVehicle(sample["vehicle_id"])
            now = parse_ts(sample["timestamp"])
            prior = [
                row
                for row in self.store.recent(sample["vehicle_id"], 40)
                if row["timestamp"] < sample["timestamp"]
            ][-30:]
            candidates = detect(meta["powertrain"], sample, prior)
            existing = self.store.recent_alerts(sample["vehicle_id"], 20)
            alerts = self._suppress(candidates, existing, now)
            for alert in alerts:
                self.store.put_alert(alert)
                logger.warning("%s %s %s", alert["vehicle_id"], alert["code"], alert["message"])
            recent = self.store.recent_alerts(sample["vehicle_id"], 20)
            health, flags = health_and_flags(recent, now, self.settings.health_window_seconds)
            item = {**sample, "health_score": health}
            self.store.put_telemetry(item)
            snapshot = build_snapshot(meta, item, health, flags)
            self.cache.set_latest(sample["vehicle_id"], snapshot)
            stored.append(item)
            created.extend(alerts)
            events.append({"type": "telemetry", "snapshot": snapshot, "alerts": alerts})

        archive_key = None
        try:
            archive_key = self.archive.put_batch(stored, created)
            if archive_key:
                self.cache.remember_archive(archive_key)
            self.archive_ok = True
        except Exception:
            self.archive_ok = False
            logger.exception("raw archive write failed")

        for event in events:
            try:
                publish(event)
            except Exception:
                logger.exception("live publish failed")

        return {"accepted": len(stored), "alerts": created, "archive_key": archive_key}

    def fleet(self) -> list[dict]:
        now = datetime.now(timezone.utc)
        vehicles = []
        for meta in CATALOG:
            vehicles.append(
                {
                    "vehicle_id": meta["vehicle_id"],
                    "name": meta["name"],
                    "model": meta["model"],
                    "powertrain": meta["powertrain"],
                    "latest": self._snapshot_for(meta, now),
                }
            )
        return vehicles

    def vehicle(self, vehicle_id: str) -> dict:
        meta = by_id(vehicle_id)
        if meta is None:
            raise UnknownVehicle(vehicle_id)
        now = datetime.now(timezone.utc)
        return {
            "vehicle_id": meta["vehicle_id"],
            "name": meta["name"],
            "model": meta["model"],
            "powertrain": meta["powertrain"],
            "latest": self._snapshot_for(meta, now),
        }

    def history(self, vehicle_id: str, limit: int) -> list[dict]:
        if by_id(vehicle_id) is None:
            raise UnknownVehicle(vehicle_id)
        return self.store.recent(vehicle_id, limit)

    def alerts(self, limit: int, vehicle_id: str | None = None) -> list[dict]:
        if vehicle_id and by_id(vehicle_id) is None:
            raise UnknownVehicle(vehicle_id)
        return self.store.list_alerts(limit, vehicle_id)

    def _snapshot_for(self, meta: dict, now: datetime):
        reading = self.cache.get_latest(meta["vehicle_id"]) or self.store.latest(meta["vehicle_id"])
        if reading is None:
            return None
        recent = self.store.recent_alerts(meta["vehicle_id"], 20)
        health, flags = health_and_flags(recent, now, self.settings.health_window_seconds)
        return build_snapshot(meta, reading, health, flags)

    def _suppress(self, candidates: list[dict], existing: list[dict], now: datetime) -> list[dict]:
        kept = []
        for alert in candidates:
            previous = next((item for item in existing if item["code"] == alert["code"]), None)
            if previous is not None:
                age = (now - parse_ts(previous["timestamp"])).total_seconds()
                if 0 <= age < self.settings.alert_cooldown_seconds:
                    continue
            kept.append(alert)
        return kept
