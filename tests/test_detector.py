"""Tests the YOLO wrapper against a stand-in for the ultralytics API (no model download needed)."""
import sys
import types

import pytest

from edge.cart_tracker import CartTracker
from edge.detector import DetectorError, ObjectDetector, SimulatedDetector


class FakeTensor(list):
    def tolist(self):
        return list(self)


class FakeBox:
    def __init__(self, cls, conf, xyxy):
        self.cls, self.conf, self.xyxy = [cls], [conf], [FakeTensor(xyxy)]


class FakeResult:
    names = {0: "apple", 1: "banana"}
    boxes = [FakeBox(0, 0.91, (1, 2, 3, 4)), FakeBox(1, 0.62, (5, 6, 7, 8))]


class FakeYOLO:
    def __init__(self, path):
        if path == "missing.pt":
            raise FileNotFoundError(path)

    def predict(self, frame, conf, verbose):
        assert conf == 0.5 and verbose is False
        return [FakeResult()]


@pytest.fixture
def fake_ultralytics(monkeypatch):
    module = types.ModuleType("ultralytics")
    module.YOLO = FakeYOLO
    monkeypatch.setitem(sys.modules, "ultralytics", module)


def test_wrapper_converts_results(fake_ultralytics):
    detections = ObjectDetector("model.pt", 0.5).detect(frame=object())
    assert [(d.label, d.confidence, d.bbox) for d in detections] == [
        ("apple", 0.91, (1.0, 2.0, 3.0, 4.0)),
        ("banana", 0.62, (5.0, 6.0, 7.0, 8.0)),
    ]


def test_missing_model_raises_clear_error(fake_ultralytics):
    with pytest.raises(DetectorError, match="missing.pt"):
        ObjectDetector("missing.pt")


def test_missing_ultralytics_raises_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "ultralytics", None)   # makes `import ultralytics` fail
    with pytest.raises(DetectorError, match="requirements-edge"):
        ObjectDetector("model.pt")


def test_simulated_detector_is_deterministic_and_trackable():
    first = [SimulatedDetector(seed=7).detect() for _ in range(1)]
    second = [SimulatedDetector(seed=7).detect() for _ in range(1)]
    assert first == second

    detector, tracker = SimulatedDetector(seed=3), CartTracker(stable_frames=3)
    last = []
    for _ in range(400):
        last = detector.detect()
        tracker.update(last)
    # after enough stable frames the tracker agrees with the virtual cart
    for _ in range(5):
        tracker.update(last)
    expected = {}
    for d in last:
        expected[d.label] = expected.get(d.label, 0) + 1
    assert tracker.items == dict(sorted(expected.items()))
