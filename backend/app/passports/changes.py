"""What applying the passport changes on the server (DM-310, the owner's word
14.12: one "Apply on the server", a window with what changes).

    GET /api/v1/servers/{id}/passport/changes   any member of the project

The passport of the base against what the box runs (its last full snapshot):
the product's ``ref``, each brand slot (``packages.<slot>``: its branch, or
its version) -- and, for one on a branch, the newer commit the box's mirror
sees. Only what differs; a component the box does not measure -- "now"
unknown. Whether the passport is applied -- by the version the box took last
(``app.ops.router``).

Changed by DM-326 (the owner's word 20.12: only real changes): a package's
version as the machine names it -- ``0.3.0``, no ``v`` before it (the ``v``
made ``0.3.0 -> v0.3.0`` of one version); a branch is held by the commit that
stands -- a package's release is ``<repo>@<commit12>``, its commit after the
``@``. A service the box runs at a version tried past the product's lock
(``tried``) goes back to the lock with the next apply: its line, and
``lower`` when that is below what stands; a service the passport holds
(``services.<stack>.version``, the machine v0.1.29) -- at that version.
``running`` -- the update of the server queued, taken or its run going: the
window does not open, the button says "Applying…".

Changed by DM-375 (the machine's DM-354, contract 1 v1.19): a part on a
commit of a test server -- a package's ``packages.<slot>.commit``, held by
the commit itself (the box's ``ref`` of it), and a service's
``services.<stack>.commit``, which the deploy runs whatever the lock says:
at that commit, never "back to the lock"."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.rules import ServerRead, ServerScope
from app.agent.models import Command, CommandState, Run, ServerState
from app.agent.queue import EXPIRE_AFTER
from app.passports.pins import (
    commits_of,
    newest_lock_verdict,
    pins_of,
    reached_of,
    version_key,
)
from app.passports.store import stored

router = APIRouter(prefix="/api/v1/servers/{server_id}/passport")
Reading = Annotated[ServerScope, Depends(ServerRead())]


class Change(BaseModel):
    component: str  # "product", "brand <slot>", "service <stack>"
    now: str | None  # as the box runs it; None -- not measured
    will: str | None  # as the passport makes it; None -- the lock of a new ref
    lower: bool = Field(default=False, exclude_if=lambda v: not v)
    """DM-326: the apply puts the component below the version that stands."""


class Running(BaseModel):
    """DM-326: the update of the server going -- its command, its run once
    the box took it."""

    command_id: uuid.UUID | None
    run_id: str | None


class Changes(BaseModel):
    version: int | None  # the passport's in the base; None -- none
    applied: int | None  # the version the box took last; None -- not known
    state: str  # applied | pending | unknown | absent
    changes: list[Change]
    running: Running | None = None
    reached: dict[str, str] = {}
    """DM-326: the services whose passport's version the lock reached -- the
    newest verdict that checked the lock says so, the passport holds it no
    more (``app.passports.pins``): the lock's version, by the service."""


def wanted_of(data: dict[str, object]) -> dict[str, str]:
    """The refs the passport asks: ``product`` and ``brand <slot>`` -- a
    package's branch, version or commit (DM-375), exactly one of them."""
    found: dict[str, str] = {}
    product = data.get("product")
    if isinstance(product, dict) and isinstance(product.get("ref"), str):
        found["product"] = str(product["ref"])
    packages = data.get("packages")
    for slot, package in (packages if isinstance(packages, dict) else {}).items():
        if not isinstance(package, dict):
            continue
        if isinstance(package.get("branch"), str):
            found[f"brand {slot}"] = str(package["branch"])
        elif package.get("version") is not None:
            found[f"brand {slot}"] = str(package["version"])
        elif isinstance(package.get("commit"), str):
            found[f"brand {slot}"] = str(package["commit"])
    return found


def commit_of(release: str) -> str:
    """DM-326: the commit of a release on a branch -- a package's is
    ``<repo>@<commit12>``, the product's the commit itself."""
    return release.rsplit("@", 1)[-1]


def _short(value: object) -> str | None:
    return value[:12] if isinstance(value, str) else None


def running_of(snapshot: dict[str, object] | None) -> dict[str, dict[str, object]]:
    """What the box runs, by the same names: its ref, its release, the head
    of its branch in the box's mirror."""
    found: dict[str, dict[str, object]] = {}
    components = (snapshot or {}).get("components")
    if not isinstance(components, dict):
        return found
    product = components.get("product")
    if isinstance(product, dict) and "ref" in product:
        found["product"] = product
    for brand in components.get("brand") or []:
        if isinstance(brand, dict) and "slot" in brand:
            found[f"brand {brand['slot']}"] = brand
    return found


def head_of(part: dict[str, object]) -> str | None:
    remote = part.get("remote")
    head = remote.get("head") if isinstance(remote, dict) else None
    commit = head.get("commit") if isinstance(head, dict) else None
    return commit if isinstance(commit, str) else None


