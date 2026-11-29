"""Pydantic v2 request/response schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from priceradar.models import AlertRule, AlertSeverity, PollOutcome


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    price_path: str = Field(
        default="price",
        min_length=1,
        max_length=200,
        description="Dotted path to the price in the JSON payload, e.g. 'data.offers.0.price'",
    )
    currency: str = Field(default="USD", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, v: str) -> str:
        if not v.isalpha():
            raise ValueError("currency must be a 3-letter ISO code")
        return v.upper()

    @field_validator("price_path")
    @classmethod
    def no_empty_segments(cls, v: str) -> str:
        if any(seg == "" for seg in v.split(".")):
            raise ValueError("price_path must not contain empty segments")
        return v


class ItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    price_path: str
    currency: str
    is_active: bool
    etag: str | None
    last_hash: str | None
    last_polled_at: datetime | None
    created_at: datetime


class SnapshotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    price: float
    payload_hash: str
    etag: str | None
    http_status: int
    fetched_at: datetime


class ItemHistory(BaseModel):
    item: ItemRead
    snapshots: list[SnapshotRead]
    stats: dict[str, Any] = Field(default_factory=dict)


class PollItemResult(BaseModel):
    item_id: int
    outcome: PollOutcome
    http_status: int | None = None
    tries: int = 1
    price: float | None = None
    snapshot_id: int | None = None
    error: str | None = None


class PollRunResult(BaseModel):
    polled: int
    changed: int
    not_modified: int
    unchanged_hash: int
    errors: int
    alerts_created: int = 0
    results: list[PollItemResult]


class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    snapshot_id: int | None
    rule: AlertRule
    severity: AlertSeverity
    value: float
    threshold: float
    price: float
    message: str
    details: dict[str, Any] | None
    created_at: datetime