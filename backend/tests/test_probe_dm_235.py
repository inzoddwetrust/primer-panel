"""DM-235, delivery 1: a key typed in the Panel reaches the passport whole --
a value that begins with ``-----BEGIN `` keeps its lines, ``LF`` and a line
break at its end -- from each place a person gives a secret: a secret's
window (``PUT …/passport/secret``), a new server (``secrets``), a passport
replaced (``secrets``). Any other value -- one line, a JSON object with a key
inside, TLS -- byte for byte as before, and a passport changed elsewhere
keeps its secrets as they lie. "Check the key" on the card: who may press it
is the answer's.

The keys here are made by the test or made up; none is anybody's."""
# ruff: noqa: S608

import asyncio
import hashlib
import json
import logging
import subprocess
import time
import uuid
from collections.abc import Callable, Coroutine, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt
import pytest
import yaml
from alembic import command
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pridem.stacks.declared import lacking
from pridem.stacks.passport import load_passport
from pridem.stacks.schema import Asked, Param, Product, load_primer_yaml
from redis import Redis
from sqlalchemy import text as sql

import app.access.projects as projects_module
import app.access.service as service_module
import app.agent.connect as connect_module
import app.fleet.card as card_module
import app.github.app as github_app
from app.agent.connect import RUNNING_PASSPORT, TOKEN_HEADER
from app.core.database import make_engine
from app.github.app import GitHubApp
from app.github.lists import CACHE
from app.ops.router import SecretIn
from tests.conftest import FRONTEND, alembic_config, execute, query_scalar, settings_for
from tests.failing import inner_app
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World, work
from tests.test_fleet import server as fleet_server
from tests.test_key_wait import KEY, RUN, notice, waiting_run
from tests.test_passport import put_field, put_secret, read
from tests.test_passport import server as moved
from tests.test_probe_dm_249 import Place, place  # noqa: F401 -- the fixture
from tests.test_probe_dm_317 import NAME, RUNNING, running, token_in
from tests.test_probe_dm_375 import _passport_with as passport_with
from tests.test_replace import NEW_KEY, new_file, path
from tests.test_replace import read as read_comms

REPO = Path(__file__).parents[2]

TOKEN = "comms.TELEGRAM_BOT_TOKEN"  # noqa: S105 -- a path, no value
MADE_UP = (
    "-----BEGIN OPENSSH PRIVATE KEY-----\n"
    "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n"
    "QyNTUxOQAAACBtYWRlLXVwLWtleS1vZi10aGUtdGVzdHMtb25seS0wMQAAAJgAAAAAAAAA\n"
    "-----END OPENSSH PRIVATE KEY-----\n"
)
"""A key's form, made up: its lines as a file holds them."""
PEM = (
    "-----BEGIN PRIVATE KEY-----\n"
    "bWFkZS11cC1wZW0tb2YtdGhlLXRlc3Rz\n"
    "-----END PRIVATE KEY-----\n"
)


def as_pasted(text: str) -> str:
    """As a browser on another system sends it: CRLF, no line break at its
    end, an empty line before."""
    return "\r\n  \r\n" + text.rstrip("\n").replace("\n", "\r\n")


def kept(world: World, side: OpsSide, name: str = SERVER) -> dict[str, str]:
    """The comms secrets of the passport as the box reads it."""
    work(world)
    return read_comms(side.as_box(name))[1]


def base_of(world: World, server_id: uuid.UUID) -> object:
    return read(world, server_id)["base"]


def test_probe_DM_235_a_key_kept_whole(ops_world: World, ops_side: OpsSide) -> None:
    """Each of the three places: a key pasted with CRLF, an empty line before
    and no line break at its end is kept with LF and one at its end."""
    server_id = moved(ops_world, SERVER, age=ops_side.box_public)
    # the window of a secret
    put_secret(
        ops_world,
        server_id,
        base_of(ops_world, server_id),
        as_pasted(MADE_UP),
        stack="comms",
        key="TELEGRAM_BOT_TOKEN",
    )
    assert kept(ops_world, ops_side)["TELEGRAM_BOT_TOKEN"] == MADE_UP
    # a passport replaced: its new secret
    ops_world.call(
        "super",
        "PUT",
        path(ops_world, server_id, "file"),
        {"passport": new_file(), "secrets": {NEW_KEY: as_pasted(PEM)}},
    )
    assert kept(ops_world, ops_side)["MAIL_RELAY_TOKEN"] == PEM
    # a new server: its secrets, in the file the owner opens
    name = "alpha-test-4"
    ops_world.call(
        "super",
        "POST",
        f"/api/v1/projects/{ops_world.projects['a']}/servers",
        {
            "passport": PASSPORT.format(name=name),
            "secrets": {TOKEN: as_pasted(MADE_UP)},
        },
        expect=201,
    )
    work(ops_world)
    opened = ops_side.opened(ops_side.raw(name), ops_side.owner_key)
    assert read_comms(opened)[1]["TELEGRAM_BOT_TOKEN"] == MADE_UP


def test_probe_DM_235_other_secrets_as_today(
    ops_world: World, ops_side: OpsSide
) -> None:
    """One line -- its line break too, as the API takes it --, a JSON object
    in lines with a key inside, and TLS: byte for byte. A passport whose key
    lies with no line break at its end, its domain changed: the key as it
    lay."""
    server_id = moved(ops_world, SERVER, age=ops_side.box_public)
    given = {
        "one line": "typed-token-0123456789\n",
        "a JSON object with a key inside": (
            '{\r\n  "type": "service_account",\n  "private_key": '
            '"-----BEGIN PRIVATE KEY-----\\nbWFkZS11cA==\\n'
            '-----END PRIVATE KEY-----\\n"\n}'
        ),
        "an indented JSON object": '  {"private_key": "-----BEGIN X"}',
    }
    for value in given.values():
        put_secret(
            ops_world,
            server_id,
            base_of(ops_world, server_id),
            value,
            stack="comms",
            key="TELEGRAM_BOT_TOKEN",
        )
        assert kept(ops_world, ops_side)["TELEGRAM_BOT_TOKEN"] == value
    # TLS: its own window, as before -- the value the route takes, untouched
    # (a pair of TLS the loader passes is more than this probe needs)
    asked = SecretIn(base=1, tls="key", value=as_pasted(PEM))
    assert asked.value == as_pasted(PEM)
    assert SecretIn(base=1, stack="s", key="K", value=as_pasted(PEM)).value == PEM
    # a key that lies with no line break at its end, the domain changed
    other = "alpha-test-3"
    lying = MADE_UP.rstrip("\n")
    text = PASSPORT.format(name=other)
    data = yaml.safe_load(text)
    data["asked"]["comms"]["TELEGRAM_BOT_TOKEN"] = lying
    ops_side.put(other, ops_side.encrypt(yaml.safe_dump(data, sort_keys=False)))
    lies = moved(ops_world, other, age=ops_side.box_public)
    assert kept(ops_world, ops_side, other)["TELEGRAM_BOT_TOKEN"] == lying
    put_field(
        ops_world,
        lies,
        base_of(ops_world, lies),
        ["domains", "frontend"],
        "test2.alpha.example",
    )
    assert kept(ops_world, ops_side, other)["TELEGRAM_BOT_TOKEN"] == lying


