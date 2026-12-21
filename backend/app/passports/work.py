"""The Panel's background work of the passports (DM-246, P3 and P5 of the
gate): what a change in the base makes, out of the person's request.

- **The file the box takes**: the passport whole -- its text, its secrets'
  values opened in memory -- as YAML on ``sops``' stdin, encrypted for the
  box (once it registered), the Panel and the owner; kept in the base for
  ``GET /agent/v1/passport``, of the version it was made of.
- **The copy in primer-ops**: that very file, a commit of the bot; one not
  laid is tried again (30 s, 2 min, then every 10 min) and said on the
  passport's screen -- it breaks nothing and delays nothing.
- **The move** (once, after migration 0007): a server with no passport in
  the base takes the one of primer-ops; a file that does not read is said
  (``passport_moves``) and the server stays without one until "refresh from
  the store".

One work at a time in the whole Panel: the lock of primer-ops (Postgres,
``ops_lock``). It wakes after each change and every ``EVERY_S``."""

import asyncio
import logging
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update

from app.core.state import Core
from app.ops.lock import ops_lock
from app.ops.passport import (
    DamagedError,
    NotRecipientError,
    age_public_key,
    checked,
    decrypted,
    encrypted,
    passport_path,
    recipients_of,
)
from app.ops.repo import NotAFileError
from app.ops.run import OpsCommandError
from app.passports.crypto import key_of
from app.passports.models import Passport, PassportMove
from app.passports.store import joined, put, text_of, values_of
from app.projects.models import Server

logger = logging.getLogger(__name__)

EVERY_S = 30.0
AGAIN = (timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=10))
"""When a copy that was not laid is tried again: then every 10 minutes."""


def _again(tries: int) -> timedelta:
    return AGAIN[min(tries, len(AGAIN)) - 1] if tries > 0 else AGAIN[0]


async def secrets_key(core: Core) -> bytes:
    """The key of the base's secrets, from the Panel's age key file."""
    text = await asyncio.to_thread(core.ops.places.age_key.read_text)
    return key_of(text)


async def _recipients(core: Core, server: Server) -> list[str]:
    panel = age_public_key(await asyncio.to_thread(core.ops.places.age_key.read_text))
    found = [panel, core.settings.ops_owner_age]
    if server.age_key_public is not None:
        found.append(server.age_key_public)
    return found


async def fresh(core: Core, server_id: uuid.UUID) -> bool:
    """Whether the box's file is of the passport's version now and for every
    recipient it is to have -- read without the lock: a box that asks for its
    passport waits for no copy in primer-ops."""
    async with core.sessions() as session:
        server = await session.get(Server, server_id)
        row = await session.get(Passport, server_id)
        if server is None or row is None or row.sops_file is None:
            return False
        recipients = await _recipients(core, server)
        return row.sops_version == row.version and set(recipients) <= set(
            recipients_of(row.sops_file.encode())
        )


async def build(core: Core, server_id: uuid.UUID) -> bool:
    """The box's file of the passport's version now (the caller holds the
    lock); whether there is one now. Made again when the version moved or
    the box's key is not among its recipients."""
    key = await secrets_key(core)
    async with core.sessions() as session:
        server = await session.get(Server, server_id)
        row = await session.get(Passport, server_id)
        if server is None or row is None:
            return False
        recipients = await _recipients(core, server)
        fresh = (
            row.sops_file is not None
            and row.sops_version == row.version
            and set(recipients) <= set(recipients_of(row.sops_file.encode()))
        )
        if fresh:
            return True
        version = row.version
        whole = joined(row.text, await values_of(session, key, server_id))
    plain = text_of(whole).encode()
    content = await encrypted(core.ops.places, plain, recipients)
    async with core.sessions() as session, session.begin():
        await session.execute(
            update(Passport)
            .where(Passport.server_id == server_id, Passport.version == version)
            .values(sops_file=content.decode(), sops_version=version)
        )
    return True


async def _behind(core: Core, server_id: uuid.UUID, said: str) -> None:
    """The copy held back: its words and the time of the next try."""
    async with core.sessions() as session, session.begin():
        row = await session.get(Passport, server_id, with_for_update=True)
        if row is None:
            return
        row.copy_error = said
        row.copy_tries += 1
        row.copy_next_at = datetime.now(UTC) + _again(row.copy_tries)


async def copy(core: Core, server_id: uuid.UUID) -> None:
    """The box's file laid in primer-ops (the caller holds the lock); a
    refusal kept with its words and the time of the next try."""
    async with core.sessions() as session:
        server = await session.get(Server, server_id)
        row = await session.get(Passport, server_id)
        if server is None or row is None or row.sops_file is None:
            return
        if row.copied_version == row.sops_version:
            return
        name, content, version = server.name, row.sops_file, row.sops_version
    repo = core.ops
    try:
        head = await repo.head()
        if head is None:
            raise OpsCommandError("git fetch", 1, "other", "primer-ops has no branch")
        message = f"passport {name}: v{version}, a copy of the Panel\n"
        commit = await repo.commit(head, passport_path(name), content.encode(), message)
        if not await repo.push(commit):
            raise OpsCommandError("git push", 1, "other", "primer-ops moved meanwhile")
    except (OpsCommandError, OSError) as error:
        said = str(error)
        logger.warning(
            "the copy of a passport was not laid",
            extra={
                "event": "passport.copy_failed",
                "ctx": {"server": name, "said": said},
            },
        )
        await _behind(core, server_id, said)
        return
    async with core.sessions() as session, session.begin():
        await session.execute(
            update(Passport)
            .where(Passport.server_id == server_id, Passport.sops_version == version)
            .values(
                copied_version=version, copy_error=None, copy_tries=0, copy_next_at=None
            )
        )


