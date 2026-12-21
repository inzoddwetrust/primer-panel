"""The routes of a server's passport (DM-158; changed by DM-246: the passport
and its secrets are kept in the Panel's own base -- ``app.passports``).

    GET  /api/v1/servers/{id}/passport          any member of the project
    PUT  /api/v1/servers/{id}/passport/field    ``passport``
    PUT  /api/v1/servers/{id}/passport/secret   ``passport``
    POST /api/v1/servers/{id}/passport/remove   ``passport``
    POST /api/v1/servers/{id}/passport/apply    ``passport``

- **States of the reading**: ``ready`` (the view of ``app.ops.passport``, its
  version as ``base``; its copy in GitHub -- ``copy``, the name of the
  repository -- ``store``), ``invalid`` (the same view of a passport the
  pinned machine's loader refuses, with its findings -- paths and codes, no
  values: an edit whose result passes mends it), ``absent`` (no passport of
  the server in the base), ``not-moved`` (its move from primer-ops after
  migration 0007 failed -- and why), ``unread`` (its secrets do not open with
  the Panel's key). A secret is ``set``, ``switched_off`` or ``empty`` (named,
  no value typed yet).
- **An edit** is one version of the base, in one transaction under the row's
  lock, asked on ``base`` -- the version the person read: another version at
  the row refuses it 409, no merge. ``server.name``, ``server.role``,
  ``version`` and the secrets are not the field route's, by their path, one
  under it or one above it (``UNTOUCHABLE``, DM-211); the whole passport must
  pass the pinned machine's loader, or the edit is refused 422 with its
  findings. No ``git`` nor ``sops`` runs on its way: the box's file and the
  copy in primer-ops follow in the background (``app.passports.work``); the
  audit row names the path and the version, never a value.
- **A removal** (DM-323): a field the version of the product does not read
  any more goes by a person's button -- a domain, a parameter, a secret
  (``REMOVABLE``: ``domains.<name>``, ``params.<stack>.<key>``,
  ``asked.<stack>.<key>``), one version up as an edit, checked whole; a path
  the passport has not is ``not_found``.
- **The checks of the machine** (DM-323, FIX2 DM-309): every check of the
  pinned machine's ``CHECKS`` with what it holds and its switch in
  ``policies.checks`` -- no key is "on"; a switch is a field of the field
  route (``policies.checks.<name>``: ``on`` or ``off``).
- **"Apply"** is the command ``update`` of the queue, through the one way in
  (``app.agent.people.enqueue``: not a button, prod's "are you sure?"), with
  the permission ``passport`` (PRIMER-PANEL-TZ-1); it refuses 409 a passport
  the base has not or the machine's loader refuses (``UNAPPLIABLE``). While
  an apply or an update of the server is queued or going (the commands and
  the open runs of the base, ``app.passports.changes.applying``) another is
  refused 409 with what goes beside the error -- its command's ``id`` and
  its ``run_url`` -- and queues nothing (FIX DM-344). It is
  **applied** when the newest green verified verdict whose ``fetch_passport``
  took it from the Panel (``source: panel``) names its version or a later one.
- **primer-ops on a person's button** (``app.passports.storage``, "refresh
  from GitHub"): it waits for the lock of primer-ops ``OPS_WAIT_S`` at most --
  ``primer-ops is busy`` (503); a refusal of ``git`` answers 503 with the
  class of its cause, never what it said; one of ``sops`` -- ``encryption``,
  with its words.
- No answer, log line or audit row carries a secret's value.
"""

import asyncio
import logging
import re
import uuid
from collections.abc import Mapping
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pridem.stacks.passport import CHECKS
from pridem.stacks.schema import EnvKey, Ident
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from sqlalchemy import select

