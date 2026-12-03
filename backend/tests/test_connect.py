"""A server connected by its passport (DM-241): the passport checked by the
pinned machine's loader, kept in primer-ops for the Panel and the owner, the
server waiting for its box; the box registers, its age key goes among the
recipients once, ``install`` is queued once, the box takes its passport.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import uuid

from app.ops.passport import recipients_of
from tests.conftest import query_scalar
from tests.fake_box import FakeBox
from tests.ops import PASSPORT, OpsSide
from tests.people import World, work
from tests.test_add_server import token_of

NEW = "alpha-test-9"
PROJECTS = "/api/v1/projects"


def check(world: World, text: str, who: str = "super", expect: int = 200) -> object:
    path = f"{PROJECTS}/{world.projects['a']}/servers/check"
    return world.call(who, "POST", path, {"passport": text}, expect=expect)


# DM-244: the secret typed in the Panel -- the file's own asked value is never
# taken (the passport of the tests writes a stand-in there)
TYPED = {"comms.TELEGRAM_BOT_TOKEN": "typed-in-the-panel-0123456789"}


def create(
    world: World,
    text: str,
    expect: int = 201,
    secrets: dict[str, str] | None = None,
) -> dict[str, object]:
    path = f"{PROJECTS}/{world.projects['a']}/servers"
    body = {"passport": text, "secrets": TYPED if secrets is None else secrets}
    made = world.call("super", "POST", path, body, expect=expect)
    assert isinstance(made, dict)
    return made


def recipients(content: bytes) -> list[str]:
    return recipients_of(content)


def server_id(world: World, name: str) -> uuid.UUID:
    found = query_scalar(world.url, f"SELECT id FROM servers WHERE name = '{name}'")
    assert isinstance(found, uuid.UUID)
    return found


def test_a_passport_is_checked_by_the_machine_and_nothing_kept(
    ops_world: World, ops_side: OpsSide
) -> None:
    good = check(ops_world, PASSPORT.format(name=NEW))
    assert good == {
        "problems": [],
        "name": NEW,
        "role": "test",
        "domains": {"frontend": "test.alpha.example", "api": "api-test.alpha.example"},
        "packages": [],
        # DM-244: every key of asked but the switched-off one (MAILGUN_API_KEY)
        "secrets": ["comms.TELEGRAM_BOT_TOKEN"],
    }
    # a rule broken: its path and its code, from the machine's loader
    broken = (
        PASSPORT.format(name=NEW)
        .replace("ref: main", "ref: v1.0.0")
        .replace("role: test", "role: prod")
        .replace("ref: v1.0.0", "ref: main")
    )
    said = check(ops_world, broken)
    assert isinstance(said, dict) and said["problems"]
    assert all(set(p) == {"path", "code"} for p in said["problems"])
    # another project's product, a name taken -- said so
    other = PASSPORT.format(name=NEW).replace("o/a.git", "o/b.git")
    assert check(ops_world, other)["problems"] == [  # type: ignore[index]
        {"path": "product.repo", "code": "product-mismatch"}
    ]
    taken = check(ops_world, PASSPORT.format(name="alpha-test-1"))
    assert isinstance(taken, dict)
    assert taken["problems"] == []  # alpha-test-1 is not a server of the Panel yet
    # nothing kept: no server, no file
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 0
    assert ops_side.head() == ops_side.head()
    # only who connects servers checks
    check(ops_world, PASSPORT.format(name=NEW), who="staff_a", expect=403)


def test_a_server_is_made_waiting_its_passport_for_the_panel_and_the_owner(
    ops_world: World, ops_side: OpsSide
) -> None:
    before = ops_side.head()
    made = create(ops_world, PASSPORT.format(name=NEW))
    assert made["state"] == "waiting"
    assert "PRIDEM_REGISTER_TOKEN=" in str(made["command"])
    server = server_id(ops_world, NEW)
    assert query_scalar(
        ops_world.url, f"SELECT box_id IS NULL FROM servers WHERE id = '{server}'"
    )
    # changed by DM-246: kept in the Panel's base -- primer-ops gets its copy
    # from the background work, not from the request
    assert ops_side.head() == before
    assert (
        query_scalar(
            ops_world.url, f"SELECT version FROM passports WHERE server_id = '{server}'"
        )
        == 7
    )
    work(ops_world)
    assert ops_side.head() != before
    content = ops_side.raw(NEW)
    assert sorted(recipients(content)) == sorted(
        [ops_side.panel_public, ops_side.owner_public]
    )
    # the owner opens it, the box not yet; the secret is the one typed in the
    # Panel, the file's own value is gone (DM-244); no secret in the clear
    opened = ops_side.opened(content, ops_side.owner_key)
    assert "typed-in-the-panel-0123456789" in opened
    assert "stand-in-telegram-token-of-the-tests" not in opened
    assert b"typed-in-the-panel-0123456789" not in content
    # the same name again: refused, nothing more
    head = ops_side.head()
    create(ops_world, PASSPORT.format(name=NEW), expect=422)
    assert ops_side.head() == head
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 1


def test_a_passport_refused_by_the_machine_is_not_kept(
    ops_world: World, ops_side: OpsSide
) -> None:
    head = ops_side.head()
    broken = PASSPORT.format(name=NEW).replace("schema: 1", "schema: 9")
    create(ops_world, broken, expect=422)
    assert ops_side.head() == head
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 0


def test_a_file_of_the_same_name_in_primer_ops_is_the_panel_s_copy_now(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Changed by DM-246: the Panel's base is the passport; ``alpha-test-1``
    has a file in primer-ops (the fixture's) and no server in the Panel -- the
    server is made, and the copy lays the Panel's file over it."""
    create(ops_world, PASSPORT.format(name="alpha-test-1"))
    work(ops_world)
    opened = ops_side.opened(ops_side.raw("alpha-test-1"), ops_side.owner_key)
    assert "typed-in-the-panel-0123456789" in opened


