"""The secrets a project knows (DM-310, the owner's word 14.12): a server's
secrets outlive it, and a new server of the project -- or a passport replaced --
is offered them, path by path, the human taking one with "Use".

    GET /api/v1/projects/{id}/secrets   any member of the project

Every value of ``asked.<stack>.<KEY>`` the project's servers hold or held:
the servers of ``role`` first, then the others by name, the removed last
(``deleted``). Values in the open (the owner's word 08.12, 09.12).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.access.rules import ProjectRead, Scope
from app.core.state import Core, get_core
from app.passports.crypto import Sealed, UnreadSecretError, unseal
from app.passports.models import PassportSecret
from app.passports.work import secrets_key
from app.projects.models import Server

router = APIRouter(prefix="/api/v1")
ProjectReading = Annotated[Scope, Depends(ProjectRead())]
CoreOf = Annotated[Core, Depends(get_core)]


class KnownSecret(BaseModel):
    path: str  # "<stack>.<KEY>", as the passport's asked names it
    value: str
    server: str  # the server it comes from, by name
    role: str | None  # None -- the server is removed
    deleted: bool


@router.get("/projects/{project_id}/secrets")
async def known_secrets(
    scope: ProjectReading,
    core: CoreOf,
    role: Annotated[str | None, Query(max_length=16)] = None,
) -> list[KnownSecret]:
    rows = await scope.session.execute(
        select(PassportSecret, Server.role)
        .outerjoin(Server, Server.id == PassportSecret.server_id)
        .where(
            PassportSecret.project_id == scope.project.id,
            PassportSecret.path.startswith("asked."),
        )
    )
    key = await secrets_key(core)
    found: list[KnownSecret] = []
    for secret, server_role in rows.all():
        try:
            value = unseal(
                key,
                secret.sealed_for,
                secret.path,
                Sealed(secret.value_enc, secret.nonce),
            )
        except UnreadSecretError:
            continue  # sealed by another key of the Panel: nothing to offer
        found.append(
            KnownSecret(
                path=secret.path.removeprefix("asked."),
                value=value,
                server=secret.source_server,
                role=server_role,
                deleted=secret.server_id is None,
            )
        )
    found.sort(
        key=lambda item: (item.deleted, item.role != role, item.server, item.path)
    )
    return found
