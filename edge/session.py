"""Glue between detections, cart tracking, behaviour classification and publishing."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Callable, Optional

from edge.behaviour import BehaviourClassifier, RuleBasedBehaviourClassifier
from edge.cart_tracker import CartEvent, CartTracker
from edge.config import EdgeConfig
from edge.detector import Detection
from edge.publisher import EventPublisher


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class CartSession:
    def __init__(
        self,
        config: EdgeConfig,
        publisher: EventPublisher,
        tracker: Optional[CartTracker] = None,
        classifier: Optional[BehaviourClassifier] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config
        self.publisher = publisher
        self.tracker = tracker or CartTracker(config.stable_frames)
        self.classifier = classifier or RuleBasedBehaviourClassifier()
        self.clock = clock
        self.started_at = _now_iso()
        self.behaviour = "idle"

    def process(self, detections: list[Detection]) -> list[CartEvent]:
        """Handle one frame's detections. Publishes any resulting events."""
        now = self.clock()
        events = self.tracker.update(detections)
        for event in events:
            self.classifier.observe(event, now)
            self.publisher.publish_event(
                {
                    "cart_id": self.config.cart_id,
                    "ts": _now_iso(),
                    "type": event.type,
                    "item": event.item,
                    "quantity_in_cart": event.quantity_in_cart,
                    "confidence": round(event.confidence, 3),
                }
            )

        behaviour = self.classifier.classify(now)
        if behaviour != self.behaviour:
            self.behaviour = behaviour
            self.publisher.publish_event(
                {
                    "cart_id": self.config.cart_id,
                    "ts": _now_iso(),
                    "type": "behaviour",
                    "behaviour": behaviour,
                }
            )
        return events

    def checkout(self) -> Optional[str]:
        """Send the current basket to the cloud and start a new one. None if the cart is empty."""
        items = self.tracker.items
        if not items:
            return None
        outcome = self.publisher.send_checkout(
            {
                "cart_id": self.config.cart_id,
                "started_at": self.started_at,
                "ended_at": _now_iso(),
                "items": items,
            }
        )
        self.tracker.reset()
        self.started_at = _now_iso()
        return outcome
