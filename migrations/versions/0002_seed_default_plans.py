"""seed default plans

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # name, rate_per_sec, burst, monthly_quota. Operators can add more plans later.
    op.execute(
        """
        INSERT INTO plans (name, rate_per_sec, burst, monthly_quota) VALUES
            ('free', 5, 10, 10000),
            ('pro', 50, 100, 1000000)
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM plans WHERE name IN ('free', 'pro')")
