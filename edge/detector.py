"""Object detection: a YOLO wrapper for real use and a simulated detector for demos and tests."""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Detection:
    label: str
    confidence: float
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # x1, y1, x2, y2


class DetectorError(RuntimeError):
    """Raised when the model cannot be loaded or inference fails."""


class ObjectDetector:
    """Runs a YOLO model (Ultralytics) on camera frames."""

    def __init__(self, model_path: str, confidence: float = 0.5) -> None:
        self.model_path = model_path
        self.confidence = confidence
        self._model = None
        self.load()

    def load(self) -> None:
        """(Re)load the model from disk. The previous model is kept if loading fails."""
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise DetectorError(
                "ultralytics is not installed. Run: pip install -r requirements-edge.txt"
            ) from exc
        try:
            model = YOLO(self.model_path)
        except Exception as exc:  # file missing, corrupt weights, download failure
            raise DetectorError(f"Could not load model {self.model_path!r}: {exc}") from exc
        self._model = model
        log.info("Loaded model %s", self.model_path)

    def detect(self, frame) -> list[Detection]:
        try:
            results = self._model.predict(frame, conf=self.confidence, verbose=False)
        except Exception as exc:
            raise DetectorError(f"Inference failed: {exc}") from exc

        detections: list[Detection] = []
        for result in results:
            names = result.names
            for box in result.boxes:
                class_id = int(box.cls[0])
                detections.append(
                    Detection(
                        label=str(names[class_id]),
                        confidence=float(box.conf[0]),
                        bbox=tuple(float(v) for v in box.xyxy[0].tolist()),
                    )
                )
        return detections


class SimulatedDetector:
    """Generates plausible detections without a camera or model.

    Items appear in and disappear from a virtual cart over time, so the whole pipeline
    (tracker, MQTT/REST, cloud analytics, dashboard) can be run and tested on any laptop.
    """

    DEFAULT_ITEMS = ("milk", "bread", "eggs", "apple", "banana", "cereal", "coffee", "butter")
    DEFAULT_BUNDLES = {"bread": "butter", "coffee": "milk", "cereal": "milk"}

    def __init__(
        self,
        items: tuple[str, ...] = DEFAULT_ITEMS,
        seed: int | None = None,
        change_probability: float = 0.04,
        max_items: int = 6,
        bundles: dict[str, str] | None = None,
    ) -> None:
        self.items = items
        self.change_probability = change_probability
        self.max_items = max_items
        self.bundles = self.DEFAULT_BUNDLES if bundles is None else bundles
        self._rng = random.Random(seed)
        self._scene: list[str] = []

    def detect(self, frame=None) -> list[Detection]:
        if self._rng.random() < self.change_probability:
            if self._scene and (len(self._scene) >= self.max_items or self._rng.random() < 0.3):
                self._scene.pop(self._rng.randrange(len(self._scene)))
            else:
                item = self._rng.choice(self.items)
                self._scene.append(item)
                partner = self.bundles.get(item)
                if partner and len(self._scene) < self.max_items and self._rng.random() < 0.7:
                    self._scene.append(partner)

        return [
            Detection(
                label=label,
                confidence=round(self._rng.uniform(0.7, 0.98), 2),
                bbox=(10.0 * i, 10.0, 10.0 * i + 50.0, 60.0),
            )
            for i, label in enumerate(self._scene)
        ]
