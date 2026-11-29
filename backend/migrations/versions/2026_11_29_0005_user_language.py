"""The language a person chose for the Panel (DM-229): it follows the person
between devices. Empty -- the person chose none, the browser's is taken. A
short language code (``en``, ``ru``); which of them the instance offers is the
frontend's -- a new language is a file of texts, not a change of the database.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("language", sa.String(8), nullable=True))
    op.create_check_constraint(
        "ck_users_language", "users", "language ~ '^[a-z]{2,3}$'"
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_language", "users", type_="check")
    op.drop_column("users", "language")