from app.access.actions import Action, permission_for
from app.access.permissions import Permission
from app.access.rules import ServerRead, ServerScope, ServerWrite, write_scope
from app.agent.models import Verdict
from app.agent.people import CommandIn, CommandOut, enqueue
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.passport import (
    age_public_key,
    checked,
    switched,
    touches,
    view,
)
from app.ops.repo import OpsRepo, store_name
from app.ops.run import OpsCommandError
from app.passports.changes import Running, applying
from app.passports.crypto import UnreadSecretError
from app.passports.models import Passport, PassportMove
from app.passports.store import joined, put, stored, text_of, values_of
from app.passports.work import secrets_key
from app.projects.models import ServerRole

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/servers/{server_id}/passport")

Reading = Annotated[ServerScope, Depends(ServerRead())]
Writing = Annotated[ServerScope, Depends(ServerWrite())]
CoreOf = Annotated[Core, Depends(get_core)]

PUSH_TRIES = 3
CHANGED = "the passport has changed since {base}: read it again"
ALREADY_RUNNING = "already running: the server is applying its passport"
NO_PASSPORT = "the server has no passport in the Panel"
NAME = "server.name is the server's name: the box reads its passport by it"
ROLE = (
    "server.role is the owner's to change, not a field: it decides whether a "
    "deploy needs deploy_test or deploy_prod"
)
DAMAGED = "the passport in primer-ops is damaged ({reason}): mend it in primer-ops"
UNAPPLIABLE = {
    "absent": "no passport of this server in primer-ops: the box would fail on it",
    "damaged": DAMAGED,
    "invalid": "the machine refuses this passport: the box would fail on it",
}
"""What "apply" refuses before the queue: the box's ``update`` would fail on
it anyway (the dispatcher's word on DM-158 B). ``not-recipient`` is not here:
the box's key may open what the Panel's does not."""
BY_ITS_ROUTE = "a secret is set by /passport/secret"
VERSION = "the version is the Panel's to raise"
UNTOUCHABLE: dict[tuple[str, ...], str] = {
    ("asked",): BY_ITS_ROUTE,
    ("policies", "tls"): BY_ITS_ROUTE,
    ("server", "name"): NAME,
    ("server", "role"): ROLE,
    ("version",): VERSION,
}
"""What the route of a field never reaches -- by the path itself, one under
it or one above it (``touches``; changed by DM-211: ``["policies"]`` would
replace ``policies.tls`` whole, ``["server", "role", "x"]`` would make the role
a mapping): the secrets go by their own route; the name the box reads its
passport by and the role that decides the permission of a deploy are the
owner's (DM-158 A); the version is the Panel's to raise."""
COMMIT = re.compile(r"[0-9a-f]{40}")


class FieldIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # changed by DM-246: the version of the passport the change is asked on
    base: int = Field(ge=1)
    path: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    value: JsonValue
    # DM-268: a new parameter -- exactly ``params.<stack>.<key>``, a stack and
    # a key of the machine's forms, a string, and a path the passport has not
    new: bool = False

    @model_validator(mode="after")
    def _a_value(self) -> "FieldIn":
        if self.value is None:
            raise ValueError("a field is set, not removed")
        return self


class SecretIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: int = Field(ge=1)
    stack: str | None = Field(default=None, min_length=1)
    key: str | None = Field(default=None, min_length=1)
    tls: Literal["cert", "key"] | None = None
    value: str = Field(min_length=1)

    @model_validator(mode="after")
    def _one_place(self) -> "SecretIn":
        named = self.stack is not None and self.key is not None
        if named == (self.tls is not None) or (self.stack is None) != (
            self.key is None
        ):
            raise ValueError("a secret is a stack and a key, or tls")
        return self

    def path(self) -> tuple[str, ...]:
        if self.tls is not None:
            return ("policies", "tls", self.tls)
        return ("asked", str(self.stack), str(self.key))


class RemoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: int = Field(ge=1)
    path: list[Annotated[str, Field(min_length=1)]] = Field(min_length=2, max_length=3)


REMOVABLE = {"domains": 2, "params": 3, "asked": 3}
"""The roots a removal reaches (DM-323) and the length of a path under each."""


class ApplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: bool = False


class EditOut(BaseModel):
    # changed by DM-246: a change is a version of the base, no commit
    version: int


