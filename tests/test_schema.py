"""The database enforces the design's rules itself, so a bug in later code
cannot silently break them. Each test names the rule it protects."""

from datetime import UTC, datetime
from typing import Any

import pytest
from alembic import command
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApiKey, Organization, Plan, UsageEvent, UsageHourly
from tests.conftest import alembic_config

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


async def make_org(session: AsyncSession, name: str = "acme") -> Organization:
    free = (await session.execute(select(Plan).where(Plan.name == "free"))).scalar_one()
    org = Organization(name=name, plan_id=free.id)
    session.add(org)
    await session.flush()
    return org


async def make_key(session: AsyncSession, org: Organization, prefix: str = "abcd1234") -> ApiKey:
    key = ApiKey(org_id=org.id, prefix=prefix, secret_hash=b"\x01" * 32)
    session.add(key)
    await session.flush()
    return key


async def test_migrations_round_trip_and_seed(clean_db: None) -> None:
    """Upgrade, downgrade to nothing, upgrade again: migrations are reversible."""
    cfg = alembic_config()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


async def test_default_plans_are_seeded(session: AsyncSession) -> None:
    names = (await session.execute(select(Plan.name).order_by(Plan.name))).scalars().all()
    assert list(names) == ["free", "pro"]


# --- plans -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("bad", "constraint"),
    [
        ({"rate_per_sec": 0, "burst": 1, "monthly_quota": 1}, "ck_plans_rate_positive"),
        ({"rate_per_sec": 1, "burst": 0, "monthly_quota": 1}, "ck_plans_burst_positive"),
        ({"rate_per_sec": 1, "burst": 1, "monthly_quota": -1}, "ck_plans_quota_non_negative"),
    ],
)
async def test_plan_rejects_nonsense_limits(
    session: AsyncSession, bad: dict[str, Any], constraint: str
) -> None:
    session.add(Plan(name="bad", **bad))
    with pytest.raises(IntegrityError, match=constraint):
        await session.flush()


async def test_plan_names_are_unique(session: AsyncSession) -> None:
    session.add(Plan(name="free", rate_per_sec=1, burst=1, monthly_quota=1))
    with pytest.raises(IntegrityError, match="uq_plans_name"):
        await session.flush()


# --- organizations ---------------------------------------------------------


async def test_organization_needs_an_existing_plan(session: AsyncSession) -> None:
    session.add(Organization(name="ghost", plan_id=999_999))
    with pytest.raises(IntegrityError, match="fk_organizations_plan_id_plans"):
        await session.flush()


async def test_plan_in_use_cannot_be_deleted(session: AsyncSession) -> None:
    org = await make_org(session)
    plan = await session.get(Plan, org.plan_id)
    await session.delete(plan)
    with pytest.raises(IntegrityError, match="fk_organizations_plan_id_plans"):
        await session.flush()


async def test_organization_names_are_unique(session: AsyncSession) -> None:
    await make_org(session, "acme")
    with pytest.raises(IntegrityError, match="uq_organizations_name"):
        await make_org(session, "acme")


# --- api keys (D2, D3, D4) ---------------------------------------------------


async def test_key_prefix_is_unique(session: AsyncSession) -> None:
    org = await make_org(session)
    await make_key(session, org, "samepref")
    with pytest.raises(IntegrityError, match="uq_api_keys_prefix"):
        await make_key(session, org, "samepref")


async def test_key_hash_must_be_32_bytes(session: AsyncSession) -> None:
    """A plaintext key (or anything not an HMAC-SHA256) cannot be stored."""
    org = await make_org(session)
    session.add(ApiKey(org_id=org.id, prefix="plain001", secret_hash=b"qk_live_plaintext_key"))
    with pytest.raises(IntegrityError, match="ck_api_keys_hash_is_32_bytes"):
        await session.flush()


async def test_new_key_defaults_to_active_and_not_revoked(session: AsyncSession) -> None:
    key = await make_key(session, await make_org(session))
    await session.refresh(key)
    assert key.status == "active"
    assert key.revoked_at is None
    assert key.expires_at is None


async def test_status_and_revoked_at_cannot_disagree(session: AsyncSession) -> None:
    org = await make_org(session)
    session.add(
        ApiKey(org_id=org.id, prefix="liar0001", secret_hash=b"\x02" * 32, status="revoked")
    )
    with pytest.raises(IntegrityError, match="ck_api_keys_revoked_consistent"):
        await session.flush()


async def test_status_must_be_known(session: AsyncSession) -> None:
    org = await make_org(session)
    session.add(ApiKey(org_id=org.id, prefix="odd00001", secret_hash=b"\x02" * 32, status="maybe"))
    with pytest.raises(IntegrityError, match="ck_api_keys_status_valid"):
        await session.flush()


# --- usage (D7, D8): the guarantee-3 foundation ----------------------------------


async def test_same_request_cannot_be_recorded_twice(session: AsyncSession) -> None:
    org = await make_org(session)
    key = await make_key(session, org)
    session.add(UsageEvent(org_id=org.id, key_id=key.id, request_id="req-1", ts=NOW))
    await session.flush()
    session.add(UsageEvent(org_id=org.id, key_id=key.id, request_id="req-1", ts=NOW))
    with pytest.raises(IntegrityError, match="uq_usage_events_org_request"):
        await session.flush()


async def test_redelivered_event_is_a_noop_with_on_conflict(session: AsyncSession) -> None:
    """The exact statement the pipeline will use. RETURNING gives an id only when
    a row was really inserted; None means "already counted, do NOT bump the rollup"."""
    org = await make_org(session)
    key = await make_key(session, org)
    stmt = (
        pg_insert(UsageEvent)
        .values(org_id=org.id, key_id=key.id, request_id="req-2", ts=NOW)
        .on_conflict_do_nothing(constraint="uq_usage_events_org_request")
        .returning(UsageEvent.id)
    )
    first = (await session.execute(stmt)).scalar_one_or_none()
    second = (await session.execute(stmt)).scalar_one_or_none()
    assert first is not None
    assert second is None
    total = (await session.execute(select(func.count()).select_from(UsageEvent))).scalar_one()
    assert total == 1


async def test_request_id_is_only_unique_per_organization(session: AsyncSession) -> None:
    """Two customers may both send "req-1"; one must not block the other."""
    org_a = await make_org(session, "a")
    org_b = await make_org(session, "b")
    key_a = await make_key(session, org_a, "keyaaaaa")
    key_b = await make_key(session, org_b, "keybbbbb")
    session.add(UsageEvent(org_id=org_a.id, key_id=key_a.id, request_id="req-1", ts=NOW))
    session.add(UsageEvent(org_id=org_b.id, key_id=key_b.id, request_id="req-1", ts=NOW))
    await session.flush()


async def test_hourly_rollup_is_one_row_per_org_per_hour(session: AsyncSession) -> None:
    org = await make_org(session)
    session.add(UsageHourly(org_id=org.id, hour_start=NOW, count=1))
    await session.flush()
    session.add(UsageHourly(org_id=org.id, hour_start=NOW, count=1))
    with pytest.raises(IntegrityError, match="pk_usage_hourly"):
        await session.flush()


async def test_hourly_count_cannot_go_negative(session: AsyncSession) -> None:
    org = await make_org(session)
    session.add(UsageHourly(org_id=org.id, hour_start=NOW, count=-1))
    with pytest.raises(IntegrityError, match="ck_usage_hourly_count_non_negative"):
        await session.flush()
