"""The Panel's ``/mcp`` (DM-249): an AI assistant (Claude, ChatGPT) reads and
acts for a person of the Panel, with that person's rights.

THE STACK, outside in -- the form of the SDK's stateless servers:
- ``Gate`` (this module): ``Authorization: Bearer <token>`` -- an access token
  of comms' door of the AI clients, checked by ``app.mcp.token``; anything
  else, and any token refused -- ONE ``401``, whose ``WWW-Authenticate`` names
  the metadata of the protected resource (RFC 9728), which names comms-auth:
  how an AI client finds where to sign in; no keys of comms to judge by --
  ``503`` with ``Retry-After``. The token goes no further: the header is cut
  out of the scope the SDK sees.
- ``StreamableHTTPASGIApp`` -- the official SDK (``mcp==2.2.0``), STATELESS:
  a fresh transport per request, answers in JSON, no session kept -- two
  workers and a restart between calls are the same. Its session manager
  runs in the application's lifespan (``app.main``): Starlette does not run a
  mounted app's lifespan.
- the tools -- ``app.mcp.tools``: the functions of the screens' routes with
  the person's scope; a refusal is the tool's result with ``isError``.

DNS-rebinding protection of the SDK is turned off: it switches itself on for
the host 127.0.0.1 and then accepts ``Host: localhost`` alone -- behind
nginx every request would be refused; the host is nginx's to check, and an
MCP client is no browser.

THE METADATA -- ``GET /.well-known/oauth-protected-resource/mcp`` (the SDK's
own route): the resource ``https://<domains.api>/mcp``, its one
authorization server ``https://<domains.auth>``, its rights ``read``,
``act``.
"""

import json
import logging
from dataclasses import dataclass

from mcp.server.auth.routes import create_protected_resource_routes
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.streamable_http_manager import (
    StreamableHTTPASGIApp,
    StreamableHTTPSessionManager,
)
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app.core.state import Core
from app.mcp.token import (
    RETRY_AFTER_S,
    SCOPES,
    Access,
    Keys,
    KeysUnavailableError,
    RefusedError,
    verify,
)
from app.mcp.tools import ToolRefusal, call

logger = logging.getLogger(__name__)

PATH = "/mcp"
METADATA_PATH = "/.well-known/oauth-protected-resource" + PATH
NAME = "primer-panel"
INSTRUCTIONS = (
    "The Panel of Primer, the deploy machine's: the projects, servers, runs, "
    "history and passports the signed-in person sees, and the buttons of "
    "their test servers -- nothing destructive, nothing on prod or preview."
)
STATE_KEY = "mcp_access"
Ctx = Context[object, Request]
"""The SDK's context of a call: no lifespan of the SDK's, the request a
Starlette one."""

READS = ToolAnnotations(readOnlyHint=True, idempotentHint=True)
ACTS = ToolAnnotations(readOnlyHint=False, destructiveHint=False)


def _bearer(scope: Scope) -> str | None:
    given = [value for name, value in scope["headers"] if name == b"authorization"]
    if len(given) != 1:
        return None
    method, _, raw = bytes(given[0]).decode("latin-1").partition(" ")
    return raw if method.lower() == "bearer" and raw else None


class Gate:
    """The door in front of the SDK (module docstring)."""

    def __init__(self, core: Core, inner: StreamableHTTPASGIApp) -> None:
        self.core = core
        self.inner = inner
        self.keys = Keys()

    def _unauthorized(self) -> Response:
        where = self.core.settings.api_origin + METADATA_PATH
        return JSONResponse(
            {"error": "unauthorized", "message": "Invalid or missing token"},
            status_code=401,
            headers={"WWW-Authenticate": f'Bearer resource_metadata="{where}"'},
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        raw = _bearer(scope)
        answer: Response | None = None
        access: Access | None = None
        if raw is None:
            answer = self._unauthorized()
        else:
            try:
                access = await verify(self.core, self.keys, raw)
            except RefusedError:
                answer = self._unauthorized()
            except KeysUnavailableError:
                answer = JSONResponse(
                    {"error": "unavailable", "message": "Try again shortly"},
                    status_code=503,
                    headers={"Retry-After": str(RETRY_AFTER_S)},
                )
        if answer is not None or access is None:
            await (answer or self._unauthorized())(scope, receive, send)
            return
        inner = dict(scope)
        inner["headers"] = [
            (name, value)
            for name, value in scope["headers"]
            if name != b"authorization"
        ]
        state = dict(scope.get("state") or {})
        state[STATE_KEY] = access
        inner["state"] = state
        await self.inner(inner, receive, send)


def _access(ctx: Ctx) -> Access:
    """The access the gate put on the request: none means the gate was passed
    by -- a failure, not a refusal."""
    request = ctx.request_context.request
    if not isinstance(request, Request):
        raise TypeError("an MCP call without its request")
    found = request.state.mcp_access
    if not isinstance(found, Access):
        raise TypeError("an MCP call without the gate's access")
    return found


def _result(payload: object, *, is_error: bool) -> CallToolResult:
    return CallToolResult(
        content=[
            TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))
        ],
        isError=is_error,
    )


async def _answer(
    core: Core, ctx: Ctx, name: str, args: dict[str, object]
) -> CallToolResult:
    """A tool's answer: its JSON, or its refusal in words (``isError``)."""
    access = _access(ctx)
    try:
        done = await call(core, access, name, args)
    except ToolRefusal as refusal:
        logger.info(
            "an MCP tool refused: %s",
            name,
            extra={"event": "mcp.tool_refused", "ctx": {"tool": name}},
        )
        # DM-394: the update going -- its id and page beside the words
        return _result({"refused": str(refusal), **refusal.beside}, is_error=True)
    logger.info(
        "an MCP tool called: %s",
        name,
        extra={
            "event": "mcp.tool_called",
            "ctx": {
                "tool": name,
                "user_id": str(access.actor.user_id),
                "client_id": access.client_id,
            },
        },
    )
    return _result(done, is_error=False)


