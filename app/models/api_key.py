import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, LargeBinary, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

STATUS_ACTIVE = "active"
STATUS_REVOKED = "revoked"


class ApiKey(Base):
    """Only a keyed hash of the secret is stored, never the key (DESIGN.md, D2)."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'revoked')", name="status_valid"),
        # HMAC-SHA256 is always 32 bytes; anything else is a bug (e.g. a plaintext key).
        CheckConstraint("octet_length(secret_hash) = 32", name="hash_is_32_bytes"),
        # status and revoked_at must never disagree.
        CheckConstraint(
            "(status = 'revoked') = (revoked_at IS NOT NULL)", name="revoked_consistent"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    # Public, non-secret lookup part of the key.
    prefix: Mapped[str] = mapped_column(String(16), unique=True)
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(10), server_default=STATUS_ACTIVE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when a key is rotated: the old key keeps working until this moment (D3).
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
