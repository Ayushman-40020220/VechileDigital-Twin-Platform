from collections import defaultdict


class MemoryStore:
    def __init__(self):
        self.telemetry = defaultdict(list)
        self.alerts = defaultdict(list)

    def ensure(self) -> None:
        return None

    def put_telemetry(self, item: dict) -> None:
        rows = self.telemetry[item["vehicle_id"]]
        self.telemetry[item["vehicle_id"]] = [
            row for row in rows if row["timestamp"] != item["timestamp"]
        ]
        self.telemetry[item["vehicle_id"]].append(item)

    def recent(self, vehicle_id: str, limit: int) -> list[dict]:
        rows = sorted(self.telemetry[vehicle_id], key=lambda row: row["timestamp"])
        return rows[-limit:]

    def latest(self, vehicle_id: str) -> dict | None:
        rows = self.recent(vehicle_id, 1)
        return rows[-1] if rows else None

    def put_alert(self, alert: dict) -> None:
        self.alerts[alert["vehicle_id"]].append(alert)

    def recent_alerts(self, vehicle_id: str, limit: int) -> list[dict]:
        rows = sorted(self.alerts[vehicle_id], key=lambda row: row["timestamp"], reverse=True)
        return rows[:limit]

    def list_alerts(self, limit: int, vehicle_id: str | None = None) -> list[dict]:
        if vehicle_id:
            rows = list(self.alerts[vehicle_id])
        else:
            rows = [alert for bucket in self.alerts.values() for alert in bucket]
        rows.sort(key=lambda row: row["timestamp"], reverse=True)
        return rows[:limit]


class MemoryCache:
    uses_redis = False

    def __init__(self):
        self.latest = {}
        self.archive_keys = []

    def ping(self) -> None:
        return None

    def set_latest(self, vehicle_id: str, snapshot: dict) -> None:
        self.latest[vehicle_id] = snapshot

    def get_latest(self, vehicle_id: str) -> dict | None:
        return self.latest.get(vehicle_id)

    def remember_archive(self, key: str) -> None:
        self.archive_keys.insert(0, key)
        del self.archive_keys[20:]

    def recent_archive(self) -> list[str]:
        return list(self.archive_keys)


class MemoryArchive:
    def __init__(self):
        self.objects = {}

    def ensure(self) -> None:
        return None

    def put_batch(self, readings: list[dict], alerts: list[dict]) -> str | None:
        if not readings:
            return None
        key = f"raw/{readings[-1]['timestamp']}-{len(self.objects) + 1}.json"
        self.objects[key] = {"readings": readings, "alerts": alerts}
        return key