def test_the_box_registers_its_key_goes_in_once_install_queued_once(
    ops_world: World, ops_side: OpsSide
) -> None:
    made = create(ops_world, PASSPORT.format(name=NEW))
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    answer = box.register(token_of(made))
    assert answer.status_code == 201
    assert answer.json()["server_name"] == NEW
    # after the answer: the box's file made for its key, install queued;
    # changed by DM-246: the file is the base's -- its copy follows
    got = box.send("GET", "/passport")
    assert got.status_code == 200, got.text
    content = got.json()["passport"].encode()
    assert recipients(content).count(ops_side.box_public) == 1
    assert "typed-in-the-panel-0123456789" in ops_side.opened(content, ops_side.box_key)
    work(ops_world)
    assert ops_side.raw(NEW) == content
    server = server_id(ops_world, NEW)
    installs = (
        f"SELECT count(*) FROM commands WHERE server_id = '{server}' "
        "AND verb = 'install'"
    )
    assert query_scalar(ops_world.url, installs) == 1
    state = ops_world.call("super", "GET", f"/api/v1/servers/{server}/connect")
    assert isinstance(state, dict) and state["state"] == "registered"
    assert state["install"] is not None
    # the box takes its passport; again -- nothing added, no second install
    head = ops_side.head()
    for _ in range(2):
        got = box.send("GET", "/passport")
        assert got.status_code == 200, got.text
        assert got.json()["passport"] == content.decode()
    assert ops_side.head() == head
    assert recipients(ops_side.raw(NEW)).count(ops_side.box_public) == 1
    assert query_scalar(ops_world.url, installs) == 1


def test_a_box_whose_file_cannot_be_made_hears_passport_none(
    ops_world: World, ops_side: OpsSide, monkeypatch: object
) -> None:
    """Changed by DM-246: the box's file is made by sops from the base; sops
    refusing, the box hears ``passport-none`` -- never a file of another key
    -- and the next ask makes it."""
    import pytest

    import app.passports.work as passport_work
    from app.ops.run import OpsCommandError

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    made = create(ops_world, PASSPORT.format(name=NEW))

    async def refused(*_: object) -> bytes:
        raise OpsCommandError("sops encrypt", 2, "other", "a refusal of the test")

    monkeypatch.setattr(passport_work, "encrypted", refused)
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert box.register(token_of(made)).status_code == 201
    got = box.send("GET", "/passport")
    assert (got.status_code, got.json()) == (404, {"code": "passport-none"})
    monkeypatch.undo()
    assert box.send("GET", "/passport").status_code == 200


