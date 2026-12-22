import uuid
from datetime import datetime

from app.timeutil import parse_ts

LIMITS = {
    "ice": {
        "temp_warn": 105,
        "temp_crit": 115,
        "volt_warn": 12.2,
        "volt_crit": 11.6,
        "fuel_warn": 12,
        "fuel_crit": 8,
    },
    "ev": {
        "temp_warn": 65,
        "temp_crit": 75,
        "volt_warn": 350,
        "volt_crit": 320,
        "fuel_warn": 15,
        "fuel_crit": 8,
    },
}

NAMES = {
    "ice": {
        "temp": "Engine temperature",
        "volts": "Battery voltage",
        "fuel": "Fuel level",
    },
    "ev": {
        "temp": "Inverter temperature",
        "volts": "Pack voltage",
        "fuel": "State of charge",
    },
}


def detect(powertrain: str, sample: dict, history: list[dict] | None = None) -> list[dict]:
    """Domain thresholds plus a rolling deviation check on temperature and voltage.

    ``history`` is optional so callers evaluating a first reading can still use
    the domain-specific threshold checks without supplying an empty list.
    """
    history = history or []
    limits = LIMITS[powertrain]
    names = NAMES[powertrain]
    alerts: list[dict] = []

    def add(severity: str, code: str, metric: str, value: float, message: str) -> None:
        alerts.append(
            {
                "alert_id": uuid.uuid4().hex[:12],
                "vehicle_id": sample["vehicle_id"],
                "timestamp": sample["timestamp"],
                "severity": severity,
                "code": code,
                "metric": metric,
                "value": round(float(value), 3),
                "message": message,
            }
        )

    temp = float(sample["engine_temp_c"])
    volts = float(sample["battery_voltage"])
    fuel = float(sample["fuel_level_pct"])

    if temp >= limits["temp_crit"]:
        add(
            "critical",
            "engine_temp_high",
            "engine_temp_c",
            temp,
            f"{names['temp']} is {temp:.1f} C, above the {limits['temp_crit']:.0f} C critical limit.",
        )
    elif temp >= limits["temp_warn"]:
        add(
            "warning",
            "engine_temp_high",
            "engine_temp_c",
            temp,
            f"{names['temp']} is {temp:.1f} C, above the {limits['temp_warn']:.0f} C warning limit.",
        )

    if volts <= limits["volt_crit"]:
        add(
            "critical",
            "battery_voltage_low",
            "battery_voltage",
            volts,
            f"{names['volts']} is {volts:.1f} V, below the {limits['volt_crit']:.1f} V critical limit.",
        )
    elif volts <= limits["volt_warn"]:
        add(
            "warning",
            "battery_voltage_low",
            "battery_voltage",
            volts,
            f"{names['volts']} is {volts:.1f} V, below the {limits['volt_warn']:.1f} V warning limit.",
        )

    if fuel <= limits["fuel_crit"]:
        add(
            "critical",
            "fuel_low",
            "fuel_level_pct",
            fuel,
            f"{names['fuel']} is {fuel:.1f}%, below the {limits['fuel_crit']:.0f}% critical limit.",
        )
    elif fuel <= limits["fuel_warn"]:
        add(
            "warning",
            "fuel_low",
            "fuel_level_pct",
            fuel,
            f"{names['fuel']} is {fuel:.1f}%, below the {limits['fuel_warn']:.0f}% warning limit.",
        )

    flagged = {alert["metric"] for alert in alerts}
    if "engine_temp_c" not in flagged:
        anomaly = _deviation([float(row["engine_temp_c"]) for row in history], temp)
        if anomaly:
            severity, mean = anomaly
            add(
                severity,
                "engine_temp_anomaly",
                "engine_temp_c",
                temp,
                f"{names['temp']} {temp:.1f} C is a sharp departure from the recent average of {mean:.1f} C.",
            )
    if "battery_voltage" not in flagged:
        anomaly = _deviation([float(row["battery_voltage"]) for row in history], volts)
        if anomaly:
            severity, mean = anomaly
            add(
                severity,
                "battery_voltage_anomaly",
                "battery_voltage",
                volts,
                f"{names['volts']} {volts:.1f} V is a sharp departure from the recent average of {mean:.1f} V.",
            )
    return alerts


def _deviation(values: list[float], current: float):
    if len(values) < 15:
        return None
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    std = variance**0.5
    delta = abs(current - mean)
    if std < 1e-6:
        if delta < 8:
            return None
        return ("critical" if delta >= 15 else "warning", mean)
    if std < 0.25:
        std = 0.25
    score = delta / std
    if score < 3:
        return None
    return ("critical" if score >= 4.5 else "warning", mean)


def health_and_flags(alerts: list[dict], now: datetime, window_seconds: int) -> tuple[int, dict]:
    """One penalty per metric. Recent faults weigh more than faults aging out of the window."""
    worst: dict[str, tuple[int, float, str]] = {}
    for alert in alerts:
        age = (now - parse_ts(alert["timestamp"])).total_seconds()
        if age < 0 or age >= window_seconds:
            continue
        rank = 2 if alert["severity"] == "critical" else 1
        current = worst.get(alert["metric"])
        if current is None or rank > current[0] or (rank == current[0] and age < current[1]):
            worst[alert["metric"]] = (rank, age, alert["severity"])

    score = 100.0
    flags = {}
    for metric, (rank, age, severity) in worst.items():
        penalty = 28 if severity == "critical" else 12
        score -= penalty * (1 - age / window_seconds)
        flags[metric] = severity
    return max(8, min(100, int(round(score)))), flags
