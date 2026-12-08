"""Cloud-side configuration, read from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class CloudConfig:
    db_path: str = "cloud_data.db"
    model_store: str = "model_store"
    mqtt_enabled: bool = True
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883

    @classmethod
    def from_env(cls) -> "CloudConfig":
        defaults = cls()
        raw_port = os.environ.get("MQTT_PORT", "")
        try:
            port = int(raw_port) if raw_port else defaults.mqtt_port
        except ValueError as exc:
            raise ValueError(f"MQTT_PORT must be an integer, got {raw_port!r}") from exc
        enabled = os.environ.get("MQTT_ENABLED", "")
        return cls(
            db_path=os.environ.get("DB_PATH", defaults.db_path),
            model_store=os.environ.get("MODEL_STORE", defaults.model_store),
            mqtt_enabled=defaults.mqtt_enabled if enabled == "" else enabled.strip().lower() in {"1", "true", "yes", "on"},
            mqtt_host=os.environ.get("MQTT_HOST", defaults.mqtt_host),
            mqtt_port=port,
        )
