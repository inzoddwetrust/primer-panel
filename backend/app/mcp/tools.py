"""The tools of the Panel's MCP (DM-249): an AI assistant reads and acts for
the person whose token it holds, with that person's rights in the Panel.

THE MCP HAS NO LISTS OF ITS OWN (the owner's word 03.12). A tool is a call of
the very function an API route of the screens is, with the person's scope
built by the same rule (``app.access.rules``): what the person does not see
in the Panel, the assistant does not see; a new field of a screen is the
tool's at once. Two projections are the MCP's own, and both only take away:
- the passport: a secret is its state -- ``set``, ``switched_off``,
  ``empty`` --, never its value, on any role;
- the people of a project: no contact -- no Telegram id, no user name.

ACTING. ``server_actions`` -- the buttons the person has on the server
(``app.agent.verbs.buttons``, the screen's own reckoning) on a TEST server
alone, less everything destructive: a verb the machine marks destructive
always (``reinstall``, ``destroy``, ``restore``), the destructive values of a
verb destructive by its arguments (``db`` restore and reset, the resets of
``seed``) taken out of its form, and a command of the product the version
installed declares destructive -- or does not declare at all (its fact not
read: nothing is known to be harmless). ``do_action`` -- the same checks
again, then ``app.agent.people.enqueue``, the one way into the queue, with
the screen's checks, the command marked ``via: mcp``. A server of the role
``prod`` or ``preview`` is read only: every action there is refused.

A refusal of a tool -- no right, a role read only, a destructive action, a
refusal of the queue -- is the tool's result with ``isError`` and the reason
in words (``ToolRefusal``), not an error of the protocol.
"""

import uuid
from collections.abc import Awaitable, Callable, Mapping

from fastapi.encoders import jsonable_encoder
from pridem.verbs import VERBS
from pydantic import ValidationError

from app.access.router import list_members, list_projects
from app.access.rules import ProjectRead, ServerRead, ServerScope, write_scope
from app.agent.declared import installed_ref, last
from app.agent.models import ServerState
from app.agent.people import (
    CommandIn,
    CommandOut,
    enqueue,
    list_commands,
    list_releases,
    list_runs,
)
from app.agent.releases import known
from app.agent.verbs import CONFIRM, Button, buttons, destructive, needed_permission
from app.core.errors import PanelError
from app.core.state import Core
from app.fleet.router import fleet, server_card
from app.mcp.token import Access
from app.ops.router import read_passport
from app.runs.router import gapless, run_page

READ = "read"
ACT = "act"
TEST = "test"
PRODUCT_VERB = "verb"
"""The machine's verb of a command the product declares (DM-323)."""


class ToolRefusal(Exception):  # noqa: N818 -- a refusal, said to the client
    """A tool refused: its reason in words, the result's ``isError``;
    ``beside`` (DM-394) -- what the refusal names beside its words: the ``id``
    and the page (``run_url``) of the update going."""

    def __init__(self, said: str, beside: Mapping[str, str | None] | None = None):
        super().__init__(said)
        self.beside: dict[str, str | None] = dict(beside or {})


def _uuid(args: Mapping[str, object], name: str) -> uuid.UUID:
    value = args.get(name)
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise ToolRefusal(f"{name} is no id") from None


def _text(args: Mapping[str, object], name: str) -> str:
    value = args.get(name)
    if not isinstance(value, str) or not value:
        raise ToolRefusal(f"{name} is needed")
    return value


async def _reading[T](
    core: Core,
    access: Access,
    server_id: uuid.UUID,
    read: Callable[[ServerScope], Awaitable[T]],
) -> T:
    """``read`` with the person's scope of the server, as ``ServerRead`` gives
    a route; the session rolled back after it."""
    async with core.sessions() as session:
        try:
            found = await ServerRead()(server_id, access.actor, session)
            return await read(found)
        finally:
            await session.rollback()


# --- reading ------------------------------------------------------------------


async def _projects(core: Core, access: Access, _: Mapping[str, object]) -> object:
    async with core.sessions() as session:
        return await list_projects(access.actor, session)


async def _servers(core: Core, access: Access, args: Mapping[str, object]) -> object:
    async with core.sessions() as session:
        rows = await fleet(access.actor, session, core)
    if args.get("project_id") is None:
        return rows
    project = _uuid(args, "project_id")
    return [row for row in rows if row.project.id == project]