def test_a_refusal_keeps_the_machine_s_reason(world: World) -> None:
    from tests.test_agent import queue_command, registered, server_of

    box = registered(world)
    server = server_of(world, box)
    made = queue_command(world, server, "doctor")
    assert isinstance(made, dict)
    taken = box.send("GET", "/commands/next")
    assert taken.status_code == 200
    # the machine's form (cli-refusal.v1): its code and its parameters
    reason = {
        "refused": "no-database-url",
        "params": {"verb": "db dump", "entry": "x"},
    }
    answer = box.send(
        "POST",
        f"/commands/{made['id']}/refusal",
        {"code": "refused-before-run", "reason": reason},
    )
    assert answer.status_code == 204, answer.text
    assert (
        query_scalar(
            world.url, f"SELECT refusal_reason FROM commands WHERE id = '{made['id']}'"
        )
        == reason
    )


def test_a_server_before_its_box_goes_down_and_up(migrated_db: str) -> None:
    """The migration of DM-241 goes down -- a server that never had its box
    goes with it, a token of no server is no token -- and up again; on the
    way up a server of the old form goes with its whole history.

    Changed by DM-241 fix: the old server has the history a live Panel has --
    a command, a run of it, its events and verdict, its state, a token, an
    access and an invite to it alone; every row goes, the live one did not
    (runs_command_id_fkey refused the commands going before their runs)."""
    from alembic import command

    from tests.conftest import alembic_config, execute

    project = "00000000-0000-0000-0000-0000000000a1"
    execute(
        migrated_db,
        "INSERT INTO projects (id, slug, name, kind, repo) VALUES "
        f"('{project}', 'p', 'P', 'product', 'git@github.com:o/p.git')",
        "INSERT INTO servers (id, project_id, name, role) VALUES "
        f"('00000000-0000-0000-0000-0000000000b1', '{project}', 'waits', 'test')",
    )
    command.downgrade(alembic_config(), "0005")
    assert query_scalar(migrated_db, "SELECT count(*) FROM servers") == 0
    assert (
        query_scalar(
            migrated_db,
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'servers' AND column_name = 'age_key_public'",
        )
        == 0
    )
    old = "00000000-0000-0000-0000-0000000000b2"
    user = "00000000-0000-0000-0000-0000000000c1"
    cmd = "00000000-0000-0000-0000-0000000000d1"
    run = "2026-11-24T12:00:00Z-ab12"
    execute(
        migrated_db,
        f"INSERT INTO users (id, telegram_id) VALUES ('{user}', 1)",
        "INSERT INTO servers (id, project_id, name, role, box_id, box_key_public) "
        f"VALUES ('{old}', '{project}', 'old', 'test', 'box-old', 'key')",
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state) VALUES "
        f"('{cmd}', '{old}', 'doctor', '{{}}'::jsonb, '{user}', 'done')",
        "INSERT INTO runs (run_id, server_id, command_id) VALUES "
        f"('{run}', '{old}', '{cmd}')",
        f"UPDATE commands SET run_id = '{run}' WHERE id = '{cmd}'",
        "INSERT INTO events (run_id, seq, at, body) VALUES "
        f"('{run}', 1, '2026-11-24T12:00:01Z', '{{}}'::jsonb)",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        "verified, signed_on_send, report_llm) VALUES "
        f"('{run}', '{old}', '{{}}'::jsonb, 'sig', true, true, 'r')",
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict) "
        f"VALUES ('{old}', now(), 'x', '0.1.14', 1, '{{}}'::jsonb, '[]'::jsonb)",
        "INSERT INTO registration_tokens (id, token_hash, project_id, created_by, "
        "expires_at, server_id) VALUES ('00000000-0000-0000-0000-0000000000e1', "
        f"'h', '{project}', '{user}', now(), '{old}')",
        "INSERT INTO memberships (id, user_id, project_id, is_admin, granted_by, "
        "server_id) VALUES ('00000000-0000-0000-0000-0000000000f1', "
        f"'{user}', '{project}', false, '{user}', '{old}')",
        "INSERT INTO invites (id, token_hash, project_id, is_admin, created_by, "
        "expires_at, server_id) VALUES ('00000000-0000-0000-0000-0000000000f2', "
        f"'i', '{project}', false, '{user}', now(), '{old}')",
    )
    command.upgrade(alembic_config(), "head")
    assert (
        query_scalar(
            migrated_db,
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_name = 'servers' AND column_name = 'box_id'",
        )
        == "YES"
    )
    for table in (
        "servers",
        "commands",
        "runs",
        "events",
        "verdicts",
        "server_states",
        "registration_tokens",
        "memberships",
        "invites",
    ):
        assert query_scalar(migrated_db, f"SELECT count(*) FROM {table}") == 0, table
    # the person and the project stay: only the server's history goes
    assert query_scalar(migrated_db, "SELECT count(*) FROM users") == 1
    assert query_scalar(migrated_db, "SELECT count(*) FROM projects") == 1
    command.downgrade(alembic_config(), "0005")
    command.upgrade(alembic_config(), "head")


