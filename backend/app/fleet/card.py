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
- **Through the Panel's GitHub app** (DM-235): the option ``github`` on, the
  tags are read with the app's pass (``app.github.app``), each with the date
  it was set and the date of its commit, with the branch's newest commit and
  the date of the commit that runs -- the window compares by the commits'
  dates, never by the tags'. ``?slot=<slot>`` -- the repository of that
  package of the passport (R1 of the gate). Every reading goes through
  ``app.github.lists.readable`` first: a repository not in the project's
  list -- ``repo-foreign``, GitHub not asked, the cache not read. GitHub
  silent or at its limit -- the last reading with its time (``known_at``);
  the app not on the repository (``app-absent``, ``repo-absent``) or the
  repository renamed (``repo-moved``) -- no last reading, it is forgotten;
  ``install`` says who installs the app and where. The app's key refused
  (``app-refused``) -- read as with no app. With the option off the answer
  is the one of before, field for field.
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
from app.github.app import RefusedError
from app.github.lists import CACHE, forget, readable
from app.github.lists import github_of as github_of
from app.passports.store import stored
from app.runs.findings import findings_of

router = APIRouter(prefix="/api/v1/servers/{server_id}")

Reading = Annotated[ServerScope, Depends(ServerRead())]
CoreOf = Annotated[Core, Depends(get_core)]

RUNS = 3
FRESH = timedelta(minutes=1)
TIMEOUT_S = 5.0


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


class Dated(BaseModel):
    """A tag: when it was set (shown) and when its commit was made (compared)."""

    tagged_at: str
    committed_at: str


class Head(BaseModel):
    branch: str
    commit: str
    committed_at: str


class Install(BaseModel):
    """The app is not on the repository: its owner's account installs it."""

    repo: str
    account: str
    url: str | None


class Tags(BaseModel):
    tags: list[str]
    live: bool
    said: str | None
    # DM-235, through the app alone (unset -- not in the answer)
    dated: dict[str, Dated] | None = None
    running: str | None = None
    head: Head | None = None
    install: Install | None = None
    known_at: str | None = None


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


@router.get("/tags", response_model_exclude_unset=True)
async def product_tags(found: Reading, core: CoreOf, slot: str | None = None) -> Tags:
    """The tags of the product's repository now (module docstring)."""
    session = found.scope.session
    address: str | None = found.scope.project.repo
    if slot is not None:
        address = await _package_repo(found, slot)
    name = None if address is None else github_of(address)
    if name is None:
        return Tags(tags=[], live=False, said="the repository is not GitHub's")
    if not await readable(session, found.scope.project, name):
        return Tags(tags=[], live=False, said="repo-foreign")
    if core.github is not None:
        state = await session.get(ServerState, found.server.id)
        through = await _through_app(core, name, _standing(state, slot))
        if through is not None:
            return through
        return await _without_app(core, name, refused=True)
    return await _without_app(core, name, refused=False)


async def _package_repo(found: ServerScope, slot: str) -> str | None:
    """The repository of package ``slot`` of the server's passport."""
    now = await stored(found.scope.session, found.server.id)
    packages = now.plain.data.get("packages") if now is not None else None
    package = packages.get(slot) if isinstance(packages, dict) else None
    repo = package.get("repo") if isinstance(package, dict) else None
    return repo if isinstance(repo, str) else None


def _standing(state: ServerState | None, slot: str | None) -> tuple[str, str]:
    """What stands: the branch it follows and the commit that runs, as the
    box measured them -- ``""`` where it is no branch or no commit."""
    snapshot = state.snapshot if state is not None else None
    components = (snapshot or {}).get("components")
    part: object = None
    if isinstance(components, dict):
        if slot is None:
            part = components.get("product")
        else:
            brand = components.get("brand")
            part = (
                next(
                    (b for b in brand if isinstance(b, dict) and b.get("slot") == slot),
                    None,
                )
                if isinstance(brand, list)
                else None
            )
    if not isinstance(part, dict):
        return "", ""
    ref, kind, release = part.get("ref"), part.get("kind"), part.get("release")
    branch = ref if kind == "branch" and isinstance(ref, str) else ""
    commit = release.rsplit("@", 1)[-1] if isinstance(release, str) else ""
    return branch, commit if re.fullmatch(r"[0-9a-f]{7,40}", commit) else ""


