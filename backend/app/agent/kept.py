"""What a server keeps, as its verdicts say it (DM-229): the copies of its
databases, and the releases of its product.

The Panel reads its own verdicts only: the box's snapshot names neither its
copies nor the tags of its product's repository (the machine's fields for these
are card DM-231, read once the Panel's pinned machine has them). Only a verdict
whose signature was checked counts, and only a step the machine wrote ``ok``.

- **A copy** is the fact of a step ``db_dump`` (contract 2, 1.24:
  ``{stack, path, bytes, ...}``), of ``db dump`` (made by hand), ``backup`` (a
  backup) and ``db restore`` (the copy taken before the restore). Its path is
  what ``db restore`` takes back. The machine never removes a copy
  (``backups/`` of the box grows, its own KNOWN CEILING), so one that was on
  the disk then is there now -- unless the box was made anew, and then
  ``db restore`` refuses, saying so.
- **The releases**: the release of the product's root on the server now and
  the one before it -- ``composition_after`` of the newest ``install``,
  ``reinstall``, ``update``, ``deploy`` or ``rollback`` that ended green or
  incomplete with ``finalize`` done (the machine's "previous release", contract
  2, 1.25), and of the newest older one with another release; the root's name
  is the stack of the step ``fetch_root``. And the tags deployed on any server
  of the project, the newest first: what a ``deploy`` can be offered without a
  field typed blind.
"""

import uuid
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.models import Verdict
from app.projects.models import Server

CopyKind = Literal["manual", "backup", "before_restore"]

KIND_OF_VERB: dict[str, CopyKind] = {
    "db dump": "manual",
    "backup": "backup",
    "db restore": "before_restore",
}
RELEASING = ("install", "reinstall", "update", "deploy", "rollback")
DONE = ("green", "incomplete")
VERDICTS_READ = 50
DEPLOYS_READ = 200


class Copy(BaseModel):
    entry: str
    path: str
    bytes: int
    kind: CopyKind
    at: str
    run_id: str


class Release(BaseModel):
    release: str
    at: str
    run_id: str


class Releases(BaseModel):
    root: str | None
    current: Release | None
    previous: Release | None
    deployed: list[str]


def _steps(body: dict[str, object]) -> list[dict[str, object]]:
    steps = body.get("steps")
    if not isinstance(steps, list):
        return []
    return [step for step in steps if isinstance(step, dict)]


def _ok(step: dict[str, object], name: str) -> bool:
    return step.get("name") == name and step.get("status") == "ok"


def copies_of(bodies: list[dict[str, object]]) -> list[Copy]:
    """The copies in the given verdicts, as they come (the newest first)."""
    found: list[Copy] = []
    for body in bodies:
        kind = KIND_OF_VERB.get(str(body.get("verb")))
        if kind is None or body.get("result") not in DONE:
            continue
        for step in _steps(body):
            fact = step.get("verify")
            if not _ok(step, "db_dump") or not isinstance(fact, dict):
                continue
            entry, path, size = fact.get("stack"), fact.get("path"), fact.get("bytes")
            if (
                isinstance(entry, str)
                and isinstance(path, str)
                and isinstance(size, int)
                and not isinstance(size, bool)
            ):
                found.append(
                    Copy(
                        entry=entry,
                        path=path,
                        bytes=size,
                        kind=kind,
                        at=str(body.get("finished")),
                        run_id=str(body.get("run_id")),
                    )
                )
    return found


def _root(body: dict[str, object]) -> str | None:
    for step in _steps(body):
        stack = step.get("stack")
        if _ok(step, "fetch_root") and isinstance(stack, str):
            return stack
    return None


def _release_of(body: dict[str, object], root: str) -> Release | None:
    after = body.get("composition_after")
    release = after.get(root) if isinstance(after, dict) else None
    if not isinstance(release, str):
        return None
    return Release(
        release=release, at=str(body.get("finished")), run_id=str(body.get("run_id"))
    )


def releases_of(bodies: list[dict[str, object]], deployed: list[str]) -> Releases:
    """The current and the previous release in the given verdicts (the newest
    first); ``deployed`` is passed through."""
    done = [
        body
        for body in bodies
        if body.get("verb") in RELEASING
        and body.get("result") in DONE
        and any(_ok(step, "finalize") for step in _steps(body))
    ]
    root = next((name for name in map(_root, done) if name is not None), None)
    if root is None:
        return Releases(root=None, current=None, previous=None, deployed=deployed)
    ordered = [r for r in (_release_of(body, root) for body in done) if r is not None]
    current = ordered[0] if ordered else None
    previous = None
    if current is not None:
        previous = next((r for r in ordered if r.release != current.release), None)
    return Releases(root=root, current=current, previous=previous, deployed=deployed)


def deployed_of(bodies: list[dict[str, object]]) -> list[str]:
    """The tags of the given ``deploy`` verdicts (the newest first), each once."""
    tags: list[str] = []
    for body in bodies:
        args = body.get("args")
        ref = args.get("ref") if isinstance(args, dict) else None
        if (
            body.get("verb") == "deploy"
            and body.get("result") in DONE
            and isinstance(ref, str)
            and ref not in tags
        ):
            tags.append(ref)
    return tags


async def _bodies(
    session: AsyncSession, servers: list[uuid.UUID], verbs: tuple[str, ...], limit: int
) -> list[dict[str, object]]:
    rows = await session.scalars(
        select(Verdict.body)
        .where(
            Verdict.server_id.in_(servers),
            Verdict.verified.is_(True),
            Verdict.body["verb"].astext.in_(verbs),
        )
        .order_by(Verdict.body["finished"].astext.desc(), Verdict.run_id.desc())
        .limit(limit)
    )
    return [body for body in rows if isinstance(body, dict)]


async def copies(session: AsyncSession, server: Server) -> list[Copy]:
    bodies = await _bodies(session, [server.id], tuple(KIND_OF_VERB), VERDICTS_READ)
    return copies_of(bodies)


async def releases(session: AsyncSession, server: Server) -> Releases:
    own = await _bodies(session, [server.id], RELEASING, VERDICTS_READ)
    project = list(
        await session.scalars(
            select(Server.id).where(Server.project_id == server.project_id)
        )
    )
    deploys = await _bodies(session, project, ("deploy",), DEPLOYS_READ)
    return releases_of(own, deployed_of(deploys))
