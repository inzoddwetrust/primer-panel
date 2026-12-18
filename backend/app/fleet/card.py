"""What a server's card asks beyond its head (DM-323).

    GET /api/v1/servers/{id}/ai     any member -- "Copy for AI", text/plain
    GET /api/v1/servers/{id}/tags   any member -- the product's tags now

- **"Copy for AI"** (the owner's word 16.12: the screenshots do not fit): one
  text -- the server (IP, role, machine, certificate, disks, memory), what
  is installed with its versions and the state of its containers, the
  passport as the base keeps it (each secret's value ``SECRET``: no value
  leaves by this route), the last ``RUNS`` runs (result, the step it stopped
  at, why, the warnings) and what is offered to update. Built of what the
  Panel holds; nothing is asked of the box.
- **The product's tags now** (the dispatcher's Б8, 16.12: the window "↑" of
  the product did not show ``v0.1.21``, the box's mirror was older): GitHub's
  API, with no key, through the proxy, for the project's repository when it
  is GitHub's -- kept ``FRESH`` in Redis. GitHub not answering (a private
  repository, no network) is no refusal: ``live: false`` and why -- the page
  offers the tags of the box's mirror, saying they are its.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from packaging.version import InvalidVersion, Version
from pydantic import BaseModel
from sqlalchemy import TIMESTAMP, cast, select

from app.access.rules import ServerRead, ServerScope
from app.agent.models import ServerState, Verdict
from app.core.state import Core, get_core
from app.fleet.router import FleetServer, _newest, describe
from app.passports.store import stored
from app.runs.findings import findings_of

router = APIRouter(prefix="/api/v1/servers/{server_id}")

Reading = Annotated[ServerScope, Depends(ServerRead())]
CoreOf = Annotated[Core, Depends(get_core)]

RUNS = 3
FRESH = timedelta(minutes=1)
TIMEOUT_S = 5.0
GITHUB = re.compile(
    r"^(?:git@github\.com:|https://github\.com/|ssh://git@(?:ssh\.)?github\.com(?::\d+)?/)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


def _size(count: int) -> str:
    gib = count / 2**30
    return f"{gib:.1f} GiB"


def _server_lines(head: FleetServer) -> list[str]:
    heard = head.heartbeat_at
    lines = [
        f"# Server {head.name}",
        f"Project: {head.project.name} ({head.project.kind})",
        f"Role: {head.role}",
        f"IP: {head.ip or 'not known'}",
        f"Machine: {head.machine_version or 'not known'}"
        f" (newest release: {head.machine_release})",
        f"Last heard: {heard.isoformat() if heard else 'never'}",
        f"Measured at: {head.measured_at or 'not measured'}",
    ]
    if head.ssl is not None:
        lines.append(f"Certificate: {head.ssl.mode}, until {head.ssl.expires}")
    resources = head.resources
    for disk in resources.disk if resources else []:
        lines.append(
            f"Disk {disk.path}: {_size(disk.free_bytes)} free"
            f" of {_size(disk.total_bytes)}"
        )
    if resources and resources.memory:
        memory = resources.memory
        lines.append(
            f"Memory: {_size(memory.available_bytes)} available"
            f" of {_size(memory.total_bytes)}"
        )
    lines.append(f"Attention: {', '.join(head.reasons) or 'none'}")
    if head.stale is not None:
        lines.append(
            f"Updating: {head.stale.verb} ended {head.stale.until},"
            " the box has not measured itself since"
        )
    return lines


def _installed_lines(head: FleetServer) -> list[str]:
    lines = ["", "## Installed"]
    components = head.components or {}
    product = components.get("product")
    if isinstance(product, dict):
        lines.append(
            f"- product {product.get('stack')}: release {product.get('release')},"
            f" ref {product.get('ref')} ({product.get('kind')})"
        )
    brand = components.get("brand")
    for slot in brand if isinstance(brand, list) else []:
        if isinstance(slot, dict):
            lines.append(
                f"- brand {slot.get('slot')}: release {slot.get('release')},"
                f" ref {slot.get('ref')}"
            )
    services = components.get("services")
    for service in services if isinstance(services, list) else []:
        if isinstance(service, dict):
            lines.append(
                f"- service {service.get('stack')}: release {service.get('release')},"
                f" lock {service.get('locked')}"
            )
    if head.stacks is None:
        lines.append("- containers: not measured")
    for stack in head.stacks or []:
        lines.append(f"- stack {stack.stack}: release {stack.release or 'not known'}")
        for container in stack.services or []:
            lines.append(
                f"  - {container.service}: {container.state}, health {container.health}"
            )
    return lines


def _run_lines(bodies: list[dict[str, object]]) -> list[str]:
    lines = ["", f"## Last runs (at most {RUNS})"]
    if not bodies:
        lines.append("- none")
    for body in bodies:
        lines.append(
            f"- {body.get('run_id')} {body.get('verb')}: {body.get('result')},"
            f" finished {body.get('finished')}"
        )
        found = findings_of(body)
        if found is None:
            continue
        for step in found.steps:
            if step.status == "failed":
                why = json.dumps(step.reason, sort_keys=True) if step.reason else ""
                lines.append(f"  stopped at {step.stack}/{step.name}: {why}")
        for warning in found.warnings or []:
            lines.append(f"  warning: {json.dumps(warning, sort_keys=True)}")
    return lines


def _offered_lines(head: FleetServer) -> list[str]:
    lines = ["", "## Offered to update"]
    if head.machine_version and head.machine_version != head.machine_release:
        lines.append(
            f"- machine: {head.machine_version} -> {head.machine_release} (if newer)"
        )
    components = head.components or {}
    product = components.get("product")
    remote = product.get("remote") if isinstance(product, dict) else None
    if isinstance(remote, dict) and isinstance(product, dict):
        tags = remote.get("tags")
        newest = tags[0] if isinstance(tags, list) and tags else None
        if isinstance(newest, dict) and newest.get("tag") != product.get("ref"):
            lines.append(
                f"- product: newest tag in the box's mirror {newest.get('tag')}"
            )
        head_commit = remote.get("head")
        release = product.get("release")
        if (
            isinstance(head_commit, dict)
            and isinstance(release, str)
            and not str(head_commit.get("commit", "")).startswith(release)
        ):
            lines.append(f"- product: new code at {head_commit.get('commit')}")
    if len(lines) == 2:
        lines.append("- nothing known")
    return lines


@router.get("/ai", response_class=PlainTextResponse)
async def copy_for_ai(found: Reading, core: CoreOf) -> str:
    """The server in one text for an AI (module docstring); no secret."""
    session = found.scope.session
    state = await session.get(ServerState, found.server.id)
    [head] = await describe(
        session, [(found.server, found.scope.project, state)], await _newest(core)
    )
    finished = cast(Verdict.body["finished"].astext, TIMESTAMP(timezone=True))
    bodies = list(
        await session.scalars(
            select(Verdict.body)
            .where(Verdict.server_id == found.server.id)
            .order_by(finished.desc(), Verdict.run_id.desc())
            .limit(RUNS)
        )
    )
    now = await stored(session, found.server.id)
    passport = (
        ["", "## Passport", "- none in the Panel"]
        if now is None
        else [
            "",
            f"## Passport (version {now.row.version}; secrets as SECRET, no values)",
            "```yaml",
            now.row.text.rstrip(),
            "```",
        ]
    )
    lines = [
        *_server_lines(head),
        *_installed_lines(head),
        *passport,
        *_run_lines(bodies),
        *_offered_lines(head),
    ]
    return "\n".join(lines) + "\n"


class Tags(BaseModel):
    tags: list[str]
    live: bool
    said: str | None


def github_of(repo: str) -> str | None:
    """``<owner>/<repo>`` of a repository of GitHub, or ``None``."""
    found = GITHUB.match(repo.strip())
    return None if found is None else f"{found['owner']}/{found['repo']}"


def _key(tag: str) -> tuple[int, Version | None]:
    try:
        return (0, Version(tag.removeprefix("v")))
    except InvalidVersion:
        return (1, None)


def ordered(tags: list[str]) -> list[str]:
    """Versions first, the newest first; then the others as they came."""
    versions = sorted(
        (t for t in tags if _key(t)[1] is not None),
        key=lambda t: _key(t)[1] or Version("0"),
        reverse=True,
    )
    return versions + [t for t in tags if _key(t)[1] is None]


async def ask_github(name: str) -> list[str]:
    """The tags of ``name`` on GitHub, as its API gives them."""
    async with httpx.AsyncClient(timeout=TIMEOUT_S, trust_env=True) as client:
        answer = await client.get(
            f"https://api.github.com/repos/{name}/tags?per_page=100",
            headers={"Accept": "application/vnd.github+json"},
        )
        answer.raise_for_status()
        data = answer.json()
    if not isinstance(data, list):
        raise ValueError("GitHub's answer is no list of tags")
    return [str(item["name"]) for item in data if isinstance(item, dict)]


@router.get("/tags")
async def product_tags(found: Reading, core: CoreOf) -> Tags:
    """The tags of the product's repository now (module docstring)."""
    name = github_of(found.scope.project.repo)
    if name is None:
        return Tags(tags=[], live=False, said="the repository is not GitHub's")
    key = f"product:tags:{name}"
    raw = await core.redis.get(key)
    if raw:
        kept = json.loads(raw)
        at = datetime.fromisoformat(kept["at"])
        if datetime.now(UTC) - at < FRESH:
            return Tags(tags=kept["tags"], live=kept["live"], said=kept["said"])
    try:
        tags = ordered(await ask_github(name))
        found_tags = Tags(tags=tags, live=True, said=None)
    except (httpx.HTTPError, ValueError, KeyError) as error:
        said = f"GitHub did not answer: {type(error).__name__}"
        found_tags = Tags(tags=[], live=False, said=said)
    await core.redis.set(
        key,
        json.dumps({**found_tags.model_dump(), "at": datetime.now(UTC).isoformat()}),
    )
    return found_tags
