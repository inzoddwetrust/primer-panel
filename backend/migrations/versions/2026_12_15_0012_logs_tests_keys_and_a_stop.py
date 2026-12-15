"""DM-312: ``stop-run`` is taken while the run it stops holds the box -- the
index of "one ``taken`` per server" leaves it out; ``key-check`` names the run
it puts in the queue again once it is green (``commands.repeat_run``).

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("uq_commands_one_taken", table_name="commands")
    op.create_index(
        "uq_commands_one_taken",
        "commands",
        ["server_id"],
        unique=True,
        postgresql_where=sa.text("state = 'taken' AND verb <> 'stop-run'"),
    )
    op.add_column("commands", sa.Column("repeat_run", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("commands", "repeat_run")
    # a stop-run taken beside a run is a second taken of its server: the old
    # index does not hold it -- it is expired, as a command that will not end
    op.execute(
        "UPDATE commands SET state = 'expired' "
        "WHERE state = 'taken' AND verb = 'stop-run'"
    )
    op.drop_index("uq_commands_one_taken", table_name="commands")
    op.create_index(
        "uq_commands_one_taken",
        "commands",
        ["server_id"],
        unique=True,
        postgresql_where=sa.text("state = 'taken'"),
    )
