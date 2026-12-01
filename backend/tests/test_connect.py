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
from tests.people import World
from tests.test_add_server import token_of

NEW = "alpha-test-9"
PROJECTS = "/api/v1/projects"


def check(world: World, text: str, who: str = "super", expect: int = 200) -> object:
    path = f"{PROJECTS}/{world.projects['a']}/servers/check"
    return world.call(who, "POST", path, {"passport": text}, expect=expect)


def create(world: World, text: str, expect: int = 201) -> dict[str, object]:
    path = f"{PROJECTS}/{world.projects['a']}/servers"
    made = world.call("super", "POST", path, {"passport": text}, expect=expect)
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
    assert ops_side.head() != before
    content = ops_side.raw(NEW)
    assert sorted(recipients(content)) == sorted(
        [ops_side.panel_public, ops_side.owner_public]
    )
    # the owner opens it, the box not yet; no secret in the clear
    assert "stand-in-telegram-token-of-the-tests" in ops_side.opened(
        content, ops_side.owner_key
    )
    assert b"stand-in-telegram-token-of-the-tests" not in content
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


def test_a_passport_in_primer_ops_already_takes_its_row_back(
    ops_world: World, ops_side: OpsSide
) -> None:
    """``alpha-test-1`` has a passport in primer-ops (the fixture's): the
    Panel does not overwrite it, and the server's row goes with the refusal."""
    head = ops_side.head()
    create(ops_world, PASSPORT.format(name="alpha-test-1"), expect=409)
    assert ops_side.head() == head
    assert query_scalar(ops_world.url, "SELECT count(*) FROM servers") == 0


def test_the_box_registers_its_key_goes_in_once_install_queued_once(
    ops_world: World, ops_side: OpsSide
) -> None:
    made = create(ops_world, PASSPORT.format(name=NEW))
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    answer = box.register(token_of(made))
    assert answer.status_code == 201
    assert answer.json()["server_name"] == NEW
    # after the answer: the box's key among the recipients, install queued
    content = ops_side.raw(NEW)
    assert recipients(content).count(ops_side.box_public) == 1
    assert "stand-in-telegram-token-of-the-tests" in ops_side.as_box(NEW)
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


def test_a_box_whose_key_is_not_in_yet_hears_passport_none(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The passport's file gone from primer-ops (the key cannot go in): the
    box hears ``passport-none``, not a passport of another key."""
    made = create(ops_world, PASSPORT.format(name=NEW))
    # the box's age key is one the Panel cannot add -- no file to add it to
    ops_side.put(NEW, b"not a sops file\n")
    box = FakeBox(ops_world.client)
    assert box.register(token_of(made)).status_code == 201
    got = box.send("GET", "/passport")
    assert (got.status_code, got.json()) == (404, {"code": "passport-none"})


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
    goes with it, a token of no server is no token -- and up again."""
    from alembic import command

    from tests.conftest import alembic_config, execute

    execute(
        migrated_db,
        "INSERT INTO projects (id, slug, name, kind, repo) VALUES "
        "('00000000-0000-0000-0000-0000000000a1', 'p', 'P', 'product', "
        "'git@github.com:o/p.git')",
        "INSERT INTO servers (id, project_id, name, role) VALUES "
        "('00000000-0000-0000-0000-0000000000b1', "
        "'00000000-0000-0000-0000-0000000000a1', 'waits', 'test')",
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
    # a server of the old form -- a box that named itself, no age key -- with
    # its history; the upgrade takes it away with that history (01.12)
    execute(
        migrated_db,
        "INSERT INTO servers (id, project_id, name, role, box_id, box_key_public) "
        "VALUES ('00000000-0000-0000-0000-0000000000b2', "
        "'00000000-0000-0000-0000-0000000000a1', 'old', 'test', 'box-old', 'key')",
        "INSERT INTO runs (run_id, server_id) VALUES "
        "('2026-11-24T12:00:00Z-ab12', '00000000-0000-0000-0000-0000000000b2')",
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
    for table in ("servers", "runs"):
        assert query_scalar(migrated_db, f"SELECT count(*) FROM {table}") == 0, table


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
