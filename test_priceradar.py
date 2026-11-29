"""PriceRadar test suite. Grows phase by phase."""

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from priceradar.db import build_engine, build_sessionmaker, init_db
from priceradar.models import AlertEvent, AlertRule, Item, PollAttempt, PollOutcome, Snapshot
from priceradar.schemas import ItemCreate, ItemRead


# ---------------------------------------------------------------- fixtures

@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    eng = build_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    await init_db(eng)
    yield eng
    await eng.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with build_sessionmaker(engine)() as s:
        yield s


async def _make_item(session: AsyncSession, url: str = "https://api.example.com/p/1") -> Item:
    item = Item(name="Widget", url=url, price_path="data.price")
    session.add(item)
    await session.commit()
    return item


# ---------------------------------------------------------------- Phase 1: foundation

async def test_sqlite_pragmas_wal_and_foreign_keys(session: AsyncSession) -> None:
    assert (await session.execute(text("PRAGMA journal_mode"))).scalar_one() == "wal"
    assert (await session.execute(text("PRAGMA foreign_keys"))).scalar_one() == 1


async def test_item_defaults_and_utc_timestamps(session: AsyncSession) -> None:
    item = await _make_item(session)
    session.expunge_all()
    loaded = (await session.execute(select(Item))).scalar_one()
    assert loaded.is_active is True
    assert loaded.currency == "USD"
    assert loaded.etag is None and loaded.last_hash is None
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at.utcoffset() == timezone.utc.utcoffset(None)
    assert loaded.id == item.id


async def test_naive_datetime_is_treated_as_utc(session: AsyncSession) -> None:
    item = await _make_item(session)
    naive = datetime(2026, 1, 1, 12, 0, 0)
    item.last_polled_at = naive
    await session.commit()
    session.expunge_all()
    loaded = (await session.execute(select(Item))).scalar_one()
    assert loaded.last_polled_at == naive.replace(tzinfo=timezone.utc)


async def test_duplicate_url_rejected(session: AsyncSession) -> None:
    await _make_item(session)
    session.add(Item(name="Dup", url="https://api.example.com/p/1"))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_snapshot_and_poll_attempt_roundtrip(session: AsyncSession) -> None:
    item = await _make_item(session)
    snap = Snapshot(item_id=item.id, price=19.99, payload_hash="a" * 64,
                    etag='"v1"', raw_payload={"data": {"price": 19.99}})
    session.add(snap)
    await session.flush()
    session.add(PollAttempt(item_id=item.id, outcome=PollOutcome.CHANGED,
                            http_status=200, snapshot_id=snap.id))
    await session.commit()

    attempt = (await session.execute(select(PollAttempt))).scalar_one()
    assert attempt.outcome is PollOutcome.CHANGED
    stored = (await session.execute(select(Snapshot))).scalar_one()
    assert stored.raw_payload == {"data": {"price": 19.99}}


async def test_deleting_item_cascades(session: AsyncSession) -> None:
    item = await _make_item(session)
    session.add(Snapshot(item_id=item.id, price=1.0, payload_hash="b" * 64))
    await session.commit()
    await session.execute(text("DELETE FROM items WHERE id = :id"), {"id": item.id})
    await session.commit()
    assert (await session.execute(select(Snapshot))).first() is None


async def test_alert_unique_per_item_rule_snapshot(session: AsyncSession) -> None:
    item = await _make_item(session)
    snap = Snapshot(item_id=item.id, price=50.0, payload_hash="c" * 64)
    session.add(snap)
    await session.flush()
    kwargs = dict(item_id=item.id, snapshot_id=snap.id, rule=AlertRule.ZSCORE_SPIKE,
                  value=4.2, threshold=3.0, price=50.0, message="spike")
    session.add(AlertEvent(**kwargs))
    await session.commit()
    session.add(AlertEvent(**kwargs))
    with pytest.raises(IntegrityError):
        await session.commit()


def test_item_create_schema_validation() -> None:
    ok = ItemCreate(name="Widget", url="https://api.example.com/p/1", currency="kes")
    assert ok.currency == "KES"
    assert ok.price_path == "price"
    with pytest.raises(ValidationError):
        ItemCreate(name="x", url="not-a-url")
    with pytest.raises(ValidationError):
        ItemCreate(name="x", url="https://a.io", price_path="data..price")
    with pytest.raises(ValidationError):
        ItemCreate(name="x", url="https://a.io", currency="U5D")


async def test_item_read_from_orm(session: AsyncSession) -> None:
    item = await _make_item(session)
    dto = ItemRead.model_validate(item)
    assert dto.id == item.id and dto.price_path == "data.price"