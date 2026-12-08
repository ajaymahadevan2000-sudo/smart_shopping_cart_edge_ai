import json

from cloud.mqtt_ingest import MqttIngest

GOOD = {"cart_id": "cart-001", "ts": "2026-01-01T10:00:00+00:00", "type": "item_added", "item": "milk"}


def test_valid_message_is_stored():
    stored = []
    ingest = MqttIngest("localhost", 1883, stored.append)
    assert ingest.handle_message(json.dumps(GOOD).encode()) is True
    assert stored[0].item == "milk"


def test_invalid_messages_are_rejected_without_crashing():
    stored = []
    ingest = MqttIngest("localhost", 1883, stored.append)
    for payload in (b"not json", b"\xff\xfe", b"[]", json.dumps({**GOOD, "type": "bad"}).encode()):
        assert ingest.handle_message(payload) is False
    assert stored == []


def test_storage_failure_is_reported():
    def boom(_event):
        raise RuntimeError("disk full")

    ingest = MqttIngest("localhost", 1883, boom)
    assert ingest.handle_message(json.dumps(GOOD).encode()) is False