def _read(data: object, branch: str) -> Tags:
    """The answer of GraphQL (``app.github.app.GRAPHQL_TAGS``), as the window
    takes it."""
    found = data.get("data") if isinstance(data, dict) else None
    repository = found.get("repository") if isinstance(found, dict) else None
    if not isinstance(repository, dict):
        # changed by FIX DM-235: no repository and no word of GitHub why --
        # not "absent" (that wipes the last reading): GitHub said nothing
        raise RefusedError("github-down")
    dated: dict[str, Dated] = {}
    refs = repository.get("refs")
    for node in refs.get("nodes", []) if isinstance(refs, dict) else []:
        target = node.get("target") if isinstance(node, dict) else None
        if not isinstance(target, dict):
            continue
        made = target.get("committedDate")
        set_at = made
        if target.get("__typename") == "Tag":
            tagger = target.get("tagger")
            inner = target.get("target")
            set_at = tagger.get("date") if isinstance(tagger, dict) else None
            made = inner.get("committedDate") if isinstance(inner, dict) else None
        if isinstance(set_at, str) and isinstance(made, str):
            dated[str(node["name"])] = Dated(tagged_at=set_at, committed_at=made)
    head = None
    ref = repository.get("branch")
    tip = ref.get("target") if isinstance(ref, dict) else None
    if isinstance(tip, dict) and branch:
        head = Head(
            branch=branch,
            commit=str(tip["oid"]),
            committed_at=str(tip["committedDate"]),
        )
    running_of = repository.get("running")
    running = running_of.get("committedDate") if isinstance(running_of, dict) else None
    return Tags(
        tags=ordered(list(dated)),
        live=True,
        said=None,
        dated=dated,
        running=running if isinstance(running, str) else None,
        head=head,
        install=None,
        known_at=None,
    )


async def _through_app(core: Core, name: str, standing: tuple[str, str]) -> Tags | None:
    """The reading through the Panel's app; ``None`` -- its key refused."""
    app = core.github
    assert app is not None  # noqa: S101 -- the caller's condition
    branch, running = standing
    key = f"{CACHE}{name.lower()}|{branch}|{running}"
    raw = await core.redis.get(key)
    kept = json.loads(raw) if raw else None
    if (
        kept is not None
        and datetime.now(UTC) - datetime.fromisoformat(kept["at"]) < FRESH
    ):
        return Tags.model_validate(kept["tags"])
    owner, repo = name.split("/", 1)
    variables: dict[str, object] = {
        "owner": owner,
        "name": repo,
        "branch": f"refs/heads/{branch}",
        "withBranch": bool(branch),
        "running": running,
        "withRunning": bool(running),
    }
    try:
        read = _read(await app.graphql(name, variables), branch)
    except RefusedError as refused:
        if refused.code == "app-refused":
            return None
        if refused.code in ("app-absent", "repo-absent", "repo-moved"):
            await forget(core, name)
            install = None
            if refused.code != "repo-moved":
                try:
                    page = await app.install_page()
                except RefusedError:
                    page = None
                url = None if page is None else f"{page}/installations/new"
                install = Install(repo=name, account=owner, url=url)
            return Tags(
                tags=[],
                live=False,
                said=refused.code,
                dated=None,
                running=None,
                head=None,
                install=install,
                known_at=None,
            )
        if kept is not None:
            last = Tags.model_validate(kept["tags"])
            last.said = refused.code
            last.known_at = kept["at"]
            return last
        return Tags(
            tags=[],
            live=False,
            said=refused.code,
            dated=None,
            running=None,
            head=None,
            install=None,
            known_at=None,
        )
    await core.redis.set(
        key,
        json.dumps(
            {"tags": read.model_dump(mode="json"), "at": datetime.now(UTC).isoformat()}
        ),
    )
    return read


async def _without_app(core: Core, name: str, *, refused: bool) -> Tags:
    """GitHub's API with no key, as before the app (DM-323)."""
    found_tags = await _asked_without_app(core, name)
    if refused:
        # DM-235 (R3 of the gate): the app's key refused -- read as with no app, said so
        found_tags.said = "app-refused"
    return found_tags


async def _asked_without_app(core: Core, name: str) -> Tags:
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
        json.dumps(
            {
                **found_tags.model_dump(exclude_unset=True),
                "at": datetime.now(UTC).isoformat(),
            }
        ),
    )
    return found_tags