def _unreachable(error: Exception) -> PanelError:
    """503 with the class of the cause -- never a line of what ``git``,
    ``ssh`` or ``sops`` said (DM-211); a fault of the container itself (a
    full ``/tmp``, a key file missing) is ``other``."""
    if isinstance(error, OpsCommandError):
        what, code, reason, said = error.what, error.code, error.reason, error.said
    else:
        what, code, reason, said = type(error).__name__, None, "other", str(error)
    logger.warning(
        "primer-ops cannot be reached",
        extra={
            "event": "ops.unreachable",
            "ctx": {"what": what, "code": code, "reason": reason, "said": said},
        },
    )
    if what.startswith("sops"):
        # changed by DM-244 fix: sops' own words, which hold no plain text of
        # the passport -- the page says the Panel could not encrypt it, and why
        return PanelError(ErrorClass.ENCRYPTION, f"{what}: {said or reason}")
    return PanelError(
        ErrorClass.UNAVAILABLE, f"primer-ops cannot be reached now ({reason})"
    )


async def _facts(found: ServerScope, wanted: dict[str, object]) -> dict[str, object]:
    """The ``fetch_passport`` fact of the newest verified verdict of the
    server that holds ``wanted``; ``{}`` -- none."""
    # changed by DM-246: the step's own filter is kept -- ``{**wanted,
    # "steps": [...]}`` dropped the wanted ``verify`` (a copy counted as the
    # Panel's), found by the test of the state of "apply"
    steps = wanted.get("steps")
    step = steps[0] if isinstance(steps, list) and steps else {}
    contains = {
        **wanted,
        "steps": [
            {**(step if isinstance(step, dict) else {}), "name": "fetch_passport"}
        ],
    }
    bodies = await found.scope.session.scalars(
        select(Verdict.body)
        .where(
            Verdict.server_id == found.server.id,
            Verdict.verified.is_(True),
            Verdict.body.contains(contains),
        )
        .order_by(Verdict.run_id.desc())
        .limit(1)
    )
    for body in bodies:
        steps = body.get("steps")
        for step in steps if isinstance(steps, list) else []:
            if isinstance(step, dict) and step.get("name") == "fetch_passport":
                verify = step.get("verify")
                if isinstance(verify, dict):
                    return verify
    return {}


async def _panel_key(repo: OpsRepo) -> str:
    return age_public_key(await asyncio.to_thread(repo.places.age_key.read_text))


async def _again(found: ServerScope, action: Action) -> ServerScope:
    """The scope taken again after a let-go transaction (DM-211): the project
    read anew and locked -- archived, the server gone or the permission taken
    meanwhile is refused here, in the transaction that writes."""
    again = await write_scope(found.scope.session, found.scope.actor, found.server.id)
    _needs_passport(again, action)
    return again


def _needs_passport(found: ServerScope, action: Action) -> None:
    needed = permission_for(action, ServerRole(found.server.role))
    if needed is not None and needed not in found.scope.permissions:
        raise PanelError(ErrorClass.FORBIDDEN, f"The permission {needed} is needed")


async def _applied_fact(found: ServerScope) -> dict[str, object]:
    return await _facts(
        found,
        # changed by DM-241: the box takes its passport from the Panel
        {"result": "green", "steps": [{"verify": {"source": "panel"}}]},
    )


MISSING = ("missing", "missing-panel")
"""The machine's refusals of a passport that lacks a field (``fetch_passport``,
``render_env``): its ``fields`` -- ``asked.<stack>.<KEY>`` for a secret."""


