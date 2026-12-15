"""DM-317: a server that runs already is connected without an install -- its
passport comes from its box once, by the token of its project
(``registration_tokens.server_id`` NULL until that passport makes the server,
as PRIMER-PANEL-TZ-1 4 has it), and the server keeps that it came running
(``servers.came_running``): the Panel queues it no ``install``.

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("registration_tokens", "server_id", nullable=True)
    op.add_column(
        "servers",
        sa.Column(
            "came_running", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("servers", "came_running")
    # a token of no server is no token of the old form: it made nothing yet
    op.execute("DELETE FROM registration_tokens WHERE server_id IS NULL")
    op.alter_column("registration_tokens", "server_id", nullable=False)
