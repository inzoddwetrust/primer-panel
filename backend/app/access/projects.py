"""A project changed and deleted by the Panel's owner (DM-235, delivery 2a).

    PATCH  /api/v1/projects/{id}   the Panel's owner -- name; slug, repo
    DELETE /api/v1/projects/{id}   the Panel's owner -- archived too
    GET    /api/v1/audit           the Panel's owner -- the trail by project

- **Name** -- always. **Short name and repository** -- while the project has
  no row of ``servers`` (a detached one counts: nothing of a server is
  deleted). A new repository that is a row of the project's list leaves the
  list: the product's repository is no row of it.
- **Deleted** for good, archived or not, while it has no server: its people,
  invites, registration tokens and list go with it (backups and kept secrets
  by their cascade), its short name is free again; the trail stays -- the
  row ``project.delete`` names what went and who deleted it.
- **One order of locks** with every writer of a project's rows: the
  project's row first (the rule of the route), then the project's
  registration tokens ``FOR UPDATE NOWAIT`` -- a box connecting right now
  holds its token (``connect.running_passport`` takes the token before it
  reads the project's repository, unlocked): that is ``server-connecting``,
  said in words, never a wait -- a wait would let it make a server of the
  old repository. Then the servers are counted. Invites are not locked
  apart: their writers take the project's row first.
- **The form** of a project, made or changed: the repository is an address
  of GitHub (``repo-not-github``); a short name taken -- ``slug-taken`` with
  the project that holds it, found before and caught at the write too (two
  makers at once: the unique index refuses the second -- still a 409).
"""

from typing import Annotated

from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import Invite, Membership
from app.access.rules import ProjectWrite, Scope
from app.agent.models import RegistrationToken
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.github.names import github_of
from app.projects.models import Project, ProjectRepo, Server

Owns = Annotated[Scope, Depends(ProjectWrite(superadmin_only=True))]
OwnsArchived = Annotated[
    Scope, Depends(ProjectWrite(superadmin_only=True, archived=True))
]

CONNECTING = "A server is connecting right now. Try again in a minute."
HAS_SERVERS = "The project has servers: its short name and repository stay"
NOT_GITHUB = "Not an address of GitHub: git@github.com:owner/name.git"
LOCK_NOT_AVAILABLE = "55P03"
UNIQUE = "23505"


def _state_of(error: DBAPIError) -> str | None:
    """The SQLSTATE of a database error, as the driver gives it."""
    origin = error.orig
    for name in ("sqlstate", "pgcode"):
        found = getattr(origin, name, None)
        if isinstance(found, str):
            return found
    cause = getattr(origin, "__cause__", None)
    found = getattr(cause, "sqlstate", None)
    return found if isinstance(found, str) else None


def checked_repo(repo: str) -> None:
    """A project's repository is an address of GitHub."""
    if github_of(repo) is None:
        raise PanelError(
            ErrorClass.INVALID,
            NOT_GITHUB,
            beside={"field": "repo", "code": "repo-not-github"},
        )


async def _taken(session: AsyncSession, slug: str) -> PanelError:
    # the write refused stays pending in the session: read past it
    with session.no_autoflush:
        holder = await session.scalar(select(Project.name).where(Project.slug == slug))
    return PanelError(
        ErrorClass.CONFLICT,
        f"{slug} is taken by {holder or slug}",
        beside={"field": "slug", "code": "slug-taken", "taken_by": holder or slug},
    )


async def checked_slug(
    session: AsyncSession, slug: str, project: Project | None = None
) -> None:
    """The short name free -- or this project's own."""
    holder = await session.scalar(select(Project.id).where(Project.slug == slug))
    if holder is not None and (project is None or holder != project.id):
        raise await _taken(session, slug)


async def made(
    session: AsyncSession, slug: str, name: str, kind: str, repo: str
) -> Project:
    """A project written, its short name's index the last word: a maker that
    came first between the check and here is still ``slug-taken``."""
    made_id = await session.scalar(
        insert(Project)
        .values(slug=slug, name=name, kind=kind, repo=repo)
        .on_conflict_do_nothing(index_elements=[Project.slug])
        .returning(Project.id)
    )
    if made_id is None:
        raise await _taken(session, slug)
    return await session.get_one(Project, made_id)