async def _missing_secrets(found: ServerScope) -> list[str]:
    """The secrets the machine found missing in the server's newest verified
    verdict (DM-244, P3): its product asks them, the passport has none --
    as ``<stack>.<KEY>``. The Panel asks them on the passport's screen."""
    bodies = await found.scope.session.scalars(
        select(Verdict.body)
        .where(Verdict.server_id == found.server.id, Verdict.verified.is_(True))
        .order_by(Verdict.run_id.desc())
        .limit(1)
    )
    missing: list[str] = []
    for body in bodies:
        steps = body.get("steps")
        for step in steps if isinstance(steps, list) else []:
            reason = step.get("reason") if isinstance(step, dict) else None
            if not isinstance(reason, dict) or step.get("status") != "failed":
                continue
            code = str(reason.get("code", "")).rsplit(":", 1)[-1]
            fields = reason.get("fields")
            if code not in MISSING or not isinstance(fields, list):
                continue
            for field in fields:
                parts = str(field).split(".")
                if len(parts) == 3 and parts[0] == "asked":
                    missing.append(f"{parts[1]}.{parts[2]}")
    return missing


async def _applied_version(found: ServerScope) -> int | None:
    """The version of the passport the box runs on: the newest verified green
    verdict whose ``fetch_passport`` took it from the Panel (changed by
    DM-246: by its version -- the base keeps no commits)."""
    fact = await _applied_fact(found)
    version = fact.get("version")
    return version if isinstance(version, int) else None


def _copy_of(row: Passport) -> dict[str, object]:
    """The copy in primer-ops as the screen says it (DM-246)."""
    return {
        "version": row.copied_version,
        "behind": row.copied_version != row.version,
        "error": row.copy_error,
        "next_at": row.copy_next_at,
    }


@router.get("")
async def read_passport(found: Reading, core: CoreOf) -> dict[str, object]:
    """The server's passport from the Panel's base (changed by DM-246): no
    git nor sops on the way. Changed by DM-310 (the owner's word 08.12,
    09.12): the secrets' values in the answer, in the open."""
    session = found.scope.session
    panel_key = await _panel_key(core.ops)
    named = {"panel_key": panel_key, "store": store_name(core.settings.ops_repo)}
    now = await stored(session, found.server.id)
    if now is None:
        moved = await session.get(PassportMove, found.server.id)
        if moved is not None:
            return {"state": "not-moved", "said": moved.said, **named}
        return {"state": "absent", **named}
    try:
        values = await values_of(session, await secrets_key(core), found.server.id)
    except UnreadSecretError:
        return {"state": "unread", "version": now.row.version, "panel_key": panel_key}
    whole = checked(text_of(joined(now.row.text, values)).encode())
    applied = await _applied_version(found)
    missing = await _missing_secrets(found)
    version = now.row.version
    return {
        "state": "invalid" if whole.problems else "ready",
        "base": version,
        "version": version,
        # changed by DM-310: the values in the open -- this route alone
        **view(_shown(now.plain.data, values), values),
        "problems": whole.problems,
        "apply": {
            "version": applied,
            "state": "unknown"
            if applied is None
            else "applied"
            if applied >= version
            else "pending",
        },
        "copy": _copy_of(now.row),
        "store": store_name(core.settings.ops_repo),
        "panel_key": panel_key,
        # DM-244: what the machine found missing and the passport has not yet
        "missing": [path for path in missing if not _has_secret(now.plain.data, path)],
        # DM-323: every check of the machine, a switch (``policies.checks``)
        "checks": checks_of(now.plain.data),
    }


def checks_of(data: Mapping[str, object]) -> list[dict[str, object]]:
    """Every check of the pinned machine (``CHECKS``, exported as
    ``passport-checks.v1.json``) with what it holds and whether it is on --
    no key: on (FIX2 DM-309) --, then a name of the passport the machine does
    not know, as it is (its run says it unknown)."""
    given = switched(data)
    known: list[dict[str, object]] = [
        {"name": name, "holds": holds, "on": given.get(name, "on") != "off"}
        for name, holds in CHECKS.items()
    ]
    other: list[dict[str, object]] = [
        {"name": name, "holds": None, "on": value != "off"}
        for name, value in sorted(given.items())
        if name not in CHECKS
    ]
    return known + other


def _shown(data: dict[str, object], values: dict[str, str]) -> dict[str, object]:
    """The passport for ``view``: a secret with a value is ``set`` there, one
    without (``SECRET`` in the text, no value) -- empty."""
    shown = joined(text_of(data), {path: "set" for path in values})
    return shown