async def move(core: Core) -> None:
    """Each server without a passport in the base takes the one primer-ops
    holds (once: after migration 0007); a file that does not read is said."""
    async with core.sessions() as session:
        servers = (
            await session.scalars(
                select(Server).where(
                    Server.detached_at.is_(None),
                    ~select(Passport.server_id)
                    .where(Passport.server_id == Server.id)
                    .exists(),
                    ~select(PassportMove.server_id)
                    .where(PassportMove.server_id == Server.id)
                    .exists(),
                )
            )
        ).all()
        found = [(s.id, s.name) for s in servers]
    if not found:
        return
    key = await secrets_key(core)
    head = await core.ops.head()
    for server_id, name in found:
        said = None
        try:
            current = (
                None if head is None else await core.ops.file(head, passport_path(name))
            )
            if current is None:
                said = f"no {passport_path(name)} in primer-ops"
            else:
                plain = checked(await decrypted(core.ops.places, current.content))
                if not plain.data:
                    said = "; ".join(plain.problems) or "not a passport"
        except (NotRecipientError, DamagedError, NotAFileError) as error:
            said = f"{type(error).__name__}: {error}"
        async with core.sessions() as session, session.begin():
            if said is not None:
                session.add(PassportMove(server_id=server_id, said=said))
                continue
            row = await put(
                session,
                key,
                server_id,
                plain.data,
                actor=None,
                base=None,
                version=plain.version(),
            )
            row.copied_version = None


async def work_once(core: Core) -> None:
    """One round: the move, then every passport whose box file or copy is
    behind and due."""
    async with ops_lock(core):
        await move(core)
        now = datetime.now(UTC)
        async with core.sessions() as session:
            due = (
                await session.scalars(
                    select(Passport.server_id).where(
                        or_(
                            Passport.sops_version.is_(None),
                            Passport.sops_version != Passport.version,
                            Passport.copied_version.is_(None),
                            Passport.copied_version != Passport.sops_version,
                        ),
                        or_(
                            Passport.copy_next_at.is_(None),
                            Passport.copy_next_at <= now,
                        ),
                    )
                )
            ).all()
        for server_id in due:
            try:
                if await build(core, server_id):
                    await copy(core, server_id)
            except (OpsCommandError, OSError) as error:
                # the box's file not made -- said where the copy is said: it
                # holds the copy back the same way (sops' words, the next try)
                await _behind(core, server_id, str(error))
                logger.warning(
                    "the file of a passport was not made",
                    extra={
                        "event": "passport.build_failed",
                        "ctx": {"said": str(error)},
                    },
                )


async def worker(core: Core, wake: asyncio.Event) -> None:
    """The work, after each change (``wake``) and every ``EVERY_S``; a round
    that fails is said -- a warning with its words: it fails no request, and
    the next round comes."""
    while True:
        try:
            await work_once(core)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "a round of the passports' work failed: %s",
                f"{type(error).__name__}: {error}",
                extra={"event": "passport.work_failed"},
            )
        # DM-293: the machine's releases, from GitHub, every ten minutes
        try:
            from app.agent.releases import EVERY, refresh

            await refresh(core, EVERY)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "the machine's releases were not asked of GitHub: %s",
                f"{type(error).__name__}: {error}",
                extra={"event": "releases.refresh_failed"},
            )
        # DM-228: the backups' round -- the rule of keeping, the Panel's copy
        try:
            from app.backups.keeping import keeping_round

            await keeping_round(core)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "a round of the backups' work failed: %s",
                f"{type(error).__name__}: {error}",
                extra={"event": "backup.work_failed"},
            )
        # DM-326: a service's version the lock reached, out of the passport
        try:
            from app.passports.pins import drop_round

            await drop_round(core, await secrets_key(core))  # its copy: next round
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "a round of the services' versions failed: %s",
                f"{type(error).__name__}: {error}",
                extra={"event": "passport.pin_round_failed"},
            )
        # DM-325: the daily updates of test servers whose time has come
        try:
            from app.agent.autoupdate import busy_round, daily_round

            await daily_round(core)
            await busy_round(core)  # DM-325's fix: the box busy -- again
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "a round of the daily updates failed: %s",
                f"{type(error).__name__}: {error}",
                extra={"event": "auto_update.round_failed"},
            )
        wake.clear()
        with suppress(TimeoutError):
            await asyncio.wait_for(wake.wait(), EVERY_S)
