"""DM-406: a server reinstalled from the Panel -- on a clean system, or to the
box its product stands on -- stays the same server: its passport, secrets,
backups, history and accesses. Its box is let go at once (``box-unknown``
from then on), its commands not done canceled; one command; the new box
registers on the same row; one ``install`` of this registration -- with the
backup chosen, asked by whoever pressed -- or none, the product standing.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import uuid
from typing import cast

import httpx2

from app.agent.connect import RUNNING_PASSPORT_AGAIN, TOKEN_HEADER
from tests.conftest import API_HOST, execute, query_scalar
from tests.fake_box import FakeBox, header_line
from tests.ops import PASSPORT, OpsSide
from tests.people import World
from tests.test_add_server import token_of
from tests.test_agent import envelope
from tests.test_connect import TYPED, create, server_id
from tests.test_probe_dm_317 import token_in

NAME = "alpha-test-6"
API = "/api/v1/servers"
SAME = PASSPORT.format(name=NAME).replace(
    "stand-in-telegram-token-of-the-tests", TYPED["comms.TELEGRAM_BOT_TOKEN"]
)
"""The passport the box runs on -- the base's own, its secret the one typed."""
NEWER = SAME.replace("version: 7", "version: 18").replace(
    "keep_releases: 2", "keep_releases: 3"
)
"""The box's passport changed on the box, at a version above the base's."""
OLD_RUN = "2026-11-24T12:00:00Z-ab12"


def connected(
    world: World, side: OpsSide, name: str = NAME
) -> tuple[uuid.UUID, FakeBox]:
    """A server connected as any: its passport, its box registered and given
    its file -- ``install`` queued, asked by the superadmin."""
    made = create(world, PASSPORT.format(name=name))
    box = FakeBox(world.client, age_public=side.box_public)
    assert box.register(token_of(made)).status_code == 201
    got = box.send("GET", "/passport")
    assert got.status_code == 200, got.text
    return server_id(world, name), box


def reinstall(
    world: World,
    sid: uuid.UUID,
    kind: str = "clean",
    restore: str | None = None,
    who: str = "super",
    expect: int = 201,
) -> dict[str, object]:
    made = world.call(
        who,
        "POST",
        f"{API}/{sid}/reinstall",
        {"kind": kind, "restore": restore},
        expect=expect,
    )
    assert isinstance(made, dict)
    return made


def backup(world: World, sid: uuid.UUID, made_at: str, state: str = "complete") -> str:
    found = f"b-{uuid.uuid4().hex[:12]}"
    execute(
        world.url,
        "INSERT INTO backups (id, kind, server_id, project_id, made_at, manifest, "
        f"place, state, bytes) SELECT '{found}', 'server', id, project_id, "
        f"'{made_at}', '{{\"databases\": [], \"volumes\": []}}', 'x/{found}', "
        f"'{state}', 10 FROM servers WHERE id = '{sid}'",
    )
    return found


def beat(box: FakeBox, lock: list[str] | None = None) -> httpx2.Response:
    body = {
        "measured_at": "2026-12-25T12:00:00Z",
        "machine_version": "0.1.35",
        "lock_open_by": lock or [],
        "journals_without_verdict": [],
    }
    return box.send("POST", "/heartbeat", body)


def one(world: World, sql: str) -> object:
    return query_scalar(world.url, sql)


def installs(world: World, sid: uuid.UUID) -> list[dict[str, object]]:
    found = one(
        world,
        "SELECT coalesce(json_agg(json_build_object('id', id, 'state', state, "
        "'args', args, 'by', requested_by) ORDER BY requested_at), '[]') "
        f"FROM commands WHERE server_id = '{sid}' AND verb = 'install'",
    )
    assert isinstance(found, list)
    return cast("list[dict[str, object]]", found)


def send_again(world: World, token: str, text: str) -> httpx2.Response:
    """As the box's curl sends it (DM-317's way): no ``Origin``, the token in
    its header, the passport's YAML -- to the path of a server reinstalled."""
    client = world.client
    saved = dict(client.headers)
    client.headers.pop("Origin", None)
    try:
        answer: httpx2.Response = client.post(
            RUNNING_PASSPORT_AGAIN,
            content=text.encode(),
            headers={TOKEN_HEADER: token, "Content-Type": "application/yaml"},
        )
        return answer
    finally:
        client.headers.clear()
        client.headers.update(saved)


