"""``Project`` and ``Server`` (PRIMER-PANEL-TZ-1 section 2).

A project is the line of visibility: every row of the Panel's own data
belongs to exactly one project, and a row of a project the person has no
access to is "not found". A project is of one of two kinds: ``product`` --
one product with all its instances -- or ``service`` -- a shared external
service on its own servers; people of product projects have no access to a
service project.

A server is an instance: a box registered by a one-time token of its
project (DM-153, ``app.agent``). It holds the box's identity -- ``box_id``,
which the Panel minted at the registration, and the public half of its key
(ed25519): the box signs every request with the other half, which never
leaves the box. The box's state is ``server_states``. Nothing is deleted: a
project is archived, a server detached.

``ProjectRepo`` (DM-235): a repository the project may read besides its own
(``projects.repo``, always its own and no row) -- a package, a service; the
Panel reads GitHub through its app only for these (``app.github.lists``).
Only the Panel's owner adds or removes one.
"""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ProjectKind(StrEnum):
    PRODUCT = "product"
    SERVICE = "service"


class ServerRole(StrEnum):
    """The role of a server, as its passport names it (contract 1)."""

    TEST = "test"
    PROD = "prod"
    PREVIEW = "preview"


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("kind IN ('product', 'service')", name="ck_projects_kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(63), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))
    repo: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Server(Base):
    __tablename__ = "servers"
    __table_args__ = (
        CheckConstraint("role IN ('test', 'prod', 'preview')", name="ck_servers_role"),
        # DM-241: the box's facts come together -- or the server waits
        CheckConstraint(
            "(box_id IS NULL) = (box_key_public IS NULL) AND (box_id IS NOT NULL"
            " OR (age_key_public IS NULL AND registered_at IS NULL))",
            name="ck_servers_connected",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    name: Mapped[str] = mapped_column(String(63), unique=True)
    role: Mapped[str] = mapped_column(String(16))
    # DM-241: None -- the server waits for its box (its passport is in the
    # Panel, the box has not registered yet)
    box_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    box_key_public: Mapped[str | None] = mapped_column(String(64))
    age_key_public: Mapped[str | None] = mapped_column(String(62))
    # DM-252: the destroy --all whose green verdict removes the server
    removal_command: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # DM-228: the backup the first install puts back (``install --restore``)
    install_restore: Mapped[str | None] = mapped_column(String(128))
    # DM-317: the server ran its product before it was connected -- its
    # passport came from its box, and no install is queued for it
    came_running: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectRepo(Base):
    """A repository of GitHub the project may read besides its own (DM-235):
    ``owner/name`` as the owner typed it, one a project whatever its case."""

    __tablename__ = "project_repos"
    __table_args__ = (
        Index(
            "uq_project_repos_name",
            "project_id",
            text("lower(repo)"),
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"))
    repo: Mapped[str] = mapped_column(String(200))
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
