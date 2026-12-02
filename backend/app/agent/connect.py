"""Connecting a server by its passport (DM-241, the owner's word of 30.11).

The way of a new server:

1. **Its passport first.** The person drops the passport's file in the Panel;
   ``check`` reads it with the pinned machine's loader -- the problems by the
   code of their rule, nothing kept -- and says the server it makes: name,
   role, domains.
2. **The server, waiting for its box.** ``create`` makes the server's row with
   no box (``box_id`` null -- "waiting to connect"), then puts the passport in
   ``primer-ops`` encrypted for the Panel's key and the owner's
   (``OPS_OWNER_AGE``); a passport that could not be put takes its row back.
   The person gets one command: the pinned release's ``install.sh``, the
   server's one-time token and the Panel's address.
3. **The box registers** (``app.agent.router.register``) with that token and
   its keys; then ``connect_box`` puts the box's age key among the passport's
   recipients (``sops rotate --add-age``, once: sops adds a key twice when
   told to) and queues ``install`` -- once, asked by whoever issued the token.
   It runs after the registration's answer, and again on each ``GET passport``
   of a box whose key is not in yet: what failed once is done the next time.
4. **The box takes its passport** (``GET /agent/v1/passport``, signed) --
   ``passport-none`` until its key is a recipient.

The Panel's own server (``primer.team``) is the one exception: its passport is
a file (R-25), it is in no fleet.
"""

import asyncio
import hashlib
import secrets
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import pridem
from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select

from app.access.permissions import Permission
from app.access.rules import ProjectWrite, Scope, ServerRead, ServerScope, ServerWrite
from app.agent.models import Command, CommandState, RegistrationToken
from app.audit.models import ActorKind
from app.audit.service import record
from app.config import Settings
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core, get_settings
from app.ops.passport import (
    MAX_BYTES,
    DamagedError,
    NotRecipientError,
    age_public_key,
    checked,
    decrypted,
    edited,
    encrypted,
    passport_path,
    template,
    with_recipient,
)
from app.ops.repo import OpsPlaces
from app.ops.router import PUSH_TRIES, _unreachable, ops_lock
from app.ops.run import OpsCommandError
from app.projects.models import Server

router = APIRouter(prefix="/api/v1")

TOKEN_TTL = timedelta(hours=1)
RELEASES = "https://github.com/inzoddwetrust/primer/releases/download"
INSTALL = "install"

Writes = Annotated[Scope, Depends(ProjectWrite(Permission.SERVERS))]
OnServer = Annotated[ServerScope, Depends(ServerWrite())]
AboutServer = Annotated[ServerScope, Depends(ServerRead())]
CoreOf = Annotated[Core, Depends(get_core)]
SettingsOf = Annotated[Settings, Depends(get_settings)]


class PassportIn(BaseModel):
    """The passport's file as the person dropped it: its text; and the values
    of its secrets typed in the Panel (DM-244), by ``<stack>.<KEY>`` -- the
    file's own values in ``asked`` are never taken (the owner's word)."""

    model_config = ConfigDict(extra="forbid")

    passport: str = Field(min_length=1, max_length=MAX_BYTES)
    secrets: dict[str, Annotated[str, Field(min_length=1)]] = {}


class Problem(BaseModel):
    """A rule the passport breaks: where, and the code of the rule (its words
    are the machine's catalog, ``passport:<code>`` in texts/codes)."""

    path: str
    code: str


class Checked(BaseModel):
    """What the passport makes: the server, or the problems -- nothing kept."""

    problems: list[Problem]
    name: str | None
    role: str | None
    domains: dict[str, str]
    # the passport's packages (the brand's slots), by their repositories' names
    packages: list[str]
    # DM-244: its secrets -- every key of asked but a switched-off one; each is
    # typed in the Panel, whatever the file writes there
    secrets: list[str]


class Connection(BaseModel):
    """A server's connection as the screen shows it. ``command`` -- only in the
    answer that made its token (the token is shown once)."""

    server: dict[str, str]
    state: Literal["waiting", "registered"]
    command: str | None
    expires_at: datetime | None
    registered_at: datetime | None
    install: uuid.UUID | None


def _as_problems(found: list[str]) -> list[Problem]:
    problems = []
    for problem in found:
        where, _, rest = problem.partition(" [")
        problems.append(Problem(path=where, code=rest.rstrip("]")))
    return problems


