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

import hashlib
import secrets
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.access.permissions import Permission
from app.access.rules import ProjectWrite, Scope, ServerRead, ServerScope, ServerWrite
from app.agent.models import Command, CommandState, RegistrationToken
from app.agent.releases import known
from app.agent.verbs import MACHINE_PIN
from app.audit.models import ActorKind
from app.audit.service import record
from app.backups.models import Backup
from app.config import Settings
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core, get_settings
from app.ops.lock import ops_lock
from app.ops.passport import (
    MAX_BYTES,
    checked,
    decrypted,
    template,
)
from app.ops.repo import OpsPlaces
from app.ops.run import OpsCommandError
from app.passports.store import put, text_of
from app.passports.work import build, fresh, secrets_key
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


BACKUP_ID = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
"""A backup's id, as the protocol's ``backup_id`` (DM-228)."""


class PassportIn(BaseModel):
    """The passport's file as the person dropped it: its text; and the values
    of its secrets typed in the Panel (DM-244), by ``<stack>.<KEY>`` -- the
    file's own values in ``asked`` are never taken (the owner's word)."""

    model_config = ConfigDict(extra="forbid")

    passport: str = Field(min_length=1, max_length=MAX_BYTES)
    secrets: dict[str, Annotated[str, Field(min_length=1)]] = {}
    # DM-228: install with the restore of a backup of the project (its id)
    restore: str | None = Field(
        default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
    )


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


def command_line(token: str, settings: Settings, release: str = MACHINE_PIN) -> str:
    """The one command of a new server: ``install.sh`` of ``release`` (changed
    by DM-293: the newest release known from GitHub, not the Panel's pin),
    the server's one-time token and the Panel's address (install.sh's own
    form: ``PRIDEM_REGISTER_TOKEN``, ``PRIDEM_PANEL``). The token is in the
    environment, never an argument (DM-139); the line starts with a space,
    which keeps it out of root's bash history on Ubuntu (DM-157)."""
    install = f"{RELEASES}/{release}/install.sh"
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


def _with_secrets(
    data: Mapping[str, object], secrets: Mapping[str, str]
) -> dict[str, object]:
    """The passport whole: its file's asked values, each the one typed in the
    Panel (DM-244: the file's own value is never taken)."""
    whole = _deep(data)
    for path, value in secrets.items():
        stack, _, key = path.partition(".")
        asked = whole.get("asked")
        if not isinstance(asked, dict):
            asked = whole["asked"] = {}
        keys = asked.get(stack)
        if not isinstance(keys, dict):
            keys = asked[stack] = {}
        keys[key] = value
    return whole


def _deep(node: Mapping[str, object]) -> dict[str, object]:
    def copy(value: object) -> object:
        if isinstance(value, Mapping):
            return {str(k): copy(v) for k, v in value.items()}
        if isinstance(value, list):
            return [copy(v) for v in value]
        return value

    found = copy(node)
    return found if isinstance(found, dict) else {}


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
    if body.restore is not None:
        # DM-228: a complete backup of this project, or none
        restorable = await scope.session.scalar(
            select(Backup.id).where(
                Backup.id == body.restore,
                Backup.project_id == scope.project.id,
                Backup.kind == "server",
                Backup.state == "complete",
            )
        )
        if restorable is None:
            raise PanelError(ErrorClass.INVALID, "no such backup of the project")
        server.install_restore = body.restore
    scope.session.add(server)
    await scope.session.flush()
    project_id, actor = scope.project.id, scope.actor.user_id
    # changed by DM-246: the passport is kept in the Panel's base, in the
    # transaction of its server -- no git nor sops on the way; the box's file
    # and the copy in primer-ops follow in the background
    whole = _with_secrets(_problems(body.passport.encode())[1], body.secrets)
    after = checked(text_of(whole).encode())
    if after.problems:
        raise PanelError(
            ErrorClass.INVALID, f"the passport is refused: {'; '.join(after.problems)}"
        )
    passport = await put(
        scope.session, await secrets_key(core), server.id, whole, actor=actor, base=None
    )
    core.wake.set()
    token, row = _token(server, scope)
    record(
        scope.session,
        actor_kind=ActorKind.USER,
        actor_id=actor,
        project_id=project_id,
        action="server.create",
        object_kind="server",
        object_id=str(server.id),
        details={"name": server.name, "role": server.role, "version": passport.version},
    )
    await scope.session.flush()
    return Connection(
        server={"id": str(server.id), "name": server.name, "role": server.role},
        state="waiting",
        command=command_line(token, settings, (await known(core)).newest),
        expires_at=row.expires_at,
        registered_at=None,
        install=None,
    )


@router.post("/servers/{server_id}/connect", status_code=201)
async def connect_again(
    found: OnServer, settings: SettingsOf, core: CoreOf
) -> Connection:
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
        command=command_line(token, settings, (await known(core)).newest),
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
    """The box registered: its file of the passport made for its key, and
    ``install`` queued once (changed by DM-246: the passport is the base's --
    the file is made for the box's key, no key goes into primer-ops' file);
    whether the box has its file now. Done again on its GET passport."""
    made = await fresh(core, server_id)
    if not made:
        try:
            async with ops_lock(core):
                made = await build(core, server_id)
        except (OpsCommandError, OSError, PanelError):
            return False
    if made:
        await _queue_install(core, server_id)
    core.wake.set()
    return made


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
                # DM-228: with the restore of the backup chosen at the connection
                args={}
                if server.install_restore is None
                else {"restore": f"panel:{server.install_restore}"},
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