def test_probe_DM_235_the_key_reads_from_the_file(
    ops_world: World, ops_side: OpsSide, tmp_path: Path
) -> None:
    """A key of OpenSSH, sent as the field sends a paste (CRLF, no line break
    at its end): decrypted out of the passport the box takes, ``ssh-keygen
    -y`` reads it. The pair: the same key glued in one line is not read."""
    made = tmp_path / "made"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "made", "-f", str(made)],
        check=True,
    )
    key = made.read_text()
    public = made.with_suffix(".pub").read_text().split()[1]
    server_id = moved(ops_world, SERVER, age=ops_side.box_public)
    put_secret(
        ops_world,
        server_id,
        base_of(ops_world, server_id),
        as_pasted(key),
        stack="comms",
        key="TELEGRAM_BOT_TOKEN",
    )
    file = tmp_path / "from-the-passport"
    file.write_text(kept(ops_world, ops_side)["TELEGRAM_BOT_TOKEN"])
    file.chmod(0o600)
    said = subprocess.run(
        ["ssh-keygen", "-y", "-f", str(file)], capture_output=True, text=True
    )
    assert said.returncode == 0, said.stderr
    assert said.stdout.split()[1] == public
    glued = tmp_path / "glued"
    glued.write_text(key.replace("\n", ""))
    glued.chmod(0o600)
    refused = subprocess.run(
        ["ssh-keygen", "-y", "-f", str(glued)], capture_output=True, text=True
    )
    assert refused.returncode != 0


def test_probe_DM_235_the_card_says_who_may_look(world: World) -> None:
    """The card's answer of a wait says whether the person may press "Check
    the key": one with the permission ``deploy`` of the role -- yes; one
    without it, or a member with no permission at all -- no. The run's page
    says the same of the same run."""
    target = waiting_run(world, notice(2, wait_s=None))
    world.staff("super", "a", "outsider", ["seeds"])
    world.person("bare_a", 7000000888)
    world.join("bare_a", world.invite("super", "a", []))
    for who, may in (("admin_a", True), ("outsider", False), ("bare_a", False)):
        found = world.call(who, "GET", f"/api/v1/servers/{target}/key-wait")
        assert isinstance(found, dict)
        assert (found["key"], found["can_key_look"]) == (KEY, may)
        page = world.call(who, "GET", f"/api/v1/servers/{target}/runs/{RUN}")
        assert isinstance(page, dict) and page["can_key_look"] is may
    execute(world.url, f"UPDATE runs SET ended_at = now() WHERE run_id = '{RUN}'")
    assert world.call("admin_a", "GET", f"/api/v1/servers/{target}/key-wait") is None


# --- delivery 2: the Panel reads GitHub through its app -----------------------
#
# GitHub answers here by the forms of its documentation (docs.github.com):
# "REST API endpoints for GitHub Apps" (GET /repos/{owner}/{repo}/installation,
# GET /app), "Generating an installation access token for a GitHub App"
# (POST /app/installations/{id}/access_tokens -- 201, token and expires_at),
# "Rate limits for the REST API" (403 with x-ratelimit-remaining: 0), "Best
# practices for using the REST API" (301 of a renamed repository), "GraphQL
# API: Objects" (Repository.refs, Ref, Tag, Commit; followRenames). The key,
# the JWT and the pass are made by the test or made up.

APP_ID = "424242"
PASS = "ghs_made-up-pass-of-the-tests-0001"  # noqa: S105 -- made up
INSTALLATION = 77
APP_PAGE = "https://github.com/apps/made-up-panel-app"
HEAD = "c" * 40
RUNS = "a" * 40
TAG_SET = "2026-12-26T14:02:00Z"
TAG_CODE = "2026-12-18T11:40:00Z"


@dataclass
class FakeGitHub:
    """GitHub by its documentation's forms; every request kept."""

    public: object
    asked: list[tuple[str, str, dict[str, str], object]] = field(default_factory=list)
    routes: dict[tuple[str, str], tuple[int, object, dict[str, str]]] = field(
        default_factory=dict
    )
    passes: int = 0

    def answer(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        path = request.url.path
        self.asked.append((request.method, path, dict(request.headers), body))
        status, data, headers = self.routes.get(
            (request.method, path), (404, {"message": "Not Found"}, {})
        )
        if (request.method, path) == (
            "POST",
            f"/app/installations/{INSTALLATION}/access_tokens",
        ) and status == 201:
            self.passes += 1
        return httpx.Response(status, json=data, headers=headers)

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p, _, _ in self.asked if method is None or m == method]


def graphql_answer(*, branch: bool = True, running: bool = True) -> dict[str, object]:
    """The answer of GRAPHQL_TAGS: v1.0.8 annotated -- set on the 26th on code
    of the 18th; v1.0.7 light -- its commit of the 10th; the branch's newest;
    the commit that runs of the 20th."""
    repository: dict[str, object] = {
        "refs": {
            "nodes": [
                {
                    "name": "v1.0.8",
                    "target": {
                        "__typename": "Tag",
                        "tagger": {"date": TAG_SET},
                        "target": {"committedDate": TAG_CODE},
                    },
                },
                {
                    "name": "v1.0.7",
                    "target": {
                        "__typename": "Commit",
                        "committedDate": "2026-12-10T09:00:00Z",
                    },
                },
            ]
        }
    }
    if branch:
        repository["branch"] = {
            "target": {"oid": HEAD, "committedDate": "2026-12-26T14:31:00Z"}
        }
    if running:
        repository["running"] = {"committedDate": "2026-12-20T09:15:00Z"}
    return {"data": {"repository": repository}}


