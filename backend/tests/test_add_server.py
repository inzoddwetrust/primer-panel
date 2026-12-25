"""A new server (DM-157; changed by DM-241): the command of a server waiting
for its box, what it says, and where a box it registers lands. The way of the
passport itself (check, store, the box's key, ``install``) -- test_connect.py.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import uuid

from tests.conftest import API_HOST, execute, query_scalar
from tests.fake_box import FakeBox
from tests.people import World
from tests.test_agent import waiting

API = "/api/v1/servers"


def issue(world: World, server: uuid.UUID, who: str = "super") -> dict[str, object]:
    made = world.call(who, "POST", f"{API}/{server}/connect", expect=201)
    assert isinstance(made, dict)
    return made


def token_of(made: dict[str, object]) -> str:
    return str(made["command"]).split("PRIDEM_REGISTER_TOKEN=")[1].split()[0]


def state(
    world: World, server: uuid.UUID, who: str = "super", expect: int = 200
) -> object:
    return world.call(who, "GET", f"{API}/{server}/connect", expect=expect)


def test_a_command_is_the_pinned_install_with_the_token_and_the_panel(
    world: World,
) -> None:
    """Changed by DM-241: one command, made by the Panel -- the pinned
    release's install.sh, the server's one-time token, the Panel's address.
    Changed by DM-312, by the dispatcher's word: the pin is v0.1.26. Changed by
    DM-323, by the dispatcher's word: the pin is v0.1.27. Changed by DM-325,
    by the dispatcher's word: the pin is v0.1.28. Changed by DM-326, by the
    dispatcher's word: the pin is v0.1.29. Changed by DM-338, by the
    dispatcher's word: the pin is v0.1.30. Changed by DM-344, by the
    dispatcher's word: the pin is v0.1.32. Changed by DM-375, by the
    dispatcher's word: the pin is v0.1.33. Changed by DM-377, by the
    dispatcher's word: the pin is v0.1.34. Changed by DM-394, by the
    dispatcher's word: the pin is v0.1.35. Changed by DM-406, by the
    dispatcher's word: the pin is v0.1.36."""
    server = waiting(world, "alpha-test-1")
    made = issue(world, server)
    token = token_of(made)
    assert len(token) >= 16
    assert made["command"] == (
        " curl -fsSLO https://github.com/inzoddwetrust/primer/releases/download/"
        f"v0.1.36/install.sh && PRIDEM_REGISTER_TOKEN={token} "
        f"PRIDEM_PANEL=https://{API_HOST} bash install.sh"
    )
    assert made["state"] == "waiting" and made["registered_at"] is None
    rows = query_scalar(
        world.url, "SELECT count(*) FROM audit WHERE action = 'server.connect'"
    )
    assert rows == 1
    assert (
        query_scalar(
            world.url,
            f"SELECT count(*) FROM audit WHERE details::text LIKE '%{token}%'",
        )
        == 0
    )


def test_probe_DM_157_registered_box_is_in_its_project_only(world: World) -> None:
    """A box registered by the token of a project's screen is a server of that
    project and of no other; the token is spent -- once, and in its hour.

    Changed by DM-157 FIX: the token's project was the last created. Two boxes
    now register by the tokens of two projects -- ``b``, in the middle of
    every order of the Panel's projects, and the service project ``s`` -- so
    no rule that sends every box to one project (the first, the last created,
    the least id) can put both where they belong.

    Changed by DM-229, by the dispatcher's word: names of the data are neutral.

    Changed by DM-241, by the dispatcher's word: a box registers to the server
    its passport made -- the token is of a server waiting for its box in its
    project; the claim is the same."""
    names = {"b": "alpha-dev", "s": "gamma-dev"}
    servers: dict[str, uuid.UUID] = {}
    tokens: dict[str, str] = {}
    for project, name in names.items():
        servers[project] = waiting(world, name, project)
        made = issue(world, servers[project])
        tokens[project] = token_of(made)
        before = state(world, servers[project])
        assert isinstance(before, dict) and before["state"] == "waiting"
        assert before["registered_at"] is None
        box = FakeBox(world.client)
        assert box.register(tokens[project]).status_code == 201
    for project, name in names.items():
        after = state(world, servers[project])
        assert isinstance(after, dict) and after["state"] == "registered"
        assert after["registered_at"] is not None
        where = query_scalar(
            world.url, f"SELECT project_id FROM servers WHERE name = '{name}'"
        )
        assert where == world.projects[project], (name, project)

    def seen(who: str) -> set[str]:
        rows = world.call(who, "GET", "/api/v1/servers", expect=200)
        assert isinstance(rows, list)
        return {str(row["name"]) for row in rows}

    assert seen("admin_b") == {"alpha-dev"}
    assert seen("admin_s") == {"gamma-dev"}
    assert seen("admin_a") == set()
    again = FakeBox(world.client).register(tokens["b"])
    assert (again.status_code, again.json()) == (410, {"code": "token-used"})
    late_server = waiting(world, "alpha-dev-3", "b")
    late = token_of(issue(world, late_server))
    execute(
        world.url,
        "UPDATE registration_tokens SET expires_at = now() - interval '1 second' "
        f"WHERE server_id = '{late_server}'",
    )
    gone = FakeBox(world.client).register(late)
    assert (gone.status_code, gone.json()) == (410, {"code": "token-expired"})


def test_a_command_again_spends_the_old_one(world: World) -> None:
    server = waiting(world, "alpha-test-1")
    first = token_of(issue(world, server))
    second = token_of(issue(world, server))
    old = FakeBox(world.client).register(first)
    assert (old.status_code, old.json()) == (410, {"code": "token-expired"})
    assert FakeBox(world.client).register(second).status_code == 201
    # a connected server gets no new command
    world.call("super", "POST", f"{API}/{server}/connect", expect=409)


def test_the_connection_of_a_server_is_its_project_s(world: World) -> None:
    server = waiting(world, "alpha-test-1", "a")
    state(world, server, who="admin_b", expect=404)
    world.call("admin_b", "POST", f"{API}/{server}/connect", expect=404)
    world.call("staff_a", "POST", f"{API}/{server}/connect", expect=403)  # no servers
    state(world, server, who="staff_a")  # a member reads it
    state(world, uuid.uuid4(), expect=404)


def test_a_server_waiting_for_its_box_takes_no_command_and_is_not_red(
    world: World,
) -> None:
    server = waiting(world, "alpha-test-1")
    world.call(
        "super",
        "POST",
        f"{API}/{server}/commands",
        {"verb": "doctor", "args": {}},
        expect=409,
    )
    rows = world.call("super", "GET", "/api/v1/servers", expect=200)
    assert isinstance(rows, list)
    [row] = [r for r in rows if r["name"] == "alpha-test-1"]
    assert row["connected"] is False and row["reasons"] == []


def test_a_token_takes_its_own_server_of_many_waiting(world: World) -> None:
    """Two servers wait for their boxes; the token of the second registers
    the second -- not the first waiting, not the last made."""
    first = waiting(world, "alpha-test-1", "a")
    second = waiting(world, "alpha-test-2", "b")
    token_of(issue(world, first))
    late = token_of(issue(world, second))
    box = FakeBox(world.client)
    assert box.register(late).status_code == 201
    assert (
        query_scalar(world.url, f"SELECT box_id FROM servers WHERE id = '{second}'")
        == box.box_id
    )
    assert (
        query_scalar(
            world.url, f"SELECT box_id IS NULL FROM servers WHERE id = '{first}'"
        )
        is True
    )
