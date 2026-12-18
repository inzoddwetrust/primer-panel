"""DM-323: the Panel speaks English alone (the owner's word 08.12, 16.12: no
Russian) -- no person chooses a language any more: ``users.language`` and its
check go.

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_users_language", "users", type_="check")
    op.drop_column("users", "language")


def downgrade() -> None:
    # the column comes back empty: the person's choice of then is not kept
    op.add_column("users", sa.Column("language", sa.String(8), nullable=True))
    op.create_check_constraint(
        "ck_users_language", "users", "language ~ '^[a-z]{2,3}$'"
    )
