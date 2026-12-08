from pydantic import BaseModel, Field, field_validator

from app.timeutil import dump_ts, parse_ts


class Reading(BaseModel):
    vehicle_id: str = Field(min_length=1, max_length=40)
    timestamp: str
    speed_kmh: float = Field(ge=0, le=400)
    engine_temp_c: float = Field(ge=-40, le=250)
    battery_voltage: float = Field(ge=0, le=1000)
    fuel_level_pct: float = Field(ge=0, le=100)
    rpm: float = Field(ge=0, le=20000)
    brake_status: bool
    odometer_km: float = Field(ge=0)

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: str) -> str:
        return dump_ts(parse_ts(value))


class IngestRequest(BaseModel):
    readings: list[Reading] = Field(min_length=1, max_length=200)
