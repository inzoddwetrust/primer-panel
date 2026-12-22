"""DM-249: the Panel's /mcp -- an AI assistant acts for a person.

- ``panel_grants.grant`` may be ``mcp``: the grant of the Panel's level that
  lets a person connect an AI assistant (the owner's word 03.12: a right of
  the Panel's own, given by the superadmin; the superadmin holds it always);
- ``commands.via`` -- how the command came: ``panel`` (a button of the Panel,
  every command before this revision) or ``mcp`` (an AI assistant, for the
  person of ``requested_by``): the history says "through MCP";
- ``users.comms_version`` -- the version of the person's last snapshot in
  comms' address book (comms 4.6: the door of the AI clients signs in only a
  person of the book, and gives only the rights of the roles its snapshot
  names; a snapshot is applied only when its version is higher). 0 -- none
  sent.

Revision ID: 0015
Revises: 0014
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_panel_grants_grant", "panel_grants", type_="check")
    op.create_check_constraint(
        "ck_panel_grants_grant", "panel_grants", "\"grant\" IN ('support', 'mcp')"
    )
    op.add_column(
        "commands",
        sa.Column("via", sa.String(8), server_default="panel", nullable=False),
    )
    op.create_check_constraint("ck_commands_via", "commands", "via IN ('panel', 'mcp')")
    op.add_column(
        "users",
        sa.Column("comms_version", sa.BigInteger(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "comms_version")
    op.drop_constraint("ck_commands_via", "commands", type_="check")
    op.drop_column("commands", "via")
    # a grant of mcp has no place below this revision: it goes with it
    op.execute("DELETE FROM panel_grants WHERE \"grant\" = 'mcp'")
    op.drop_constraint("ck_panel_grants_grant", "panel_grants", type_="check")
    op.create_check_constraint(
        "ck_panel_grants_grant", "panel_grants", "\"grant\" IN ('support')"
    )
