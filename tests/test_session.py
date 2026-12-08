from edge.config import EdgeConfig
from edge.detector import Detection
from edge.session import CartSession


class RecordingPublisher:
    def __init__(self):
        self.events, self.checkouts = [], []

    def publish_event(self, event):
        self.events.append(event)
        return "mqtt"

    def send_checkout(self, payload):
        self.checkouts.append(payload)
        return "rest"


def test_events_behaviour_and_checkout():
    clock = [0.0]
    pub = RecordingPublisher()
    session = CartSession(EdgeConfig(stable_frames=2, cart_id="cart-9"), pub, clock=lambda: clock[0])

    for _ in range(2):
        session.process([Detection("milk", 0.9)])
    types = [e["type"] for e in pub.events]
    assert types == ["item_added", "behaviour"]
    assert pub.events[0]["cart_id"] == "cart-9" and pub.events[0]["item"] == "milk"
    assert pub.events[1]["behaviour"] == "adding"

    clock[0] = 60.0   # a minute later nothing has changed: shopper is idle
    session.process([Detection("milk", 0.9)])
    assert pub.events[-1] == {**pub.events[-1], "type": "behaviour", "behaviour": "idle"}

    assert session.checkout() == "rest"
    assert pub.checkouts[0]["items"] == {"milk": 1}
    assert session.checkout() is None          # empty cart: nothing to send
