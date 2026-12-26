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

Changed by DM-317 (the owner's word 12.12, 14.12, 15.12; R-25 cancelled): a
server that runs its product already -- the Panel's own among them -- is
connected without an install and without a file of the person's:

1. **A token of the project** (``running``), with no server yet: the person
   gets one command (``running_command_line``).
2. **The box sends the passport it runs on** -- the machine's copy,
   ``/opt/pridem/passport.yaml``, secrets and all -- by the first half of that
   command (``running_passport``): the pinned machine's loader reads it whole,
   the server is made of it, marked ``came_running``, the passport kept at its
   own version (the box refuses an older one, ``version-back``) and the token
   bound to the server. The values of ``asked`` are the file's here -- the one
   way they are (DM-244 asks them of the person).
3. **The box registers** by the second half -- ``install.sh`` with the same
   token, as any box; ``connect_box`` queues no ``install`` for a server that
   came running: its product is there, and ``install`` is no update.

Changed by DM-406 (the owner's word 25.12: servers put on a clean system, the
bases kept): **a server reinstalled** stays the same server -- its passport,
secrets, backups, history and accesses. ``reinstall`` lets its box go at once
(the box's facts and its state gone, its commands not done canceled, its
unused tokens spent) and gives one command of one of two kinds:

1. **A clean system** -- ``install.sh`` with a new token; once the new box
   registers, one ``install`` is queued -- with the restore of the backup
   chosen (``panel:<id>``), asked by whoever pressed.
2. **The product stands already** (``came_running``) -- the box sends the
   passport it runs on to ``RUNNING_PASSPORT_AGAIN`` (the same server, the
   same product: kept one version above both), then registers; no
   ``install``. The Panel's own server has this kind alone (``panel_own``):
   the Panel runs on it.
"""

import hashlib
import secrets
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pridem.steps.passport import PASSPORT_COPY
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.permissions import Permission
from app.access.rules import (
    ProjectRead,
    ProjectWrite,
    Public,
    Scope,
    ServerRead,
    ServerScope,
    ServerWrite,
)
from app.agent.models import Command, CommandState, RegistrationToken, ServerState
from app.agent.releases import known
from app.agent.verbs import MACHINE_PIN
from app.audit.models import ActorKind
from app.audit.service import record
from app.backups.models import Backup
from app.config import Settings
from app.core.database import get_db_session
from app.core.errors import ErrorClass, PanelError
from app.core.ratelimit import rate_limit
from app.core.state import Core, get_core, get_settings
from app.ops.lock import ops_lock
from app.ops.passport import (
    MAX_BYTES,
    Plain,
    checked,
    decrypted,
    template,
)
from app.ops.repo import OpsPlaces
from app.ops.run import OpsCommandError
from app.passports.models import Passport
from app.passports.store import joined, put, text_of, values_of
from app.passports.typed import as_typed
from app.passports.work import build, fresh, secrets_key
from app.projects.models import Project, Server

router = APIRouter(prefix="/api/v1")
box_router = APIRouter()

TOKEN_TTL = timedelta(hours=1)
RELEASES = "https://github.com/inzoddwetrust/primer/releases/download"
INSTALL = "install"
TOKEN_HEADER = "X-Primer-Token"  # noqa: S105 -- the name of a header
"""The header the box's passport comes with (DM-317): the token, never in the
address (an address is kept in logs)."""
RUNNING_PASSPORT = "/connect/passport"
"""Where a running box sends its passport (DM-317): out of ``/api/v1`` -- a
box is no browser and sends no ``Origin`` (``app.core.origin``) -- and out of
``/agent/v1``, the paths of contract 4; a router of its own, ``box_router``."""
RUNNING_PASSPORT_AGAIN = "/connect/passport/again"
"""Where the box of a server reinstalled with its product standing sends its
passport (DM-406): the same server, the same product -- kept above both."""

Writes = Annotated[Scope, Depends(ProjectWrite(Permission.SERVERS))]
OnServer = Annotated[ServerScope, Depends(ServerWrite())]
# DM-406: the project's row FOR NO KEY UPDATE -- the reinstall waits for the
# server's row after it, and the registration, the install queued, a box's
# answers it may wait for insert the audit with a key on the project
Reinstalls = Annotated[ServerScope, Depends(ServerWrite(key_share=True))]
AboutServer = Annotated[ServerScope, Depends(ServerRead())]
Reads = Annotated[Scope, Depends(ProjectRead(Permission.SERVERS))]
Anybody = Annotated[None, Depends(Public())]
Writer = Annotated[AsyncSession, Depends(get_db_session)]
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

    @field_validator("secrets")
    @classmethod
    def _typed(cls, secrets: dict[str, str]) -> dict[str, str]:
        # DM-235: a key typed is kept with its lines (``app.passports.typed``)
        return {path: as_typed(value) for path, value in secrets.items()}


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
    answer that made its token (the token is shown once); ``running`` -- the
    server came running (DM-317): no ``install`` is ever queued for it."""

    server: dict[str, str]
    state: Literal["waiting", "registered"]
    command: str | None
    expires_at: datetime | None
    registered_at: datetime | None
    install: uuid.UUID | None
    running: bool


class Running(BaseModel):
    """A connection of a server that runs already (DM-317), as the screen
    shows it: its token's id (never the token), the one command -- only in the
    answer that made the token -- until when it holds, and the server once the
    box's passport has made it."""

    token: uuid.UUID
    command: str | None
    expires_at: datetime
    connection: Connection | None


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


def running_command_line(
    token: str, settings: Settings, release: str = MACHINE_PIN, *, again: bool = False
) -> str:
    """The one command of a server that runs already (DM-317): its box sends
    the passport it runs on -- the machine's copy -- to ``running_passport``,
    then ``install.sh`` of ``release`` registers it with the same token. The
    token is a shell variable: ``printf`` is bash's own, so the header reaches
    curl on its stdin and no process has the token among its arguments
    (DM-139); the line starts with a space, out of root's history (DM-157).
    ``again`` (DM-406): of a server reinstalled -- the passport goes to
    ``RUNNING_PASSPORT_AGAIN``."""
    copy = "/" + str(PASSPORT_COPY)
    where = RUNNING_PASSPORT_AGAIN if again else RUNNING_PASSPORT
    header = f"{TOKEN_HEADER}: %s\\nContent-Type: application/yaml\\n"
    return (
        f" T={token}; printf '{header}' \"$T\" | curl -sS --fail-with-body "
        f"-w '\\n' -H @- --data-binary @{copy} {settings.api_origin}{where}"
        " && "
        f"curl -fsSLO {RELEASES}/{release}/install.sh && "
        f"PRIDEM_REGISTER_TOKEN=$T PRIDEM_PANEL={settings.api_origin} bash install.sh"
    )


def _token(
    project_id: uuid.UUID, server: Server | None, scope: Scope
) -> tuple[str, RegistrationToken]:
    token = secrets.token_urlsafe(32)
    row = RegistrationToken(
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        project_id=project_id,
        server_id=None if server is None else server.id,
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
    token, row = _token(server.project_id, server, scope)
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
        running=server.came_running,
    )


@router.post("/servers/{server_id}/connect", status_code=201)
async def connect_again(
    found: OnServer, settings: SettingsOf, core: CoreOf
) -> Connection:
    """A new command for a server still waiting for its box: a new token,
    the old ones of the server spent (DM-241, P10). Changed by DM-406: of
    the kind the server waits by -- the product standing (``came_running``),
    the box sends its passport first."""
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
    token, made = _token(server.project_id, server, found.scope)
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
    return _waiting(server, token, made, settings, (await known(core)).newest)


def _waiting(
    server: Server,
    token: str,
    made: RegistrationToken,
    settings: Settings,
    release: str,
) -> Connection:
    """A server waiting for its box, with its one command (DM-406): a box
    with its product standing sends its passport first."""
    line = (
        running_command_line(token, settings, release, again=True)
        if server.came_running
        else command_line(token, settings, release)
    )
    return Connection(
        server={"id": str(server.id), "name": server.name, "role": server.role},
        state="waiting",
        command=line,
        expires_at=made.expires_at,
        registered_at=None,
        install=None,
        running=server.came_running,
    )


@router.get("/servers/{server_id}/connect")
async def connection(found: AboutServer) -> Connection:
    """Where the server's connection is: waiting for its box (and until when
    its last command holds), or registered -- with the ``install`` the Panel
    queued for it. Changed by DM-406: the ``install`` of this registration --
    none while the server waits (one of a box gone would lead the page to its
    old run), the one asked after it registered once it is."""
    server = found.server
    session = found.scope.session
    expires = await session.scalar(
        select(RegistrationToken.expires_at)
        .where(RegistrationToken.server_id == server.id)
        .order_by(RegistrationToken.expires_at.desc())
        .limit(1)
    )
    install = await this_install(session, server)
    return Connection(
        server={"id": str(server.id), "name": server.name, "role": server.role},
        state="waiting" if server.box_id is None else "registered",
        command=None,
        expires_at=expires,
        registered_at=server.registered_at,
        install=install,
        running=server.came_running,
    )


async def this_install(session: AsyncSession, server: Server) -> uuid.UUID | None:
    """The ``install`` of the server's registration now (DM-406): the first
    asked after the box registered; none while it waits for its box."""
    if server.box_id is None or server.registered_at is None:
        return None
    found: uuid.UUID | None = await session.scalar(
        select(Command.id)
        .where(
            Command.server_id == server.id,
            Command.verb == INSTALL,
            Command.requested_at >= server.registered_at,
        )
        .order_by(Command.requested_at)
        .limit(1)
    )
    return found


def _connection(server: Server, install: uuid.UUID | None = None) -> Connection:
    return Connection(
        server={"id": str(server.id), "name": server.name, "role": server.role},
        state="waiting" if server.box_id is None else "registered",
        command=None,
        expires_at=None,
        registered_at=server.registered_at,
        install=install,
        running=server.came_running,
    )


@router.post("/projects/{project_id}/servers/running", status_code=201)
async def running_token(scope: Writes, settings: SettingsOf, core: CoreOf) -> Running:
    """A token of a server that runs already (DM-317): no server yet -- the
    box's passport makes it; the one command. The project's tokens of this
    kind not used yet stop: one command holds at a time."""
    now = datetime.now(UTC)
    old = await scope.session.scalars(
        select(RegistrationToken).where(
            RegistrationToken.project_id == scope.project.id,
            RegistrationToken.server_id.is_(None),
            RegistrationToken.used_at.is_(None),
        )
    )
    for row in old:
        row.expires_at = min(row.expires_at, now)
    token, made = _token(scope.project.id, None, scope)
    await scope.session.flush()
    record(
        scope.session,
        actor_kind=ActorKind.USER,
        actor_id=scope.actor.user_id,
        project_id=scope.project.id,
        action="server.connect",
        object_kind="project",
        object_id=str(scope.project.id),
        details={"running": True, "expires_at": made.expires_at.isoformat()},
    )
    return Running(
        token=made.id,
        command=running_command_line(token, settings, (await known(core)).newest),
        expires_at=made.expires_at,
        connection=None,
    )


@router.get("/projects/{project_id}/servers/running/{token_id}")
async def running_state(token_id: uuid.UUID, scope: Reads) -> Running:
    """Where a token of a server that runs already is (DM-317): no server yet,
    or the server its box's passport made and its connection."""
    made = await scope.session.scalar(
        select(RegistrationToken).where(
            RegistrationToken.id == token_id,
            RegistrationToken.project_id == scope.project.id,
        )
    )
    if made is None:
        raise PanelError(ErrorClass.NOT_FOUND, "Not found")
    server = (
        None
        if made.server_id is None
        else await scope.session.get(Server, made.server_id)
    )
    if server is not None and not server.came_running:
        raise PanelError(ErrorClass.NOT_FOUND, "Not found")  # a token of a new server
    return Running(
        token=made.id,
        command=None,
        expires_at=made.expires_at,
        connection=None if server is None else _connection(server),
    )


class ReinstallIn(BaseModel):
    """The kind of the reinstall (DM-406): a clean system, with the restore of
    a backup of the server or none; or the product standing already."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["clean", "running"]
    restore: str | None = Field(default=None, pattern=BACKUP_ID)


def panel_own(data: Mapping[str, object], settings: Settings) -> bool:
    """Whether the passport is of the Panel's own server (DM-406): its domains
    hold the one the Panel answers on."""
    return settings.domain_api in _domains(dict(data)).values()


async def _is_panel(
    session: AsyncSession, server_id: uuid.UUID, settings: Settings
) -> bool:
    text = await session.scalar(
        select(Passport.text).where(Passport.server_id == server_id)
    )
    return text is not None and panel_own(checked(text.encode()).data, settings)


@router.post("/servers/{server_id}/reinstall", status_code=201)
async def reinstall(
    body: ReinstallIn, found: Reinstalls, settings: SettingsOf, core: CoreOf
) -> Connection:
    """The server put on a clean system, or connected to the box its product
    stands on (DM-406): the same server -- passport, secrets, backups,
    history, accesses; its box let go now (its facts and state gone, its
    commands not done canceled, its unused tokens spent) and one command.
    Pressed again before a box registers: a new command, the old one spent.
    Locks: the project's row (``FOR NO KEY UPDATE``), the server's unused
    tokens, then the server's row -- the order of ``register``."""
    scope = found.scope
    if Permission.SERVERS not in scope.permissions and not scope.actor.is_superadmin:
        raise PanelError(ErrorClass.FORBIDDEN, "The permission servers is needed")
    session = scope.session
    server_id = found.server.id
    if body.kind == "running" and body.restore is not None:
        raise PanelError(ErrorClass.INVALID, "a restore is of a clean system")
    if body.kind == "clean" and await _is_panel(session, server_id, settings):
        raise PanelError(
            ErrorClass.CONFLICT, "the Panel runs on this server: its product stands"
        )
    if body.restore is not None:
        restorable = await session.scalar(
            select(Backup.id).where(
                Backup.id == body.restore,
                Backup.server_id == server_id,
                Backup.kind == "server",
                Backup.state == "complete",
            )
        )
        if restorable is None:
            raise PanelError(ErrorClass.INVALID, "no such backup of the server")
    now = datetime.now(UTC)
    old = await session.scalars(
        select(RegistrationToken)
        .where(
            RegistrationToken.server_id == server_id,
            RegistrationToken.used_at.is_(None),
        )
        .with_for_update()
    )
    for row in old:
        row.expires_at = min(row.expires_at, now)
    server = await session.scalar(
        select(Server)
        .where(Server.id == server_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if server is None:  # the project's row is held: no removal meanwhile
        raise PanelError(ErrorClass.NOT_FOUND, "Not found")
    box = server.box_id
    server.box_id = None
    server.box_key_public = None
    server.age_key_public = None
    server.registered_at = None
    server.install_restore = body.restore
    server.came_running = body.kind == "running"
    server.removal_command = None  # its destroy is canceled below
    canceled = (
        await session.scalars(
            update(Command)
            .where(
                Command.server_id == server_id,
                Command.state.in_(
                    [CommandState.QUEUED.value, CommandState.TAKEN.value]
                ),
            )
            .values(state=CommandState.CANCELED.value)
            .returning(Command.id)
        )
    ).all()
    await session.execute(delete(ServerState).where(ServerState.server_id == server_id))
    token, made = _token(server.project_id, server, scope)
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=scope.actor.user_id,
        project_id=server.project_id,
        action="server.reinstall",
        object_kind="server",
        object_id=str(server_id),
        details={
            "kind": body.kind,
            "restore": body.restore,
            "box": box,
            "canceled": [str(each) for each in canceled],
            "expires_at": made.expires_at.isoformat(),
        },
    )
    await session.flush()
    return _waiting(server, token, made, settings, (await known(core)).newest)


def _refused(code: str, status: ErrorClass = ErrorClass.CONFLICT) -> PanelError:
    """A refusal of the box's passport: its code first -- the console shows
    the body (``--fail-with-body``) and nothing else."""
    return PanelError(status, code)


@box_router.post(
    RUNNING_PASSPORT,
    status_code=201,
    # a public route: one-time tokens are tried here, as on register (DM-212)
    dependencies=[Depends(rate_limit("running-passport", limit=10, window_s=60))],
)
async def running_passport(
    request: Request, _: Anybody, session: Writer, core: CoreOf
) -> Connection:
    """The passport a running box sends (DM-317) -- the one its machine runs
    on, secrets and all: read whole by the pinned machine's loader, of the
    token's project and of a name no server has, it makes the server (came
    running), is kept at its own version, and the token is bound to it. The
    same passport again with the same token -- the line run twice -- is the
    same answer; another is refused. Nothing is kept on a refusal."""
    token, plain = await _token_and_passport(request, session)
    key = await secrets_key(core)
    if token.server_id is not None:
        return await _again(session, key, token.server_id, plain.data)
    project = await session.get(Project, token.project_id)
    if project is None or project.archived_at is not None:
        raise _refused("token-unknown", ErrorClass.UNAUTHORIZED)
    if _repo_of(plain.data) != project.repo:
        raise _refused("product-mismatch", ErrorClass.INVALID)
    name, role = _server_of(plain.data)
    if name is None or role is None:  # the loader passed it: never
        raise _refused("the passport is refused", ErrorClass.INVALID)
    if await session.scalar(select(Server.id).where(Server.name == name)) is not None:
        raise _refused("name-taken", ErrorClass.INVALID)
    server = Server(project_id=project.id, name=name, role=role, came_running=True)
    session.add(server)
    await session.flush()
    passport = await put(
        session, key, server.id, plain.data, actor=token.created_by, base=None
    )
    token.server_id = server.id
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=token.created_by,
        project_id=project.id,
        action="server.create",
        object_kind="server",
        object_id=str(server.id),
        details={
            "name": server.name,
            "role": server.role,
            "version": passport.version,
            "running": True,
        },
    )
    await session.flush()
    core.wake.set()
    return _connection(server)


async def _token_and_passport(
    request: Request, session: AsyncSession
) -> tuple[RegistrationToken, Plain]:
    """The token of a box's passport, locked and good, and the passport read
    whole by the pinned machine's loader -- else the refusal by its code."""
    given = request.headers.get(TOKEN_HEADER, "")
    if not given:
        raise _refused("token-missing", ErrorClass.UNAUTHORIZED)
    digest = hashlib.sha256(given.encode()).hexdigest()
    # the token's row, then the server's: the order of register (DM-241 gate)
    token = await session.scalar(
        select(RegistrationToken)
        .where(RegistrationToken.token_hash == digest)
        .with_for_update()
    )
    if token is None:
        raise _refused("token-unknown", ErrorClass.UNAUTHORIZED)
    if token.used_at is not None:
        raise _refused("token-used")
    if token.expires_at <= datetime.now(UTC):
        raise _refused("token-expired", ErrorClass.UNAUTHORIZED)
    body = await request.body()
    if not body or len(body) > MAX_BYTES:
        raise _refused("passport-size", ErrorClass.INVALID)
    plain = checked(body)
    if plain.problems:
        raise _refused(
            "the passport is refused: " + "; ".join(plain.problems), ErrorClass.INVALID
        )
    return token, plain


@box_router.post(
    RUNNING_PASSPORT_AGAIN,
    status_code=201,
    dependencies=[Depends(rate_limit("running-passport", limit=10, window_s=60))],
)
async def running_passport_again(
    request: Request, _: Anybody, session: Writer, core: CoreOf
) -> Connection:
    """The passport of the box of a server reinstalled with its product
    standing (DM-406): the token's server, waiting for its box by this kind
    (``came_running``); the same server and the same product -- its name,
    role and repository the base's. Kept one version above both the base's
    and the box's; the same passport again, not newer than the base's, is
    the same answer and keeps nothing."""
    token, plain = await _token_and_passport(request, session)
    if token.server_id is None:
        raise _refused("token-unknown", ErrorClass.UNAUTHORIZED)
    server = await session.scalar(
        select(Server).where(Server.id == token.server_id).with_for_update()
    )
    row = await session.get(Passport, token.server_id)
    if server is None or server.box_id is not None or row is None:
        raise _refused("token-used")
    if not server.came_running:
        # the command of a clean system does not open this way
        raise _refused("kind-mismatch")
    project = await session.get(Project, server.project_id)
    if project is None or _repo_of(plain.data) != project.repo:
        raise _refused("product-mismatch", ErrorClass.INVALID)
    if _server_of(plain.data) != (server.name, server.role):
        raise _refused("server-mismatch", ErrorClass.INVALID)
    key = await secrets_key(core)
    kept = joined(row.text, await values_of(session, key, server.id))
    sent = plain.data.get("version")
    sent_version = sent if isinstance(sent, int) else 0
    same = {**kept, "version": 0} == {**plain.data, "version": 0}
    if not (same and sent_version <= row.version):
        version = max(row.version, sent_version) + 1
        await put(
            session,
            key,
            server.id,
            plain.data,
            actor=token.created_by,
            base=row.version,
            version=version,
        )
        record(
            session,
            actor_kind=ActorKind.USER,
            actor_id=token.created_by,
            project_id=server.project_id,
            action="passport.from_box",
            object_kind="server",
            object_id=str(server.id),
            details={"version": version, "box_version": sent_version},
        )
        await session.flush()
        core.wake.set()
    return _connection(server)


async def _again(
    session: AsyncSession,
    key: bytes,
    server_id: uuid.UUID,
    data: Mapping[str, object],
) -> Connection:
    """The line run again: the server still waits for its box and keeps the
    very passport sent -- the same answer; else ``token-used``."""
    server = await session.scalar(
        select(Server).where(Server.id == server_id).with_for_update()
    )
    row = await session.get(Passport, server_id)
    if server is None or server.box_id is not None or row is None:
        raise _refused("token-used")
    kept = joined(row.text, await values_of(session, key, server_id))
    if kept != {**data, "version": row.version}:
        raise _refused("token-used")
    return _connection(server)


async def connect_box(core: Core, server_id: uuid.UUID) -> bool:
    """The box registered: its file of the passport made for its key, and
    ``install`` queued once -- unless the server came running (DM-317) --
    (changed by DM-246: the passport is the base's -- the file is made for the
    box's key, no key goes into primer-ops' file); whether the box has its file
    now. Done again on its GET passport."""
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
    """``install`` of the server's product, once a registration: asked by
    whoever issued the token the box registered with -- none for a server that
    came running. Changed by DM-406: once a registration, not once ever -- a
    server reinstalled is installed anew; the asker -- the token of this
    registration, the one used last."""
    async with core.sessions() as session, session.begin():
        server = await session.get(Server, server_id, with_for_update=True)
        if server is None or server.came_running or server.box_id is None:
            # DM-317: a server that runs already is updated, never installed
            return
        if await this_install(session, server) is not None:
            return
        asker = await session.scalar(
            select(RegistrationToken.created_by)
            .where(
                RegistrationToken.server_id == server_id,
                RegistrationToken.used_at.is_not(None),
            )
            .order_by(RegistrationToken.used_at.desc())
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