def _problems(text: bytes) -> tuple[list[Problem], dict[str, object], list[str]]:
    """The rules the passport breaks as it is dropped in -- every rule but
    the values of ``asked`` (the pinned machine's ``template_problems``) --
    its mapping and its secrets (DM-244)."""
    plain, secrets = template(text)
    return _as_problems(plain.problems), plain.data, secrets


def _domains(data: dict[str, object]) -> dict[str, str]:
    domains = data.get("domains")
    if not isinstance(domains, dict):
        return {}
    return {str(k): str(v) for k, v in domains.items()}


def _packages(data: dict[str, object]) -> list[str]:
    packages = data.get("packages")
    if not isinstance(packages, dict):
        return []
    names: list[str] = []
    for package in packages.values():
        repo = package.get("repo") if isinstance(package, dict) else None
        if isinstance(repo, str):
            name = repo.rsplit("/", 1)[-1].removesuffix(".git")
            if name not in names:
                names.append(name)
    return names


def _server_of(data: dict[str, object]) -> tuple[str | None, str | None]:
    server = data.get("server")
    if not isinstance(server, dict):
        return None, None
    name, role = server.get("name"), server.get("role")
    return (
        name if isinstance(name, str) else None,
        role if isinstance(role, str) else None,
    )


def _repo_of(data: dict[str, object]) -> str | None:
    product = data.get("product")
    repo = product.get("repo") if isinstance(product, dict) else None
    return repo if isinstance(repo, str) else None


def command_line(token: str, settings: Settings) -> str:
    """The one command of a new server: the pinned release's ``install.sh``,
    the server's one-time token and the Panel's address (install.sh's own
    form: ``PRIDEM_REGISTER_TOKEN``, ``PRIDEM_PANEL``). The token is in the
    environment, never an argument (DM-139); the line starts with a space,
    which keeps it out of root's bash history on Ubuntu (DM-157)."""
    install = f"{RELEASES}/v{pridem.__version__}/install.sh"
    return (
        f" curl -fsSLO {install} && PRIDEM_REGISTER_TOKEN={token} "
        f"PRIDEM_PANEL={settings.api_origin} bash install.sh"
    )


def _token(server: Server, scope: Scope) -> tuple[str, RegistrationToken]:
    token = secrets.token_urlsafe(32)
    row = RegistrationToken(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        project_id=server.project_id,
        server_id=server.id,
        created_by=scope.actor.user_id,
        expires_at=datetime.now(UTC) + TOKEN_TTL,
    )
    scope.session.add(row)
    return token, row


@router.post("/projects/{project_id}/servers/check")
async def check_passport(body: PassportIn, scope: Writes) -> Checked:
    """The passport through the pinned machine's loader: the server it makes,
    or the rules it breaks. Nothing is kept."""
    problems, data, secrets = _problems(body.passport.encode())
    repo = _repo_of(data)
    if not problems and repo != scope.project.repo:
        problems.append(Problem(path="product.repo", code="product-mismatch"))
    name, role = _server_of(data)
    if not problems and name is not None:
        taken = await scope.session.scalar(select(Server.id).where(Server.name == name))
        if taken is not None:
            problems.append(Problem(path="server.name", code="name-taken"))
    return Checked(
        problems=problems,
        name=name,
        role=role,
        domains=_domains(data),
        packages=_packages(data),
        secrets=secrets,
    )


def secrets_given(asked: list[str], given: Mapping[str, str]) -> None:
    """Every secret of the passport typed, and nothing else (DM-244): the
    passport is not kept while one is missing."""
    missing = [path for path in asked if path not in given]
    extra = sorted(set(given) - set(asked))
    if missing:
        raise PanelError(ErrorClass.INVALID, f"secrets not given: {', '.join(missing)}")
    if extra:
        raise PanelError(
            ErrorClass.INVALID, f"no secrets of the passport: {', '.join(extra)}"
        )


async def refuse_unless_whole(places: OpsPlaces, content: bytes) -> None:
    """The file to be kept, decrypted in memory, through every rule of the
    pinned machine's loader -- the typed secrets' length, and no placeholder
    left (``R12.secret-placeholder``): refused by path and rule, never a
    value; nothing is kept."""
    plain = checked(await decrypted(places, content))
    if plain.problems:
        raise PanelError(
            ErrorClass.INVALID, "the passport is refused: " + "; ".join(plain.problems)
        )


