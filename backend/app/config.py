from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    store_backend: str = "memory"
    cache_backend: str = "memory"
    live_fanout: bool = True
    redis_url: str = "redis://localhost:6379/0"
    dynamodb_endpoint: str = ""
    dynamodb_table_telemetry: str = "vehicle_telemetry"
    dynamodb_table_alerts: str = "vehicle_alerts"
    s3_endpoint: str = ""
    s3_bucket: str = "vehicle-telemetry"
    aws_region: str = "us-east-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    alert_cooldown_seconds: int = 30
    health_window_seconds: int = 180


def get_settings() -> Settings:
    return Settings()
