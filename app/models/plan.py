from sqlalchemy import BigInteger, CheckConstraint, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Plan(Base):
    """Limits are data, not code, so an operator can change them without a deploy."""

    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint("rate_per_sec > 0", name="rate_positive"),
        CheckConstraint("burst >= 1", name="burst_positive"),
        CheckConstraint("monthly_quota >= 0", name="quota_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    # Token bucket: refill rate and bucket size (see DESIGN.md, D5).
    rate_per_sec: Mapped[float] = mapped_column(Float)
    burst: Mapped[int] = mapped_column(Integer)
    monthly_quota: Mapped[int] = mapped_column(BigInteger)
