"""DM-377: ``key-look`` ("Check the key") is taken while the run that waits for
a key holds the box -- the index of "one ``taken`` per server" leaves it out,
as ``stop-run``; ``commands.attended`` -- whether a person started the command
(an automatic update is the Panel's own: its run waits for no key).

Revision ID: 0016
Revises: 0015
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _index(where: str) -> None:
    op.drop_index("uq_commands_one_taken", table_name="commands")
    op.create_index(
        "uq_commands_one_taken",
        "commands",
        ["server_id"],
        unique=True,
        postgresql_where=sa.text(where),
    )


def upgrade() -> None:
    _index("state = 'taken' AND verb NOT IN ('stop-run', 'key-look')")
    op.add_column(
        "commands",
        sa.Column(
            "attended", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("commands", "attended")
    # a key-look taken beside a run is a second taken of its server: the old
    # index does not hold it -- it is expired, as a command that will not end
    op.execute(
        "UPDATE commands SET state = 'expired' "
        "WHERE state = 'taken' AND verb = 'key-look'"
    )
    _index("state = 'taken' AND verb <> 'stop-run'")
