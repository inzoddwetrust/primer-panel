"""The account of the backups (DM-228): ``backups`` and ``backup_files``;
``servers.install_restore`` -- the backup a server's first install puts back.

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # the backup the first install of a server puts back (its id)
    op.add_column(
        "servers", sa.Column("install_restore", sa.String(128), nullable=True)
    )
    op.create_table(
        "backups",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column(
            "server_id",
            sa.Uuid(),
            sa.ForeignKey("servers.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("run_id", sa.String(64), nullable=True),
        sa.Column("made_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("manifest", JSONB(), nullable=False),
        sa.Column("place", sa.Text(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("bytes", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('server', 'panel')", name="ck_backups_kind"),
        sa.CheckConstraint(
            "state IN ('receiving', 'complete', 'pruned')", name="ck_backups_state"
        ),
    )
    op.create_table(
        "backup_files",
        sa.Column(
            "backup_id",
            sa.String(128),
            sa.ForeignKey("backups.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("file", sa.Text(), primary_key=True),
        sa.Column("bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("stored", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("servers", "install_restore")
    op.drop_table("backup_files")
    op.drop_table("backups")
