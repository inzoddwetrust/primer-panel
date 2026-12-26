"""DM-235: ``project_repos`` -- the repositories of GitHub a project may read
besides its own (``projects.repo``, which is no row: always the project's).
Filled from what the project's servers already hold: the repositories of the
packages of their passports and of the brand their box measured. A service's
repository is in neither (the lock names no repository): the Panel's owner
adds it by hand. A passport that does not read, a snapshot of another form,
a repository not of GitHub -- passed over, not a failure. The code of the app
is not imported: the migration reads the rows as they are.

Revision ID: 0017
Revises: 0016
"""

import json
import re
from collections.abc import Iterator, Sequence

import sqlalchemy as sa
import yaml
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GITHUB = re.compile(
    r"^(?:git@github\.com:|https://github\.com/|ssh://git@(?:ssh\.)?github\.com(?::\d+)?/)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
"""The addresses of a repository of GitHub (``app.fleet.card.GITHUB`` of 0017)."""


def _name(address: object) -> str | None:
    if not isinstance(address, str):
        return None
    found = GITHUB.match(address.strip())
    return None if found is None else f"{found['owner']}/{found['repo']}"


def _packages(text: str) -> Iterator[object]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return
    packages = data.get("packages") if isinstance(data, dict) else None
    if isinstance(packages, dict):
        for package in packages.values():
            if isinstance(package, dict):
                yield package.get("repo")


def _brand(snapshot: object) -> Iterator[object]:
    if isinstance(snapshot, str):
        try:
            snapshot = json.loads(snapshot)
        except ValueError:
            return
    components = snapshot.get("components") if isinstance(snapshot, dict) else None
    brand = components.get("brand") if isinstance(components, dict) else None
    if isinstance(brand, list):
        for slot in brand:
            if isinstance(slot, dict):
                yield slot.get("repo")


def upgrade() -> None:
    op.create_table(
        "project_repos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("repo", sa.String(length=200), nullable=False),
        sa.Column(
            "added_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("added_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["added_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_project_repos_name",
        "project_repos",
        ["project_id", sa.text("lower(repo)")],
        unique=True,
    )
    bind = op.get_bind()
    own = {
        row.id: (_name(row.repo) or "").lower()
        for row in bind.execute(sa.text("SELECT id, repo FROM projects"))
    }
    found: dict[object, dict[str, str]] = {}

    def take(project: object, address: object) -> None:
        name = _name(address)
        if name is None or name.lower() == own.get(project):
            return
        found.setdefault(project, {}).setdefault(name.lower(), name)

    for row in bind.execute(
        sa.text(
            "SELECT s.project_id, p.text FROM passports p "
            "JOIN servers s ON s.id = p.server_id"
        )
    ):
        for address in _packages(row.text):
            take(row.project_id, address)
    for row in bind.execute(
        sa.text(
            "SELECT s.project_id, st.snapshot FROM server_states st "
            "JOIN servers s ON s.id = st.server_id WHERE st.snapshot IS NOT NULL"
        )
    ):
        for address in _brand(row.snapshot):
            take(row.project_id, address)
    for project, names in found.items():
        for name in names.values():
            bind.execute(
                sa.text(
                    "INSERT INTO project_repos (id, project_id, repo) "
                    "VALUES (gen_random_uuid(), :project, :repo) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"project": project, "repo": name},
            )


def downgrade() -> None:
    op.drop_index("uq_project_repos_name", table_name="project_repos")
    op.drop_table("project_repos")
