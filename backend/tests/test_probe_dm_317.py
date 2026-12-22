"""DM-317: a server that runs already is connected to the Panel -- the Panel's
own among them -- without an install and without a file of the person's.

A token of the project and one command: its first half sends the passport the
box runs on (the machine's copy) with the token in a header read from stdin,
which makes the server -- came running, its passport at its own version, the
file's values its secrets; its second half is ``install.sh`` with the same
token, the box registers, and no ``install`` is queued. The Panel's age key
the box will render at its next update is the one the Panel runs on.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import asyncio
import os
import re
import stat
import subprocess
import uuid
from pathlib import Path

import httpx
import httpx2
import yaml
from pridem.stacks.routes import _paths
from pridem.stacks.schema import load_primer_yaml
from pridem.steps.passport import PASSPORT_COPY

from app.agent.connect import RUNNING_PASSPORT, TOKEN_HEADER, running_command_line
from app.config import Settings
from tests.conftest import API_HOST, FRONTEND, execute, query_scalar
from tests.failing import inner_app
from tests.fake_box import FakeBox
from tests.ops import PASSPORT, OpsSide
from tests.people import World, access_app, work
from tests.test_add_server import token_of
from tests.test_connect import TYPED, create, server_id

NAME = "alpha-test-9"
PROJECTS = "/api/v1/projects"
STAND_IN = "stand-in-telegram-token-of-the-tests"
RUNNING = PASSPORT.format(name=NAME).replace("version: 7", "version: 18")
"""The passport a running box sends: its own version (18, as the Panel's box
had it 15.12), every asked value its file's."""


def running(world: World, who: str = "super", expect: int = 201) -> dict[str, object]:
    path = f"{PROJECTS}/{world.projects['a']}/servers/running"
    made = world.call(who, "POST", path, expect=expect)
    assert isinstance(made, dict)
    return made


def token_in(made: dict[str, object]) -> str:
    """The token of a running server's command: the shell variable ``T``."""
    found = re.match(r"^ T=([A-Za-z0-9_-]+); ", str(made["command"]))
    assert found is not None, made["command"]
    return found.group(1)


def send(
    world: World, token: str | None, text: str, origin: bool = False
) -> httpx2.Response:
    """As the box's curl sends it: no ``Origin`` (a box is no browser), the
    token in its header, the passport's YAML as the body."""
    headers = {"Content-Type": "application/yaml"}
    if token is not None:
        headers[TOKEN_HEADER] = token
    if origin:
        headers.update(FRONTEND)
    client = world.client
    saved = dict(client.headers)
    client.headers.pop("Origin", None)
    try:
        # changed by DM-249: Starlette's TestClient runs on httpx2 once `mcp`
        # brings it -- its answer is httpx2's
        answer: httpx2.Response = client.post(
            RUNNING_PASSPORT, content=text.encode(), headers=headers
        )
        return answer
    finally:
        client.headers.clear()
        client.headers.update(saved)


def installs(world: World, server: uuid.UUID) -> object:
    return query_scalar(
        world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{server}' "
        "AND verb = 'install'",
    )


def box_file(box: FakeBox, side: OpsSide) -> dict[str, object]:
    """The passport the Panel gives the box, opened with the box's key."""
    got = box.send("GET", "/passport")
    assert got.status_code == 200, got.text
    opened = yaml.safe_load(side.opened(got.json()["passport"].encode(), side.box_key))
    assert isinstance(opened, dict)
    return opened