async def _server(core: Core, access: Access, args: Mapping[str, object]) -> object:
    return await _reading(
        core, access, _uuid(args, "server_id"), lambda f: server_card(f, core)
    )


async def _runs(core: Core, access: Access, args: Mapping[str, object]) -> object:
    return await _reading(core, access, _uuid(args, "server_id"), list_runs)


async def _run(core: Core, access: Access, args: Mapping[str, object]) -> object:
    run_id = _text(args, "run_id")

    async def read(found: ServerScope) -> object:
        page = await run_page(run_id, found, core)  # the run is the server's
        lines = await gapless(found.scope.session, run_id, 0)
        return {"run": page, "journal": [body for _, body in lines]}

    return await _reading(core, access, _uuid(args, "server_id"), read)


async def _history(core: Core, access: Access, args: Mapping[str, object]) -> object:
    async def read(found: ServerScope) -> object:
        return {
            "commands": await list_commands(found, core),
            "runs": await list_runs(found),
        }

    return await _reading(core, access, _uuid(args, "server_id"), read)


def no_secret_values(passport: Mapping[str, object]) -> dict[str, object]:
    """The passport as the screen reads it, a secret by its state alone."""
    shown = dict(passport)
    for part in ("secrets", "tls"):
        given = shown.get(part)
        if isinstance(given, list):
            shown[part] = [
                {k: v for k, v in item.items() if k != "value"}
                for item in given
                if isinstance(item, dict)
            ]
    return shown


async def _passport(core: Core, access: Access, args: Mapping[str, object]) -> object:
    async def read(found: ServerScope) -> object:
        return no_secret_values(await read_passport(found, core))

    return await _reading(core, access, _uuid(args, "server_id"), read)


async def _releases(core: Core, access: Access, args: Mapping[str, object]) -> object:
    async def read(found: ServerScope) -> object:
        return {
            "product": await list_releases(found),
            "machine": list((await known(core)).tags),
        }

    return await _reading(core, access, _uuid(args, "server_id"), read)


def no_contacts(members: list[object]) -> list[dict[str, object]]:
    """The people of a project and their rights, without a contact."""
    shown: list[dict[str, object]] = []
    for member in jsonable_encoder(members):
        user = member.get("user") or {}
        member["user"] = {"id": user.get("id"), "first_name": user.get("first_name")}
        shown.append(member)
    return shown


async def _people(core: Core, access: Access, args: Mapping[str, object]) -> object:
    project = _uuid(args, "project_id")
    async with core.sessions() as session:
        try:
            scope = await ProjectRead()(project, access.actor, session)
            return no_contacts(list(await list_members(scope)))
        finally:
            await session.rollback()


# --- acting -------------------------------------------------------------------


def _without_destructive(button: Button) -> dict[str, object]:
    """The button's form with the destructive values of its fields taken out
    (``when``); a field left with no value it may take goes."""
    schema = jsonable_encoder(button.schema)
    fields = schema.get("properties")
    if isinstance(fields, dict):
        for name, bad in button.destructive_options.items():
            field = fields.get(name)
            choices = field.get("enum") if isinstance(field, dict) else None
            if isinstance(field, dict) and isinstance(choices, list):
                kept = [choice for choice in choices if choice not in bad]
                if kept:
                    field["enum"] = kept
                    continue
            fields.pop(name, None)
            required = schema.get("required")
            if isinstance(required, list) and name in required:
                required.remove(name)
    return {
        "verb": button.verb,
        "preset": button.preset,
        "form": schema,
        "positionals": button.positionals,
    }


async def _declared_verbs(found: ServerScope) -> list[dict[str, object]] | None:
    """The commands the product's installed version declares, by its fact;
    ``None`` -- no fact read."""
    session = found.scope.session
    state = await session.get(ServerState, found.server.id)
    ref = installed_ref(None if state is None else state.snapshot)
    held = None if ref is None else await last(session, found.server.id, ref)
    if held is None:
        return None
    return [verb.model_dump() for verb in held[0].verbs]


