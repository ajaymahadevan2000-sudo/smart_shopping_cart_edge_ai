"""Request validation models for the REST API and MQTT ingest."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

Name = Annotated[str, Field(min_length=1, max_length=100)]
CartId = Annotated[str, Field(min_length=1, max_length=64)]


class EventIn(BaseModel):
    cart_id: CartId
    ts: datetime
    type: Literal["item_added", "item_removed", "behaviour"]
    item: Optional[Name] = None
    quantity_in_cart: Optional[int] = Field(default=None, ge=0)
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    behaviour: Optional[Name] = None

    @model_validator(mode="after")
    def _check_required_fields(self) -> "EventIn":
        if self.type in ("item_added", "item_removed") and not self.item:
            raise ValueError("item is required for item_added / item_removed events")
        if self.type == "behaviour" and not self.behaviour:
            raise ValueError("behaviour is required for behaviour events")
        return self


class CheckoutIn(BaseModel):
    cart_id: CartId
    started_at: datetime
    ended_at: datetime
    items: dict[Name, Annotated[int, Field(ge=1, le=1000)]]

    @field_validator("items")
    @classmethod
    def _not_empty(cls, value: dict) -> dict:
        if not value:
            raise ValueError("items must contain at least one item")
        return value

    @model_validator(mode="after")
    def _check_times(self) -> "CheckoutIn":
        # Compare as UTC-aware values when possible; naive values are compared as given.
        try:
            if self.ended_at < self.started_at:
                raise ValueError("ended_at must not be before started_at")
        except TypeError:
            pass  # mixed naive/aware datetimes cannot be compared; accept them
        return self