def test_probe_DM_317_a_running_box_connects_without_install(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The passport makes the server -- waiting for its box, came running;
    the box registers with the same token, takes its file, and no
    ``install`` is queued, ever. The pair: a server made by its passport's
    file in the same Panel gets its ``install`` (the queue works)."""
    made = running(ops_world)
    assert made["connection"] is None
    token = token_in(made)
    answer = send(ops_world, token, RUNNING)
    assert answer.status_code == 201, answer.text
    connection = answer.json()
    assert (connection["state"], connection["running"]) == ("waiting", True)
    server = server_id(ops_world, NAME)
    assert query_scalar(
        ops_world.url,
        f"SELECT came_running AND box_id IS NULL FROM servers WHERE id = '{server}'",
    )
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    registered = box.register(token)
    assert registered.status_code == 201, registered.text
    assert registered.json()["server_name"] == NAME
    box_file(box, ops_side)  # the file made for its key, as any box's
    box_file(box, ops_side)
    assert installs(ops_world, server) == 0
    state = ops_world.call("super", "GET", f"/api/v1/servers/{server}/connect")
    assert isinstance(state, dict)
    assert (state["state"], state["install"], state["running"]) == (
        "registered",
        None,
        True,
    )
    seen = ops_world.call(
        "super",
        "GET",
        f"{PROJECTS}/{ops_world.projects['a']}/servers/running/{made['token']}",
    )
    assert isinstance(seen, dict) and seen["connection"]["state"] == "registered"
    # the pair: a server of a passport's file gets its install
    other = create(ops_world, PASSPORT.format(name="alpha-test-8"))
    other_box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert other_box.register(token_of(other)).status_code == 201
    other_box.send("GET", "/passport")
    assert installs(ops_world, server_id(ops_world, "alpha-test-8")) == 1


def test_probe_DM_317_the_passport_comes_from_the_box_once(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Kept at the box's own version (the box refuses an older one), its
    values the file's -- the box gets them back; the line run again with the
    same passport is the same answer, one server; another passport with that
    token, or any once the box registered, is refused and changes nothing."""
    token = token_in(running(ops_world))
    first = send(ops_world, token, RUNNING)
    assert first.status_code == 201, first.text
    server = server_id(ops_world, NAME)
    version = f"SELECT version FROM passports WHERE server_id = '{server}'"
    assert query_scalar(ops_world.url, version) == 18
    again = send(ops_world, token, RUNNING)
    assert again.status_code == 201, again.text
    assert again.json() == first.json()
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 1
    other = RUNNING.replace("keep_releases: 2", "keep_releases: 3")
    refused = send(ops_world, token, other)
    assert refused.status_code == 409 and "token-used" in refused.text
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert box.register(token).status_code == 201
    opened = box_file(box, ops_side)
    assert opened["version"] == 18
    asked = opened["asked"]
    assert isinstance(asked, dict)
    assert asked["comms"]["TELEGRAM_BOT_TOKEN"] == STAND_IN
    after = send(ops_world, token, RUNNING)
    assert after.status_code == 409 and "token-used" in after.text
    assert query_scalar(ops_world.url, version) == 18
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 1


def _identity(side: OpsSide) -> str:
    """The Panel's age identity as a passport writes it: the key's line and
    its newline (a block ``|``), the file's comments not."""
    lines = side.places.age_key.read_text().splitlines()
    [key] = [line for line in lines if line.startswith("AGE-SECRET-KEY-")]
    return key + "\n"


def test_probe_DM_317_the_age_key_stays(ops_world: World, ops_side: OpsSide) -> None:
    """The owner's invariant: the transfer does not change the Panel's age key.
    The key of the base's secrets is the one before -- another server's
    secret still opens -- and the age key the box will render at its next
    update (``/run/panel/ops-age.key``) is, byte for byte, the identity the
    Panel runs on: the file's value, its newline kept."""
    before = create(ops_world, PASSPORT.format(name="alpha-test-8"))
    identity = _identity(ops_side)
    block = "".join(f"      {line}\n" for line in identity.splitlines())
    own = RUNNING.replace("asked:\n", f"asked:\n  a:\n    OPS_AGE_KEY: |\n{block}", 1)
    token = token_in(running(ops_world))
    answer = send(ops_world, token, own)
    assert answer.status_code == 201, answer.text
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert box.register(token).status_code == 201
    asked = box_file(box, ops_side)["asked"]
    assert isinstance(asked, dict)
    assert asked["a"]["OPS_AGE_KEY"] == identity
    # the secrets of the server made before open with the same key
    seen = ops_world.call(
        "super",
        "GET",
        f"/api/v1/servers/{before['server']['id']}/passport",  # type: ignore[index]
    )
    assert isinstance(seen, dict) and seen["state"] == "ready", seen
    assert TYPED["comms.TELEGRAM_BOT_TOKEN"] in str(seen)
    work(ops_world)


def test_probe_DM_317_the_machine_button_on_a_running_box(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A server that came running has the machine's "↑" as any server has it: the
    superadmin's button ``self-update``; the product's "↑" is its passport's
    ref and "Apply" -- ``update``, as any server's."""
    from tests.test_probe_dm_218 import keep_releases

    keep_releases()
    token = token_in(running(ops_world))
    assert send(ops_world, token, RUNNING).status_code == 201
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert box.register(token).status_code == 201
    server = server_id(ops_world, NAME)
    found = ops_world.call("super", "GET", f"/api/v1/servers/{server}/verbs")
    assert isinstance(found, list)
    verbs = {button["verb"] for button in found}
    assert {"self-update", "update"} <= verbs


COMMAND = (
    " T=tok-en_0123456789abcdefghij; printf 'X-Primer-Token: %s\\nContent-Type: "
    "application/yaml\\n' \"$T\" | curl -sS --fail-with-body -w '\\n' -H @- "
    "--data-binary @/opt/pridem/passport.yaml https://api.panel.example.test"
    "/connect/passport && curl -fsSLO https://github.com/inzoddwetrust/primer/"
    "releases/download/v9.9.9/install.sh && PRIDEM_REGISTER_TOKEN=$T "
    "PRIDEM_PANEL=https://api.panel.example.test bash install.sh"
)
"""The one command, written as bash gets it -- not by the code's template."""


STUB = """#!/usr/bin/env python3
import os, sys
here = os.environ["STUB_DIR"]
with open(os.path.join(here, "argv"), "a") as out:
    out.write("\\0".join(sys.argv) + "\\n")
if "--fail-with-body" in sys.argv:
    with open(os.path.join(here, "stdin"), "w") as out:
        out.write(sys.stdin.read())
elif "-fsSLO" in sys.argv:
    with open("install.sh", "w") as out:
        out.write('printf "%s\\\\0%s\\\\n" "$PRIDEM_REGISTER_TOKEN" "$PRIDEM_PANEL"'
                  ' > "$STUB_DIR/env"; printf "%s\\\\n" "$0 $*" >> "$STUB_DIR/argv"\\n')
"""


def test_probe_DM_317_one_line_and_no_token_in_argv(tmp_path: Path) -> None:
    """One line, as bash runs it (curl a stand-in that writes what it got):
    no process has the token among its arguments; curl reads it on stdin, in
    its header; the passport sent is the machine's copy; ``install.sh`` gets
    the token and the Panel in its environment. No ``sed``, no file edited."""
    settings = Settings.model_construct(domain_api=API_HOST)
    line = running_command_line("tok-en_0123456789abcdefghij", settings, "v9.9.9")
    assert line == COMMAND
    assert "\n" not in line and line.startswith(" ") and "sed" not in line
    assert "/" + str(PASSPORT_COPY) == "/opt/pridem/passport.yaml"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text(STUB)
    curl.chmod(curl.stat().st_mode | stat.S_IXUSR)
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_DIR": str(tmp_path),
        "HOME": str(tmp_path),
    }
    subprocess.run(["bash", "-c", line], cwd=work_dir, env=env, check=True)
    calls = (tmp_path / "argv").read_text().splitlines()
    assert len(calls) == 3  # curl, curl, then install.sh as bash ran it
    assert not any("tok-en_0123456789abcdefghij" in call for call in calls)
    assert "--data-binary\0@/opt/pridem/passport.yaml" in calls[0]
    assert (tmp_path / "stdin").read_text() == (
        "X-Primer-Token: tok-en_0123456789abcdefghij\nContent-Type: application/yaml\n"
    )
    assert (tmp_path / "env").read_text() == (
        "tok-en_0123456789abcdefghij\0https://api.panel.example.test\n"
    )


def test_a_token_of_a_running_server_is_the_servers_permission(
    ops_world: World,
) -> None:
    """Who connects servers takes it; a new one stops the project's last one
    not used yet; its state is the project's, never another's."""
    running(ops_world, who="staff_a", expect=403)
    first = running(ops_world)
    second = running(ops_world)
    assert send(ops_world, token_in(first), RUNNING).status_code == 401
    assert send(ops_world, token_in(second), RUNNING).status_code == 201
    ops_world.call(
        "super",
        "GET",
        f"{PROJECTS}/{ops_world.projects['b']}/servers/running/{second['token']}",
        expect=404,
    )
    ops_world.call(
        "staff_a",
        "GET",
        f"{PROJECTS}/{ops_world.projects['a']}/servers/running/{second['token']}",
        expect=403,
    )


def test_a_running_box_s_passport_refused_keeps_nothing(
    ops_world: World,
) -> None:
    """No token, an unknown one, a spent one; a passport the loader refuses,
    of another project's product, of a name the Panel has; an empty body --
    refused by a code, nothing kept, the token still good for the right one."""
    token = token_in(running(ops_world))
    said = {
        "no token": send(ops_world, None, RUNNING),
        "unknown": send(ops_world, "x" * 43, RUNNING),
        "empty": send(ops_world, token, ""),
        "loader": send(ops_world, token, RUNNING.replace("schema: 1", "schema: 9")),
        "product": send(ops_world, token, RUNNING.replace("o/a.git", "o/b.git")),
    }
    assert {k: v.status_code for k, v in said.items()} == {
        "no token": 401,
        "unknown": 401,
        "empty": 422,
        "loader": 422,
        "product": 422,
    }
    assert "token-missing" in said["no token"].text
    assert "product-mismatch" in said["product"].text
    create(ops_world, PASSPORT.format(name=NAME))
    taken = send(ops_world, token, RUNNING)
    assert taken.status_code == 422 and "name-taken" in taken.text
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 1
    good = send(ops_world, token, RUNNING.replace(NAME, "alpha-test-7"))
    assert good.status_code == 201, good.text


def test_a_running_box_s_passport_takes_no_origin(ops_world: World) -> None:
    """A box sends no ``Origin``: its path is out of ``/api/v1`` (the guard of
    DM-151) -- and the browser's frontend gets no more than a box."""
    from app.core.origin import guarded

    assert not guarded(RUNNING_PASSPORT)
    token = token_in(running(ops_world))
    assert send(ops_world, token, RUNNING, origin=True).status_code == 201


def test_a_token_of_no_server_registers_no_box(ops_world: World) -> None:
    """The box's passport makes its server first; a box with the token alone
    hears ``token-unknown`` and the token stays good."""
    token = token_in(running(ops_world))
    box = FakeBox(ops_world.client)
    refused = box.register(token)
    assert (refused.status_code, refused.json()) == (404, {"code": "token-unknown"})
    assert send(ops_world, token, RUNNING).status_code == 201
    assert FakeBox(ops_world.client).register(token).status_code == 201


def test_two_passports_of_one_token_at_once(
    migrated_db: str, redis_url: str, ops_world: World, ops_side: OpsSide
) -> None:
    """The line run twice at the same moment, five rounds: one server, both
    answered 201 or the second refused ``token-used`` -- never two servers,
    never a 500 (the token's row is locked first, as on ``register``)."""
    for round_ in range(5):
        token = token_in(running(ops_world))
        text = RUNNING.replace(NAME, f"alpha-race-{round_}")
        others = RUNNING.replace(NAME, f"alpha-race-{round_}").replace(
            "keep_releases: 2", "keep_releases: 3"
        )

        async def both(first: str, second: str, given: str = token) -> list[int]:
            served = access_app(
                migrated_db,
                redis_url,
                ops=(ops_side.url, ops_side.places),
                owner_age=ops_side.owner_public,
            )
            core = inner_app(served).state.core
            transport = httpx.ASGITransport(app=served)
            try:
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://t"
                ) as client:
                    answers = await asyncio.gather(
                        *(
                            client.post(
                                RUNNING_PASSPORT,
                                content=body.encode(),
                                headers={TOKEN_HEADER: given},
                            )
                            for body in (first, second)
                        )
                    )
            finally:
                await core.engine.dispose()
                await core.redis.aclose()
            return sorted(answer.status_code for answer in answers)

        same = asyncio.run(both(text, text))
        assert same == [201, 201], same
        count = f"SELECT count(*) FROM servers WHERE name = 'alpha-race-{round_}'"
        assert query_scalar(migrated_db, count) == 1
        token = token_in(running(ops_world))
        name = f"alpha-race-{round_}-b"
        mixed = asyncio.run(
            both(
                text.replace(f"alpha-race-{round_}", name),
                others.replace(f"alpha-race-{round_}", name),
                token,
            )
        )
        assert mixed == [201, 409], mixed
        assert (
            query_scalar(
                migrated_db, f"SELECT count(*) FROM servers WHERE name = '{name}'"
            )
            == 1
        )


