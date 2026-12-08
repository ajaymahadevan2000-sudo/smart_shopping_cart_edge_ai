import pytest

from edge.cart_tracker import CartTracker
from edge.detector import Detection


def det(label, conf=0.9):
    return Detection(label, conf)


def feed(tracker, detections, frames):
    events = []
    for _ in range(frames):
        events += tracker.update(detections)
    return events


def test_item_is_added_only_after_stable_frames():
    tracker = CartTracker(stable_frames=3)
    assert feed(tracker, [det("milk")], 2) == []
    events = feed(tracker, [det("milk")], 1)
    assert [(e.type, e.item, e.quantity_in_cart) for e in events] == [("item_added", "milk", 1)]
    assert tracker.items == {"milk": 1}


def test_flicker_is_ignored():
    tracker = CartTracker(stable_frames=3)
    feed(tracker, [det("milk")], 3)
    # milk disappears for 2 frames only, then comes back: no events
    assert feed(tracker, [], 2) == []
    assert feed(tracker, [det("milk")], 5) == []
    assert tracker.items == {"milk": 1}


def test_item_removed_after_stable_absence():
    tracker = CartTracker(stable_frames=2)
    feed(tracker, [det("milk")], 2)
    events = feed(tracker, [], 2)
    assert [(e.type, e.item, e.quantity_in_cart) for e in events] == [("item_removed", "milk", 0)]
    assert tracker.items == {}


def test_multiple_units_emit_one_event_per_unit():
    tracker = CartTracker(stable_frames=1)
    events = tracker.update([det("eggs"), det("eggs"), det("eggs")])
    assert [e.quantity_in_cart for e in events] == [1, 2, 3]
    assert tracker.items == {"eggs": 3}


def test_reset_clears_cart():
    tracker = CartTracker(stable_frames=1)
    tracker.update([det("milk")])
    tracker.reset()
    assert tracker.items == {}


def test_invalid_stable_frames():
    with pytest.raises(ValueError):
        CartTracker(stable_frames=0)
