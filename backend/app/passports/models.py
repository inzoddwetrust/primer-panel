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

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, Text, func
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
    __tablename__ = "passport_secrets"

    server_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("servers.id", ondelete="CASCADE"), primary_key=True
    )
    path: Mapped[str] = mapped_column(String(255), primary_key=True)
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
