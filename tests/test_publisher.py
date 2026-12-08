import json

from edge.config import EdgeConfig
from edge.publisher import EventPublisher


class FakeLink:
    def __init__(self, connected=True, accept=True):
        self.connected = connected
        self.accept = accept
        self.sent = []
        self.subscriptions = {}

    def publish(self, topic, payload):
        if not self.accept:
            return False
        self.sent.append((topic, json.loads(payload)))
        return True

    def subscribe(self, topic, handler):
        self.subscriptions[topic] = handler


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


class FakeHttp:
    def __init__(self, status=201, fail=False):
        self.status = status
        self.fail = fail
        self.calls = []

    def __call__(self, url, json=None, timeout=None):
        if self.fail:
            raise ConnectionError("cloud down")
        self.calls.append((url, json))
        return FakeResponse(self.status)


EVENT = {"cart_id": "cart-001", "ts": "2026-01-01T00:00:00+00:00", "type": "item_added", "item": "milk"}


def make(tmp_path, link=None, http=None):
    config = EdgeConfig(buffer_path=str(tmp_path / "buffer.jsonl"), api_url="http://cloud:8000/")
    return EventPublisher(config, link=link, http_post=http or FakeHttp()), config


def test_uses_mqtt_when_connected(tmp_path):
    link, http = FakeLink(), FakeHttp()
    pub, _ = make(tmp_path, link, http)
    assert pub.publish_event(EVENT) == "mqtt"
    assert link.sent == [("cart/cart-001/events", EVENT)]
    assert http.calls == []


def test_falls_back_to_rest_when_mqtt_down(tmp_path):
    http = FakeHttp()
    pub, _ = make(tmp_path, FakeLink(connected=False), http)
    assert pub.publish_event(EVENT) == "rest"
    assert http.calls[0][0] == "http://cloud:8000/api/events"


def test_buffers_when_everything_is_down_then_flushes(tmp_path):
    http = FakeHttp(fail=True)
    pub, config = make(tmp_path, FakeLink(connected=False), http)
    assert pub.publish_event(EVENT) == "buffered"
    assert pub.send_checkout({"cart_id": "cart-001", "items": {"milk": 1}}) == "buffered"
    assert pub.pending_count() == 2
    assert pub.flush_buffer() == 0            # still down: nothing lost, nothing sent
    assert pub.pending_count() == 2

    http.fail = False
    assert pub.flush_buffer() == 2
    assert pub.pending_count() == 0
    assert [call[0] for call in http.calls] == [
        "http://cloud:8000/api/events",
        "http://cloud:8000/api/checkout",
    ]


def test_permanent_rejection_is_dropped_not_buffered(tmp_path):
    pub, _ = make(tmp_path, None, FakeHttp(status=422))
    assert pub.publish_event(EVENT) == "rejected"
    assert pub.pending_count() == 0


def test_server_error_is_buffered(tmp_path):
    pub, _ = make(tmp_path, None, FakeHttp(status=503))
    assert pub.publish_event(EVENT) == "buffered"


def test_corrupt_buffer_line_is_dropped(tmp_path):
    pub, config = make(tmp_path, None, FakeHttp())
    with open(config.buffer_path, "w") as fh:
        fh.write("not json\n")
        fh.write(json.dumps({"kind": "event", "payload": EVENT}) + "\n")
    assert pub.flush_buffer() == 1
    assert pub.pending_count() == 0


def test_command_subscription_parses_json(tmp_path):
    link = FakeLink()
    pub, _ = make(tmp_path, link)
    received = []
    pub.subscribe_commands(received.append)
    handler = link.subscriptions["cart/cart-001/commands"]
    handler(b'{"command": "update_model"}')
    handler(b"garbage")
    assert received == [{"command": "update_model"}]
    assert "cart/all/commands" in link.subscriptions
