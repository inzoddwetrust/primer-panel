"""The repositories a project may read (DM-235).

    GET    /api/v1/projects/{id}/repos                any member
    POST   /api/v1/projects/{id}/repos                the Panel's owner
    DELETE /api/v1/projects/{id}/repos/{owner}/{name} the Panel's owner

A project reads its own repository (``projects.repo``) always -- it is no row
of the list: a project made after the migration has it too; first in the
list, said "the product's", with no "Remove" (a request to remove it is
``409`` with ``code: repo-product``). The others are rows of
``project_repos``, one a name whatever its case; each change is a line of the
audit. ``readable`` is the gate every reading of GitHub for a project goes
through -- before the cache, before GitHub: a repository not in the list is
not asked of GitHub and not read from the cache another project filled.
"""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.rules import ProjectRead, ProjectWrite, Scope
from app.audit.models import ActorKind
from app.audit.service import record
from app.core.errors import ErrorClass, PanelError
from app.core.state import Core
from app.projects.models import Project, ProjectRepo

router = APIRouter(prefix="/api/v1/projects/{project_id}/repos")

Reads = Annotated[Scope, Depends(ProjectRead())]
OwnerWrites = Annotated[Scope, Depends(ProjectWrite(superadmin_only=True))]

GITHUB = re.compile(
    r"^(?:git@github\.com:|https://github\.com/|ssh://git@(?:ssh\.)?github\.com(?::\d+)?/)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
NAME = r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"
CACHE = "github:tags:"
"""The prefix of the readings of a repository kept in Redis (``app.fleet.card``)."""


def github_of(repo: str) -> str | None:
    """``<owner>/<repo>`` of a repository of GitHub, or ``None``."""
    found = GITHUB.match(repo.strip())
    return None if found is None else f"{found['owner']}/{found['repo']}"


class RepoIn(BaseModel):
    repo: str = Field(pattern=NAME, max_length=200)


class RepoOut(BaseModel):
    repo: str
    # the project's own repository: always read, never removed
    product: bool


async def readable(session: AsyncSession, project: Project, name: str) -> bool:
    """Whether ``project`` may read ``name`` (``owner/name``) of GitHub: its
    own repository, or one of its list."""
    own = github_of(project.repo)
    if own is not None and own.lower() == name.lower():
        return True
    found = await session.scalar(
        select(ProjectRepo.id).where(
            ProjectRepo.project_id == project.id,
            func.lower(ProjectRepo.repo) == name.lower(),
        )
    )
    return found is not None


async def forget(core: Core, name: str) -> None:
    """Every reading of ``name`` kept in Redis, gone: the access is taken."""
    async for key in core.redis.scan_iter(match=f"{CACHE}{name.lower()}|*"):
        await core.redis.delete(key)


async def _list(session: AsyncSession, project: Project) -> list[RepoOut]:
    rows = await session.scalars(
        select(ProjectRepo.repo)
        .where(ProjectRepo.project_id == project.id)
        .order_by(func.lower(ProjectRepo.repo))
    )
    own = github_of(project.repo)
    head = [RepoOut(repo=own, product=True)] if own is not None else []
    return head + [RepoOut(repo=repo, product=False) for repo in rows]


@router.get("")
async def list_repos(scope: Reads) -> list[RepoOut]:
    return await _list(scope.session, scope.project)


@router.post("")
async def add_repo(body: RepoIn, scope: OwnerWrites) -> list[RepoOut]:
    """Added once: the same name again (in any case) changes nothing."""
    if await readable(scope.session, scope.project, body.repo):
        return await _list(scope.session, scope.project)
    added = await scope.session.execute(
        insert(ProjectRepo)
        .values(
            project_id=scope.project.id, repo=body.repo, added_by=scope.actor.user_id
        )
        .on_conflict_do_nothing()
        .returning(ProjectRepo.id)
    )
    if added.scalar_one_or_none() is not None:
        record(
            scope.session,
            actor_kind=ActorKind.USER,
            actor_id=scope.actor.user_id,
            project_id=scope.project.id,
            action="project.repo_added",
            object_kind="project",
            object_id=str(scope.project.id),
            details={"repo": body.repo},
        )
    await scope.session.flush()
    return await _list(scope.session, scope.project)


@router.delete("/{owner}/{name}")
async def remove_repo(owner: str, name: str, scope: OwnerWrites) -> Response:
    """Removed: read no more from now on -- ``readable`` stands before the
    cache, so a reading kept of it is not read by this project; another
    project whose list holds it reads it on."""
    repo = f"{owner}/{name}"
    own = github_of(scope.project.repo)
    if own is not None and own.lower() == repo.lower():
        raise PanelError(
            ErrorClass.CONFLICT,
            "The project's own repository is read always",
            beside={"code": "repo-product"},
        )
    gone = await scope.session.execute(
        delete(ProjectRepo)
        .where(
            ProjectRepo.project_id == scope.project.id,
            func.lower(ProjectRepo.repo) == repo.lower(),
        )
        .returning(ProjectRepo.repo)
    )
    removed = gone.scalar_one_or_none()
    if removed is None:
        raise PanelError(ErrorClass.NOT_FOUND, "No such repository in the list")
    record(
        scope.session,
        actor_kind=ActorKind.USER,
        actor_id=scope.actor.user_id,
        project_id=scope.project.id,
        action="project.repo_removed",
        object_kind="project",
        object_id=str(scope.project.id),
        details={"repo": removed},
    )
    return Response(status_code=204)