def said(answer: httpx2.Response) -> object:
    """The code of a refusal of the box's passport (DM-317's form)."""
    return answer.json()["error"]["message"]


def as_kept(world: World, sid: uuid.UUID) -> object:
    """What a refusal must leave as it was (FIX DM-406): the server's row,
    its passport and secrets, its box's state, its commands and tokens."""
    return one(
        world,
        "SELECT json_build_object("
        "'server', (SELECT row_to_json(s) FROM servers s WHERE s.id = x.id), "
        "'passport', (SELECT json_build_object('version', p.version, 'text', p.text) "
        "FROM passports p WHERE p.server_id = x.id), "
        "'secrets', (SELECT count(*) FROM passport_secrets WHERE server_id = x.id), "
        "'state', (SELECT count(*) FROM server_states WHERE server_id = x.id), "
        "'commands', (SELECT coalesce(json_agg(json_build_object('id', c.id, "
        "'state', c.state) ORDER BY c.id), '[]') FROM commands c "
        "WHERE c.server_id = x.id), "
        "'tokens', (SELECT coalesce(json_agg(json_build_object('id', t.id, "
        "'expires_at', t.expires_at, 'used_at', t.used_at) ORDER BY t.id), '[]') "
        "FROM registration_tokens t WHERE t.server_id = x.id)) "
        f"FROM servers x WHERE x.id = '{sid}'",
    )


def passport_version(world: World, sid: uuid.UUID) -> object:
    return one(world, f"SELECT version FROM passports WHERE server_id = '{sid}'")


