"""A server's passport replaced by a new file (DM-244; changed by DM-244
FIX 2 and DM-246: in the Panel's base, the new file's word first).

The person drops the server's new passport on its screen "Паспорт"; the
Panel checks it with the pinned machine's loader as at the connection
(``app.agent.connect``) and says which of its secrets are known and which
are to be typed. The new file's word is first:

- a secret the new file writes ``SECRET`` and the server has -- known, kept,
  not asked again;
- ``SECRET`` and the server has none -- typed in the Panel;
- ``primer-switched-off`` -- switched off, whatever the server had;
- a path the new file has not -- gone;
- a secret of another server is never offered nor put.

Changed by DM-323: the check says what the new file changes -- a field "was
-> will be" by value, a secret by its change alone (changed, added,
removed; no value) -- the table the screen shows before "Save".

Kept in the base on the version it was checked on, one up, checked whole
first; the box's file and the copy in primer-ops follow in the background.
"""

from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.access.actions import Action
from app.agent.connect import (
    Checked,
    Problem,
    _domains,
    _packages,
    _problems,
    _server_of,
)
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core, get_core
from app.ops.passport import MAX_BYTES, checked
from app.ops.router import NO_PASSPORT, Writing, _needs_passport
from app.passports.storage import FieldChange, SecretChange, difference
from app.passports.store import (
    PLACEHOLDER,
    joined,
    put,
    secret_paths,
    stored,
    text_of,
    values_of,
)
from app.passports.typed import as_typed
from app.passports.work import secrets_key

router = APIRouter(prefix="/api/v1/servers/{server_id}/passport")
CoreOf = Annotated[Core, Depends(get_core)]


class NewPassportIn(BaseModel):
    """The new file, and the values of its new secrets typed in the Panel."""

    model_config = ConfigDict(extra="forbid")

    passport: str = Field(min_length=1, max_length=MAX_BYTES)
    secrets: dict[str, Annotated[str, Field(min_length=1)]] = {}

    @field_validator("secrets")
    @classmethod
    def _typed(cls, secrets: dict[str, str]) -> dict[str, str]:
        # DM-235: a key typed is kept with its lines (``app.passports.typed``)
        return {path: as_typed(value) for path, value in secrets.items()}


class NewChecked(Checked):
    """``Checked`` of the new file, and which of its secrets the server has
    already (``known`` -- kept, not asked)."""

    known: list[str]
    # DM-323: what the new file changes, field by field and secret by secret
    fields: list[FieldChange] = Field(default_factory=list)
    secret_changes: list[SecretChange] = Field(default_factory=list)


class Replaced(BaseModel):
    version: int


def _short(path: str) -> str:
    """``asked.<stack>.<KEY>`` as the screen names it: ``<stack>.<KEY>``."""
    return path.removeprefix("asked.")


def _long(path: str) -> str:
    return path if path.startswith("policies.") else f"asked.{path}"


def _same_server(found: Writing, data: Mapping[str, object]) -> list[Problem]:
    name, role = _server_of(dict(data))
    problems = []
    if name != found.server.name:
        problems.append(Problem(path="server.name", code="another-server"))
    if role != found.server.role:
        problems.append(Problem(path="server.role", code="another-role"))
    return problems


async def _known(found: Writing, core: Core) -> dict[str, str]:
    """The secrets the server has now, by their long paths, opened in memory."""
    return await values_of(
        found.scope.session, await secrets_key(core), found.server.id
    )


def _split(
    secrets: list[str], known: Mapping[str, str], data: Mapping[str, object]
) -> tuple[list[str], list[str]]:
    """The new file's secrets that are known (its ``SECRET`` and the server
    has the value) and those to type (its ``SECRET``, no value) -- short paths.
    A value the file writes itself is no secret to type nor to keep: the
    file's word."""
    marked = {
        path for path, value in secret_paths(data).items() if value == PLACEHOLDER
    }
    known_ones, new_ones = [], []
    for short in secrets:
        path = _long(short)
        if path in known and path in marked:
            known_ones.append(short)
        else:
            new_ones.append(short)
    return known_ones, new_ones


@router.post("/file/check")
async def check_new_passport(
    body: NewPassportIn, found: Writing, core: CoreOf
) -> NewChecked:
    """The new file through the pinned machine's loader, and its secrets:
    known to this server, or to be typed. Nothing is kept."""
    _needs_passport(found, Action.PASSPORT_EDIT)
    problems, data, secrets = _problems(body.passport.encode())
    if not problems:
        problems += _same_server(found, data)
    known_values = await _known(found, core)
    known, new = _split(secrets, known_values, data)
    name, role = _server_of(data)
    fields: list[FieldChange] = []
    changes: list[SecretChange] = []
    now = await stored(found.scope.session, found.server.id)
    if not problems and now is not None:
        theirs = dict(data)
        _fill(theirs, {_long(p): known_values[_long(p)] for p in known})
        fields, changes = difference(joined(now.row.text, known_values), theirs)
        changes = [c.model_copy(update={"path": _short(c.path)}) for c in changes]
    return NewChecked(
        fields=fields,
        secret_changes=changes,
        problems=problems,
        name=name,
        role=role,
        domains=_domains(data),
        packages=_packages(data),
        secrets=new,
        known=known,
    )


@router.put("/file")
async def replace_passport(
    body: NewPassportIn, found: Writing, core: CoreOf
) -> Replaced:
    """The server's passport replaced: the new file, its known secrets kept,
    its new ones as typed; the version one above the passport's now."""
    _needs_passport(found, Action.PASSPORT_EDIT)
    problems, data, secrets = _problems(body.passport.encode())
    problems += _same_server(found, data) if not problems else []
    if problems:
        raise PanelError(
            ErrorClass.INVALID,
            "the passport is refused: "
            + "; ".join(f"{p.path} [{p.code}]" for p in problems),
        )
    session = found.scope.session
    now = await stored(session, found.server.id, lock=True)
    if now is None:
        raise PanelError(ErrorClass.NOT_FOUND, NO_PASSPORT)
    known_values = await _known(found, core)
    known, new = _split(secrets, known_values, data)
    missing = [path for path in new if path not in body.secrets]
    extra = sorted(set(body.secrets) - set(new))
    if missing or extra:
        raise PanelError(
            ErrorClass.INVALID,
            f"secrets not given: {', '.join(missing)}"
            if missing
            else f"no new secrets of the passport: {', '.join(extra)}",
        )
    whole = dict(data)
    _fill(whole, {_long(p): known_values[_long(p)] for p in known})
    _fill(whole, {_long(p): v for p, v in body.secrets.items()})
    whole["version"] = now.row.version + 1
    after = checked(text_of(whole).encode())
    if after.problems:
        raise PanelError(
            ErrorClass.INVALID, f"the passport is refused: {'; '.join(after.problems)}"
        )
    row = await put(
        session,
        await secrets_key(core),
        found.server.id,
        whole,
        actor=found.scope.actor.user_id,
        base=now.row.version,
    )
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=found.scope.actor.user_id,
        project_id=found.scope.project.id,
        action="passport.replace",
        object_kind="server",
        object_id=str(found.server.id),
        details={"version": row.version},
    )
    core.wake.set()
    return Replaced(version=row.version)


def _fill(data: dict[str, object], values: Mapping[str, str]) -> None:
    for path, value in values.items():
        node: dict[str, object] = data
        parts = path.split(".")
        for part in parts[:-1]:
            child = node.get(part)
            child = dict(child) if isinstance(child, dict) else {}
            node[part] = child
            node = child
        node[parts[-1]] = value
