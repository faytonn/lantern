"""placed later points

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13 16:50:22.424452
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:

    op.add_column(
        "projection_points", sa.Column("placed_later", sa.Boolean(), server_default="false", nullable=False)
    )


def downgrade() -> None:

    op.drop_column("projection_points", "placed_later")
