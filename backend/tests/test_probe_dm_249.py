"""Probes of DM-249: the Panel's /mcp -- an AI assistant reads and acts for
a person, with that person's rights; comms 4.6's door of the AI clients signs
the person in and gives the token.

comms is a stand-in here, by its contract (comms ``deploy/contract/
openapi.json``): ``GET /api/v1/oauth/keys`` -- a JWK Set of the test's own
P-256 key; ``PUT /api/v1/recipients/{id}`` -- the snapshots it takes, kept.
The tokens are signed here with that key, as comms-auth signs them
(``app/oauth/keys.py sign_access_token``: ES256, ``kid`` in the header, the
claims iss aud sub client_id scope iat exp jti). The names are neutral (the
owner's rule)."""

# ruff: noqa: S608 -- the SQL is the tests' own

import json
import logging
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import httpx2
import jwt
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm
from pridem.stacks.lock import load_primer_lock
from pridem.stacks.schema import Product, ProvideUrl, load_primer_yaml
from redis import Redis
from starlette.routing import Route

from app.access.actor import current_identity
from app.access.permissions import Permission
from app.agent.verbs import buttons
from app.core.state import Core
from app.main import create_app
from app.mcp import book
from app.mcp.server import Gate
from app.mcp.token import SCOPES, Keys
from tests.conftest import (
    API_HOST,
    AUTH_HOST,
    FRONTEND,
    SUPERADMIN_ID,
    execute,
    query_scalar,
    settings_for,
)
from tests.failing import inner_app
from tests.ops import PASSPORT, OpsSide
from tests.people import World, build_world, identity_from_header
from tests.test_passport import SECRET, read, server

REPO = Path(__file__).resolve().parents[2]
KID = "test-key-1"
CLIENT = "https://claude.ai/oauth/mcp-oauth-client-metadata"
ISSUER = f"https://{AUTH_HOST}"
RESOURCE = f"https://{API_HOST}/mcp"
SERVERS = "/api/v1/servers"


