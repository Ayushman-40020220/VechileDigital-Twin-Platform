"""Drive-cycle simulator for the registered twin fleet.

The script pulls the vehicle catalog from the API, replays one minute of
history, then streams one sample per vehicle each second. A few faults are
intentional so the dashboard has alerts as soon as it opens.
"""

import json
import os
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API_BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000")
INTERVAL = float(os.environ.get("TELEMETRY_INTERVAL", "1"))
BACKFILL = int(os.environ.get("BACKFILL_SECONDS", "60"))


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class SimVehicle:
    def __init__(self, meta: dict):
        self.meta = meta
        self.rng = random.Random(meta["vehicle_id"])
        self.tick = 0
        self.speed = 42.0
        self.target_speed = 70.0
        self.brake = False
        self.rpm = 1800.0
        identity = meta["vehicle_id"]
        if meta["powertrain"] == "ev":
            self.temp = 36.0
            self.voltage = 392.0
            self.fuel = 76.0
        else:
            self.temp = 86.0
            self.voltage = 14.2
            self.fuel = {"VT-101": 67.0, "VT-204": 54.0, "VT-427": 10.5}[identity]
        self.odometer = {"VT-101": 18420.0, "VT-204": 40211.0, "VT-318": 9330.0, "VT-427": 128440.0}[identity]

    def step(self, timestamp: str) -> dict:
        self.tick += 1
        kind = self.meta["powertrain"]
        identity = self.meta["vehicle_id"]
        if self.tick % 15 == 0:
            self.target_speed = self.rng.uniform(12, 108)
        if self.target_speed + 6 < self.speed:
            self.brake = True
            self.speed -= 3.2
        else:
            self.brake = False
            if abs(self.speed - self.target_speed) >= 1.5:
                self.speed += 2.4 if self.target_speed > self.speed else -1.2
        self.speed = clamp(self.speed + self.rng.uniform(-0.25, 0.25), 0, 150)

        if kind == "ice":
            idle = 650 if identity == "VT-427" else 750
            self.rpm = idle + self.speed * (32 if identity == "VT-427" else 27)
            target_temp = 86 if identity == "VT-101" else 84 + self.speed * 0.08
            self.temp += (target_temp - self.temp) * 0.15
            self.voltage = (14.15 if self.speed > 5 else 13.75) + self.rng.uniform(-0.04, 0.04)
            burn = 0.03 if identity == "VT-427" else 0.006 + self.speed * 0.00025
        else:
            self.rpm = 200 + self.speed * 55
            self.temp += ((34 + self.speed * 0.06) - self.temp) * 0.12
            self.voltage = 392 - self.speed * 0.03 + self.rng.uniform(-0.4, 0.4)
            burn = 0.01 + self.speed * 0.0003

        self.fuel = clamp(self.fuel - burn, 0, 100)
        self.odometer += self.speed / 3600

        phase = self.tick % 90
        if identity == "VT-204" and 20 <= phase <= 48:
            self.temp = 106 + (phase - 20) * 0.55
            self.brake = False
        if identity == "VT-318" and 30 <= (self.tick % 75) <= 40:
            self.voltage = 316
        if identity == "VT-101" and phase == 10:
            self.temp = 97

        return {
            "vehicle_id": identity,
            "timestamp": timestamp,
            "speed_kmh": round(self.speed, 1),
            "engine_temp_c": round(self.temp, 1),
            "battery_voltage": round(self.voltage, 1),
            "fuel_level_pct": round(self.fuel, 1),
            "rpm": int(self.rpm),
            "brake_status": bool(self.brake),
            "odometer_km": round(self.odometer, 1),
        }


def fetch_catalog(base: str) -> list[dict]:
    url = base.rstrip("/") + "/api/vehicles"
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                vehicles = json.load(response)["vehicles"]
            if vehicles:
                print(f"catalog: {', '.join(vehicle['vehicle_id'] for vehicle in vehicles)}", flush=True)
                return vehicles
        except Exception as exc:
            print(f"waiting for api: {exc}", flush=True)
            time.sleep(2)


def post_readings(base: str, readings: list[dict]) -> dict:
    url = base.rstrip("/") + "/api/telemetry"
    payload = json.dumps({"readings": readings}).encode()
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"{exc.code} {detail}") from exc


def send(base: str, readings: list[dict]) -> dict:
    delay = 1
    for attempt in range(8):
        try:
            return post_readings(base, readings)
        except Exception as exc:
            print(f"ingest failed ({attempt + 1}): {exc}", flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 8)
    return {"alerts": []}


def flush(base: str, batch: list[dict]) -> None:
    while batch:
        chunk = batch[:40]
        del batch[:40]
        result = send(base, chunk)
        if result.get("alerts"):
            print(f"backfill alerts: {len(result['alerts'])}", flush=True)


def main() -> None:
    catalog = fetch_catalog(API_BASE)
    fleet = [SimVehicle(vehicle) for vehicle in catalog]
    origin = datetime.now(timezone.utc) - timedelta(seconds=BACKFILL)
    pending = []
    for index in range(BACKFILL):
        stamp = iso(origin + timedelta(seconds=index))
        for vehicle in fleet:
            pending.append(vehicle.step(stamp))
    print(f"backfilling {len(pending)} samples", flush=True)
    flush(API_BASE, pending)

    while True:
        stamp = iso(datetime.now(timezone.utc))
        readings = [vehicle.step(stamp) for vehicle in fleet]
        result = send(API_BASE, readings)
        alerts = result.get("alerts") or []
        summary = ", ".join(f"{item['vehicle_id']} {item['speed_kmh']} km/h" for item in readings)
        if alerts:
            summary += " | " + "; ".join(alert["message"] for alert in alerts)
        print(summary, flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
