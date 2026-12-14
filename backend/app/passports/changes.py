"""What applying the passport changes on the server (DM-310, the owner's word
14.12: one "Apply on the server", a window with what changes).

    GET /api/v1/servers/{id}/passport/changes   any member of the project

The passport of the base against what the box runs (its last full snapshot):
the product's ``ref``, each brand slot (``packages.<slot>``: its branch, or
``v<version>``) -- and, for one on a branch, the newer commit the box's mirror
sees. Only what differs; a component the box does not measure -- "now"
unknown. Whether the passport is applied -- by the version the box took last
(``app.ops.router``)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.access.rules import ServerRead, ServerScope
from app.agent.models import ServerState
from app.passports.store import stored

router = APIRouter(prefix="/api/v1/servers/{server_id}/passport")
Reading = Annotated[ServerScope, Depends(ServerRead())]


class Change(BaseModel):
    component: str  # "product", "brand <slot>"
    now: str | None  # as the box runs it; None -- not measured
    will: str  # as the passport makes it


class Changes(BaseModel):
    version: int | None  # the passport's in the base; None -- none
    applied: int | None  # the version the box took last; None -- not known
    state: str  # applied | pending | unknown | absent
    changes: list[Change]


def wanted_of(data: dict[str, object]) -> dict[str, str]:
    """The refs the passport asks: ``product`` and ``brand <slot>``."""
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
            found[f"brand {slot}"] = f"v{package['version']}"
    return found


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
        if (
            part.get("kind") == "branch"
            and isinstance(release, str)
            and head is not None
            and not head.startswith(release)
            and not release.startswith(head)
        ):
            found.append(
                Change(
                    component=name,
                    now=f"{ref} @ {_short(release)}",
                    will=f"{ref} @ {_short(head)}",
                )
            )
    return found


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
    return Changes(
        version=version,
        applied=applied,
        state="unknown"
        if applied is None
        else "applied"
        if applied >= version
        else "pending",
        changes=changes_of(
            wanted_of(now.plain.data),
            running_of(None if state is None else state.snapshot),
        ),
    )
