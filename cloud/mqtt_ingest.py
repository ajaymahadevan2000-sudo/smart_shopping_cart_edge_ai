"""Subscribes to cart events on MQTT and stores them. Can also send commands to carts."""
from __future__ import annotations

import json
import logging
from typing import Callable

from cloud.schemas import EventIn

log = logging.getLogger(__name__)

EVENTS_TOPIC = "cart/+/events"


class MqttIngest:
    def __init__(self, host: str, port: int, store: Callable[[EventIn], None]) -> None:
        self.host = host
        self.port = port
        self._store = store
        self.connected = False
        self._client = None
        self._mqtt = None

    def handle_message(self, payload: bytes) -> bool:
        """Validate and store one MQTT payload. Returns False (and logs) if it is rejected."""
        try:
            event = EventIn.model_validate(json.loads(payload))
        except ValueError as exc:  # bad JSON, bad encoding or failed validation
            log.warning("Rejected MQTT message: %s", exc)
            return False
        try:
            self._store(event)
        except Exception:
            log.exception("Could not store MQTT event")
            return False
        return True

    def start(self) -> None:
        import paho.mqtt.client as mqtt

        self._mqtt = mqtt
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="cloud-ingest")
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = lambda c, u, msg: self.handle_message(msg.payload)
        self._client = client
        try:
            client.connect_async(self.host, self.port, keepalive=30)
            client.loop_start()
        except Exception as exc:
            log.warning("MQTT ingest could not start: %s", exc)

    def stop(self) -> None:
        if self._client is not None:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception as exc:
                log.debug("MQTT ingest stop: %s", exc)

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.warning("MQTT ingest connection refused: %s", reason_code)
            return
        self.connected = True
        client.subscribe(EVENTS_TOPIC, qos=1)
        log.info("MQTT ingest connected to %s:%s", self.host, self.port)

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        self.connected = False
        log.warning("MQTT ingest disconnected (%s)", reason_code)

    def publish_command(self, cart_id: str, command: dict) -> bool:
        """Send a command (for example update_model) to one cart, or to all carts with 'all'."""
        if self._client is None or not self.connected:
            return False
        try:
            info = self._client.publish(f"cart/{cart_id}/commands", json.dumps(command), qos=1)
            return info.rc == self._mqtt.MQTT_ERR_SUCCESS
        except Exception as exc:
            log.warning("Could not publish command: %s", exc)
            return False