def github_on(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: str = "o/a"
) -> FakeGitHub:
    """The Panel's app on: a key of the test, GitHub answering every step."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    file = tmp_path / "github-app.key"
    file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    fake = FakeGitHub(public=key.public_key())
    fake.routes.update(
        {
            ("GET", f"/repos/{repo}/installation"): (200, {"id": INSTALLATION}, {}),
            ("POST", f"/app/installations/{INSTALLATION}/access_tokens"): (
                201,
                {"token": PASS, "expires_at": "2099-01-01T00:00:00Z"},
                {},
            ),
            ("POST", "/graphql"): (200, graphql_answer(), {}),
            ("GET", "/app"): (200, {"html_url": APP_PAGE}, {}),
        }
    )
    monkeypatch.setattr(github_app, "TRANSPORT", httpx.MockTransport(fake.answer))
    core = inner_app(world.client.app).state.core
    # the Core is frozen: the app is set on it as create_app sets it
    object.__setattr__(core, "github", GitHubApp(APP_ID, file))
    return fake


def standing_server(
    world: World, name: str = "alpha-gh", project: str = "a"
) -> uuid.UUID:
    """A test server on the branch ``develop``, its commit ``RUNS``."""
    return fleet_server(
        world,
        name,
        project,
        state={
            "components": {
                "machine": {"version": "0.1.36"},
                "product": {
                    "stack": "alpha",
                    "release": RUNS,
                    "ref": "develop",
                    "kind": "branch",
                    "remote": {"unmeasured": "no mirror"},
                },
                "brand": [],
                "services": [],
            }
        },
    )


def tags(
    world: World, sid: uuid.UUID, who: str = "admin_a", slot: str = ""
) -> dict[str, object]:
    query = f"?slot={slot}" if slot else ""
    found = world.call(who, "GET", f"/api/v1/servers/{sid}/tags{query}", expect=200)
    assert isinstance(found, dict)
    return found


def aged(clean_redis: Redis, seconds: int) -> None:
    """Every reading of GitHub kept, made ``seconds`` older."""
    for key in clean_redis.scan_iter(match=f"{CACHE}*"):
        kept = json.loads(str(clean_redis.get(key)))
        at = datetime.fromisoformat(kept["at"]) - timedelta(seconds=seconds)
        clean_redis.set(key, json.dumps({**kept, "at": at.isoformat()}))


def test_probe_DM_235_the_panel_stands_without_the_app(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Row 5. The option ``github`` is the Panel's own and not required; the
    pinned machine's loader reads it, and the passport of today's Panel --
    its sample, no option ``github``, no number, no key -- lacks nothing of
    it (``product_fit``). With the option off the Panel reads GitHub as
    before, with no key, and the answer is the one of before; a key that
    does not read -- the Panel stands, reads as before, ``app-refused``."""
    product = load_primer_yaml(REPO / "primer.yaml")
    assert isinstance(product, Product)
    assert "github" in product.options and "github" not in product.options_required
    number, key = product.env["GITHUB_APP_ID"], product.env["GITHUB_APP_KEY"]
    assert isinstance(number, Param) and number.when == "github"
    assert isinstance(key, Asked) and key.when == "github"
    assert key.file is not None and str(key.file.path) == str(github_app.KEY_FILE)
    today = load_passport(REPO / "deploy" / "panel-passport.example.yaml")
    assert "github" not in (today.options or [])
    assert lacking(product, [], today, variables=True) == {
        "domains": [],
        "options": [],
        "asked": [],
        "params": [],
    }
    off = settings_for(world.url, "redis://x:1/15").model_validate(
        {
            **settings_for(world.url, "redis://x:1/15").model_dump(by_alias=True),
            "GITHUB_APP": "false",
            "GITHUB_APP_ID": "primer-switched-off",
        }
    )
    assert off.github_app is False
    sid = standing_server(world)
    asked: list[str] = []

    async def no_key(name: str) -> list[str]:
        asked.append(name)
        return ["v1.0.7"]

    monkeypatch.setattr(card_module, "ask_github", no_key)
    assert tags(world, sid) == {"tags": ["v1.0.7"], "live": True, "said": None}
    assert asked == ["o/a"]
    # the app on with a key that does not read: as before, said
    fake = github_on(world, tmp_path, monkeypatch)
    (tmp_path / "github-app.key").write_text("not a key")
    clean_redis.flushdb()
    found = tags(world, sid)
    assert (found["tags"], found["said"]) == (["v1.0.7"], "app-refused")
    assert fake.asked == []