def test_a_running_server_goes_down_and_up(migrated_db: str) -> None:
    """Migration 0011 goes down -- a token of no server is no token of the
    old form and goes, a token of a server stays -- and up again."""
    from alembic import command

    from tests.conftest import alembic_config

    project = "00000000-0000-0000-0000-0000000000a1"
    user = "00000000-0000-0000-0000-0000000000c1"
    server = "00000000-0000-0000-0000-0000000000b1"
    execute(
        migrated_db,
        "INSERT INTO projects (id, slug, name, kind, repo) VALUES "
        f"('{project}', 'p', 'P', 'product', 'git@github.com:o/p.git')",
        f"INSERT INTO users (id, telegram_id) VALUES ('{user}', 1)",
        "INSERT INTO servers (id, project_id, name, role, came_running) VALUES "
        f"('{server}', '{project}', 'runs', 'test', true)",
        "INSERT INTO registration_tokens (id, token_hash, project_id, created_by, "
        "expires_at, server_id) VALUES ('00000000-0000-0000-0000-0000000000e1', "
        f"'h1', '{project}', '{user}', now(), NULL), "
        "('00000000-0000-0000-0000-0000000000e2', "
        f"'h2', '{project}', '{user}', now(), '{server}')",
    )
    command.downgrade(alembic_config(), "0010")
    assert query_scalar(migrated_db, "SELECT count(*) FROM registration_tokens") == 1
    assert query_scalar(migrated_db, "SELECT count(*) FROM servers") == 1
    command.upgrade(alembic_config(), "head")
    assert (
        query_scalar(
            migrated_db, f"SELECT came_running FROM servers WHERE id = '{server}'"
        )
        is False
    )
    command.downgrade(alembic_config(), "0010")
    command.upgrade(alembic_config(), "head")


def test_history_has_its_own_limit() -> None:
    """A box registered with no cursor sends its whole history/ (twenty
    envelopes a request, each a verdict and its report): the exact address
    of ``history`` takes 16M, the rest of the route keeps its 1M. Read as the
    machine reads it (its loader, its render of a route's paths)."""
    primer = Path(__file__).parents[2] / "primer.yaml"
    product = load_primer_yaml(primer)
    assert product.host is not None
    api = product.host.routes["api"]
    assert api.max_body == "1M"
    located = {head: rest for head, *rest in _paths("api", api)}
    [head] = [h for h in located if h.endswith("/agent/v1/history")]
    assert head.split()[-2] == "="  # exact: the agent posts this address alone
    # (read timeout, buffering, max body): the machine's default read and
    # buffer, the limit its own
    assert located[head] == [None, True, "16M"]
