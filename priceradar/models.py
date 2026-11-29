"""ORM models: tracked items, price snapshots, poll attempts and alert events."""

from __future__ import annotations

import enum
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from priceradar.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator[datetime]):
    """Stores datetimes as UTC and always returns tz-aware values (SQLite drops tzinfo)."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        return value.replace(tzinfo=timezone.utc) if value is not None else None


class PollOutcome(str, enum.Enum):
    CHANGED = "changed"                # new snapshot stored
    NOT_MODIFIED = "not_modified"      # server returned 304 for our ETag
    UNCHANGED_HASH = "unchanged_hash"  # 200 but SHA-256 matched last payload
    ERROR = "error"                    # gave up after retries / bad payload


class AlertRule(str, enum.Enum):
    ZSCORE_SPIKE = "zscore_spike"
    PCT_FROM_HIGH = "pct_from_high"
    PCT_FROM_LOW = "pct_from_low"
    MA_CROSSOVER = "ma_crossover"


class AlertSeverity(str, enum.Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2048), unique=True)
    price_path: Mapped[str] = mapped_column(String(200), default="price")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Conditional-request state, updated by the poller
    etag: Mapped[str | None] = mapped_column(String(512), default=None)
    last_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    last_polled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow) njmjmjm,FIELDNAME = models.CommaSeparatedIntegerField()

    snapshots: Mapped[list[Snapshot]] = relationship(
        back_populates="item", cascade="all, delete-orphan", passive_deletes=True
    )
    alerts: Mapped[list[AlertEvent]] = relationship(
        back_populates="item", cascade="all, delete-orphan", passive_deletes=True
    )


class Snapshot(Base):
    __tablename__ = "snapshots"
    __table_args__ = (Index("ix_snapshots_item_fetched", "item_id", "fetched_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    price: Mapped[float] = mapped_column(Float)
    payload_hash: Mapped[str] = mapped_column(String(64))
    etag: Mapped[str | None] = mapped_column(String(512), default=None)
    http_status: Mapped[int] = mapped_column(Integer, default=200)
    raw_payload: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSON, default=None)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    item: Mapped[Item] = relationship(back_populates="snapshots")


class PollAttempt(Base):
    """One row per item per poll run, including the no-op 304/hash outcomes."""

    __tablename__ = "poll_attempts"
    __table_args__ = (Index("ix_poll_attempts_item_at", "item_id", "attempted_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    outcome: Mapped[PollOutcome] = mapped_column(Enum(PollOutcome, native_enum=False, length=20))
    http_status: Mapped[int | None] = mapped_column(Integer, default=None)
    tries: Mapped[int] = mapped_column(Integer, default=1)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    snapshot_id: Mapped[int | None] = mapped_column(
        ForeignKey("snapshots.id", ondelete="SET NULL"), default=None
    )
    attempted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AlertEvent(Base):
    __tablename__ = "alert_events"
    # The same rule can't fire twice for the same snapshot: re-running analysis is idempotent.
    __table_args__ = (
        UniqueConstraint("item_id", "rule", "snapshot_id", name="uq_alert_item_rule_snapshot"),
        Index("ix_alert_events_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    snapshot_id: Mapped[int | None] = mapped_column(
        ForeignKey("snapshots.id", ondelete="SET NULL"), default=None
    )
    rule: Mapped[AlertRule] = mapped_column(Enum(AlertRule, native_enum=False, length=20))
    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity, native_enum=False, length=10), default=AlertSeverity.WARNING
    )
    value: Mapped[float] = mapped_column(Float)
    threshold: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    item: Mapped[Item] = relationship(back_populates="alerts")