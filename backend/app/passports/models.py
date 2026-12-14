"""A server's passport and its secrets, in the Panel's base (DM-246).

``passports`` -- one row a server: the passport's text (YAML, as the
Panel writes it -- its secrets' values not in it, each a ``SECRET`` there),
its version, who changed it and when; the file made for the box (``sops``,
encrypted for the box, the Panel and the owner) and the version it is of; the
copy in primer-ops -- the version that went there, the last refusal, the next
try.

``passport_secrets`` -- the values of the secrets, each encrypted with the
Panel's key (``app.passports.crypto``), bound to its server and its path.

``passport_moves`` -- a server whose passport could not be moved from
primer-ops into the base (its file did not read): why, and when it was tried.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Passport(Base):
    __tablename__ = "passports"

    server_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("servers.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # the file the box takes (sops, for the box, the Panel and the owner)
    sops_file: Mapped[str | None] = mapped_column(Text)
    sops_version: Mapped[int | None] = mapped_column(Integer)
    # the copy in primer-ops
    copied_version: Mapped[int | None] = mapped_column(Integer)
    copy_error: Mapped[str | None] = mapped_column(Text)
    copy_tries: Mapped[int] = mapped_column(Integer, server_default="0")
    copy_next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PassportSecret(Base):
    """A secret of a server's passport, sealed. Changed by DM-310 (the owner's
    word 14.12): it outlives its server -- ``server_id`` NULL once the server
    is removed, its project and the server's name kept, the server it was
    sealed for (``sealed_for``) the associated data of its seal -- offered to
    a new server of the project."""

    __tablename__ = "passport_secrets"
    __table_args__ = (
        UniqueConstraint("server_id", "path", name="uq_passport_secrets_server_path"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    server_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("servers.id", ondelete="SET NULL")
    )
    sealed_for: Mapped[uuid.UUID] = mapped_column(Uuid)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE")
    )
    source_server: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(String(255))
    value_enc: Mapped[bytes] = mapped_column(LargeBinary)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    set_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    set_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class PassportMove(Base):
    __tablename__ = "passport_moves"

    server_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("servers.id", ondelete="CASCADE"), primary_key=True
    )
    said: Mapped[str] = mapped_column(Text)
    tried_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