def _register(server: MCPServer[object], core: Core) -> None:
    @server.tool(
        name="list_projects",
        description=("The projects the person sees in the Panel."),
        annotations=READS,
        structured_output=False,
    )
    async def list_projects(ctx: Ctx) -> CallToolResult:
        return await _answer(core, ctx, "list_projects", {})

    @server.tool(
        name="list_servers",
        description=(
            "The servers of the fleet the person sees, of one project if named:"
            " role, state, versions, warnings."
        ),
        annotations=READS,
        structured_output=False,
    )
    async def list_servers(ctx: Ctx, project_id: str | None = None) -> CallToolResult:
        return await _answer(core, ctx, "list_servers", {"project_id": project_id})

    @server.tool(
        name="server_state",
        description=(
            "A server's state: its components, the parts of the machine, containers,"
            " certificate, disk, memory, connection."
        ),
        annotations=READS,
        structured_output=False,
    )
    async def server_state(ctx: Ctx, server_id: str) -> CallToolResult:
        return await _answer(core, ctx, "server_state", {"server_id": server_id})

    @server.tool(
        name="server_runs",
        description=("A server's last runs, the last first, with their outcome."),
        annotations=READS,
        structured_output=False,
    )
    async def server_runs(ctx: Ctx, server_id: str) -> CallToolResult:
        return await _answer(core, ctx, "server_runs", {"server_id": server_id})

    @server.tool(
        name="run",
        description=("One run of a server: its steps, findings, verdict and journal."),
        annotations=READS,
        structured_output=False,
    )
    async def run(ctx: Ctx, server_id: str, run_id: str) -> CallToolResult:
        return await _answer(
            core, ctx, "run", {"server_id": server_id, "run_id": run_id}
        )

    @server.tool(
        name="server_history",
        description=(
            "A server's history: its commands -- each says how it came: a button,"
            " or an AI assistant for its person (via) -- and its runs."
        ),
        annotations=READS,
        structured_output=False,
    )
    async def server_history(ctx: Ctx, server_id: str) -> CallToolResult:
        return await _answer(core, ctx, "server_history", {"server_id": server_id})

    @server.tool(
        name="server_passport",
        description=(
            "A server's passport: its fields, rules and secrets by state alone --"
            " set, switched off, empty; never a secret's value."
        ),
        annotations=READS,
        structured_output=False,
    )
    async def server_passport(ctx: Ctx, server_id: str) -> CallToolResult:
        return await _answer(core, ctx, "server_passport", {"server_id": server_id})

    @server.tool(
        name="server_releases",
        description=(
            "The releases of the product and of the machine a server may update to."
        ),
        annotations=READS,
        structured_output=False,
    )
    async def server_releases(ctx: Ctx, server_id: str) -> CallToolResult:
        return await _answer(core, ctx, "server_releases", {"server_id": server_id})

    @server.tool(
        name="project_people",
        description=("The people of a project and their rights, no contacts."),
        annotations=READS,
        structured_output=False,
    )
    async def project_people(ctx: Ctx, project_id: str) -> CallToolResult:
        return await _answer(core, ctx, "project_people", {"project_id": project_id})

    @server.tool(
        name="server_actions",
        description=(
            "What the person may do on a test server through an assistant: the"
            " buttons of the Panel, nothing destructive. Empty on prod and preview."
        ),
        annotations=ACTS,
        structured_output=False,
    )
    async def server_actions(ctx: Ctx, server_id: str) -> CallToolResult:
        return await _answer(core, ctx, "server_actions", {"server_id": server_id})

    @server.tool(
        name="do_action",
        description=(
            "Do one action of server_actions on a test server: into the server's"
            " queue, as its button does, marked as an AI assistant's for the person."
            " args: the action's preset and the fields of its form."
        ),
        annotations=ACTS,
        structured_output=False,
    )
    async def do_action(
        ctx: Ctx, server_id: str, verb: str, args: dict[str, object] | None = None
    ) -> CallToolResult:
        return await _answer(
            core,
            ctx,
            "do_action",
            {"server_id": server_id, "verb": verb, "args": args or {}},
        )


@dataclass(frozen=True)
class McpApp:
    """One ``/mcp``: the SDK's session manager (run in the lifespan, once),
    the gated endpoint, the route of its metadata."""

    session_manager: StreamableHTTPSessionManager
    asgi: Gate
    routes: list[Route]


def build(core: Core) -> McpApp:
    """A fresh ``/mcp`` of one application (a session manager runs once)."""
    server: MCPServer[object] = MCPServer(
        name=NAME, instructions=INSTRUCTIONS, version=core.settings.release
    )
    _register(server, core)
    server.streamable_http_app(
        streamable_http_path=PATH,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False
        ),
    )
    manager = server.session_manager
    settings = core.settings
    return McpApp(
        session_manager=manager,
        asgi=Gate(core, StreamableHTTPASGIApp(manager)),
        routes=create_protected_resource_routes(
            AnyHttpUrl(settings.mcp_resource),
            [AnyHttpUrl(settings.auth_issuer)],
            scopes_supported=list(SCOPES),
            resource_name=NAME,
        ),
    )
