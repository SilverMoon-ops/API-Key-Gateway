import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UsageEvent(Base):
    """One row per served request.

    The unique constraint on (org_id, request_id) is what makes the usage
    pipeline idempotent: redelivered events cannot be counted twice (D8).
    """

    __tablename__ = "usage_events"
    __table_args__ = (
        UniqueConstraint("org_id", "request_id", name="uq_usage_events_org_request"),
        Index("ix_usage_events_org_ts", "org_id", "ts"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    key_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("api_keys.id", ondelete="RESTRICT"))
    request_id: Mapped[str] = mapped_column(String(128))
    # When the request was served (not when the consumer saved it).
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UsageHourly(Base):
    """Rollup for fast "usage over time" queries. Only incremented when a new
    usage_events row was really inserted, so it always equals the event count."""

    __tablename__ = "usage_hourly"
    __table_args__ = (CheckConstraint("count >= 0", name="count_non_negative"),)

    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), primary_key=True
    )
    hour_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(BigInteger, default=0)
