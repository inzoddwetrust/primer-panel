"""The Panel's people in comms' address book (DM-249).

comms 4.6's door of the AI clients (comms-auth, the domain auth) signs in
only a person of its book -- by the Telegram id Telegram proves -- and gives
the rights of the roles that person's snapshot names (comms
``app/oauth/signin.py``, ``app/oauth/consent.py``). The Panel puts there
exactly the people who may connect an AI assistant, and the ones it put there
before, as they are now:

- ``roles: [person]`` -- an active person holding the grant ``mcp``, or the
  superadmin (who holds every grant, computed); ``roles: []`` -- anybody else
  the book holds: comms then has nothing to grant them, and revokes their
  connections at their next refresh (comms ``app/oauth/tokens.py``);
- ``active`` -- the account not deactivated: a snapshot of ``active: false``
  revokes every connection of the person in comms at once;
- ``telegram_id`` -- the account's; no address, no language, no zone: the
  Panel keeps none of them (``null`` is a value of comms' snapshot).

THE VERSION. comms applies a snapshot only when its version is higher than
the one it holds. A round takes each person's row ``FOR UPDATE``, adds one to
``users.comms_version``, reads the snapshot of that version and commits; the
call to comms goes after the commit, outside any lock. The writers of what a
snapshot reads -- a grant given or revoked, a deactivation -- hold the same
row ``FOR UPDATE`` (``app.access.service``): a version is read either before
such a change or after its commit, never halfway; two rounds or a round and a
change give two versions, and comms keeps the higher one whatever the order
of their calls.

WHEN. After each change of the grant ``mcp`` or of an account (the routes wake
the work) and every ``EVERY_S`` -- at the start too: a new superadmin of the
passport, whom no route announces, is in the book within a round. A round
sends every snapshot again (``KNOWN CEILING`` below). comms not answering,
or answering off its form, loses nothing: the next round sends a newer
version.

KNOWN CEILING (DM-249):
1. mechanics -- every round adds a version for every person of the book and
   sends it, changed or not; the book is the few people who may connect an
   assistant, a round every ten minutes: a few calls, a few rows;
2. status -- acknowledged by design;
3. task -- none: nothing waits on it;
4. trigger -- the book reaches a size where a round's calls show in comms'
   load, or in the Panel's;
5. agreed fix -- keep the digest of the last snapshot comms applied and skip
   a person whose snapshot is the same;
6. rejected -- reading comms' book to compare: it names no roles, so a
   change of a role cannot be seen there.
"""

import asyncio
import logging
import uuid
from contextlib import suppress
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.comms import (
    CommsClient,
    CommsOffFormError,
    CommsUnreachableError,
    put_person,
)
from app.access.models import PanelGrant, User
from app.access.permissions import PanelGrantKind
from app.core.state import Core

logger = logging.getLogger(__name__)

EVERY_S = 600
"""A round every ten minutes (the dispatcher's word on the gate of DM-249)."""

ROLE = "person"
"""The one role of comms-profile/types.yaml `oauth.roles`: read and act."""


@dataclass(frozen=True)
class Snapshot:
    """One person's snapshot of one version, as comms' PUT takes it."""

    person: uuid.UUID
    version: int
    telegram_id: int
    active: bool
    roles: tuple[str, ...]

    def body(self) -> dict[str, object]:
        return {
            "version": self.version,
            "telegram_id": self.telegram_id,
            "email": None,
            "locale": None,
            "timezone": None,
            "active": self.active,
            "roles": list(self.roles),
        }


async def holds_mcp(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """Whether the person holds the grant ``mcp`` now."""
    found = await session.scalar(
        select(PanelGrant.id).where(
            PanelGrant.user_id == user_id,
            PanelGrant.grant == PanelGrantKind.MCP.value,
            PanelGrant.revoked_at.is_(None),
        )
    )
    return found is not None


async def may_connect(
    session: AsyncSession, user: User, superadmin_telegram_id: int
) -> bool:
    """Whether the person may connect an AI assistant now: active, and the
    superadmin or holding ``mcp``."""
    if user.deactivated_at is not None:
        return False
    if user.telegram_id == superadmin_telegram_id:
        return True
    return await holds_mcp(session, user.id)


async def _book(session: AsyncSession, superadmin_telegram_id: int) -> list[uuid.UUID]:
    """The people the book holds or must hold: the superadmin, every holder
    of ``mcp``, everyone a snapshot was sent of before."""
    granted = select(PanelGrant.user_id).where(
        PanelGrant.grant == PanelGrantKind.MCP.value,
        PanelGrant.revoked_at.is_(None),
    )
    rows = await session.scalars(
        select(User.id)
        .where(
            or_(
                User.telegram_id == superadmin_telegram_id,
                User.id.in_(granted),
                User.comms_version > 0,
            )
        )
        .order_by(User.id)
    )
    return list(rows)


async def stage(core: Core, person: uuid.UUID) -> Snapshot | None:
    """The person's next snapshot, its version taken under the row's lock and
    committed; ``None`` -- no such person."""
    async with core.sessions() as session, session.begin():
        user = await session.scalar(
            select(User).where(User.id == person).with_for_update()
        )
        if user is None:
            return None
        user.comms_version += 1
        allowed = await may_connect(session, user, core.settings.superadmin_telegram_id)
        return Snapshot(
            person=user.id,
            version=user.comms_version,
            telegram_id=user.telegram_id,
            active=user.deactivated_at is None,
            roles=(ROLE,) if allowed else (),
        )


async def send(comms: CommsClient, snapshot: Snapshot) -> bool:
    """The snapshot to comms; whether comms took it (applied, or holding a
    newer one). A failure is said in a line and left to the next round."""
    try:
        refused = await put_person(comms, str(snapshot.person), snapshot.body())
    except (CommsUnreachableError, CommsOffFormError) as error:
        logger.warning(
            "a snapshot not in comms' book: %s",
            error,
            extra={"event": "mcp.book.failed", "ctx": {"reason": str(error)}},
        )
        return False
    if refused is not None:
        logger.info(
            "comms holds a newer snapshot: %s",
            refused,
            extra={"event": "mcp.book.refused", "ctx": {"class": refused}},
        )
    return True


async def round_once(core: Core) -> int:
    """One round: every person of the book, a new version each, sent; the
    number comms took. comms not connected -- nothing to do."""
    comms = core.comms
    if comms is None:
        return 0
    async with core.sessions() as session:
        people = await _book(session, core.settings.superadmin_telegram_id)
    taken = 0
    for person in people:
        snapshot = await stage(core, person)
        if snapshot is not None and await send(comms, snapshot):
            taken += 1
    return taken


async def worker(core: Core, wake: asyncio.Event) -> None:
    """Rounds: at the start, after each change (``wake``) and every
    ``EVERY_S``; a round that fails is said -- a warning with its words: it
    fails no request, and the next round comes."""
    while True:
        wake.clear()
        try:
            await round_once(core)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "a round of comms' book failed: %s",
                f"{type(error).__name__}: {error}",
                extra={"event": "mcp.book.round_failed"},
            )
        with suppress(TimeoutError):
            await asyncio.wait_for(wake.wait(), EVERY_S)