def test_probe_DM_235_versions_of_a_private_repository(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Row 6. Through the app: the tags with the date each was set and the
    date of its commit, the branch's newest commit, the date of the commit
    that runs. The JWT is the app's, a minute back, nine ahead; the pass is
    of the one repository, ``contents: read``; read again within a minute --
    GitHub not asked; after it -- asked, with the pass kept; a pass near its
    end -- a new one; a pass GitHub no longer takes -- a new one, once; GitHub
    at its limit or silent -- the last reading with its time."""
    fake = github_on(world, tmp_path, monkeypatch)
    sid = standing_server(world)
    found = tags(world, sid)
    assert found == {
        "tags": ["v1.0.8", "v1.0.7"],
        "live": True,
        "said": None,
        "dated": {
            "v1.0.8": {"tagged_at": TAG_SET, "committed_at": TAG_CODE},
            "v1.0.7": {
                "tagged_at": "2026-12-10T09:00:00Z",
                "committed_at": "2026-12-10T09:00:00Z",
            },
        },
        "running": "2026-12-20T09:15:00Z",
        "head": {
            "branch": "develop",
            "commit": HEAD,
            "committed_at": "2026-12-26T14:31:00Z",
        },
        "install": None,
        "known_at": None,
    }
    method, _, _, body = fake.asked[1]
    assert (method, body) == (
        "POST",
        {"repositories": ["a"], "permissions": {"contents": "read"}},
    )
    token = fake.asked[0][2]["authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, fake.public, algorithms=["RS256"])  # type: ignore[arg-type]
    now = time.time()
    assert claims["iss"] == APP_ID
    assert now - 70 <= claims["iat"] <= now - 50
    assert claims["exp"] - claims["iat"] <= 10 * 60
    graphql = fake.asked[2]
    assert graphql[2]["authorization"] == f"Bearer {PASS}"
    assert graphql[3]["variables"] == {  # type: ignore[index]
        "owner": "o",
        "name": "a",
        "branch": "refs/heads/develop",
        "withBranch": True,
        "running": RUNS,
        "withRunning": True,
    }
    assert "followRenames: false" in graphql[3]["query"]  # type: ignore[index]
    # within a minute: not asked
    tags(world, sid)
    assert len(fake.asked) == 3
    # after it: asked, the pass kept in memory
    aged(clean_redis, 61)
    tags(world, sid)
    assert fake.paths() == [
        "/repos/o/a/installation",
        f"/app/installations/{INSTALLATION}/access_tokens",
        "/graphql",
        "/graphql",
    ]
    # a pass near its end: a new one
    app = inner_app(world.client.app).state.core.github
    for kept in app.passes.values():
        kept.ends = datetime.now(UTC) + timedelta(minutes=4)
    aged(clean_redis, 61)
    tags(world, sid)
    assert fake.passes == 2
    # a pass GitHub no longer takes (401): a new one, the question again
    calls: Iterator[tuple[int, dict[str, str], dict[str, str]]] = iter(
        [(401, {"message": "Bad credentials"}, {})]
    )
    real = fake.answer

    def once(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/graphql":
            step = next(calls, None)
            if step is not None:
                fake.asked.append(("POST", "/graphql", dict(request.headers), None))
                return httpx.Response(step[0], json=step[1])
        return real(request)

    monkeypatch.setattr(github_app, "TRANSPORT", httpx.MockTransport(once))
    aged(clean_redis, 61)
    again = tags(world, sid)
    assert again["said"] is None and again["tags"] == ["v1.0.8", "v1.0.7"]
    assert fake.passes == 3
    monkeypatch.setattr(github_app, "TRANSPORT", httpx.MockTransport(fake.answer))
    # GitHub at its limit: the last reading, its time
    fake.routes[("POST", "/graphql")] = (
        403,
        {"message": "API rate limit exceeded"},
        {"x-ratelimit-remaining": "0"},
    )
    aged(clean_redis, 61)
    limited = tags(world, sid)
    assert limited["said"] == "github-limited"
    assert limited["tags"] == ["v1.0.8", "v1.0.7"] and limited["known_at"]
    # GitHub silent: the same
    fake.routes[("POST", "/graphql")] = (502, {"message": "Server Error"}, {})
    silent = tags(world, sid)
    assert (silent["said"], silent["tags"]) == ("github-down", ["v1.0.8", "v1.0.7"])


def test_probe_DM_235_no_app_on_the_repository_said(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Row 7. The versions were read; the app is taken off the repository
    (404 of its installation): said which repository and whose account
    installs it, with the app's page -- no tag, and the last reading is gone
    (GitHub silent next -- still nothing). A repository renamed (301): not
    followed -- ``repo-moved``, no tag, no last reading."""
    fake = github_on(world, tmp_path, monkeypatch)
    sid = standing_server(world)
    assert tags(world, sid)["tags"] == ["v1.0.8", "v1.0.7"]
    app = inner_app(world.client.app).state.core.github
    app.passes.clear()
    fake.routes[("GET", "/repos/o/a/installation")] = (
        404,
        {"message": "Not Found"},
        {},
    )
    aged(clean_redis, 61)
    found = tags(world, sid)
    assert (found["tags"], found["live"], found["said"]) == ([], False, "app-absent")
    assert found["install"] == {
        "repo": "o/a",
        "account": "o",
        "url": f"{APP_PAGE}/installations/new",
    }
    assert list(clean_redis.scan_iter(match=f"{CACHE}*")) == []
    fake.routes[("GET", "/repos/o/a/installation")] = (502, {}, {})
    assert tags(world, sid)["tags"] == []
    # renamed: 301 to the new name -- not followed
    fake.routes[("GET", "/repos/o/a/installation")] = (
        301,
        {
            "message": "Moved Permanently",
            "url": "https://api.github.com/repositories/9",
        },
        {"location": "https://api.github.com/repositories/9/installation"},
    )
    moved = tags(world, sid)
    assert (moved["tags"], moved["said"], moved["install"]) == ([], "repo-moved", None)
    assert "/repositories/9/installation" not in fake.paths()


def test_probe_DM_235_the_list_of_a_project(world: World) -> None:
    """Row 8. The project's own repository is first, "the product's", always;
    the others are the list. Only the Panel's owner adds and removes; the
    project's admin reads it whole; the same name twice (in another case) --
    one row; the own one is not removed (``repo-product``); each change --
    a line of the audit."""
    base = "/api/v1/projects/{}/repos".format(world.projects["a"])
    assert world.call("admin_a", "GET", base, expect=200) == [
        {"repo": "o/a", "product": True}
    ]
    world.call("admin_a", "POST", base, {"repo": "o/brand"}, expect=403)
    world.call("super", "POST", base, {"repo": "o/brand"}, expect=200)
    world.call("super", "POST", base, {"repo": "O/Brand"}, expect=200)
    world.call("super", "POST", base, {"repo": "o/a"}, expect=200)
    world.call("super", "POST", base, {"repo": "not a name"}, expect=422)
    assert world.call("admin_a", "GET", base, expect=200) == [
        {"repo": "o/a", "product": True},
        {"repo": "o/brand", "product": False},
    ]
    world.call("admin_a", "DELETE", f"{base}/o/brand", expect=403)
    refused = world.call("super", "DELETE", f"{base}/o/a", expect=409)
    assert isinstance(refused, dict) and refused["code"] == "repo-product"
    world.call("super", "DELETE", f"{base}/O/BRAND", expect=204)
    world.call("super", "DELETE", f"{base}/o/brand", expect=404)
    assert (
        query_scalar(
            world.url,
            "SELECT string_agg(action || ' ' || (details->>'repo'), ', ' ORDER BY at) "
            "FROM audit WHERE action LIKE 'project.repo_%'",
        )
        == "project.repo_added o/brand, project.repo_removed o/brand"
    )


def test_probe_DM_235_a_new_project_reads_its_own(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Row 8 (the dispatcher's 1): a project made after the migration has no
    row of its own repository -- and reads its versions all the same."""
    world.project("fresh")
    github_on(world, tmp_path, monkeypatch, repo="o/fresh")
    sid = standing_server(world, "fresh-test", "fresh")
    found = world.call("super", "GET", f"/api/v1/servers/{sid}/tags", expect=200)
    assert isinstance(found, dict)
    assert (found["said"], found["tags"]) == (None, ["v1.0.8", "v1.0.7"])


def test_probe_DM_235_the_list_filled_by_the_migration(migrated_db: str) -> None:
    """Row 8. Migration 0017 fills the lists from what the servers hold: the
    packages of their passports and the brand their boxes measured -- each
    once, not the project's own repository, not one of another host; a
    passport that does not read is passed over, the others filled."""
    command.downgrade(alembic_config(), "0016")
    project = uuid.uuid4()
    execute(
        migrated_db,
        "INSERT INTO projects (id, slug, name, kind, repo) VALUES "
        f"('{project}', 'mig', 'MIG', 'product', 'git@github.com:o/mig.git')",
    )
    texts = {
        "one": yaml.safe_dump(
            {
                "packages": {
                    "skin": {"repo": "git@github.com:o/mig-skin.git", "ref": "main"},
                    "self": {"repo": "https://github.com/o/mig", "ref": "main"},
                    "far": {"repo": "git@gitlab.com:o/far.git", "ref": "main"},
                }
            }
        ),
        "two": "packages: [not: {a: mapping",
        "three": yaml.safe_dump(
            {"packages": {"texts": {"repo": "git@github.com:o/mig-texts.git"}}}
        ),
    }
    for name, text in texts.items():
        sid = uuid.uuid4()
        execute(
            migrated_db,
            "INSERT INTO servers (id, project_id, name, role, box_id, box_key_public) "
            f"VALUES ('{sid}', '{project}', '{name}', 'test', '{uuid.uuid4()}', 'k')",
        )
        quoted = text.replace("'", "''")
        execute(
            migrated_db,
            "INSERT INTO passports (server_id, version, text) "
            f"VALUES ('{sid}', 1, '{quoted}')",
        )
        if name == "three":
            snap = {
                "components": {
                    "brand": [{"slot": "skin", "repo": "git@github.com:O/Mig-Skin.git"}]
                }
            }
            execute(
                migrated_db,
                "INSERT INTO server_states (server_id, last_heartbeat_at, "
                "measured_at, machine_version, protocol_version, lock_open_by, "
                "journals_without_verdict, snapshot) VALUES "
                f"('{sid}', now(), now(), '0.1.36', 1, '[]', '[]', "
                f"'{json.dumps(snap)}'::jsonb)",
            )
    command.upgrade(alembic_config(), "head")
    assert (
        query_scalar(
            migrated_db,
            "SELECT string_agg(repo, ', ' ORDER BY lower(repo)) FROM project_repos "
            f"WHERE project_id = '{project}'",
        )
        == "o/mig-skin, o/mig-texts"
    )


def test_probe_DM_235_a_foreign_repository_reads_nothing(
    ops_world: World,
    ops_side: OpsSide,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Row 9. The admin wrote into the passport a package of a repository not
    in the list: no versions and no word that it is there -- GitHub not asked,
    and not the reading another project, whose list holds it, left in the
    cache. Added to the list by the owner -- read."""
    held = {
        "packages": {"skin": {"repo": "git@github.com:x/foreign.git", "ref": "main"}}
    }
    passport_with(ops_side, SERVER, "test", held)
    sid = moved(ops_world, age=ops_side.box_public)
    fake = github_on(ops_world, tmp_path, monkeypatch, repo="x/foreign")
    # project b holds it and has read it: the reading is in the cache
    base_b = "/api/v1/projects/{}/repos".format(ops_world.projects["b"])
    ops_world.call("super", "POST", base_b, {"repo": "x/foreign"}, expect=200)
    clean_redis.set(
        f"{CACHE}x/foreign||",
        json.dumps(
            {
                "tags": {"tags": ["v9.9.9"], "live": True, "said": None},
                "at": datetime.now(UTC).isoformat(),
            }
        ),
    )
    found = tags(ops_world, sid, "admin_a", slot="skin")
    assert found == {"tags": [], "live": False, "said": "repo-foreign"}
    assert fake.asked == []
    base_a = "/api/v1/projects/{}/repos".format(ops_world.projects["a"])
    ops_world.call("super", "POST", base_a, {"repo": "x/foreign"}, expect=200)
    clean_redis.flushdb()
    read_now = tags(ops_world, sid, "admin_a", slot="skin")
    assert (read_now["said"], read_now["tags"]) == (None, ["v1.0.8", "v1.0.7"])
    assert fake.paths("GET") == ["/repos/x/foreign/installation"]


def test_probe_DM_235_removed_is_read_no_more(
    ops_world: World,
    ops_side: OpsSide,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Row 8 (the dispatcher's 4). A repository removed from the list is read
    no more at once -- its reading fresh in the cache, not waited out."""
    held = {"packages": {"skin": {"repo": "git@github.com:o/skin.git", "ref": "main"}}}
    passport_with(ops_side, SERVER, "test", held)
    sid = moved(ops_world, age=ops_side.box_public)
    github_on(ops_world, tmp_path, monkeypatch, repo="o/skin")
    base = "/api/v1/projects/{}/repos".format(ops_world.projects["a"])
    ops_world.call("super", "POST", base, {"repo": "o/skin"}, expect=200)
    assert tags(ops_world, sid, slot="skin")["tags"] == ["v1.0.8", "v1.0.7"]
    ops_world.call("super", "DELETE", f"{base}/o/skin", expect=204)
    assert tags(ops_world, sid, slot="skin") == {
        "tags": [],
        "live": False,
        "said": "repo-foreign",
    }


def test_probe_DM_235_the_app_s_secrets_leave_nothing(
    place: Place,  # noqa: F811 -- the fixture of DM-249
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Row 10. The app's key, the JWT and the pass are in no answer of the
    API, no line of the audit, no log, no "Copy for AI", no answer of MCP --
    the pair: they were made and used (GitHub got them)."""
    caplog.set_level(logging.DEBUG)
    world = place.world
    fake = github_on(world, tmp_path, monkeypatch)
    sid = standing_server(world)
    projects = f"/api/v1/projects/{world.projects['a']}/repos"
    answers = [
        json.dumps(tags(world, sid)),
        json.dumps(world.call("super", "GET", projects)),
    ]
    app = place.core.github
    assert app is not None
    app.passes.clear()
    fake.routes[("GET", "/repos/o/a/installation")] = (404, {}, {})
    aged(clean_redis, 61)
    answers.append(json.dumps(tags(world, sid, "super")))
    answers.append(
        world.client.get(
            f"/api/v1/servers/{sid}/ai", headers=world.people["super"].headers
        ).text
    )
    token = place.door.token(place.of("super"))
    for tool, args in (
        ("server_releases", {"server_id": str(sid)}),
        ("server_state", {"server_id": str(sid)}),
        ("server_passport", {"server_id": str(sid)}),
    ):
        answers.append(json.dumps(place.tool(token, tool, **args)))
    jwts = [h["authorization"].removeprefix("Bearer ") for _, _, h, _ in fake.asked]
    assert PASS in jwts and len([j for j in jwts if j != PASS]) >= 2
    body = (tmp_path / "github-app.key").read_text().splitlines()[1]
    audit = str(
        query_scalar(
            world.url, "SELECT coalesce(string_agg(details::text, ''), '') FROM audit"
        )
    )
    for text in [*answers, audit, caplog.text]:
        for secret in [PASS, body, *jwts]:
            assert secret not in text


# --- FIX of delivery 2: the limits and the errors of GraphQL -------------------
#
# "Rate limits and query limits for the GraphQL API" (docs.github.com): the
# primary limit -- 200, ``errors`` in the body, ``x-ratelimit-remaining: 0``;
# the secondary -- 200 or 403 with its message. "Forming calls with GraphQL":
# a repository GitHub does not show -- ``data.repository: null`` and an error
# of ``type: NOT_FOUND`` whose ``path`` is ``["repository"]``.

LIMITED = {
    "data": None,
    "errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}],
}


def read_once(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeGitHub, uuid.UUID]:
    """The app on, the versions read once and kept, the keeping aged."""
    fake = github_on(world, tmp_path, monkeypatch)
    sid = standing_server(world)
    assert tags(world, sid)["tags"] == ["v1.0.8", "v1.0.7"]
    aged(clean_redis, 61)
    return fake, sid


def test_probe_DM_235_graphql_at_its_limit_keeps_the_last(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIX, 1 of 3. GraphQL at its limit answers 200 with ``errors`` -- the
    primary (``x-ratelimit-remaining: 0``), the secondary (its message, a
    ``retry-after``; or 403 with the message alone): ``github-limited``, the
    last reading with its time, nothing wiped, no word of the app."""
    fake, sid = read_once(world, clean_redis, tmp_path, monkeypatch)
    secondary = {
        "data": None,
        "errors": [{"message": "You have exceeded a secondary rate limit."}],
    }
    for status, body, headers in (
        (200, LIMITED, {"x-ratelimit-remaining": "0"}),
        (200, secondary, {"retry-after": "60"}),
        (403, {"message": "You have exceeded a secondary rate limit."}, {}),
    ):
        fake.routes[("POST", "/graphql")] = (status, body, headers)
        found = tags(world, sid)
        assert found["said"] == "github-limited", (status, body)
        assert found["tags"] == ["v1.0.8", "v1.0.7"] and found["known_at"]
        assert found["install"] is None
    assert list(clean_redis.scan_iter(match=f"{CACHE}*")) != []


def test_probe_DM_235_graphql_not_found_is_absent(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIX, 2 of 3. GitHub itself says the repository is not there
    (``NOT_FOUND`` on ``repository``): ``repo-absent`` -- who installs the
    app, no tag, the last reading wiped."""
    fake, sid = read_once(world, clean_redis, tmp_path, monkeypatch)
    fake.routes[("POST", "/graphql")] = (
        200,
        {
            "data": {"repository": None},
            "errors": [
                {
                    "type": "NOT_FOUND",
                    "path": ["repository"],
                    "message": "Could not resolve to a Repository with the name 'o/a'.",
                }
            ],
        },
        {},
    )
    found = tags(world, sid)
    assert (found["said"], found["tags"], found["live"]) == ("repo-absent", [], False)
    assert found["install"] == {
        "repo": "o/a",
        "account": "o",
        "url": f"{APP_PAGE}/installations/new",
    }
    assert list(clean_redis.scan_iter(match=f"{CACHE}*")) == []


def test_probe_DM_235_graphql_other_errors_keep_the_last(
    world: World,
    clean_redis: Redis,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIX, 3 of 3. Any other ``errors`` with no repository -- GitHub's own
    trouble, a ``NOT_FOUND`` of another field, no ``errors`` at all with no
    repository: ``github-down``, the last reading kept with its time."""
    fake, sid = read_once(world, clean_redis, tmp_path, monkeypatch)
    for body in (
        {"data": None, "errors": [{"message": "Something went wrong"}]},
        {
            "data": {"repository": None},
            "errors": [{"type": "NOT_FOUND", "path": ["viewer"], "message": "no"}],
        },
        {"data": {"repository": None}},
    ):
        fake.routes[("POST", "/graphql")] = (200, body, {})
        found = tags(world, sid)
        assert found["said"] == "github-down", body
        assert found["tags"] == ["v1.0.8", "v1.0.7"] and found["known_at"]
        assert found["install"] is None


# --- delivery 2a: a project changed and deleted by the Panel's owner ----------

P = "/api/v1/projects"


def project_of(world: World, name: str) -> str:
    return str(world.projects[name])


def trail(world: World, action: str) -> list[dict[str, object]]:
    rows = world.call("super", "GET", "/api/v1/audit", expect=200)
    assert isinstance(rows, list)
    return [row for row in rows if row["action"] == action]


def rows_of(world: World, table: str, project: str) -> object:
    return query_scalar(
        world.url, f"SELECT count(*) FROM {table} WHERE project_id = '{project}'"
    )


def test_probe_DM_235_the_owner_changes_a_project(world: World) -> None:
    """2a, item 1. A project with no server: its name, short name and
    repository change; a new repository that was a row of the list leaves
    it (the product's is no row); each change -- a line of the trail with
    what was and what is; the same values again -- no line."""
    world.project("fresh")
    pid = project_of(world, "fresh")
    repos = f"{P}/{pid}/repos"
    world.call("super", "POST", repos, {"repo": "o/fresh-2"}, expect=200)
    made = world.call("super", "PATCH", f"{P}/{pid}", {"name": "Fresh"}, expect=200)
    assert isinstance(made, dict)
    assert (made["name"], made["has_servers"]) == ("Fresh", False)
    body = {"slug": "fresh-2", "repo": "git@github.com:O/Fresh-2.git"}
    changed = world.call("super", "PATCH", f"{P}/{pid}", body, expect=200)
    assert isinstance(changed, dict)
    assert (changed["slug"], changed["repo"]) == ("fresh-2", body["repo"])
    assert world.call("super", "GET", repos) == [{"repo": "O/Fresh-2", "product": True}]
    world.call("super", "PATCH", f"{P}/{pid}", {"name": "Fresh"}, expect=200)
    world.call("super", "PATCH", f"{P}/{pid}", {}, expect=422)
    lines = [row["details"] for row in trail_of(world, pid, "project.change")]
    assert lines == [
        {"before": {"name": "FRESH"}, "after": {"name": "Fresh"}},
        {
            "before": {"slug": "fresh", "repo": "git@github.com:o/fresh.git"},
            "after": {"slug": "fresh-2", "repo": "git@github.com:O/Fresh-2.git"},
        },
    ]


def trail_of(world: World, project: str, action: str) -> list[dict[str, object]]:
    rows = world.call("super", "GET", f"/api/v1/audit?project_id={project}")
    assert isinstance(rows, list)
    return [row for row in rows if row["action"] == action]


def test_probe_DM_235_servers_close_the_short_name_and_repository(
    world: World,
) -> None:
    """2a, item 1. A project with a row of servers -- a detached one too: its
    short name and repository stay, said why at the field; its name still
    changes; it says so (``has_servers``)."""
    world.project("held")
    pid = project_of(world, "held")
    fleet_server(world, "held-test", "held", detached=True)
    found = world.call("super", "GET", f"{P}/{pid}", expect=200)
    assert isinstance(found, dict) and found["has_servers"] is True
    for field_, value in (("slug", "held-2"), ("repo", "git@github.com:o/held-2.git")):
        refused = world.call(
            "super", "PATCH", f"{P}/{pid}", {field_: value}, expect=409
        )
        assert isinstance(refused, dict)
        assert (refused["code"], refused["field"]) == ("project-has-servers", field_)
    world.call("super", "PATCH", f"{P}/{pid}", {"name": "Held"}, expect=200)


def test_probe_DM_235_the_owner_deletes_a_project(world: World) -> None:
    """2a, item 2. A project with no server, archived even: the short name
    typed again, it goes for good -- its people, invites, registration
    tokens and list with it; its short name is free; the trail stays and is
    read by its id; the deletion names what went and who."""
    world.project("gone")
    pid = project_of(world, "gone")
    world.staff("super", "gone", "outsider", [])
    world.invite("super", "gone", [])
    world.call("super", "POST", f"{P}/{pid}/servers/running", expect=201)
    world.call("super", "POST", f"{P}/{pid}/repos", {"repo": "o/gone-skin"}, expect=200)
    world.call("super", "POST", f"{P}/{pid}/archive", expect=200)
    tables = ("memberships", "invites", "registration_tokens", "project_repos")
    assert all(rows_of(world, t, pid) for t in tables)
    wrong = world.call("super", "DELETE", f"{P}/{pid}", {"confirm": "Gone"}, expect=422)
    assert isinstance(wrong, dict) and wrong["code"] == "confirm-mismatch"
    world.call("super", "DELETE", f"{P}/{pid}", {"confirm": "gone"}, expect=204)
    assert [rows_of(world, t, pid) for t in tables] == [0, 0, 0, 0]
    world.call("super", "GET", f"{P}/{pid}", expect=404)
    world.call("super", "DELETE", f"{P}/{pid}", {"confirm": "gone"}, expect=404)
    [deleted] = trail(world, "project.delete")
    assert deleted["project_id"] == pid
    assert deleted["actor_id"] == str(world.people["super"].id)
    assert deleted["details"] == {
        "slug": "gone",
        "name": "GONE",
        "kind": "product",
        "repo": "git@github.com:o/gone.git",
        "archived": True,
    }
    rows = world.call("super", "GET", f"/api/v1/audit?project_id={pid}")
    assert isinstance(rows, list)
    assert [row["action"] for row in rows][:1] == ["project.create"]
    assert rows[-1]["action"] == "project.delete"
    world.project("gone")  # the short name is free


def test_probe_DM_235_a_project_with_servers_is_not_deleted(world: World) -> None:
    """2a, item 2. A row of servers -- a detached one too: not deleted,
    said why; nothing of it gone."""
    world.project("kept")
    pid = project_of(world, "kept")
    fleet_server(world, "kept-test", "kept", detached=True)
    world.invite("super", "kept", [])
    refused = world.call(
        "super", "DELETE", f"{P}/{pid}", {"confirm": "kept"}, expect=409
    )
    assert isinstance(refused, dict) and refused["code"] == "project-has-servers"
    assert rows_of(world, "invites", pid) == 1
    world.call("super", "GET", f"{P}/{pid}", expect=200)


def test_probe_DM_235_only_the_owner_changes_or_deletes(world: World) -> None:
    """2a, items 1-2. The project's admin, its member: 403; a person of
    another project: 404; the owner's trail -- the owner's alone."""
    world.project("own")
    pid = project_of(world, "own")
    world.staff("super", "own", "staff_a", ["seeds"])
    for who, code in (("staff_a", 403), ("admin_a", 404)):
        world.call(who, "PATCH", f"{P}/{pid}", {"name": "X"}, expect=code)
        world.call(who, "DELETE", f"{P}/{pid}", {"confirm": "own"}, expect=code)
    world.call("admin_a", "GET", "/api/v1/audit", expect=403)
    world.call("admin_a", "GET", f"/api/v1/audit?project_id={pid}", expect=403)
    assert world.call("super", "GET", f"{P}/{pid}", expect=200)


def test_probe_DM_235_the_form_of_a_project(world: World) -> None:
    """2a, item 4. The repository is an address of GitHub -- made or changed;
    a short name taken -- said at its field with the project that holds it."""
    world.project("mx")
    world.call("super", "PATCH", f"{P}/{project_of(world, 'mx')}", {"name": "djmuxes"})
    body = {
        "slug": "new",
        "name": "N",
        "kind": "product",
        "repo": "it@github.com:o/n.git",
    }
    refused = world.call("super", "POST", P, body, expect=422)
    assert isinstance(refused, dict)
    assert (refused["code"], refused["field"]) == ("repo-not-github", "repo")
    taken = world.call(
        "super",
        "POST",
        P,
        {**body, "slug": "mx", "repo": "git@github.com:o/n.git"},
        expect=409,
    )
    assert isinstance(taken, dict)
    assert (taken["code"], taken["field"], taken["taken_by"]) == (
        "slug-taken",
        "slug",
        "djmuxes",
    )
    assert taken["error"]["message"] == "mx is taken by djmuxes"
    world.project("other")
    pid = project_of(world, "other")
    again = world.call("super", "PATCH", f"{P}/{pid}", {"slug": "mx"}, expect=409)
    assert isinstance(again, dict) and again["taken_by"] == "djmuxes"
    wrong = world.call(
        "super", "PATCH", f"{P}/{pid}", {"repo": "https://gitlab.com/o/x"}, expect=422
    )
    assert isinstance(wrong, dict) and wrong["code"] == "repo-not-github"


def test_probe_DM_235_a_short_name_taken_at_the_write(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2a, the dispatcher's 8. Another maker came first between the check and
    the write (the check let it pass): the unique index refuses -- still
    ``409 slug-taken`` with the holder, made or changed; never a 500."""
    world.project("first")

    async def passes(*_: object) -> None:
        return None

    monkeypatch.setattr(service_module, "checked_slug", passes)
    monkeypatch.setattr(projects_module, "checked_slug", passes)
    body = {
        "slug": "first",
        "name": "N",
        "kind": "product",
        "repo": "git@github.com:o/n.git",
    }
    made = world.call("super", "POST", P, body, expect=409)
    assert isinstance(made, dict) and (made["code"], made["taken_by"]) == (
        "slug-taken",
        "FIRST",
    )
    world.project("second")
    pid = project_of(world, "second")
    changed = world.call("super", "PATCH", f"{P}/{pid}", {"slug": "first"}, expect=409)
    assert isinstance(changed, dict) and changed["code"] == "slug-taken"


# --- 2a: one order of locks, two connections -----------------------------------

PAUSE_S = 0.6
Asks = Callable[[httpx.AsyncClient], Coroutine[object, object, int]]
"""A request of the tests, by its client: its status."""


def both(
    world: World,
    first: Asks,
    second: Asks,
    held: asyncio.Event,
) -> tuple[int, int]:
    """``first`` until it holds its locks (``held``), then ``second``; both
    answers' statuses -- a deadlock is a 500 (``40P01``), never hidden."""

    async def run() -> tuple[int, int]:
        transport = httpx.ASGITransport(app=world.client.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            one = asyncio.create_task(first(client))
            await asyncio.wait_for(held.wait(), 10)
            two = await second(client)
            return await one, two

    portal = world.client.portal
    assert portal is not None
    found = portal.call(asyncio.wait_for, run(), 30)
    assert isinstance(found, tuple)
    return found


SAID: list[object] = []
"""The codes the requests of ``request`` were answered with, in order."""


def request(
    world: World, method: str, path: str, body: object = None, who: str = "super"
) -> Asks:
    async def go(client: httpx.AsyncClient) -> int:
        headers = {**world.people[who].headers, **FRONTEND}
        answer = await client.request(method, path, json=body, headers=headers)
        said = answer.json() if answer.content else None
        SAID.append(said.get("code") if isinstance(said, dict) else None)
        return answer.status_code

    return go


def paused(monkeypatch: pytest.MonkeyPatch, module: object, name: str) -> asyncio.Event:
    """``module.name`` (async) waits a while before it runs: the request that
    calls it holds its locks meanwhile; the event says it is there."""
    real = getattr(module, name)
    event = asyncio.Event()

    async def slow(*args: object, **kwargs: object) -> object:
        event.set()
        await asyncio.sleep(PAUSE_S)
        return await real(*args, **kwargs)

    monkeypatch.setattr(module, name, slow)
    return event


def test_probe_DM_235_a_connecting_box_holds_off_the_change(
    ops_world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2a, locks. A box connecting holds its token (``running_passport``):
    the deletion and the change of the repository answer 409
    ``server-connecting`` at once -- never a wait that would let the box make
    a server of the old repository; the box goes to its end (201); then the
    project has a server -- 409 ``project-has-servers``."""
    pid = project_of(ops_world, "a")
    for at, second in enumerate(
        (
            request(ops_world, "DELETE", f"{P}/{pid}", {"confirm": "a"}),
            request(
                ops_world, "PATCH", f"{P}/{pid}", {"repo": "git@github.com:o/b2.git"}
            ),
        )
    ):
        token = token_in(running(ops_world))
        text = RUNNING.replace(NAME, f"{NAME}-{at}")

        async def connects(
            client: httpx.AsyncClient, given: str = token, body: str = text
        ) -> int:
            answer = await client.post(
                RUNNING_PASSPORT,
                content=body.encode(),
                headers={TOKEN_HEADER: given, "Content-Type": "application/yaml"},
            )
            return answer.status_code

        held = paused(monkeypatch, connect_module, "secrets_key")
        SAID.clear()
        box, change = both(ops_world, connects, second, held)
        assert (box, change, SAID) == (201, 409, ["server-connecting"])
        monkeypatch.undo()
    said = ops_world.call("super", "DELETE", f"{P}/{pid}", {"confirm": "a"}, expect=409)
    assert isinstance(said, dict) and said["code"] == "project-has-servers"
    found = ops_world.call("super", "GET", f"{P}/{pid}")
    assert isinstance(found, dict) and found["repo"] == "git@github.com:o/a.git"


def test_probe_DM_235_an_invite_accepted_beside_the_deletion(
    ops_world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2a, locks. An invite accepted and the project deleted at once, both
    ways: no deadlock. The deletion first -- the invite is gone (404); the
    acceptance first -- its person goes with the project (204)."""
    for order in ("delete-first", "accept-first"):
        ops_world.project(f"race-{order}")
        pid = project_of(ops_world, f"race-{order}")
        token = ops_world.invite("super", f"race-{order}", [])
        accept = request(
            ops_world,
            "POST",
            "/api/v1/invites/accept",
            {"token": token},
            who="outsider",
        )
        delete_ = request(
            ops_world, "DELETE", f"{P}/{pid}", {"confirm": f"race-{order}"}
        )
        if order == "delete-first":
            held = paused(monkeypatch, projects_module, "_no_box_connecting")
            deleted, accepted = both(ops_world, delete_, accept, held)
            assert (deleted, accepted) == (204, 404)
        else:
            accepted, deleted = accepted_first(ops_world, token, accept, delete_)
            assert (accepted, deleted) == (201, 204)
            assert rows_of(ops_world, "memberships", pid) == 0
        monkeypatch.undo()


def accepted_first(
    world: World,
    token: str,
    accept: Asks,
    delete_: Asks,
) -> tuple[int, int]:
    """The acceptance holds the project's row first: a third connection holds
    the invite's row, so the acceptance -- the project's row taken, as it
    takes it first -- waits there; the deletion comes and waits for the
    project's row; the invite let go -- both end."""
    digest = hashlib.sha256(token.encode()).hexdigest()

    async def run() -> tuple[int, int]:
        engine = make_engine(world.url)
        transport = httpx.ASGITransport(app=world.client.app)
        try:
            async with (
                engine.connect() as gate,
                httpx.AsyncClient(
                    transport=transport, base_url="http://testserver"
                ) as client,
            ):
                await gate.begin()
                await gate.execute(
                    sql(
                        "SELECT id FROM invites "
                        f"WHERE token_hash = '{digest}' FOR UPDATE"
                    )
                )
                one = asyncio.create_task(accept(client))
                await asyncio.sleep(PAUSE_S)
                two = asyncio.create_task(delete_(client))
                await asyncio.sleep(PAUSE_S)
                await gate.rollback()
                return await one, await two
        finally:
            await engine.dispose()

    portal = world.client.portal
    assert portal is not None
    found = portal.call(asyncio.wait_for, run(), 30)
    assert isinstance(found, tuple)
    return found


def test_probe_DM_235_a_token_issued_beside_the_deletion(
    ops_world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2a, locks. A token of a running server issued and the project deleted
    at once, both ways: no deadlock. The deletion first -- the issue finds no
    project (404); the issue first -- its token goes with the project."""
    for order in ("delete-first", "issue-first"):
        ops_world.project(f"tok-{order}")
        pid = project_of(ops_world, f"tok-{order}")
        issue = request(ops_world, "POST", f"{P}/{pid}/servers/running")
        delete_ = request(
            ops_world, "DELETE", f"{P}/{pid}", {"confirm": f"tok-{order}"}
        )
        if order == "delete-first":
            held = paused(monkeypatch, projects_module, "_no_box_connecting")
            deleted, issued = both(ops_world, delete_, issue, held)
            assert (deleted, issued) == (204, 404)
        else:
            held = paused(monkeypatch, connect_module, "known")
            issued, deleted = both(ops_world, issue, delete_, held)
            assert (issued, deleted) == (201, 204)
            assert rows_of(ops_world, "registration_tokens", pid) == 0
        monkeypatch.undo()