def _has_secret(data: dict[str, object], path: str) -> bool:
    stack, _, key = path.partition(".")
    asked = data.get("asked")
    keys = asked.get(stack) if isinstance(asked, dict) else None
    return isinstance(keys, dict) and key in keys


async def _edit(
    found: ServerScope,
    core: Core,
    base: int,
    path: tuple[str, ...],
    value: JsonValue,
    new: bool = False,
    drop: bool = False,
    need: Action | None = Action.PASSPORT_EDIT,
) -> EditOut:
    """One change of the passport, in the base (changed by DM-246): its new
    version on ``base`` -- a change made meanwhile refuses it --, checked whole
    by the machine's loader before it is kept; the box's file and the copy
    follow in the background. ``new`` (DM-268): the path is not in the
    passport yet, or 409 -- a change of it is "Edit"'s. ``need`` -- the
    action whose permission the change needs (DM-325: None -- the branch an
    auto-update's token names, its maker's update is the right)."""
    if need is not None:
        _needs_passport(found, need)
    session = found.scope.session
    key = await secrets_key(core)
    now = await stored(session, found.server.id, lock=True)
    if now is None:
        raise PanelError(
            ErrorClass.NOT_FOUND, "the server has no passport in the Panel"
        )
    if now.row.version != base:
        raise PanelError(ErrorClass.CONFLICT, CHANGED.format(base=base))
    whole = joined(now.row.text, await values_of(session, key, found.server.id))
    if new and _holds(whole, path):
        raise PanelError(
            ErrorClass.CONFLICT,
            f"{'.'.join(path)} is in the passport already: change it, it is not new",
        )
    if drop:
        if not _holds(whole, path):
            raise PanelError(
                ErrorClass.NOT_FOUND, f"{'.'.join(path)} is not in the passport"
            )
        _drop_at(whole, path)
    else:
        _put_at(whole, path, value)
    after = checked(text_of({**whole, "version": base + 1}).encode())
    if after.problems:
        raise PanelError(
            ErrorClass.INVALID, f"the passport is refused: {'; '.join(after.problems)}"
        )
    row = await put(
        session, key, found.server.id, whole, actor=found.scope.actor.user_id, base=base
    )
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=found.scope.project.id,
        action="passport.edit",
        object_kind="server",
        object_id=str(found.server.id),
        details={
            "path": ".".join(path),
            "version": row.version,
            **({"removed": True} if drop else {}),
        },
    )
    core.wake.set()
    return EditOut(version=row.version)


