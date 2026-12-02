"""A server's passport replaced by a new file (DM-244, the owner's word of
02.12).

The person drops the server's new passport on its screen "Паспорт"; the
Panel checks it with the pinned machine's loader as at the connection
(``app.agent.connect``) -- its secrets by the machine's stand-ins -- and says
which of its secrets are known and which are to be typed:

- **a secret belongs to the server** (its instance): a key of ``asked`` the
  server's passport has now is known -- it stays as it is, not asked again;
- **a new key is typed** in the Panel; whatever the new file writes in
  ``asked`` (``SECRET`` by agreement) is never taken;
- **a secret of another server** is never offered nor put: no secret is the
  product's.

Kept only with every new secret typed: the new file encrypted for the
recipients the server's passport has now (the Panel, the owner, its box),
each secret set by ``sops set`` with its value on stdin -- the known from the
passport now, read in memory under the lock; the version one above the
passport's now. The name and the role are the server's -- a passport of
another server is refused. Then "apply", as an edit (DM-158).
"""

from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.access.actions import Action
from app.agent.connect import (
    Checked,
    Problem,
    _domains,
    _packages,
    _problems,
    _server_of,
    refuse_unless_whole,
    secret_changes,
)
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.passport import (
    MAX_BYTES,
    DamagedError,
    NotRecipientError,
    checked,
    decrypted,
    edited,
    encrypted,
    passport_path,
    recipients_of,
)
from app.ops.router import (
    Writing,
    _again,
    _needs_passport,
    _unreachable,
    ops_lock,
)
from app.ops.run import OpsCommandError

router = APIRouter(prefix="/api/v1/servers/{server_id}/passport")
CoreOf = Annotated[Core, Depends(get_core)]


class NewPassportIn(BaseModel):
    """The new file, and the values of its new secrets typed in the Panel."""

    model_config = ConfigDict(extra="forbid")

    passport: str = Field(min_length=1, max_length=MAX_BYTES)
    secrets: dict[str, Annotated[str, Field(min_length=1)]] = {}


class NewChecked(Checked):
    """``Checked`` of the new file, and which of its secrets the server has
    already (``known`` -- kept, not asked)."""

    known: list[str]


class Replaced(BaseModel):
    commit: str
    version: int


def _asked_now(data: Mapping[str, object]) -> dict[str, str]:
    """The secrets the server has now, by ``<stack>.<KEY>``: its passport's
    ``asked`` values, read in memory -- never a switched-off one."""
    asked = data.get("asked")
    found: dict[str, str] = {}
    if not isinstance(asked, dict):
        return found
    for stack, keys in asked.items():
        if not isinstance(keys, dict):
            continue
        for key, value in keys.items():
            if isinstance(value, str) and value != "primer-switched-off":
                found[f"{stack}.{key}"] = value
    return found


async def _now(core: Core, name: str) -> tuple[str, bytes, dict[str, object]]:
    """The head, the passport's file there and its mapping, decrypted in memory."""
    repo = core.ops
    head = await repo.head()
    current = None if head is None else await repo.file(head, passport_path(name))
    if head is None or current is None:
        raise PanelError(
            ErrorClass.NOT_FOUND, f"no {passport_path(name)} in primer-ops"
        )
    plain = checked(await decrypted(repo.places, current.content))
    return head, current.content, plain.data


def _same_server(found: Writing, data: Mapping[str, object]) -> list[Problem]:
    name, role = _server_of(dict(data))
    problems = []
    if name != found.server.name:
        problems.append(Problem(path="server.name", code="another-server"))
    if role != found.server.role:
        problems.append(Problem(path="server.role", code="another-role"))
    return problems


@router.post("/file/check")
async def check_new_passport(
    body: NewPassportIn, found: Writing, core: CoreOf
) -> NewChecked:
    """The new file through the pinned machine's loader, and its secrets:
    known to this server, or to be typed. Nothing is kept."""
    _needs_passport(found, Action.PASSPORT_EDIT)
    text = body.passport.encode()
    problems, data, secrets = _problems(text)
    if not problems:
        problems += _same_server(found, data)
    await found.scope.session.commit()  # no lock of the project over primer-ops
    try:
        async with ops_lock(core):
            _, _, now = await _now(core, found.server.name)
    except (OpsCommandError, OSError) as error:
        raise _unreachable(error) from error
    except (NotRecipientError, DamagedError) as error:
        raise PanelError(
            ErrorClass.CONFLICT, "the passport now cannot be read"
        ) from error
    known = [path for path in secrets if path in _asked_now(now)]
    name, role = _server_of(data)
    return NewChecked(
        problems=problems,
        name=name,
        role=role,
        domains=_domains(data),
        packages=_packages(data),
        secrets=[path for path in secrets if path not in known],
        known=known,
    )


@router.put("/file")
async def replace_passport(
    body: NewPassportIn, found: Writing, core: CoreOf
) -> Replaced:
    """The server's passport replaced: the new file, its known secrets kept,
    its new ones as typed; the version one above the passport's now."""
    _needs_passport(found, Action.PASSPORT_EDIT)
    text = body.passport.encode()
    problems, data, secrets = _problems(text)
    problems += _same_server(found, data) if not problems else []
    if problems:
        raise PanelError(
            ErrorClass.INVALID,
            "the passport is refused: "
            + "; ".join(f"{p.path} [{p.code}]" for p in problems),
        )
    repo = core.ops
    name = found.server.name
    where = passport_path(name)
    await found.scope.session.commit()  # no lock of the project over primer-ops
    try:
        async with ops_lock(core):
            head, content_now, now = await _now(core, name)
            known = _asked_now(now)
            new = [path for path in secrets if path not in known]
            missing = [path for path in new if path not in body.secrets]
            extra = sorted(set(body.secrets) - set(new))
            if missing or extra:
                raise PanelError(
                    ErrorClass.INVALID,
                    f"secrets not given: {', '.join(missing)}"
                    if missing
                    else f"no new secrets of the passport: {', '.join(extra)}",
                )
            values = {path: known[path] for path in secrets if path in known}
            values.update(body.secrets)
            version_now = now.get("version")
            if not isinstance(version_now, int):
                raise PanelError(ErrorClass.INVALID, "the passport now has no version")
            version = version_now + 1
            content = await encrypted(repo.places, text, recipients_of(content_now))
            content = await edited(
                repo.places,
                content,
                [*secret_changes(values), (("version",), version)],
            )
            await refuse_unless_whole(repo.places, content)
            found = await _again(found, Action.PASSPORT_EDIT)
            await found.scope.session.commit()
            message = (
                f"passport {name}: v{version}, replaced\n"
                f"\nEdited-By: {found.scope.actor.user_id}\n"
            )
            # one try: the file is the person's whole new passport, put on
            # the head it was checked against; moved meanwhile -- drop it again
            commit = await repo.commit(head, where, content, message)
            if not await repo.push(commit):
                raise PanelError(
                    ErrorClass.CONFLICT, "primer-ops moved meanwhile: try again"
                )
    except (OpsCommandError, OSError) as error:
        raise _unreachable(error) from error
    except (NotRecipientError, DamagedError) as error:
        raise PanelError(
            ErrorClass.CONFLICT, "the passport now cannot be read"
        ) from error
    record(
        found.scope.session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=found.scope.project.id,
        action="passport.replace",
        object_kind="server",
        object_id=str(found.server.id),
        details={"commit": commit, "version": version},
    )
    return Replaced(commit=commit, version=version)
