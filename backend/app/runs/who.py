"""Who started a run and what a machine update changed (DM-221): the words of
the card, the history and the run's page.

- **Who** -- a run a command of the Panel started is its person's: the one who
  asked the command (``commands.requested_by``), and how (changed by DM-249:
  ``via`` -- a button, or an AI assistant for the person). Any other run is told by the
  machine's own actor (contract 2: ``via``): ``timer`` -- by itself, ``local``
  -- from the console of the box, ``panel`` without a command the Panel knows
  -- through the Panel; a run with no header -- not known.
- **The machine updated: X -> Y** -- a green verified ``self-update``: Y is its
  tag, X the box's machine when the command was asked (``commands.
  machine_from``, kept at the queue); a run from the console has no X.
"""

import uuid
from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import User
from app.agent.models import Command, Run

SELF_UPDATE = "self-update"
VIA: dict[str, Literal["timer", "console", "panel"]] = {
    "timer": "timer",
    "local": "console",
    "panel": "panel",
}


class StartedBy(BaseModel):
    kind: Literal["person", "timer", "console", "panel", "unknown"]
    user_id: uuid.UUID | None = None
    name: str | None = None
    # DM-249: a person's run -- how its command came: ``panel`` (a button) or
    # ``mcp`` (an AI assistant acting for the person); None -- no person's
    via: Literal["panel", "mcp"] | None = None


class MachineUpdate(BaseModel):
    """``from`` -- the machine before (``None``: not known), ``to`` -- after."""

    model_config = ConfigDict(serialize_by_alias=True, populate_by_name=True)

    from_: str | None = Field(alias="from")
    to: str | None
    run_id: str

    @classmethod
    def of(cls, run_id: str, tag: object, machine_from: str | None) -> "MachineUpdate":
        to = tag[1:] if isinstance(tag, str) and tag.startswith("v") else None
        return cls(from_=machine_from, to=to, run_id=run_id)


def _name(user: User) -> str:
    return user.first_name or user.username or str(user.telegram_id)


async def started_by(
    session: AsyncSession, runs: Iterable[Run]
) -> dict[str, StartedBy]:
    """Who started each of ``runs``, by its run id."""
    runs = list(runs)
    commands = [run.command_id for run in runs if run.command_id is not None]
    people: dict[uuid.UUID, User] = {}
    ways: dict[uuid.UUID, str] = {}
    if commands:
        found = await session.execute(
            select(Command.id, Command.via, User)
            .join(User, User.id == Command.requested_by)
            .where(Command.id.in_(commands))
        )
        rows = found.all()
        people = {command_id: user for command_id, _, user in rows}
        ways = {command_id: way for command_id, way, _ in rows}
    told: dict[str, StartedBy] = {}
    for run in runs:
        command = run.command_id
        person = None if command is None else people.get(command)
        if command is not None and person is not None:
            told[run.run_id] = StartedBy(
                kind="person",
                user_id=person.id,
                name=_name(person),
                via="mcp" if ways.get(command) == "mcp" else "panel",
            )
            continue
        via = (run.actor or {}).get("via")
        kind = VIA.get(via, "unknown") if isinstance(via, str) else "unknown"
        told[run.run_id] = StartedBy(kind=kind)
    return told


async def machine_from(session: AsyncSession, run: Run) -> str | None:
    """The box's machine when the run's ``self-update`` was asked."""
    if run.command_id is None:
        return None
    command = await session.get(Command, run.command_id)
    return None if command is None else command.machine_from
