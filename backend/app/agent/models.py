"""The Panel's copies of what boxes say (PRIMER-PANEL-TZ-1 sections 2 and 4).

- ``ServerState`` -- one row per server, rewritten by every heartbeat: when it
  was heard, its versions, its lock, the journals without a verdict and the
  full form ``box-state.v1`` when the heartbeat carries it;
- ``RegistrationToken`` -- one-time, an hour, the sha256 kept, never the token;
- ``Command`` -- a verb of the machine for one server, put in the queue by a
  person: ``queued`` -> ``taken`` -> ``done`` / ``refused`` / ``expired`` /
  ``canceled``; one ``taken`` per server, held by a partial unique index;
- ``Run``, ``Event``, ``Verdict`` -- the run, the lines of its journal by
  ``(run_id, seq)`` and its verdict in the box's envelope. They outlive the
  box; a verdict whose signature does not hold is kept with ``verified:
  false``;
- ``AutoUpdate`` (DM-325) -- one row per test server: the token of its
  address "update now", the branch it updates to, the time of its daily
  update (none -- off), the day it last queued one and its last command.
"""

import uuid
from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class CommandState(StrEnum):
    QUEUED = "queued"
    TAKEN = "taken"
    DONE = "done"
    REFUSED = "refused"
    EXPIRED = "expired"
    CANCELED = "canceled"


class ServerState(Base):
    __tablename__ = "server_states"

    server_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("servers.id"), primary_key=True
    )
    last_heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    measured_at: Mapped[str] = mapped_column(String(32))
    machine_version: Mapped[str] = mapped_column(String(64))
    protocol_version: Mapped[int] = mapped_column(Integer)
    lock_open_by: Mapped[list[str]] = mapped_column(JSONB)
    journals_without_verdict: Mapped[list[str]] = mapped_column(JSONB)
    last_run_id: Mapped[str | None] = mapped_column(String(32))
    snapshot: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    # DM-310: the address the agent last came from (``app.core.client_ip``)
    ip: Mapped[str | None] = mapped_column(String(45))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RegistrationToken(Base):
    __tablename__ = "registration_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # DM-241: the token of one server, from its issue; changed by DM-317: a
    # token of a server that runs already names none until the passport its
    # box sends makes the server
    server_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("servers.id"))


class Command(Base):
    __tablename__ = "commands"
    __table_args__ = (
        CheckConstraint(
            "state IN ('queued', 'taken', 'done', 'refused', 'expired', 'canceled')",
            name="ck_commands_state",
        ),
        # DM-249: a button of the Panel, or an AI assistant for the person
        CheckConstraint("via IN ('panel', 'mcp')", name="ck_commands_via"),
        # changed by DM-312: ``stop-run`` is taken while the run it stops
        # holds the box -- it is no second run; changed by DM-377: nor is
        # ``key-look``, taken while the run waits for its key
        Index(
            "uq_commands_one_taken",
            "server_id",
            unique=True,
            postgresql_where=text(
                "state = 'taken' AND verb NOT IN ('stop-run', 'key-look')"
            ),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    server_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("servers.id"), index=True)
    verb: Mapped[str] = mapped_column(String(64))
    args: Mapped[dict[str, object]] = mapped_column(JSONB)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()")
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(16))
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[str | None] = mapped_column(String(32))
    refusal: Mapped[str | None] = mapped_column(String(32))
    # DM-241: why it was refused before a run, as the machine says it
    # (``cli-refusal.v1``; None -- the agent's own refusal, or none said)
    refusal_reason: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    # self-update only: the box's machine when the command was asked (DM-221)
    machine_from: Mapped[str | None] = mapped_column(String(64))
    # DM-312: key-check only -- the run whose verb and arguments go to the
    # queue again once this one is green ("I added the key")
    repeat_run: Mapped[str | None] = mapped_column(String(32))
    # DM-249: how it came -- ``panel`` (a button) or ``mcp`` (an AI assistant
    # acting for ``requested_by``); the history says it
    via: Mapped[str] = mapped_column(String(8), server_default=text("'panel'"))
    # DM-377: a person started it and is there to press "Check the key"; false
    # -- the Panel by itself (an automatic update): its run waits for no key
    attended: Mapped[bool] = mapped_column(server_default=text("true"))


class Run(Base):
    __tablename__ = "runs"

    run_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    server_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("servers.id"), index=True)
    command_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("commands.id"))
    verb: Mapped[str | None] = mapped_column(String(64))
    actor: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    started_at: Mapped[str | None] = mapped_column(String(32))
    ended_at: Mapped[str | None] = mapped_column(String(32))
    outcome: Mapped[str | None] = mapped_column(String(16))


class Event(Base):
    __tablename__ = "events"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[str] = mapped_column(String(32))
    body: Mapped[dict[str, object]] = mapped_column(JSONB)


class Verdict(Base):
    __tablename__ = "verdicts"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), primary_key=True)
    server_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("servers.id"), index=True)
    body: Mapped[dict[str, object]] = mapped_column(JSONB)
    envelope_signature: Mapped[str] = mapped_column(Text)
    verified: Mapped[bool] = mapped_column(Boolean)
    signed_on_send: Mapped[bool] = mapped_column(Boolean)
    report_llm: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AutoUpdate(Base):
    """The update of a test server without the Panel's screen (DM-325)."""

    __tablename__ = "auto_updates"

    server_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("servers.id", ondelete="CASCADE"), primary_key=True
    )
    # shown to the people of the Panel as it is (the owner's word 0.3)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    branch: Mapped[str] = mapped_column(String(200))
    # UTC; None -- no daily update
    daily_at: Mapped[time | None] = mapped_column(Time)
    last_day: Mapped[date | None] = mapped_column(Date)
    last_command_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("commands.id", ondelete="SET NULL")
    )
    made_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    made_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
