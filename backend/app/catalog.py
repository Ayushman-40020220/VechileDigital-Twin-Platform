"""Registered vehicles. The simulator discovers this list from the API."""

CATALOG = [
    {
        "vehicle_id": "VT-101",
        "name": "Apex Sedan",
        "model": "KP-S 2.0",
        "powertrain": "ice",
    },
    {
        "vehicle_id": "VT-204",
        "name": "Ridge SUV",
        "model": "KP-X 3.0",
        "powertrain": "ice",
    },
    {
        "vehicle_id": "VT-318",
        "name": "Lumen EV",
        "model": "KP-E 82",
        "powertrain": "ev",
    },
    {
        "vehicle_id": "VT-427",
        "name": "Haul Truck",
        "model": "KP-T 6.7",
        "powertrain": "ice",
    },
]


def by_id(vehicle_id: str) -> dict | None:
    for vehicle in CATALOG:
        if vehicle["vehicle_id"] == vehicle_id:
            return vehicle
    return None
