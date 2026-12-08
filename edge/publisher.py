"""Delivers cart data to the cloud.

Events go over MQTT when the broker is reachable, fall back to the REST API, and are written to a
local JSONL file as a last resort so nothing is lost while the cart is offline. The buffer is
re-sent by `flush_buffer()` once the cloud is reachable again.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Callable, Optional, Protocol

from edge.config import EdgeConfig

log = logging.getLogger(__name__)


class Link(Protocol):
    connected: bool

    def publish(self, topic: str, payload: str) -> bool: ...

    def subscribe(self, topic: str, handler: Callable[[bytes], None]) -> None: ...


class MqttLink:
    """Thin wrapper around paho-mqtt (v2) with automatic reconnects."""

    def __init__(self, host: str, port: int, client_id: str) -> None:
        import paho.mqtt.client as mqtt

        self._mqtt = mqtt
        self.host = host
        self.port = port
        self.connected = False
        self._handlers: dict[str, Callable[[bytes], None]] = {}
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def start(self) -> None:
        try:
            self.client.connect_async(self.host, self.port, keepalive=30)
            self.client.loop_start()
        except Exception as exc:
            log.warning("MQTT start failed (%s); will rely on REST fallback", exc)

    def stop(self) -> None:
        try:
            self.client.loop_stop()
            self.client.disconnect()
        except Exception as exc:
            log.debug("MQTT stop: %s", exc)

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.warning("MQTT connection refused: %s", reason_code)
            return
        self.connected = True
        log.info("MQTT connected to %s:%s", self.host, self.port)
        for topic in self._handlers:
            client.subscribe(topic, qos=1)

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        self.connected = False
        log.warning("MQTT disconnected (%s)", reason_code)

    def _on_message(self, client, userdata, msg) -> None:
        for pattern, handler in self._handlers.items():
            if self._mqtt.topic_matches_sub(pattern, msg.topic):
                try:
                    handler(msg.payload)
                except Exception:
                    log.exception("MQTT handler failed for topic %s", msg.topic)

    def publish(self, topic: str, payload: str) -> bool:
        if not self.connected:
            return False
        try:
            info = self.client.publish(topic, payload, qos=1)
            return info.rc == self._mqtt.MQTT_ERR_SUCCESS
        except Exception as exc:
            log.debug("MQTT publish failed: %s", exc)
            return False

    def subscribe(self, topic: str, handler: Callable[[bytes], None]) -> None:
        self._handlers[topic] = handler
        if self.connected:
            self.client.subscribe(topic, qos=1)


class EventPublisher:
    def __init__(
        self,
        config: EdgeConfig,
        link: Optional[Link] = None,
        http_post: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.config = config
        self.link = link
        self._http_post = http_post
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ delivery
    def topic(self, suffix: str) -> str:
        return f"cart/{self.config.cart_id}/{suffix}"

    def _post(self, path: str, payload: dict) -> Optional[int]:
        """POST JSON to the cloud API. Returns the HTTP status, or None on network failure."""
        url = f"{self.config.api_url.rstrip('/')}{path}"
        try:
            post = self._http_post
            if post is None:
                import requests

                post = requests.post
            return post(url, json=payload, timeout=3).status_code
        except Exception as exc:  # timeouts, DNS/connection errors, requests not installed
            log.debug("POST %s failed: %s", url, exc)
            return None

    def _deliver_rest(self, path: str, payload: dict) -> str:
        """Returns 'rest', 'rejected' (permanent 4xx) or 'retry' (try again later)."""
        status = self._post(path, payload)
        if status is None or status >= 500:
            return "retry"
        if 200 <= status < 300:
            return "rest"
        log.warning("Cloud rejected %s (HTTP %s); dropping payload", path, status)
        return "rejected"

    def _deliver_event(self, event: dict) -> str:
        if self.link is not None and self.link.connected:
            if self.link.publish(self.topic("events"), json.dumps(event)):
                return "mqtt"
        return self._deliver_rest("/api/events", event)

    def publish_event(self, event: dict) -> str:
        """Send one event. Returns 'mqtt', 'rest', 'rejected' or 'buffered'."""
        outcome = self._deliver_event(event)
        if outcome == "retry":
            self._buffer("event", event)
            return "buffered"
        return outcome

    def send_checkout(self, payload: dict) -> str:
        """Send a finished basket. Returns 'rest', 'rejected' or 'buffered'."""
        outcome = self._deliver_rest("/api/checkout", payload)
        if outcome == "retry":
            self._buffer("checkout", payload)
            return "buffered"
        return outcome

    # ------------------------------------------------------------------ offline buffer
    def _buffer(self, kind: str, payload: dict) -> None:
        line = json.dumps({"kind": kind, "payload": payload})
        with self._lock:
            directory = os.path.dirname(self.config.buffer_path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(self.config.buffer_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        log.info("Cloud unreachable; buffered %s locally", kind)

    def pending_count(self) -> int:
        try:
            with open(self.config.buffer_path, encoding="utf-8") as fh:
                return sum(1 for line in fh if line.strip())
        except FileNotFoundError:
            return 0

    def flush_buffer(self) -> int:
        """Re-send buffered items in order. Stops at the first failure. Returns how many were sent."""
        with self._lock:
            try:
                with open(self.config.buffer_path, encoding="utf-8") as fh:
                    lines = [ln for ln in fh.read().splitlines() if ln.strip()]
            except FileNotFoundError:
                return 0
            except OSError as exc:
                log.error("Could not read buffer file: %s", exc)
                return 0

            remaining: list[str] = []
            sent = 0
            for index, line in enumerate(lines):
                try:
                    entry = json.loads(line)
                    kind, payload = entry["kind"], entry["payload"]
                except (json.JSONDecodeError, KeyError, TypeError):
                    log.warning("Dropping corrupt line in buffer file")
                    continue
                if kind == "event":
                    outcome = self._deliver_event(payload)
                else:
                    outcome = self._deliver_rest("/api/checkout", payload)
                if outcome == "retry":
                    remaining = lines[index:]  # keep this and everything after, preserve order
                    break
                if outcome in ("mqtt", "rest"):
                    sent += 1

            if remaining:
                tmp_path = self.config.buffer_path + ".tmp"
                with open(tmp_path, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(remaining) + "\n")
                os.replace(tmp_path, self.config.buffer_path)
            else:
                try:
                    os.remove(self.config.buffer_path)
                except FileNotFoundError:
                    pass
        if sent:
            log.info("Re-sent %d buffered item(s)", sent)
        return sent

    # ------------------------------------------------------------------ commands from the cloud
    def subscribe_commands(self, handler: Callable[[dict], None]) -> None:
        """Listen for commands such as {"command": "update_model"} sent over MQTT."""
        if self.link is None:
            return

        def on_payload(payload: bytes) -> None:
            try:
                data = json.loads(payload)
            except ValueError:
                log.warning("Ignoring malformed command payload")
                return
            if isinstance(data, dict):
                handler(data)

        self.link.subscribe(self.topic("commands"), on_payload)
        self.link.subscribe("cart/all/commands", on_payload)
