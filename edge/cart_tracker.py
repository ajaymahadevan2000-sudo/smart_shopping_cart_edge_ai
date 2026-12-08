"""Turns noisy per-frame detections into stable cart events (item added / item removed)."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from edge.detector import Detection


@dataclass(frozen=True)
class CartEvent:
    type: str  # "item_added" or "item_removed"
    item: str
    quantity_in_cart: int
    confidence: float


class CartTracker:
    """Debounces detections: a change in an item's count is only accepted after it has been
    seen for `stable_frames` consecutive frames. This filters out flicker from missed detections.
    """

    def __init__(self, stable_frames: int = 5) -> None:
        if stable_frames < 1:
            raise ValueError("stable_frames must be at least 1")
        self.stable_frames = stable_frames
        self._confirmed: Counter[str] = Counter()
        self._candidates: dict[str, tuple[int, int]] = {}  # label -> (observed count, streak)
        self._last_confidence: dict[str, float] = {}

    @property
    def items(self) -> dict[str, int]:
        """Confirmed cart contents as {item: quantity}."""
        return {label: qty for label, qty in sorted(self._confirmed.items()) if qty > 0}

    def reset(self) -> None:
        self._confirmed.clear()
        self._candidates.clear()
        self._last_confidence.clear()

    def update(self, detections: list[Detection]) -> list[CartEvent]:
        seen = Counter(d.label for d in detections)
        for d in detections:
            self._last_confidence[d.label] = d.confidence

        events: list[CartEvent] = []
        labels = sorted(set(seen) | set(self._confirmed) | set(self._candidates))
        for label in labels:
            observed = seen.get(label, 0)
            confirmed = self._confirmed.get(label, 0)

            if observed == confirmed:
                self._candidates.pop(label, None)
                continue

            previous_count, streak = self._candidates.get(label, (None, 0))
            streak = streak + 1 if previous_count == observed else 1
            if streak < self.stable_frames:
                self._candidates[label] = (observed, streak)
                continue

            self._candidates.pop(label, None)
            step = 1 if observed > confirmed else -1
            quantity = confirmed
            for _ in range(abs(observed - confirmed)):
                quantity += step
                events.append(
                    CartEvent(
                        type="item_added" if step > 0 else "item_removed",
                        item=label,
                        quantity_in_cart=quantity,
                        confidence=self._last_confidence.get(label, 0.0),
                    )
                )
            if observed:
                self._confirmed[label] = observed
            else:
                self._confirmed.pop(label, None)
        return events