def secret_changes(values: Mapping[str, str]) -> list[tuple[tuple[str, ...], object]]:
    """``sops set`` of each secret at ``asked.<stack>.<KEY>``."""
    changes: list[tuple[tuple[str, ...], object]] = []
    for path, value in values.items():
        stack, _, key = path.partition(".")
        changes.append((("asked", stack, key), value))
    return changes


@router.post("/projects/{project_id}/servers", status_code=201)
async def create_server(
    body: PassportIn, scope: Writes, core: CoreOf, settings: SettingsOf
) -> Connection:
    """The server of the passport, waiting for its box; the passport in
    primer-ops for the Panel and the owner; the one command."""
    checked_ = await check_passport(body, scope)
    if checked_.problems or checked_.name is None or checked_.role is None:
        raise PanelError(ErrorClass.INVALID, "the passport is refused: check it first")
    secrets_given(checked_.secrets, body.secrets)
    server = Server(project_id=scope.project.id, name=checked_.name, role=checked_.role)
    scope.session.add(server)
    await scope.session.flush()
    project_id, actor = scope.project.id, scope.actor.user_id
    # the row holds the name while primer-ops is written; a passport that
    # could not be put takes the row back
    await scope.session.commit()
    try:
        commit = await _put_passport(
            core, settings, checked_.name, body.passport.encode(), body.secrets
        )
    except BaseException as error:
        await scope.session.execute(delete(Server).where(Server.id == server.id))
        await scope.session.commit()
        if isinstance(error, (OpsCommandError, OSError)):
            # changed by DM-244 fix: a refusal of git or sops in words, by its
            # class -- not a 500 the page reads as "no connection"
            raise _unreachable(error) from error
        raise
    token, row = _token(server, scope)
    record(
        scope.session,
        actor_kind=ActorKind.USER,
        actor_id=actor,
        project_id=project_id,
        action="server.create",
        object_kind="server",
        object_id=str(server.id),
        details={"name": server.name, "role": server.role, "commit": commit},
    )
    await scope.session.flush()
    return Connection(
        server={"id": str(server.id), "name": server.name, "role": server.role},
        state="waiting",
        command=command_line(token, settings),
        expires_at=row.expires_at,
        registered_at=None,
        install=None,
    )


async def _put_passport(
    core: Core, settings: Settings, name: str, plain: bytes, secrets: Mapping[str, str]
) -> str:
    """The passport encrypted as the person wrote it, then each secret set by
    ``sops set`` with its value on stdin (DM-244): the file's own values of
    ``asked`` never stay, and no value is on a disk or in an argument."""
    repo = core.ops
    where = passport_path(name)
    async with ops_lock(core):
        panel = age_public_key(await asyncio.to_thread(repo.places.age_key.read_text))
        content = await encrypted(repo.places, plain, [panel, settings.ops_owner_age])
        if secrets:
            content = await edited(repo.places, content, secret_changes(secrets))
        await refuse_unless_whole(repo.places, content)
        message = f"passport {name}: made by the Panel\n"
        for _ in range(PUSH_TRIES):
            head = await repo.head()
            if head is None:
                raise PanelError(ErrorClass.UNAVAILABLE, "primer-ops has no branch")
            if await repo.file(head, where) is not None:
                raise PanelError(
                    ErrorClass.CONFLICT, f"{where} is in primer-ops already"
                )
            commit = await repo.commit(head, where, content, message)
            if await repo.push(commit):
                return commit
        raise PanelError(ErrorClass.CONFLICT, "primer-ops moved meanwhile: try again")


