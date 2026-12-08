"""The account of the backups (DM-228).

``backups`` -- one row a backup: the box's id of it (``backup_id`` of the
protocol), whose it is (a server of a project, or the Panel itself), its
manifest (the copy the account keeps -- the one on the backup server is
encrypted), where it lies on the backup server, its state: ``receiving`` --
its files coming, not shown; ``complete`` -- every file laid; ``pruned`` --
taken off the backup server by the rule of keeping.

``backup_files`` -- each file of a backup: its size and sha256 (the
manifest's), and whether it lies whole on the backup server.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Backup(Base):
    __tablename__ = "backups"
    __table_args__ = (
        CheckConstraint("kind IN ('server', 'panel')", name="ck_backups_kind"),
        CheckConstraint(
            "state IN ('receiving', 'complete', 'pruned')", name="ck_backups_state"
        ),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # server | panel
    server_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("servers.id", ondelete="CASCADE")
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE")
    )
    run_id: Mapped[str | None] = mapped_column(String(64))
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    manifest: Mapped[dict[str, object]] = mapped_column(JSONB)
    place: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16))
    bytes: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BackupFile(Base):
    __tablename__ = "backup_files"

    backup_id: Mapped[str] = mapped_column(
        ForeignKey("backups.id", ondelete="CASCADE"), primary_key=True
    )
    file: Mapped[str] = mapped_column(Text, primary_key=True)
    bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    stored: Mapped[bool] = mapped_column(Boolean, server_default="false")
