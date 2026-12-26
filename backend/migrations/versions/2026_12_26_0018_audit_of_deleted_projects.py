"""DM-235 (delivery 2a): a project deleted for good leaves its trail. The
foreign key of ``audit.project_id`` goes: the trail is only added to (the
trigger of 0002 refuses ``UPDATE``, so ``ON DELETE SET NULL`` cannot be), and
its rows keep the id of a project that is no more. The column and its index
stay; the trigger is not touched.

Revision ID: 0018
Revises: 0017
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("audit_project_id_fkey", "audit", type_="foreignkey")


def downgrade() -> None:
    # rows of a deleted project would break the key: going down, the key is
    # put back only over the projects that are (NOT VALID -- old rows unread)
    op.create_foreign_key(
        "audit_project_id_fkey",
        "audit",
        "projects",
        ["project_id"],
        ["id"],
        postgresql_not_valid=True,
    )
