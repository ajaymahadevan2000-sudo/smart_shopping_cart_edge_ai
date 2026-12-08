"""Edge-side configuration, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, replace


def _get_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc


def _get_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a number, got {raw!r}") from exc


def _get_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class EdgeConfig:
    cart_id: str = "cart-001"
    mqtt_enabled: bool = True
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    api_url: str = "http://localhost:8000"
    model_path: str = "yolov8n.pt"
    confidence: float = 0.5
    stable_frames: int = 5
    buffer_path: str = "edge_buffer.jsonl"

    def __post_init__(self) -> None:
        if not self.cart_id:
            raise ValueError("cart_id must not be empty")
        if not 0 < self.confidence <= 1:
            raise ValueError("confidence must be in the range (0, 1]")
        if self.stable_frames < 1:
            raise ValueError("stable_frames must be at least 1")

    @classmethod
    def from_env(cls) -> "EdgeConfig":
        defaults = cls()
        return cls(
            cart_id=os.environ.get("CART_ID", defaults.cart_id),
            mqtt_enabled=_get_bool("MQTT_ENABLED", defaults.mqtt_enabled),
            mqtt_host=os.environ.get("MQTT_HOST", defaults.mqtt_host),
            mqtt_port=_get_int("MQTT_PORT", defaults.mqtt_port),
            api_url=os.environ.get("API_URL", defaults.api_url),
            model_path=os.environ.get("MODEL_PATH", defaults.model_path),
            confidence=_get_float("CONFIDENCE", defaults.confidence),
            stable_frames=_get_int("STABLE_FRAMES", defaults.stable_frames),
            buffer_path=os.environ.get("BUFFER_PATH", defaults.buffer_path),
        )

    def with_overrides(self, **overrides) -> "EdgeConfig":
        """Return a copy with any non-None overrides applied (used for CLI flags)."""
        return replace(self, **{k: v for k, v in overrides.items() if v is not None})