def _harmless_product_verb(
    verbs: list[dict[str, object]] | None, name: object, role: str
) -> str | None:
    """Why the product's command ``name`` is no action of an assistant;
    ``None`` -- it is one."""
    if verbs is None:
        return "what the installed version declares is not read"
    for verb in verbs:
        if verb.get("name") != name:
            continue
        if verb.get("destructive"):
            return f"{name} is destructive: only by hand in the Panel"
        roles = verb.get("roles")
        if isinstance(roles, list) and role not in roles:
            return f"{name} is no command of the role {role}"
        return None
    return f"{name} is no command the installed version declares"


def _read_only(found: ServerScope) -> None:
    if found.server.role != TEST:
        raise ToolRefusal(
            f"the server is {found.server.role}: an assistant only reads there"
        )


async def _actions(core: Core, access: Access, args: Mapping[str, object]) -> object:
    releases = (await known(core)).tags

    async def read(found: ServerScope) -> object:
        if found.server.role != TEST:
            return {"actions": [], "why": "an assistant only reads on this role"}
        verbs = await _declared_verbs(found)
        shown: list[dict[str, object]] = []
        for button in buttons(found.server.role, found.scope.permissions, releases):
            if button.name == "always":
                continue  # destructive always: only by hand
            if button.verb == PRODUCT_VERB:
                for verb in verbs or []:
                    name = verb.get("name")
                    if _harmless_product_verb(verbs, name, found.server.role) is None:
                        shown.append(
                            {
                                "verb": PRODUCT_VERB,
                                "preset": {"name": name},
                                "args": verb.get("args"),
                            }
                        )
                continue
            shown.append(_without_destructive(button))
        return {"actions": shown}

    return await _reading(core, access, _uuid(args, "server_id"), read)


async def _act(core: Core, access: Access, args: Mapping[str, object]) -> object:
    server_id = _uuid(args, "server_id")
    given = args.get("args", {})
    if not isinstance(given, dict):
        raise ToolRefusal("args is an object")
    try:
        body = CommandIn(verb=_text(args, "verb"), args=given)
    except ValidationError as error:
        said = error.errors()[0]["msg"]
        raise ToolRefusal(f"the action is off its form: {said}") from None
    releases = (await known(core)).tags
    async with core.sessions() as session, session.begin():
        found = await write_scope(session, access.actor, server_id)
        _read_only(found)
        verb = VERBS.get(body.verb)
        if CONFIRM in body.args or (verb is not None and verb.destructive.always):
            raise ToolRefusal(f"{body.verb} is destructive: only by hand in the Panel")
        if body.verb == PRODUCT_VERB:
            why = _harmless_product_verb(
                await _declared_verbs(found), body.args.get("name"), found.server.role
            )
            if why is not None:
                raise ToolRefusal(why)
        elif verb is not None and destructive(body.verb, body.args):
            raise ToolRefusal(f"{body.verb} is destructive: only by hand in the Panel")
        command = await enqueue(
            found,
            body,
            needed_permission,
            releases,
            via="mcp",
            origin=core.settings.frontend_origin,  # DM-394: a refusal's page
        )
        return CommandOut.model_validate(command)


# --- the list -----------------------------------------------------------------

Run = Callable[[Core, Access, Mapping[str, object]], Awaitable[object]]

BY_NAME: dict[str, tuple[str, Run]] = {
    "list_projects": (READ, _projects),
    "list_servers": (READ, _servers),
    "server_state": (READ, _server),
    "server_runs": (READ, _runs),
    "run": (READ, _run),
    "server_history": (READ, _history),
    "server_passport": (READ, _passport),
    "server_releases": (READ, _releases),
    "project_people": (READ, _people),
    "server_actions": (ACT, _actions),
    "do_action": (ACT, _act),
}
"""Each tool: the right it needs, its function (``app.mcp.server`` names
them to the SDK, with their words)."""


async def call(
    core: Core, access: Access, name: str, args: Mapping[str, object]
) -> object:
    """The tool's answer, JSON-ready; ``ToolRefusal`` -- refused, in words."""
    scope, run = BY_NAME[name]
    if scope not in access.scopes:
        raise ToolRefusal(
            f"this connection was not granted the right {scope}: connect the"
            " assistant again and allow it on the consent page"
        )
    try:
        return jsonable_encoder(await run(core, access, args))
    except PanelError as error:
        raise ToolRefusal(error.message, error.beside) from error