async def _changed(
    session: AsyncSession, project: Project, after: dict[str, object]
) -> None:
    """The project's row changed, its short name's index the last word (as
    ``made``): the statement in a savepoint, its refusal a 409."""
    try:
        async with session.begin_nested():
            await session.execute(
                update(Project).where(Project.id == project.id).values(**after)
            )
    except IntegrityError as error:
        if _state_of(error) != UNIQUE:
            raise
        raise await _taken(session, str(after.get("slug", project.slug))) from error
    await session.refresh(project)


async def has_servers(session: AsyncSession, project_id: object) -> bool:
    found = await session.scalar(
        select(exists().where(Server.project_id == project_id))
    )
    return bool(found)


async def _no_box_connecting(session: AsyncSession, project: Project) -> None:
    """The project's registration tokens, held -- or ``server-connecting``."""
    try:
        async with session.begin_nested():
            await session.execute(
                select(RegistrationToken.id)
                .where(RegistrationToken.project_id == project.id)
                .with_for_update(nowait=True)
            )
    except DBAPIError as error:
        if _state_of(error) != LOCK_NOT_AVAILABLE:
            raise
        raise PanelError(
            ErrorClass.CONFLICT,
            CONNECTING,
            beside={"code": "server-connecting"},
        ) from error


async def _no_servers(scope: Scope, field: str | None) -> None:
    """The tokens held, then no row of servers -- else ``project-has-servers``."""
    await _no_box_connecting(scope.session, scope.project)
    if await has_servers(scope.session, scope.project.id):
        beside: dict[str, str | None] = {"code": "project-has-servers"}
        if field is not None:
            beside["field"] = field
        raise PanelError(ErrorClass.CONFLICT, HAS_SERVERS, beside=beside)


class ProjectChange(BaseModel):
    name: str | None = None
    slug: str | None = None
    repo: str | None = None


async def change(scope: Scope, asked: ProjectChange) -> Project:
    """The project changed by the Panel's owner (module docstring)."""
    project = scope.project
    if asked.name is None and asked.slug is None and asked.repo is None:
        raise PanelError(ErrorClass.INVALID, "Nothing to change")
    before: dict[str, object] = {}
    after: dict[str, object] = {}
    moved = [
        name
        for name, value in (("slug", asked.slug), ("repo", asked.repo))
        if value is not None and value != getattr(project, name)
    ]
    if moved:
        await _no_servers(scope, moved[0])
    if asked.repo is not None:
        checked_repo(asked.repo)
    if asked.slug is not None:
        await checked_slug(scope.session, asked.slug, project)
    for name, value in (("name", asked.name), *[(m, getattr(asked, m)) for m in moved]):
        if value is not None and value != getattr(project, name):
            before[name] = getattr(project, name)
            after[name] = value
    if not after:
        return project
    await _changed(scope.session, project, after)
    if "repo" in after:
        own = github_of(str(after["repo"]))
        if own is not None:
            await scope.session.execute(
                delete(ProjectRepo).where(
                    ProjectRepo.project_id == project.id,
                    func.lower(ProjectRepo.repo) == own.lower(),
                )
            )
    record(
        scope.session,
        actor_kind=ActorKind.USER,
        actor_id=scope.actor.user_id,
        project_id=project.id,
        action="project.change",
        object_kind="project",
        object_id=str(project.id),
        details={"before": before, "after": after},
    )
    return project


async def remove(scope: Scope, confirm: str) -> None:
    """The project deleted for good (module docstring)."""
    project = scope.project
    if confirm != project.slug:
        raise PanelError(
            ErrorClass.INVALID,
            "Type the project's short name to delete it",
            beside={"field": "confirm", "code": "confirm-mismatch"},
        )
    await _no_servers(scope, None)
    session = scope.session
    gone = {
        "slug": project.slug,
        "name": project.name,
        "kind": project.kind,
        "repo": project.repo,
        "archived": project.archived_at is not None,
    }
    for table in (Invite, RegistrationToken, Membership, ProjectRepo):
        await session.execute(delete(table).where(table.project_id == project.id))
    await session.execute(delete(Project).where(Project.id == project.id))
    record(
        session,
        actor_kind=ActorKind.USER,
        actor_id=scope.actor.user_id,
        project_id=project.id,
        action="project.delete",
        object_kind="project",
        object_id=str(project.id),
        details=gone,
    )