def _put_at(data: dict[str, object], path: tuple[str, ...], value: object) -> None:
    node: dict[str, object] = data
    for part in path[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[path[-1]] = value


def _drop_at(data: dict[str, object], path: tuple[str, ...]) -> None:
    """The leaf at ``path`` removed, and every mapping under the root it
    leaves empty (a root -- ``params``, ``domains`` -- stays, empty)."""
    nodes: list[dict[str, object]] = [data]
    for part in path[:-1]:
        child = nodes[-1][part]
        if not isinstance(child, dict):  # _holds passed: a mapping all the way
            return
        nodes.append(child)
    del nodes[-1][path[-1]]
    for depth in range(len(nodes) - 1, 1, -1):
        if nodes[depth]:
            break
        del nodes[depth - 1][path[depth - 1]]


@router.put("/field")
async def edit_field(body: FieldIn, found: Writing, core: CoreOf) -> EditOut:
    path = tuple(body.path)
    for root, why in UNTOUCHABLE.items():
        if touches(path, root):
            raise PanelError(ErrorClass.INVALID, why)
    if body.new:
        _a_new_param(path, body.value)
    return await _edit(found, core, body.base, path, body.value, new=body.new)


STACK_NAME = TypeAdapter(Ident)
PARAM_KEY = TypeAdapter(EnvKey)


def _a_new_param(path: tuple[str, ...], value: JsonValue) -> None:
    """A new parameter (DM-268): exactly ``params.<stack>.<key>`` -- the stack
    of the machine's form of a name (``Ident``), the key of its form of a key of
    ``env`` (``EnvKey``), the value a string not empty. Whether the product has
    the stack is the machine's word on its ``update``, not the Panel's."""
    if len(path) != 3 or path[0] != "params":
        raise PanelError(ErrorClass.INVALID, "a new parameter is params.<stack>.<key>")
    for adapter, part, what in (
        (STACK_NAME, path[1], "stack"),
        (PARAM_KEY, path[2], "key"),
    ):
        try:
            adapter.validate_python(part)
        except ValidationError as error:
            raise PanelError(
                ErrorClass.INVALID, f"{part!r} is no {what} of the machine's form"
            ) from error
    if not isinstance(value, str) or value == "":
        raise PanelError(ErrorClass.INVALID, "a parameter is a string, not empty")


def _holds(data: dict[str, object], path: tuple[str, ...]) -> bool:
    node: object = data
    for part in path:
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


@router.put("/secret")
async def edit_secret(body: SecretIn, found: Writing, core: CoreOf) -> EditOut:
    return await _edit(found, core, body.base, body.path(), body.value)


@router.post("/remove")
async def remove_field(body: RemoveIn, found: Writing, core: CoreOf) -> EditOut:
    """A field the version of the product does not read, removed (DM-323)."""
    path = tuple(body.path)
    if REMOVABLE.get(path[0]) != len(path):
        raise PanelError(
            ErrorClass.INVALID,
            "a removal is domains.<name>, params.<stack>.<key> or asked.<stack>.<key>",
        )
    return await _edit(found, core, body.base, path, None, drop=True)


def going_of(core: Core, server_id: uuid.UUID, going: Running) -> dict[str, str | None]:
    """FIX DM-344: what a refused apply says of the one that goes -- its
    command's ``id`` (null: a run the box began with no command of the
    Panel's) and its page: the command's, one address from the queue to the
    verdict (as the auto-update's, DM-325), or the run's."""
    origin = core.settings.frontend_origin
    if going.command_id is not None:
        page = f"{origin}/servers/{server_id}/commands/{going.command_id}"
        return {"id": str(going.command_id), "run_url": page}
    return {"id": None, "run_url": f"{origin}/servers/{server_id}/runs/{going.run_id}"}


@router.post("/apply", status_code=201)
async def apply_passport(body: ApplyIn, found: Writing, core: CoreOf) -> CommandOut:
    """``update`` of the server: it takes its passport from the Panel (changed
    by DM-246: a passport the base has and the machine's loader passes).
    Changed by DM-326: refused while an update of the server is queued or
    going (``app.passports.changes.applying``)."""
    _needs_passport(found, Action.PASSPORT_APPLY)
    session = found.scope.session
    now = await stored(session, found.server.id)
    if now is None:
        raise PanelError(ErrorClass.CONFLICT, NO_PASSPORT)
    values = await values_of(session, await secrets_key(core), found.server.id)
    if checked(text_of(joined(now.row.text, values)).encode()).problems:
        raise PanelError(ErrorClass.CONFLICT, UNAPPLIABLE["invalid"])
    found = await _again(found, Action.PASSPORT_APPLY)
    # DM-326: one apply at a time -- read under the project's lock, which
    # every writer of the server's commands takes first
    going = await applying(session, found.server.id)
    if going is not None:
        raise PanelError(
            ErrorClass.CONFLICT,
            ALREADY_RUNNING,
            beside=going_of(core, found.server.id, going),
        )
    command = await enqueue(
        found,
        CommandIn(verb="update", args={}, confirmed=body.confirmed),
        lambda _verb, _args, _role: Permission.PASSPORT,
    )
    record(
        found.scope.session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=found.scope.project.id,
        action="passport.apply",
        object_kind="command",
        object_id=str(command.id),
        details={"server_id": str(found.server.id)},
    )
    return CommandOut.model_validate(command)
