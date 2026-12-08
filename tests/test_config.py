import pytest

from edge.config import EdgeConfig


def test_defaults_and_env(monkeypatch):
    monkeypatch.setenv("CART_ID", "cart-77")
    monkeypatch.setenv("MQTT_PORT", "1884")
    monkeypatch.setenv("MQTT_ENABLED", "0")
    config = EdgeConfig.from_env()
    assert (config.cart_id, config.mqtt_port, config.mqtt_enabled) == ("cart-77", 1884, False)


def test_bad_number_gives_clear_error(monkeypatch):
    monkeypatch.setenv("MQTT_PORT", "abc")
    with pytest.raises(ValueError, match="MQTT_PORT"):
        EdgeConfig.from_env()


def test_invalid_values_rejected():
    with pytest.raises(ValueError):
        EdgeConfig(confidence=0)
    with pytest.raises(ValueError):
        EdgeConfig(stable_frames=0)


def test_overrides_ignore_none():
    config = EdgeConfig().with_overrides(cart_id="x", mqtt_enabled=None)
    assert config.cart_id == "x" and config.mqtt_enabled is True