def test_probe_DM_406_reinstall_keeps_the_server(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Its passport, secrets, backups, history and accesses stay; its box's
    facts and its state go -- it waits for its box, the backup chosen to
    restore. The pair: the new box registers on the same row."""
    sid, box = connected(ops_world, ops_side)
    assert beat(box).status_code == 204
    sent = box.send("POST", f"/runs/{OLD_RUN}/verdict", envelope(box, OLD_RUN))
    assert sent.status_code == 204, sent.text
    chosen = backup(ops_world, sid, "2026-12-24T03:00:00Z")
    kept = {
        "passport": f"SELECT version FROM passports WHERE server_id = '{sid}'",
        "secrets": f"SELECT count(*) FROM passport_secrets WHERE server_id = '{sid}'",
        "backups": f"SELECT count(*) FROM backups WHERE server_id = '{sid}' "
        "AND state = 'complete'",
        "runs": f"SELECT count(*) FROM runs WHERE server_id = '{sid}'",
        "verdicts": f"SELECT count(*) FROM verdicts WHERE server_id = '{sid}'",
        "accesses": "SELECT count(*) FROM memberships WHERE revoked_at IS NULL",
    }
    before = {name: one(ops_world, sql) for name, sql in kept.items()}
    assert before["secrets"] and before["runs"] == 1 and before["backups"] == 1
    reinstall(ops_world, sid, "clean", chosen, who="staff_a", expect=403)
    # a backup not whole (its files still coming): refused, nothing changed
    coming = backup(ops_world, sid, "2026-12-24T04:00:00Z", state="receiving")
    unchanged = as_kept(ops_world, sid)
    reinstall(ops_world, sid, "clean", coming, expect=422)
    # FIX DM-406: a whole backup of another server of the same project --
    # refused, nothing changed (the base read, not the answer alone)
    create(ops_world, PASSPORT.format(name="alpha-test-4"))
    foreign = backup(
        ops_world, server_id(ops_world, "alpha-test-4"), "2026-12-24T05:00:00Z"
    )
    reinstall(ops_world, sid, "clean", foreign, expect=422)
    assert as_kept(ops_world, sid) == unchanged
    assert (
        one(ops_world, f"SELECT box_id FROM servers WHERE id = '{sid}'") == box.box_id
    )
    made = reinstall(ops_world, sid, "clean", chosen)
    assert (made["state"], made["install"], made["running"]) == ("waiting", None, False)
    assert "PRIDEM_REGISTER_TOKEN=" in str(made["command"])
    assert {name: one(ops_world, sql) for name, sql in kept.items()} == before
    assert one(
        ops_world,
        "SELECT box_id IS NULL AND box_key_public IS NULL AND age_key_public IS NULL "
        f"AND registered_at IS NULL AND install_restore = '{chosen}' "
        f"AND NOT came_running FROM servers WHERE id = '{sid}'",
    )
    assert (
        one(ops_world, f"SELECT count(*) FROM server_states WHERE server_id = '{sid}'")
        == 0
    )
    state = ops_world.call("super", "GET", f"{API}/{sid}")
    assert isinstance(state, dict) and state["connected"] is False
    # the pair: the new box takes the same server
    new = FakeBox(ops_world.client, age_public=ops_side.box_public)
    registered = new.register(token_of(made))
    assert registered.status_code == 201, registered.text
    assert registered.json()["server_name"] == NAME
    assert new.box_id != box.box_id
    assert (
        one(ops_world, f"SELECT box_id FROM servers WHERE id = '{sid}'") == new.box_id
    )


def test_probe_DM_406_one_install_after_registration(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The old box's commands canceled -- taken and queued; once the new box
    registers, one ``install`` of this registration -- the backup chosen,
    asked by whoever pressed (not the first token's maker); the new box takes
    it first, again and again nothing more."""
    sid, box = connected(ops_world, ops_side)
    [first] = installs(ops_world, sid)
    taken = box.send("GET", "/commands/next")
    assert taken.status_code == 200 and taken.json()["id"] == first["id"]
    doctor = ops_world.call(
        "admin_a",
        "POST",
        f"{API}/{sid}/commands",
        {"verb": "doctor", "args": {}, "confirmed": True},
        expect=201,
    )
    assert isinstance(doctor, dict)
    chosen = backup(ops_world, sid, "2026-12-24T03:00:00Z")
    ops_world.staff("super", "a", "outsider", ["servers"])
    made = reinstall(ops_world, sid, "clean", chosen, who="outsider")
    states = one(
        ops_world,
        "SELECT json_object_agg(id, state) FROM commands "
        f"WHERE id IN ('{first['id']}', '{doctor['id']}')",
    )
    assert states == {first["id"]: "canceled", doctor["id"]: "canceled"}
    new = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert new.register(token_of(made)).status_code == 201
    for _ in range(2):  # connect_box on every GET passport
        assert new.send("GET", "/passport").status_code == 200
    found = installs(ops_world, sid)
    assert isinstance(found, list) and len(found) == 2
    later = found[1]
    assert later["state"] == "queued"
    assert later["args"] == {"restore": f"panel:{chosen}"}
    assert later["by"] == str(ops_world.people["outsider"].id)
    given = new.send("GET", "/commands/next")
    assert given.status_code == 200 and given.json()["id"] == later["id"]


def test_probe_DM_406_the_old_box_unknown(ops_world: World, ops_side: OpsSide) -> None:
    """The box let go hears ``box-unknown`` on every way -- its heartbeat, its
    next command, its run's events and verdict, its history -- and nothing of
    it is written for the server. The pair: the new box is heard."""
    sid, box = connected(ops_world, ops_side)
    assert beat(box).status_code == 204
    reinstall(ops_world, sid)
    runs = f"SELECT count(*) FROM runs WHERE server_id = '{sid}'"
    assert one(ops_world, runs) == 0
    asks = [
        beat(box),
        box.send("GET", "/commands/next"),
        box.send(
            "POST",
            f"/runs/{OLD_RUN}/events",
            {"from_seq": 1, "events": [header_line(OLD_RUN)]},
        ),
        box.send("POST", f"/runs/{OLD_RUN}/verdict", envelope(box, OLD_RUN)),
        box.send(
            "POST",
            "/history",
            {"envelopes": [envelope(box, OLD_RUN).model_dump(mode="json")]},
        ),
    ]
    for answer in asks:
        assert (answer.status_code, answer.json()) == (403, {"code": "box-unknown"})
    assert one(ops_world, runs) == 0
    assert (
        one(ops_world, f"SELECT count(*) FROM server_states WHERE server_id = '{sid}'")
        == 0
    )
    # the pair: the new box registered is heard
    made = ops_world.call("super", "POST", f"{API}/{sid}/connect", expect=201)
    assert isinstance(made, dict)
    new = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert new.register(token_of(made)).status_code == 201
    assert beat(new).status_code == 204


def test_probe_DM_406_product_stands_no_install(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The product standing: the box's passport -- the same server, the same
    product -- the base's as it is, or one version above both; the box
    registers on the same row and no ``install`` is queued. Another server's
    passport, or a token of a clean system on this way, is refused. The
    Panel's own server has this kind alone."""
    sid, _ = connected(ops_world, ops_side)
    assert len(installs(ops_world, sid)) == 1
    clean = reinstall(ops_world, sid, "clean")
    refused = send_again(ops_world, token_of(clean), SAME)
    assert (refused.status_code, said(refused)) == (409, "kind-mismatch")
    made = reinstall(ops_world, sid, "running")
    assert (made["state"], made["running"]) == ("waiting", True)
    assert RUNNING_PASSPORT_AGAIN in str(made["command"])
    token = token_in(made)
    # the base's own passport: kept as it is, no version up
    answer = send_again(ops_world, token, SAME)
    assert answer.status_code == 201, answer.text
    assert passport_version(ops_world, sid) == 7
    # changed on the box at 18: one above both
    answer = send_again(ops_world, token, NEWER)
    assert answer.status_code == 201, answer.text
    assert passport_version(ops_world, sid) == 19
    assert "keep_releases: 3" in str(
        one(ops_world, f"SELECT text FROM passports WHERE server_id = '{sid}'")
    )
    # the line run again: the same answer, nothing up
    assert send_again(ops_world, token, NEWER).status_code == 201
    assert passport_version(ops_world, sid) == 19
    other = send_again(ops_world, token, NEWER.replace(NAME, "alpha-test-5"))
    assert (other.status_code, said(other)) == (422, "server-mismatch")
    assert passport_version(ops_world, sid) == 19
    # FIX DM-406: the same name and role, another product -- refused by its
    # repository, nothing changed (the base read, not the answer alone)
    unchanged = as_kept(ops_world, sid)
    foreign = NEWER.replace("git@github.com:o/a.git", "git@github.com:o/b.git")
    assert foreign != NEWER
    answer = send_again(ops_world, token, foreign)
    assert (answer.status_code, said(answer)) == (422, "product-mismatch")
    assert as_kept(ops_world, sid) == unchanged
    new = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert new.register(token).status_code == 201
    for _ in range(2):
        assert new.send("GET", "/passport").status_code == 200
    assert len(installs(ops_world, sid)) == 1
    state = ops_world.call("super", "GET", f"{API}/{sid}/connect")
    assert isinstance(state, dict)
    assert (state["state"], state["install"], state["running"]) == (
        "registered",
        None,
        True,
    )
    # the Panel's own server: its domains hold the Panel's -- this kind alone
    own = PASSPORT.format(name="alpha-test-5").replace(
        "api-test.alpha.example", API_HOST
    )
    panel = create(ops_world, own)
    server = panel["server"]
    assert isinstance(server, dict)
    panel_id = uuid.UUID(server["id"])
    head = ops_world.call("super", "GET", f"{API}/{panel_id}")
    assert isinstance(head, dict) and head["panel"] is True
    reinstall(ops_world, panel_id, "clean", expect=409)
    reinstall(ops_world, panel_id, "running")
    mine = ops_world.call("super", "GET", f"{API}/{sid}")
    assert isinstance(mine, dict) and mine["panel"] is False


def test_probe_DM_406_again_before_registration(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Pressed again before a box registered: a new command, the old one
    spent; "a command again" of a server reinstalled with its product
    standing gives that kind's command."""
    sid, _ = connected(ops_world, ops_side)
    first = reinstall(ops_world, sid)
    second = reinstall(ops_world, sid)
    late = FakeBox(ops_world.client, age_public=ops_side.box_public)
    spent = late.register(token_of(first))
    assert (spent.status_code, spent.json()) == (410, {"code": "token-expired"})
    new = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert new.register(token_of(second)).status_code == 201
    running = reinstall(ops_world, sid, "running")
    again = ops_world.call("super", "POST", f"{API}/{sid}/connect", expect=201)
    assert isinstance(again, dict) and again["running"] is True
    assert RUNNING_PASSPORT_AGAIN in str(again["command"])
    old = send_again(ops_world, token_in(running), SAME)
    assert (old.status_code, said(old)) == (401, "token-expired")
    assert send_again(ops_world, token_in(again), SAME).status_code == 201


def test_probe_DM_406_the_connect_page_shows_this_install(
    ops_world: World, ops_side: OpsSide
) -> None:
    """While the server waits for its box: no ``install`` -- the old box's
    would lead the page to its old run; once registered: this
    registration's, not the first."""
    sid, box = connected(ops_world, ops_side)
    [first] = installs(ops_world, sid)
    path = f"{API}/{sid}/connect"
    state = ops_world.call("super", "GET", path)
    assert isinstance(state, dict) and state["install"] == first["id"]
    taken = box.send("GET", "/commands/next")
    assert taken.status_code == 200
    line = header_line(OLD_RUN, verb="install", command=str(first["id"]))
    sent = box.send(
        "POST", f"/runs/{OLD_RUN}/events", {"from_seq": 1, "events": [line]}
    )
    assert sent.status_code == 200, sent.text
    made = reinstall(ops_world, sid)
    state = ops_world.call("super", "GET", path)
    assert isinstance(state, dict)
    assert (state["state"], state["install"]) == ("waiting", None)
    new = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert new.register(token_of(made)).status_code == 201
    assert new.send("GET", "/passport").status_code == 200
    [_, later] = installs(ops_world, sid)
    state = ops_world.call("super", "GET", path)
    assert isinstance(state, dict)
    assert (state["state"], state["install"]) == ("registered", later["id"])


def test_probe_DM_406_a_run_of_the_box_let_go_is_abandoned(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A run of the old box with no end: ``silent`` while the server waits,
    ``abandoned`` once the new box registered -- it knows nothing of it. The
    pair: a run of the new box, begun after it registered, runs."""
    sid, box = connected(ops_world, ops_side)
    line = header_line(OLD_RUN)
    sent = box.send(
        "POST", f"/runs/{OLD_RUN}/events", {"from_seq": 1, "events": [line]}
    )
    assert sent.status_code == 200, sent.text
    assert beat(box, [OLD_RUN]).status_code == 204

    def status(run_id: str) -> object:
        found = ops_world.call("super", "GET", f"{API}/{sid}/runs/{run_id}")
        assert isinstance(found, dict)
        return found["status"]

    assert status(OLD_RUN) == "running"
    made = reinstall(ops_world, sid)
    assert status(OLD_RUN) == "silent"
    new = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert new.register(token_of(made)).status_code == 201
    assert beat(new).status_code == 204
    assert status(OLD_RUN) == "abandoned"
    fresh = "2099-01-01T00:00:00Z-cd34"
    line = {**header_line(fresh), "started": "2099-01-01T00:00:00Z"}
    sent = new.send("POST", f"/runs/{fresh}/events", {"from_seq": 1, "events": [line]})
    assert sent.status_code == 200, sent.text
    assert status(fresh) == "running"


def test_probe_DM_406_a_connected_server_keeps_its_one_install(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A server connected long ago, its ``install`` asked after it
    registered: its box's every GET passport queues no second one. The pair:
    an ``install`` asked before the box registered (an old box's) -- this
    registration gets its own."""
    sid, box = connected(ops_world, ops_side)
    [first] = installs(ops_world, sid)
    execute(
        ops_world.url,
        "UPDATE servers SET registered_at = now() - interval '30 days' "
        f"WHERE id = '{sid}'",
        "UPDATE commands SET requested_at = now() - interval '30 days' "
        f"+ interval '1 minute' WHERE id = '{first['id']}'",
    )
    for _ in range(2):
        assert box.send("GET", "/passport").status_code == 200
    assert len(installs(ops_world, sid)) == 1
    execute(
        ops_world.url,
        "UPDATE commands SET requested_at = now() - interval '31 days' "
        f"WHERE id = '{first['id']}'",
    )
    assert box.send("GET", "/passport").status_code == 200
    assert len(installs(ops_world, sid)) == 2
