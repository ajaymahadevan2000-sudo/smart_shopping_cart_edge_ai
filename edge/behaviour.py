"""Shopper behaviour classification.

`RuleBasedBehaviourClassifier` is a simple baseline that works from cart events. To use a trained
model instead (for example your multi-task model), implement the `BehaviourClassifier` protocol
and pass it to `CartSession`.
"""
from __future__ import annotations

from collections import deque
from typing import Protocol

from edge.cart_tracker import CartEvent


class BehaviourClassifier(Protocol):
    def observe(self, event: CartEvent, now: float) -> None: ...

    def classify(self, now: float) -> str: ...


class RuleBasedBehaviourClassifier:
    """Labels: idle, adding, removing, hesitating (put back an item that was just added)."""

    def __init__(self, idle_after: float = 10.0, hesitation_window: float = 15.0) -> None:
        self.idle_after = idle_after
        self.hesitation_window = hesitation_window
        self._history: deque[tuple[float, str, str]] = deque(maxlen=50)  # (time, type, item)

    def observe(self, event: CartEvent, now: float) -> None:
        self._history.append((now, event.type, event.item))

    def classify(self, now: float) -> str:
        if not self._history or now - self._history[-1][0] > self.idle_after:
            return "idle"
        when, kind, item = self._history[-1]
        if kind == "item_removed":
            added_recently = any(
                k == "item_added" and i == item and when - t <= self.hesitation_window
                for t, k, i in self._history
            )
            return "hesitating" if added_recently else "removing"
        return "adding"