def changes_of(
    wanted: dict[str, str], running: dict[str, dict[str, object]]
) -> list[Change]:
    found: list[Change] = []
    for name, ref in wanted.items():
        part = running.get(name)
        if part is None:
            found.append(Change(component=name, now=None, will=ref))
            continue
        if part.get("ref") != ref:
            found.append(Change(component=name, now=str(part.get("ref")), will=ref))
            continue
        release, head = part.get("release"), head_of(part)
        if part.get("kind") != "branch" or not isinstance(release, str):
            continue
        commit = commit_of(release)
        stands = head is None or head.startswith(commit) or commit.startswith(head)
        if not stands:
            found.append(
                Change(
                    component=name,
                    now=f"{ref} @ {_short(commit)}",
                    will=f"{ref} @ {_short(head)}",
                )
            )
    return found


def services_of(
    snapshot: dict[str, object] | None,
    product_moves: bool,
    pins: dict[str, str] | None = None,
    commits: dict[str, str] | None = None,
) -> list[Change]:
    """DM-326: each service the apply puts at another version than runs. One
    the passport holds (``services.<stack>.version``, rule 20) above its
    lock -- at that version; one tried past the lock and not held -- back to
    the lock: of the release that stands, or, the product's ref changing, of
    the new one (not known here). ``lower`` -- below what stands. DM-375: one
    the passport holds on a commit (``commits``) -- at that commit, whatever
    the lock says; never ``lower`` (a commit has no order)."""
    components = (snapshot or {}).get("components")
    services = components.get("services") if isinstance(components, dict) else None
    found: list[Change] = []
    for service in services if isinstance(services, list) else []:
        if not isinstance(service, dict):
            continue
        stack = str(service.get("stack"))
        release, locked = service.get("release"), service.get("locked")
        if not isinstance(release, str):
            continue
        pin = (pins or {}).get(stack)
        pin_key = None if pin is None else version_key(pin)
        lock_key = version_key(locked) if isinstance(locked, str) else None
        commit = (commits or {}).get(stack)
        will: str | None
        if commit is not None:
            if commit == release:
                continue
            found.append(Change(component=f"service {stack}", now=release, will=commit))
            continue
        if pin_key is not None and (lock_key is None or pin_key > lock_key):
            will = f"v{pin}"
        elif service.get("tried") is True:
            will = None if product_moves or not isinstance(locked, str) else locked
        else:
            continue
        if will == release:
            continue
        now_key = version_key(release)
        will_key = None if will is None else version_key(will)
        lower = now_key is not None and will_key is not None and will_key < now_key
        found.append(
            Change(
                component=f"service {stack}",
                now=release,
                will=will,
                lower=lower,
            )
        )
    return found


async def applying(session: AsyncSession, server_id: uuid.UUID) -> Running | None:
    """DM-326: the update of the server queued, taken (and not expired), or
    its run open on the box; read alone -- the expiry is the queue's to
    write (``app.agent.queue.expire_taken``)."""
    state = await session.get(ServerState, server_id, populate_existing=True)
    open_runs = set(state.lock_open_by) if state is not None else set()
    rows = await session.execute(
        select(Command.id, Command.state, Command.run_id, Command.taken_at)
        .where(
            Command.server_id == server_id,
            Command.verb == "update",
            Command.state.in_([CommandState.QUEUED.value, CommandState.TAKEN.value]),
        )
        .order_by(Command.requested_at)
    )
    fresh = datetime.now(UTC) - EXPIRE_AFTER
    for command_id, command_state, run_id, taken_at in rows.all():
        if command_state == CommandState.QUEUED.value:
            return Running(command_id=command_id, run_id=None)
        if run_id is None and taken_at is not None and taken_at >= fresh:
            return Running(command_id=command_id, run_id=None)
        if run_id is not None and run_id in open_runs:
            return Running(command_id=command_id, run_id=run_id)
    if open_runs:
        run_id = await session.scalar(
            select(Run.run_id)
            .where(
                Run.server_id == server_id,
                Run.run_id.in_(sorted(open_runs)),
                Run.verb == "update",
            )
            .limit(1)
        )
        if run_id is not None:
            return Running(command_id=None, run_id=run_id)
    return None


@router.get("/changes")
async def passport_changes(found: Reading) -> Changes:
    from app.ops.router import _applied_version

    session = found.scope.session
    now = await stored(session, found.server.id)
    if now is None:
        return Changes(version=None, applied=None, state="absent", changes=[])
    state = await session.get(ServerState, found.server.id)
    applied = await _applied_version(found)
    version = now.row.version
    wanted = wanted_of(now.plain.data)
    running = running_of(None if state is None else state.snapshot)
    rows = changes_of(wanted, running)
    snapshot = None if state is None else state.snapshot
    moves = any(row.component == "product" for row in rows)
    rows += services_of(
        snapshot, moves, pins_of(now.plain.data), commits_of(now.plain.data)
    )
    pins = pins_of(now.plain.data)
    lock_verdict = await newest_lock_verdict(session, found.server.id)
    reached = {} if lock_verdict is None else reached_of(lock_verdict.body)
    return Changes(
        version=version,
        applied=applied,
        state="unknown"
        if applied is None
        else "applied"
        if applied >= version
        else "pending",
        changes=rows,
        running=await applying(session, found.server.id),
        reached={k: v for k, v in sorted(reached.items()) if k not in pins},
    )
