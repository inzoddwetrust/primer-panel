"""The version a box's machine was on when ``self-update`` was asked
(DM-221): the card of a server says "the machine updated: X -> Y", and X is
nowhere else -- the Panel keeps the last heartbeat only, and the steps of the
update do not carry it. Filled when the command is queued; nothing before
this revision had it.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("commands", sa.Column("machine_from", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("commands", "machine_from")