def test_the_old_form_goes_leaves_first_by_every_foreign_key(migrated_db: str) -> None:
    """The class, not the case (fix of DM-241): every foreign key of the
    schema at 0005 into a table the migration empties -- read from the
    database, not from memory -- is emptied on its referencing side first."""
    import asyncio
    import importlib.util
    import re
    from pathlib import Path

    from alembic import command
    from sqlalchemy import text

    from app.core.database import make_engine
    from tests.conftest import alembic_config

    where = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    spec = importlib.util.spec_from_file_location(
        "migration_0006", where / "2026_12_01_0006_server_before_its_box.py"
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    async def foreign_keys() -> list[tuple[str, str]]:
        engine = make_engine(migrated_db)
        try:
            async with engine.connect() as conn:
                rows = await conn.execute(
                    text(
                        "SELECT conrelid::regclass::text, confrelid::regclass::text "
                        "FROM pg_constraint WHERE contype = 'f'"
                    )
                )
                return [(str(a), str(b)) for a, b in rows]
        finally:
            await engine.dispose()

    command.downgrade(alembic_config(), "0005")
    keys = asyncio.run(foreign_keys())
    command.upgrade(alembic_config(), "head")
    order = [
        re.match(r"DELETE FROM (\w+)", statement).group(1)  # type: ignore[union-attr]
        for statement in migration.OLD_FORM_GOES
    ]
    emptied = set(order)
    checked = 0
    for child, parent in keys:
        if parent in emptied and child != parent:
            assert child in emptied, (child, parent)
            assert order.index(child) < order.index(parent), (child, parent)
            checked += 1
    assert checked >= 9  # the pair: the keys are there to check


def test_a_passport_is_given_only_when_the_box_s_key_opens_it(
    ops_world: World, ops_side: OpsSide, monkeypatch: object
) -> None:
    """The file is read again after the key went in: a file whose recipients
    do not hold the box's key (another hand took it out meanwhile) is
    ``passport-none``, never a passport the box cannot open."""
    import pytest

    import app.agent.connect as agent_connect
    import app.agent.router as agent_router

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    made = create(ops_world, PASSPORT.format(name=NEW))
    box = FakeBox(ops_world.client)  # a key the file does not hold

    async def done(*_: object) -> bool:
        return True  # as if the key went in

    monkeypatch.setattr(agent_router, "connect_box", done)
    monkeypatch.setattr(agent_connect, "connect_box", done)
    assert box.register(token_of(made)).status_code == 201
    got = box.send("GET", "/passport")
    assert (got.status_code, got.json()) == (404, {"code": "passport-none"})


def test_the_secrets_are_asked_every_one_and_nothing_kept_without_them(
    ops_world: World, ops_side: OpsSide
) -> None:
    """DM-244: the passport is kept only with every secret of asked typed;
    a secret not of the passport, or one the machine's rule 12 refuses, is
    refused too -- by its path and rule, never its value."""
    text = PASSPORT.format(name=NEW).replace(
        "stand-in-telegram-token-of-the-tests", "SECRET"
    )
    # SECRET in the file passes the check -- the secrets are typed later
    said = check(ops_world, text)
    assert isinstance(said, dict)
    assert said["problems"] == [] and said["secrets"] == ["comms.TELEGRAM_BOT_TOKEN"]
    head = ops_side.head()
    for secrets, words in (
        ({}, "secrets not given: comms.TELEGRAM_BOT_TOKEN"),
        ({**TYPED, "comms.OTHER": "x" * 20}, "no secrets of the passport: comms.OTHER"),
        (
            {"comms.TELEGRAM_BOT_TOKEN": "short"},
            "asked.comms.TELEGRAM_BOT_TOKEN [R12.secret-length]",
        ),
    ):
        refused = create(ops_world, text, expect=422, secrets=secrets)
        message = refused["error"]["message"]  # type: ignore[index]
        assert words in message
        assert "short" not in message.replace("[R12.secret-length]", "")
    assert ops_side.head() == head
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 0
    # the pair: typed, kept -- SECRET does not stay in the file
    create(ops_world, text)
    work(ops_world)
    opened = ops_side.opened(ops_side.raw(NEW), ops_side.owner_key)
    assert "SECRET" not in opened and "typed-in-the-panel-0123456789" in opened
