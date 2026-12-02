"""A server before its box (DM-241): the person drops its passport in the
Panel, and the server is there -- waiting for its box. The box registers with
the one-time token of that server and brings its keys: the signing key
(``box_key_public``) and the age key the Panel puts among the passport's
recipients (``age_key_public``). "Waiting to connect" is ``box_id`` null; the
facts of the box come together or not at all. A server of the old form --
no age key -- goes with its history (the owner's word of 01.12).

A token is the token of one server from the start (``server_id`` not null): a
token of the old form -- of a project, spent by a box that named itself -- is
gone (nothing old is kept, the owner's word of 30.11).

Why a command was refused before a run, as the machine says it
(``cli-refusal.v1``), beside its code: ``commands.refusal_reason``.

Revision ID: 0006
Revises: 0005
"""
# ruff: noqa: S608 -- the statements are the migration's own literals

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONNECTED = (
    "(box_id IS NULL) = (box_key_public IS NULL) AND (box_id IS NOT NULL"
    " OR (age_key_public IS NULL AND registered_at IS NULL))"
)


OLD = "SELECT id FROM servers WHERE age_key_public IS NULL"
# a run names a command of its own server only: the Panel refuses a run of
# another server's command (DM-196, run-foreign)
OLD_RUNS = f"SELECT run_id FROM runs WHERE server_id IN ({OLD})"
OLD_FORM_GOES = (
    # the history goes leaves first -- by the foreign keys of the schema at
    # 0005, read from it (fix of DM-241: the commands went before the runs
    # that name them, runs_command_id_fkey refused):
    #   events.run_id, verdicts.run_id -> runs.run_id
    #   runs.command_id -> commands.id
    #   commands, runs, verdicts, server_states, registration_tokens,
    #   memberships, invites .server_id -> servers.id
    f"DELETE FROM events WHERE run_id IN ({OLD_RUNS})",
    f"DELETE FROM verdicts WHERE run_id IN ({OLD_RUNS}) OR server_id IN ({OLD})",
    f"DELETE FROM runs WHERE run_id IN ({OLD_RUNS})",
    f"DELETE FROM commands WHERE server_id IN ({OLD})",
    f"DELETE FROM server_states WHERE server_id IN ({OLD})",
    f"DELETE FROM registration_tokens WHERE server_id IN ({OLD})",
    # an access given to one of these servers only goes with it -- kept, it
    # would read as an access to the whole project
    f"DELETE FROM memberships WHERE server_id IN ({OLD})",
    f"DELETE FROM invites WHERE server_id IN ({OLD})",
    f"DELETE FROM servers WHERE id IN ({OLD})",
)
"""The statements that take a server of the old form away, children first."""


def upgrade() -> None:
    op.add_column("servers", sa.Column("age_key_public", sa.String(62), nullable=True))
    # A server of the old form -- registered by a box that named itself, with
    # no age key -- goes, with its history (the owner's word of 01.12: no
    # legacy is kept; its box is made anew and connected by its passport).
    # The audit stays: it is only added to, and names a server by its id.
    for statement in OLD_FORM_GOES:
        op.execute(statement)
    op.alter_column("servers", "box_id", nullable=True)
    op.alter_column("servers", "box_key_public", nullable=True)
    op.alter_column("servers", "registered_at", nullable=True, server_default=None)
    op.create_check_constraint("ck_servers_connected", "servers", CONNECTED)
    op.execute("DELETE FROM registration_tokens WHERE server_id IS NULL")
    op.alter_column("registration_tokens", "server_id", nullable=False)
    op.add_column(
        "commands",
        sa.Column("refusal_reason", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("commands", "refusal_reason")
    op.alter_column("registration_tokens", "server_id", nullable=True)
    op.drop_constraint("ck_servers_connected", "servers", type_="check")
    # a server that never had its box cannot go back to a table that wants one
    op.execute(
        "DELETE FROM registration_tokens WHERE server_id IN "
        "(SELECT id FROM servers WHERE box_id IS NULL)"
    )
    op.execute("DELETE FROM servers WHERE box_id IS NULL")
    op.alter_column(
        "servers", "registered_at", nullable=False, server_default=sa.func.now()
    )
    op.alter_column("servers", "box_key_public", nullable=False)
    op.alter_column("servers", "box_id", nullable=False)
    op.drop_column("servers", "age_key_public")