@router.post("/servers/{server_id}/connect", status_code=201)
async def connect_again(found: OnServer, settings: SettingsOf) -> Connection:
    """A new command for a server still waiting for its box: a new token,
    the old ones of the server spent (DM-241, P10)."""
    if (
        Permission.SERVERS not in found.scope.permissions
        and not found.scope.actor.is_superadmin
    ):
        raise PanelError(ErrorClass.FORBIDDEN, "The permission servers is needed")
    server = found.server
    if server.box_id is not None:
        raise PanelError(ErrorClass.CONFLICT, "the server is connected already")
    now = datetime.now(UTC)
    old = await found.scope.session.scalars(
        select(RegistrationToken).where(
            RegistrationToken.server_id == server.id,
            RegistrationToken.used_at.is_(None),
        )
    )
    for row in old:
        row.expires_at = min(row.expires_at, now)
    token, made = _token(server, found.scope)
    record(
        found.scope.session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=server.project_id,
        action="server.connect",
        object_kind="server",
        object_id=str(server.id),
        details={"expires_at": made.expires_at.isoformat()},
    )
    await found.scope.session.flush()
    return Connection(
        server={"id": str(server.id), "name": server.name, "role": server.role},
        state="waiting",
        command=command_line(token, settings),
        expires_at=made.expires_at,
        registered_at=None,
        install=None,
    )


@router.get("/servers/{server_id}/connect")
async def connection(found: AboutServer) -> Connection:
    """Where the server's connection is: waiting for its box (and until when
    its last command holds), or registered -- with the ``install`` the Panel
    queued for it."""
    server = found.server
    session = found.scope.session
    expires = await session.scalar(
        select(RegistrationToken.expires_at)
        .where(RegistrationToken.server_id == server.id)
        .order_by(RegistrationToken.expires_at.desc())
        .limit(1)
    )
    install = await session.scalar(
        select(Command.id)
        .where(Command.server_id == server.id, Command.verb == INSTALL)
        .order_by(Command.requested_at)
        .limit(1)
    )
    return Connection(
        server={"id": str(server.id), "name": server.name, "role": server.role},
        state="waiting" if server.box_id is None else "registered",
        command=None,
        expires_at=expires,
        registered_at=server.registered_at,
        install=install,
    )


async def connect_box(core: Core, server_id: uuid.UUID) -> bool:
    """The box's age key among its passport's recipients, and ``install``
    queued once; whether the passport opens for the box now. Done again
    until it holds: each step is a no-op when it is done."""
    async with core.sessions() as session:
        server = await session.get(Server, server_id)
        if server is None or server.age_key_public is None:
            return False
        name, key = server.name, server.age_key_public
    repo = core.ops
    where = passport_path(name)
    try:
        async with ops_lock(core):
            for _ in range(PUSH_TRIES):
                head = await repo.head()
                current = None if head is None else await repo.file(head, where)
                if head is None or current is None:
                    return False
                content = await with_recipient(repo.places, current.content, key)
                if content is None:
                    break
                commit = await repo.commit(
                    head, where, content, f"passport {name}: the box's key\n"
                )
                if await repo.push(commit):
                    break
            else:
                return False
    except (OpsCommandError, OSError, NotRecipientError, DamagedError, PanelError):
        # primer-ops cannot take the key now: done again on the box's next
        # GET passport -- the box hears passport-none meanwhile
        return False
    await _queue_install(core, server_id)
    return True


async def _queue_install(core: Core, server_id: uuid.UUID) -> None:
    """``install`` of the server's product, once: asked by whoever issued the
    token the box registered with."""
    async with core.sessions() as session, session.begin():
        server = await session.get(Server, server_id, with_for_update=True)
        if server is None:
            return
        queued = await session.scalar(
            select(Command.id).where(
                Command.server_id == server_id, Command.verb == INSTALL
            )
        )
        if queued is not None:
            return
        asker = await session.scalar(
            select(RegistrationToken.created_by)
            .where(
                RegistrationToken.server_id == server_id,
                RegistrationToken.used_at.is_not(None),
            )
            .limit(1)
        )
        if asker is None:
            return
        session.add(
            Command(
                server_id=server_id,
                verb=INSTALL,
                args={},
                state=CommandState.QUEUED.value,
                requested_by=asker,
            )
        )
        record(
            session,
            actor_kind=ActorKind.SYSTEM,
            actor_id=None,
            project_id=server.project_id,
            action="command.create",
            object_kind="server",
            object_id=str(server_id),
            details={"verb": INSTALL, "why": "the box registered"},
        )


def after_register(tasks: BackgroundTasks, core: Core, server_id: uuid.UUID) -> None:
    """``connect_box`` once the registration is answered (its row committed)."""
    tasks.add_task(connect_box, core, server_id)
