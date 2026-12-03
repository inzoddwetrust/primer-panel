"""The servers' passports and secrets in the Panel's base (DM-246, the
owner's word of 02.12): ``passports``, ``passport_secrets`` (each value
encrypted with the Panel's key), ``passport_moves`` (a passport that could not
be moved from primer-ops). The passports are moved by the Panel's background
work after this migration, not here: primer-ops is no part of a deployment.

Revision ID: 0007
Revises: 0006
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _server() -> sa.Column[uuid.UUID]:
    return sa.Column(
        "server_id",
        sa.Uuid(),
        sa.ForeignKey("servers.id", ondelete="CASCADE"),
        primary_key=True,
    )


def upgrade() -> None:
    op.create_table(
        "passports",
        _server(),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("changed_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("sops_file", sa.Text(), nullable=True),
        sa.Column("sops_version", sa.Integer(), nullable=True),
        sa.Column("copied_version", sa.Integer(), nullable=True),
        sa.Column("copy_error", sa.Text(), nullable=True),
        sa.Column("copy_tries", sa.Integer(), server_default="0", nullable=False),
        sa.Column("copy_next_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "passport_secrets",
        _server(),
        sa.Column("path", sa.String(255), primary_key=True),
        sa.Column("value_enc", sa.LargeBinary(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column(
            "set_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("set_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_table(
        "passport_moves",
        _server(),
        sa.Column("said", sa.Text(), nullable=False),
        sa.Column(
            "tried_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("passport_moves")
    op.drop_table("passport_secrets")
    op.drop_table("passports")
