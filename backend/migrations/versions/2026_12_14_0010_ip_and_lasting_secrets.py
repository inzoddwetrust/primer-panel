"""DM-310: a server's address as its agent last came (``server_states.ip``);
a server's secrets outlive it (the owner's word 14.12) -- ``passport_secrets``
no more goes with its server: a row of its own (``id``), its project and the
name of its server kept, the server NULL once it is removed, the server it was
sealed for kept (``sealed_for``: the associated data of its seal).

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("server_states", sa.Column("ip", sa.String(45), nullable=True))
    op.add_column(
        "passport_secrets",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
    )
    op.add_column("passport_secrets", sa.Column("sealed_for", sa.Uuid(), nullable=True))
    op.add_column("passport_secrets", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.add_column(
        "passport_secrets", sa.Column("source_server", sa.String(255), nullable=True)
    )
    op.execute(
        "UPDATE passport_secrets AS s SET sealed_for = s.server_id, "
        "project_id = v.project_id, source_server = v.name "
        "FROM servers AS v WHERE v.id = s.server_id"
    )
    op.alter_column("passport_secrets", "sealed_for", nullable=False)
    op.alter_column("passport_secrets", "project_id", nullable=False)
    op.alter_column("passport_secrets", "source_server", nullable=False)
    op.drop_constraint("passport_secrets_pkey", "passport_secrets", type_="primary")
    op.create_primary_key("passport_secrets_pkey", "passport_secrets", ["id"])
    op.drop_constraint(
        "passport_secrets_server_id_fkey", "passport_secrets", type_="foreignkey"
    )
    op.alter_column("passport_secrets", "server_id", nullable=True)
    op.create_foreign_key(
        "passport_secrets_server_id_fkey",
        "passport_secrets",
        "servers",
        ["server_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "passport_secrets_project_id_fkey",
        "passport_secrets",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_passport_secrets_server_path", "passport_secrets", ["server_id", "path"]
    )


def downgrade() -> None:
    op.execute("DELETE FROM passport_secrets WHERE server_id IS NULL")
    op.drop_constraint(
        "uq_passport_secrets_server_path", "passport_secrets", type_="unique"
    )
    op.drop_constraint(
        "passport_secrets_project_id_fkey", "passport_secrets", type_="foreignkey"
    )
    op.drop_constraint(
        "passport_secrets_server_id_fkey", "passport_secrets", type_="foreignkey"
    )
    op.alter_column("passport_secrets", "server_id", nullable=False)
    op.create_foreign_key(
        "passport_secrets_server_id_fkey",
        "passport_secrets",
        "servers",
        ["server_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("passport_secrets_pkey", "passport_secrets", type_="primary")
    op.create_primary_key(
        "passport_secrets_pkey", "passport_secrets", ["server_id", "path"]
    )
    for column in ("source_server", "project_id", "sealed_for", "id"):
        op.drop_column("passport_secrets", column)
    op.drop_column("server_states", "ip")