@dataclass
class Door:
    """The stand-in of comms' door: its key, its book."""

    key: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )
    silent: bool = False
    keys_read: int = 0
    book: dict[str, list[dict[str, object]]] = field(default_factory=dict)

    def jwks(self) -> dict[str, object]:
        jwk = ECAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        return {"keys": [{**jwk, "kid": KID, "alg": "ES256", "use": "sig"}]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.silent:
            raise httpx.ConnectError("comms is silent", request=request)
        if request.url.path == "/api/v1/oauth/keys":
            self.keys_read += 1
            return httpx.Response(200, json=self.jwks())
        if request.method == "PUT" and request.url.path.startswith(
            "/api/v1/recipients/"
        ):
            person = request.url.path.rsplit("/", 1)[1]
            self.book.setdefault(person, []).append(json.loads(request.content))
            return httpx.Response(200, json={"recipient_id": person})
        return httpx.Response(404, json={"error": {"class": "not_found"}})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def token(
        self,
        sub: object,
        *,
        scope: str = "read act",
        key: ec.EllipticCurvePrivateKey | None = None,
        algorithm: str = "ES256",
        kid: str | None = KID,
        drop: tuple[str, ...] = (),
        **claims: object,
    ) -> str:
        now = int(time.time())
        body: dict[str, object] = {
            "iss": ISSUER,
            "aud": RESOURCE,
            "sub": str(sub),
            "client_id": CLIENT,
            "scope": scope,
            "iat": now,
            "exp": now + 600,
            "jti": str(uuid.uuid4()),
            **claims,
        }
        for name in drop:
            body.pop(name)
        headers = {} if kid is None else {"kid": kid}
        if algorithm == "HS256":
            return jwt.encode(
                body, "a-public-key-used-here-as-a-shared-secret", "HS256", headers
            )
        return jwt.encode(body, key or self.key, algorithm, headers)


@dataclass
class Place:
    world: World
    door: Door
    core: Core
    app: FastAPI
    ops: OpsSide

    def round(self) -> None:
        """One round of the book, on the app's own loop."""
        portal = self.world.client.portal
        assert portal is not None, "the client is not entered"
        portal.call(book.round_once, self.core)

    def gate(self) -> Gate:
        for route in self.app.router.routes:
            if isinstance(route, Route) and route.path == "/mcp":
                assert isinstance(route.app, Gate)
                return route.app
        raise AssertionError("no /mcp")

    def mcp(
        self, token: str | None, method: str, params: object = None
    ) -> httpx2.Response:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        body: dict[str, object] = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            body["params"] = params
        answer: httpx2.Response = self.world.client.post(
            "/mcp", content=json.dumps(body), headers=headers
        )
        return answer

    def tool(self, token: str, name: str, **args: object) -> tuple[bool, object]:
        """A tool's answer: whether it refused, and its JSON."""
        answer = self.mcp(token, "tools/call", {"name": name, "arguments": args})
        assert answer.status_code == 200, answer.text
        result = answer.json()["result"]
        return bool(result["isError"]), json.loads(result["content"][0]["text"])

    def of(self, who: str) -> uuid.UUID:
        return self.world.people[who].id

    def grant(self, who: str) -> str:
        made = self.world.call(
            "super",
            "POST",
            "/api/v1/panel-grants",
            {"user_id": str(self.of(who)), "grant": "mcp"},
            expect=201,
        )
        assert isinstance(made, dict)
        return str(made["id"])

    def commands(self, server_id: uuid.UUID) -> list[tuple[str, str]]:
        rows = self.world.call("super", "GET", f"{SERVERS}/{server_id}/commands")
        assert isinstance(rows, list)
        return [(row["verb"], row["via"]) for row in rows]


@pytest.fixture
def place(
    migrated_db: str, redis_url: str, clean_redis: Redis, ops_side: OpsSide
) -> Iterator[Place]:
    door = Door()
    settings = settings_for(
        migrated_db,
        redis_url,
        SUPERADMIN_ID,
        comms=True,
        ops=ops_side.url,
        owner_age=ops_side.owner_public,
    )
    served = create_app(
        settings, comms_transport=door.transport, ops_places=ops_side.places
    )
    inner_app(served).dependency_overrides[current_identity] = identity_from_header
    with TestClient(served, headers=FRONTEND) as client:
        app = inner_app(served)
        yield Place(
            build_world(client, migrated_db),
            door,
            app.state.core,
            app,
            ops_side,
        )


def _refused(
    place: Place, token: str, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.mcp.token")
    answer = place.mcp(token, "initialize", {"protocolVersion": "2025-06-18"})
    assert answer.status_code == 401
    assert answer.json() == {
        "error": "unauthorized",
        "message": "Invalid or missing token",
    }  # no reason in the answer: one 401
    assert answer.headers["www-authenticate"] == (
        f'Bearer resource_metadata="https://{API_HOST}'
        '/.well-known/oauth-protected-resource/mcp"'
    )
    said = [r.args[0] for r in caplog.records if isinstance(r.args, tuple) and r.args]
    assert reason in said, caplog.text
    assert token not in caplog.text


def _ok(place: Place, token: str) -> None:
    answer = place.mcp(token, "initialize", {"protocolVersion": "2025-06-18"})
    assert answer.status_code == 200, answer.text


# --- the door of comms --------------------------------------------------------


def test_probe_DM_249_door_declared() -> None:
    """The option oauth, required; the domain auth under it; its route into
    comms-auth; the two seams comms requires of the product -- the root of
    the domain auth and /mcp on the domain api; comms v4.6.0 in the lock.
    The pair: the frontend and the api domains stand under no option.
    Changed by DM-375, by the dispatcher's word 23.12: comms v4.6.1 in the
    lock (the door's consent from Chrome; no migration since v4.6.0).
    Changed by DM-398, by the dispatcher's word 24.12: comms v4.6.2 in the
    lock ("Allow" pressed twice keeps the connection)."""
    product = load_primer_yaml(REPO / "primer.yaml")
    assert isinstance(product, Product)
    assert "oauth" in product.options and "oauth" in product.options_required
    assert product.host is not None
    domains = product.host.domains
    assert domains[:2] == ["frontend", "api"]  # the pair: no option
    auth = domains[2]
    assert not isinstance(auth, str)
    assert (auth.name, auth.when) == ("auth", "oauth")
    assert product.host.routes["auth"].to == "comms/comms-auth:8001"
    issuer, resource = (
        product.provides["OAUTH_ISSUER"],
        product.provides["OAUTH_RESOURCE_URL"],
    )
    assert isinstance(issuer, ProvideUrl) and isinstance(resource, ProvideUrl)
    assert (issuer.from_, issuer.path) == ("auth", "/")
    assert (resource.from_, resource.path) == ("api", "/mcp")
    lock = load_primer_lock(REPO / "primer.lock")
    assert lock.dependencies["comms"].version == "4.6.2"


def test_probe_DM_249_profile_valid() -> None:
    """The door's rights and its one role in the profile, the Panel's own
    rights the same; the texts of the page in English and in Russian, the
    same keys, a text of every right (CI runs ``comms validate --profile``).
    The pair: no type has templates."""
    profile = yaml.safe_load((REPO / "comms-profile" / "types.yaml").read_text())
    assert profile["oauth"] == {
        "scopes": ["read", "act"],
        "roles": {"person": ["read", "act"]},
    }
    assert list(SCOPES) == profile["oauth"]["scopes"]
    sheets = {
        language: yaml.safe_load(
            (REPO / "comms-profile" / "templates" / f"{language}.yaml").read_text()
        )
        for language in ("en", "ru")
    }
    for sheet in sheets.values():
        assert list(sheet) == ["oauth"]  # the pair: no type's templates
        assert sorted(sheet["oauth"]["scopes"]) == ["act", "read"]
    assert sorted(sheets["en"]["oauth"]) == sorted(sheets["ru"]["oauth"])


# --- the token ----------------------------------------------------------------


def test_probe_DM_249_token_bad_signature(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    other = ec.generate_private_key(ec.SECP256R1())
    _refused(
        place,
        place.door.token(place.of("super"), key=other),
        "signature_or_form",
        caplog,
    )
    _ok(place, place.door.token(place.of("super")))  # the pair


def test_probe_DM_249_token_alg_not_es256(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    _refused(
        place,
        place.door.token(place.of("super"), algorithm="HS256"),
        "algorithm",
        caplog,
    )
    _ok(place, place.door.token(place.of("super")))


def test_probe_DM_249_token_no_kid(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    _refused(place, place.door.token(place.of("super"), kid=None), "no_kid", caplog)
    _ok(place, place.door.token(place.of("super")))


def test_probe_DM_249_token_unknown_kid(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    """A ``kid`` comms does not publish -- refused; comms is asked its keys
    again at most once a minute: a second unknown ``kid`` right after is
    refused with no new reading. The pair: comms' own ``kid`` goes."""
    for kid in ("another-key", "one-more-key"):
        _refused(
            place,
            place.door.token(place.of("super"), kid=kid),
            "unknown_kid",
            caplog,
        )
    assert place.door.keys_read == 1
    _ok(place, place.door.token(place.of("super")))
    assert place.door.keys_read == 1


def test_probe_DM_249_token_wrong_iss(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    token = place.door.token(place.of("super"), iss=f"{ISSUER}/")
    _refused(place, token, "issuer", caplog)
    _ok(place, place.door.token(place.of("super")))


def test_probe_DM_249_token_wrong_aud(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    token = place.door.token(place.of("super"), aud=f"https://{API_HOST}/other")
    _refused(place, token, "audience", caplog)
    _ok(place, place.door.token(place.of("super")))


def test_probe_DM_249_token_expired(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    gone = int(time.time()) - 1
    _refused(place, place.door.token(place.of("super"), exp=gone), "expired", caplog)
    _ok(place, place.door.token(place.of("super")))


def test_probe_DM_249_token_no_sub(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    token = place.door.token(place.of("super"), drop=("sub",))
    _refused(place, token, "missing_claim", caplog)
    _ok(place, place.door.token(place.of("super")))


def test_probe_DM_249_token_sub_not_a_person(
    place: Place, caplog: pytest.LogCaptureFixture
) -> None:
    """``sub`` no person of the Panel, no id, a deactivated one -- refused,
    each with its word. The pair: an active person."""
    _refused(place, place.door.token(uuid.uuid4()), "unknown_subject", caplog)
    _refused(place, place.door.token("not-an-id"), "subject", caplog)
    place.grant("staff_a")
    execute(
        place.world.url,
        f"UPDATE users SET deactivated_at = now() WHERE id = '{place.of('staff_a')}'",
    )
    _refused(place, place.door.token(place.of("staff_a")), "inactive", caplog)
    _ok(place, place.door.token(place.of("super")))


def test_probe_DM_249_keys_unavailable_503(place: Place) -> None:
    """comms gives no keys and none are held: 503 with Retry-After -- not a
    401 that would send the client to sign in again. The pair: comms
    answers -- the token is judged."""
    place.door.silent = True
    answer = place.mcp(place.door.token(place.of("super")), "ping")
    assert answer.status_code == 503
    assert int(answer.headers["retry-after"]) > 0
    # the pair: a door of its own, held no keys yet, comms answering
    place.door.silent = False
    place.gate().keys = Keys()
    _ok(place, place.door.token(place.of("super")))


# --- who may connect ------------------------------------------------------------


def test_probe_DM_249_mcp_right(place: Place, caplog: pytest.LogCaptureFixture) -> None:
    """A person without the grant ``mcp`` -- refused, ``no_mcp`` (comms would
    give them nothing: no role; this is the second line, a grant revoked
    within a token's life). The grant given -- in; revoked -- out again. The
    superadmin, with no grant -- in."""
    token = place.door.token(place.of("staff_a"))
    _refused(place, token, "no_mcp", caplog)
    grant = place.grant("staff_a")
    _ok(place, token)
    place.world.call(
        "super", "POST", f"/api/v1/panel-grants/{grant}/revoke", expect=200
    )
    _refused(place, token, "no_mcp", caplog)
    _ok(place, place.door.token(place.of("super")))
    # the grant is the superadmin's to give: a person refused
    place.world.call(
        "admin_a",
        "POST",
        "/api/v1/panel-grants",
        {"user_id": str(place.of("staff_a")), "grant": "mcp"},
        expect=403,
    )


def test_probe_DM_249_people_in_comms(place: Place) -> None:
    """A round puts in comms' book the superadmin and every holder of
    ``mcp`` with the role ``person``; a grant revoked -- the same person, no
    role; a person deactivated -- ``active: false``; each snapshot a higher
    version; nobody else is sent. A grant wakes the round once committed."""
    book_of = place.door.book
    place.core.book.clear()
    grant = place.grant("staff_a")
    assert place.core.book.is_set()  # the route woke the round
    place.round()
    sup, staff = str(place.of("super")), str(place.of("staff_a"))
    assert sorted(book_of) == sorted([sup, staff])  # nobody else
    first = book_of[staff][-1]
    assert first == {
        "version": first["version"],
        "telegram_id": place.world.people["staff_a"].telegram_id,
        "email": None,
        "locale": None,
        "timezone": None,
        "active": True,
        "roles": ["person"],
    }
    assert book_of[sup][-1]["roles"] == ["person"]
    place.world.call(
        "super", "POST", f"/api/v1/panel-grants/{grant}/revoke", expect=200
    )
    place.round()
    revoked = book_of[staff][-1]
    assert revoked["roles"] == [] and revoked["active"] is True
    assert int(str(revoked["version"])) > int(str(first["version"]))
    place.world.call("super", "POST", f"/api/v1/users/{staff}/deactivate", expect=200)
    place.round()
    assert book_of[staff][-1]["active"] is False
    assert book_of[staff][-1]["roles"] == []
    stored = query_scalar(
        place.world.url, f"SELECT comms_version FROM users WHERE id = '{staff}'"
    )
    assert stored == book_of[staff][-1]["version"]


# --- reading --------------------------------------------------------------------


def _servers(place: Place) -> dict[str, uuid.UUID]:
    """A server of each role in the project a, each with its passport."""
    found: dict[str, uuid.UUID] = {}
    for role in ("test", "prod", "preview"):
        name = f"alpha-{role}"
        passport = PASSPORT.format(name=name).replace("role: test", f"role: {role}")
        place.ops.put(name, place.ops.encrypt(passport))
        found[role] = server(place.world, name, role=role, age=place.ops.box_public)
    return found


def test_probe_DM_249_scopes(place: Place) -> None:
    """``read`` reads, ``act`` acts; a right the Panel does not know is
    dropped; none -- every tool refuses in words, the door opens."""
    sid = _servers(place)["test"]
    sup = place.of("super")
    read_only = place.door.token(sup, scope="read")
    assert place.tool(read_only, "server_state", server_id=str(sid))[0] is False
    refused, said = place.tool(read_only, "server_actions", server_id=str(sid))
    assert refused and "act" in str(said)
    act_only = place.door.token(sup, scope="act")
    assert place.tool(act_only, "server_state", server_id=str(sid))[0] is True
    assert place.tool(act_only, "server_actions", server_id=str(sid))[0] is False
    unknown = place.door.token(sup, scope="write read")
    assert place.tool(unknown, "list_projects")[0] is False
    nothing = place.door.token(sup, scope="")
    _ok(place, nothing)
    assert place.tool(nothing, "list_projects")[0] is True


def test_probe_DM_249_reads_as_the_panel(place: Place) -> None:
    """A person reads through an assistant what the Panel shows them, no
    more: a server of a project not theirs is "not found", as in the Panel;
    the fleet holds their projects' servers alone. The pair: a member of
    the project reads it."""
    sid = _servers(place)["test"]
    for who in ("staff_b", "staff_a"):
        place.grant(who)
    outsider = place.door.token(place.of("staff_b"))
    refused, said = place.tool(outsider, "server_state", server_id=str(sid))
    assert refused and said == {"refused": "Not found"}
    api = place.world.call("staff_b", "GET", f"{SERVERS}/{sid}", expect=404)
    assert api is not None
    fleet = place.tool(outsider, "list_servers")[1]
    assert isinstance(fleet, list) and str(sid) not in json.dumps(fleet)
    member = place.door.token(place.of("staff_a"))
    refused, state = place.tool(member, "server_state", server_id=str(sid))
    assert not refused and isinstance(state, dict) and state["id"] == str(sid)
    projects = place.tool(member, "list_projects")[1]
    assert isinstance(projects, list)
    assert sorted(p["slug"] for p in projects) == ["a"]
    people = place.tool(
        member, "project_people", project_id=str(place.world.projects["a"])
    )[1]
    assert isinstance(people, list) and people
    for row in people:
        assert set(row["user"]) == {"id", "first_name"}  # no contact


def test_probe_DM_249_no_secret_values(place: Place) -> None:
    """The passport through an assistant: a secret by its state alone, never
    its value, on every role. The pair: the Panel's own reading holds it."""
    servers = _servers(place)
    token = place.door.token(place.of("super"))
    for role, sid in servers.items():
        refused, passport = place.tool(token, "server_passport", server_id=str(sid))
        assert not refused, role
        assert SECRET not in json.dumps(passport), role
        assert isinstance(passport, dict)
        secrets = {s["key"]: s for s in passport["secrets"]}
        assert secrets["TELEGRAM_BOT_TOKEN"] == {
            "stack": "comms",
            "key": "TELEGRAM_BOT_TOKEN",
            "state": "set",
        }
        assert secrets["MAILGUN_API_KEY"]["state"] == "switched_off"
        assert SECRET in json.dumps(read(place.world, sid))  # the pair


# --- acting ---------------------------------------------------------------------


def test_probe_DM_249_actions_on_test(place: Place) -> None:
    """On a test server an assistant has the person's buttons, less what is
    destructive -- the same reckoning as the screen; an action goes into the
    same queue, marked ``mcp``; a button the person does not have is refused
    as the screen refuses it."""
    sid = _servers(place)["test"]
    place.grant("staff_a")
    token = place.door.token(place.of("staff_a"))
    refused, shown = place.tool(token, "server_actions", server_id=str(sid))
    assert not refused and isinstance(shown, dict)
    verbs = {action["verb"] for action in shown["actions"]}
    screen = {
        b.verb
        for b in buttons("test", frozenset({Permission.DEPLOY_TEST}))
        if b.name != "always" and b.verb != "verb"
    }
    assert verbs == screen and "restart" in verbs
    refused, made = place.tool(token, "do_action", server_id=str(sid), verb="restart")
    assert not refused and isinstance(made, dict) and made["via"] == "mcp"
    assert place.commands(sid) == [("restart", "mcp")]
    # no permission seeds: refused as the button is
    refused, said = place.tool(
        token, "do_action", server_id=str(sid), verb="seed", args={}
    )
    assert refused and "seeds" in str(said)
    assert place.commands(sid) == [("restart", "mcp")]


def test_probe_DM_249_destructive_refused_on_test(place: Place) -> None:
    """Every destructive action is refused through an assistant on a test
    server -- by its verb or by its arguments -- and nothing is queued; the
    superadmin holds every permission. The pair: the same verbs, harmless
    arguments, go."""
    sid = _servers(place)["test"]
    token = place.door.token(place.of("super"))
    for verb, args in (
        ("reinstall", {}),
        ("destroy", {}),
        ("restore", {}),
        ("db", {"action": "reset"}),
        ("db", {"action": "restore"}),
        ("seed", {"reset": True}),
        ("restart", {"confirm": "alpha-test"}),
    ):
        refused, said = place.tool(
            token, "do_action", server_id=str(sid), verb=verb, args=args
        )
        assert refused and "destructive" in str(said), (verb, args)
    assert place.commands(sid) == []
    shown = place.tool(token, "server_actions", server_id=str(sid))[1]
    assert isinstance(shown, dict)
    verbs = {a["verb"] for a in shown["actions"]}
    assert not verbs & {"reinstall", "destroy", "restore"}
    db_form = next(a for a in shown["actions"] if a["verb"] == "db")["form"]
    assert not {"reset", "restore"} & set(db_form["properties"]["action"]["enum"])
    refused, _ = place.tool(token, "do_action", server_id=str(sid), verb="seed")
    assert not refused  # the pair
    assert place.commands(sid) == [("seed", "mcp")]


def test_probe_DM_249_product_commands_on_test(place: Place) -> None:
    """The product's own commands, by what its installed version declares:
    an assistant has those of the role and not destructive; a destructive
    one, one of another role, one not declared -- refused, nothing queued.
    The pair: the harmless one goes, marked ``mcp``."""
    sid = _servers(place)["test"]
    execute(
        place.world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, "
        "journals_without_verdict, snapshot) VALUES "
        f"('{sid}', now(), now(), '0.1.32', 1, '[]', '[]', "
        """'{"components": {"product": {"ref": "main"}}}'::jsonb)""",
    )
    command = {"stack": "alpha", "args": ["user"], "roles": ["test"]}
    fact = {
        "ref": "main",
        "commit": "0123456789abcdef0123456789abcdef01234567",
        "domains": [],
        "options": [],
        "asked": [],
        "params": [],
        "verbs": [
            {**command, "name": "setrole", "destructive": False},
            {**command, "name": "wipe", "destructive": True},
            {**command, "name": "promote", "roles": ["prod"], "destructive": False},
        ],
    }
    run_id = "2026-12-22T11:00:00Z-dd01"
    body = {
        "run_id": run_id,
        "verb": "declared",
        "result": "green",
        "finished": "2026-12-22T11:00:05Z",
        "steps": [
            {"stack": "pridem", "name": "declared", "status": "ok", "verify": fact}
        ],
    }
    execute(
        place.world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id}', '{sid}')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
        f"$${json.dumps(body)}$$::jsonb, 'sig', true, false, '')",
    )
    token = place.door.token(place.of("super"))
    shown = place.tool(token, "server_actions", server_id=str(sid))[1]
    assert isinstance(shown, dict)
    product = [a for a in shown["actions"] if a["verb"] == "verb"]
    assert product == [
        {"verb": "verb", "preset": {"name": "setrole"}, "args": ["user"]}
    ]
    for name in ("wipe", "promote", "undeclared"):
        refused, _ = place.tool(
            token, "do_action", server_id=str(sid), verb="verb", args={"name": name}
        )
        assert refused, name
    assert place.commands(sid) == []
    refused, _ = place.tool(
        token,
        "do_action",
        server_id=str(sid),
        verb="verb",
        args={"name": "setrole", "pairs": ["user=7"]},
    )
    assert not refused
    assert place.commands(sid) == [("verb", "mcp")]


def test_probe_DM_249_any_action_on_prod_refused(place: Place) -> None:
    """On prod and preview an assistant only reads: no action listed, every
    action refused, nothing queued. The pair: the same action on test goes."""
    servers = _servers(place)
    token = place.door.token(place.of("super"))
    for role in ("prod", "preview"):
        sid = servers[role]
        shown = place.tool(token, "server_actions", server_id=str(sid))[1]
        assert isinstance(shown, dict) and shown["actions"] == []
        refused, said = place.tool(
            token, "do_action", server_id=str(sid), verb="status"
        )
        assert refused and role in str(said)
        assert place.commands(sid) == []
    refused, _ = place.tool(
        token, "do_action", server_id=str(servers["test"]), verb="status"
    )
    assert not refused


def test_probe_DM_249_history_marks_mcp(place: Place) -> None:
    """A command of an assistant says ``via: mcp`` in the server's commands,
    and its run says it in the history (``started_by.via``) beside the
    person; a button's -- ``panel``."""
    sid = _servers(place)["test"]
    token = place.door.token(place.of("super"))
    place.tool(token, "do_action", server_id=str(sid), verb="status")
    place.world.call(
        "super", "POST", f"{SERVERS}/{sid}/commands", {"verb": "restart"}, expect=201
    )
    assert sorted(place.commands(sid)) == [("restart", "panel"), ("status", "mcp")]
    for verb, run_id in (
        ("status", "2026-12-22T10:00:00Z-aa01"),
        ("restart", "2026-12-22T10:00:01Z-aa02"),
    ):
        command = query_scalar(
            place.world.url,
            f"SELECT id FROM commands WHERE server_id = '{sid}' AND verb = '{verb}'",
        )
        execute(
            place.world.url,
            "INSERT INTO runs (run_id, server_id, command_id, verb, started_at) "
            f"VALUES ('{run_id}', '{sid}', '{command}', '{verb}', now())",
        )
    runs = place.world.call("super", "GET", f"{SERVERS}/{sid}/runs")
    assert isinstance(runs, list)
    ways = {row["verb"]: row["started_by"] for row in runs}
    assert ways["status"]["via"] == "mcp" and ways["status"]["kind"] == "person"
    assert ways["restart"]["via"] == "panel"


def test_probe_DM_249_protocol(place: Place) -> None:
    """MCP over the SDK, stateless: initialize says the version, tools/list
    the eleven tools, a tool's refusal is its result with ``isError``, an
    unknown method an error of JSON-RPC; the metadata of the resource names
    comms-auth. The pair: without a token -- 401 before the SDK."""
    token = place.door.token(place.of("super"))
    started = place.mcp(
        token,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "probe", "version": "1"},
        },
    )
    assert started.status_code == 200
    assert started.json()["result"]["protocolVersion"] == "2025-06-18"
    listed = place.mcp(token, "tools/list").json()["result"]["tools"]
    assert sorted(t["name"] for t in listed) == sorted(
        [
            "list_projects",
            "list_servers",
            "server_state",
            "server_runs",
            "run",
            "server_history",
            "server_passport",
            "server_releases",
            "project_people",
            "server_actions",
            "do_action",
        ]
    )
    refused, said = place.tool(token, "server_state", server_id="not-an-id")
    assert refused and said == {"refused": "server_id is no id"}
    unknown = place.mcp(token, "no/such").json()
    assert unknown["error"]["code"] == -32601
    meta = place.world.client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert meta["resource"] == RESOURCE
    assert meta["authorization_servers"] == [f"{ISSUER}/"] or meta[
        "authorization_servers"
    ] == [ISSUER]
    assert meta["scopes_supported"] == ["read", "act"]
    assert place.mcp(None, "tools/list").status_code == 401
