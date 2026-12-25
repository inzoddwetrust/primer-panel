"""A server's passport and secrets in the Panel's base (DM-246).

A passport is kept as its text -- YAML as PyYAML writes it, dates as dates --
with each secret's value taken out of it (``SECRET`` in its place); the
values are rows of ``passport_secrets``, each sealed with the Panel's key
(``app.passports.crypto``). A secret is every leaf under ``asked`` and
``policies.tls`` (``SECRET_ROOTS``) but a switched-off one
(``primer-switched-off`` is no value of a secret: it stays in the text).

Every change is one version up -- the ``version`` of the passport itself, the
one the machine reads -- in one transaction with its secrets, taken only on
the version it was asked on (``base``): a change made meanwhile refuses it
(409). The file the box takes and the copy in primer-ops follow in the
background (``app.passports.work``): this module calls no ``git`` nor
``sops``."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

import yaml
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ErrorClass, PanelError
from app.ops.passport import SECRET_ROOTS, SWITCHED_OFF, Plain, checked, touches
from app.passports.crypto import Sealed, seal, unseal
from app.passports.models import Passport, PassportSecret
from app.projects.models import Server

PLACEHOLDER = "SECRET"
Path_ = tuple[str, ...]


def _is_secret(path: Path_) -> bool:
    return any(touches(path, root) and len(path) > len(root) for root in SECRET_ROOTS)


def _leaves(node: object, prefix: Path_) -> list[tuple[Path_, object]]:
    if isinstance(node, dict) and node:
        found: list[tuple[Path_, object]] = []
        for key, value in node.items():
            found += _leaves(value, (*prefix, str(key)))
        return found
    return [(prefix, node)]


def secret_paths(data: Mapping[str, object]) -> dict[str, object]:
    """Every secret leaf of ``data`` -- ``asked.<stack>.<KEY>``,
    ``policies.tls.<part>`` -- and its value; a switched-off one is none."""
    return {
        ".".join(path): value
        for path, value in _leaves(dict(data), ())
        if _is_secret(path) and value != SWITCHED_OFF
    }


def _set(data: dict[str, object], path: Path_, value: object) -> None:
    node: dict[str, object] = data
    for part in path[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[path[-1]] = value


def split(data: Mapping[str, object]) -> tuple[str, dict[str, str]]:
    """The text to keep (each secret's value a ``SECRET``) and the values."""
    kept = _copy(data)
    values: dict[str, str] = {}
    for path, value in secret_paths(data).items():
        values[path] = str(value)
        _set(kept, tuple(path.split(".")), PLACEHOLDER)
    return text_of(kept), values


def _copy(node: object) -> dict[str, object]:
    def deep(value: object) -> object:
        if isinstance(value, dict):
            return {str(k): deep(v) for k, v in value.items()}
        if isinstance(value, list):
            return [deep(v) for v in value]
        return value

    copied = deep(node)
    return copied if isinstance(copied, dict) else {}


def text_of(data: Mapping[str, object]) -> str:
    """A passport as YAML -- PyYAML's own writer, dates as dates (unquoted),
    the order of its keys kept; the machine's loader reads it back."""
    dumped: str = yaml.safe_dump(
        dict(data), sort_keys=False, allow_unicode=True, default_flow_style=False
    )
    return dumped


def joined(text: str, values: Mapping[str, str]) -> dict[str, object]:
    """The passport whole: its text, each secret's value put back."""
    plain = checked(text.encode())
    data = _copy(plain.data)
    for path, value in values.items():
        _set(data, tuple(path.split(".")), value)
    return data


@dataclass(frozen=True)
class Stored:
    row: Passport
    plain: Plain  # the text as the machine's loader reads it (no values)
    secret_paths: list[str]  # the secrets the passport has, set or not


async def stored(
    session: AsyncSession, server: uuid.UUID, *, lock: bool = False
) -> Stored | None:
    query = select(Passport).where(Passport.server_id == server)
    row = await session.scalar(query.with_for_update() if lock else query)
    if row is None:
        return None
    plain = checked(row.text.encode())
    paths = sorted(
        path for path, value in secret_paths(plain.data).items() if value == PLACEHOLDER
    )
    return Stored(row, plain, paths)


async def values_of(
    session: AsyncSession, key: bytes, server: uuid.UUID
) -> dict[str, str]:
    """The secrets' values of ``server``, opened in memory."""
    rows = await session.scalars(
        select(PassportSecret).where(PassportSecret.server_id == server)
    )
    return {
        row.path: unseal(
            key, row.sealed_for, row.path, Sealed(row.value_enc, row.nonce)
        )
        for row in rows
    }


async def put(
    session: AsyncSession,
    key: bytes,
    server: uuid.UUID,
    data: Mapping[str, object],
    *,
    actor: uuid.UUID | None,
    base: int | None,
    version: int | None = None,
) -> Passport:
    """``data`` -- the passport whole, its secrets' values in it -- kept as
    the server's passport: one version up from ``base`` (the version the
    change was asked on; None -- a passport new to the base, its version its
    own or ``version``; changed by DM-406: ``version`` with a ``base`` -- the
    version it is kept at). Its secrets replaced, those it has no more removed;
    the file of the box and the copy are due again."""
    row = await session.scalar(
        select(Passport).where(Passport.server_id == server).with_for_update()
    )
    if row is not None and base is None:
        raise PanelError(ErrorClass.CONFLICT, "the server has a passport already")
    whole = _copy(data)
    if row is not None:
        # DM-406: ``version`` -- the version it is kept at (a passport of a
        # box reinstalled: above the base's and the box's)
        new_version = row.version + 1 if version is None else version
    elif version is not None:
        new_version = version
    else:
        found = whole.get("version")
        new_version = found if isinstance(found, int) else 1
    whole["version"] = new_version
    text, values = split(whole)
    now = datetime.now(UTC)
    if row is None:
        row = Passport(server_id=server, version=new_version, text=text)
        session.add(row)
    row.version = new_version
    row.text = text
    row.changed_at = now
    row.changed_by = actor
    row.copy_tries = 0
    row.copy_error = None
    row.copy_next_at = now
    await session.execute(
        delete(PassportSecret).where(PassportSecret.server_id == server)
    )
    owner = (
        await session.execute(
            select(Server.project_id, Server.name).where(Server.id == server)
        )
    ).one()
    for path, value in values.items():
        sealed = seal(key, server, path, value)
        session.add(
            PassportSecret(
                server_id=server,
                sealed_for=server,
                project_id=owner.project_id,
                source_server=owner.name,
                path=path,
                value_enc=sealed.value_enc,
                nonce=sealed.nonce,
                set_at=now,
                set_by=actor,
            )
        )
    await session.flush()
    return row
