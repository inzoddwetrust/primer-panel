"""A server's role changed and a server removed (DM-252).

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import asyncio
import uuid

from pridem.protocol import VerdictEnvelope, verdict_bytes
from pridem.report.schema import Verdict
from sqlalchemy import text

from app.agent.manage import _GOES
from app.core.database import make_engine
from tests.conftest import query_scalar
from tests.fake_box import RUN_ID, FakeBox, verdict
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World, work
from tests.test_agent import registered, server_of
from tests.test_passport import passer, read, server

API = "/api/v1/servers"


def role(
    world: World, sid: object, to: str, base: int, who: str = "super", expect: int = 200
) -> object:
    return world.call(
        who, "POST", f"{API}/{sid}/role", {"role": to, "base": base}, expect=expect
    )


def remove(
    world: World, sid: object, how: str, who: str = "super", expect: int = 200
) -> object:
    return world.call(
        who, "DELETE", f"{API}/{sid}", {"how": how, "confirmed": True}, expect=expect
    )


# --- the role ---------------------------------------------------------------------


def test_the_role_is_the_owner_s_and_the_machine_s_rules_decide(
    ops_world: World, ops_side: OpsSide
) -> None:
    sid = server(ops_world, age=ops_side.box_public)
    role(ops_world, sid, "prod", 7, who=passer(ops_world), expect=403)
    # on prod product.ref is a release tag: refused by the machine's rule
    refused = role(ops_world, sid, "prod", 7, expect=422)
    assert "R4." in refused["error"]["message"]  # type: ignore[index]
    assert read(ops_world, sid)["version"] == 7
    # the same role -- refused; a stale version -- 409
    role(ops_world, sid, "test", 7, expect=422)
    role(ops_world, sid, "prod", 6, expect=409)


def test_a_prod_server_becomes_test_with_its_tag(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Prod -> test with a release tag (changed by DM-252: the machine's DM-248
    -- a test box takes any ref): the role changes, the tag stays."""
    prod = (
        PASSPORT.format(name=SERVER)
        .replace("role: test", "role: prod")
        .replace("ref: main", "ref: v1.0.0")
    )
    ops_side.put(SERVER, ops_side.encrypt(prod))
    sid = server(ops_world, role="prod", age=ops_side.box_public)
    assert role(ops_world, sid, "test", 7) == {"role": "test", "version": 8}
    owned = f"SELECT role FROM servers WHERE id = '{sid}'"
    assert query_scalar(ops_world.url, owned) == "test"
    work(ops_world)
    assert "ref: v1.0.0" in ops_side.as_box(SERVER)


def test_a_role_from_test_to_prod_with_a_tag_goes(
    ops_world: World, ops_side: OpsSide
) -> None:
    tagged = PASSPORT.format(name=SERVER).replace("ref: main", "ref: v1.0.0")
    ops_side.put(SERVER, ops_side.encrypt(tagged))
    sid = server(ops_world, age=ops_side.box_public)
    assert read(ops_world, sid)["state"] in {"ready", "invalid"}
    made = role(ops_world, sid, "prod", 7)
    assert made == {"role": "prod", "version": 8}
    assert (
        query_scalar(ops_world.url, f"SELECT role FROM servers WHERE id = '{sid}'")
        == "prod"
    )
    work(ops_world)
    assert "role: prod" in ops_side.as_box(SERVER)
    assert (
        query_scalar(
            ops_world.url,
            "SELECT details->>'from' || '>' || (details->>'to') FROM audit "
            "WHERE action = 'server.role'",
        )
        == "test>prod"
    )


# --- the removal ------------------------------------------------------------------


def test_a_removal_only_from_the_panel_takes_the_history_keeps_the_audit(
    ops_world: World, ops_side: OpsSide
) -> None:
    sid = server(ops_world, age=ops_side.box_public)
    head = ops_side.head()
    remove(ops_world, sid, "panel", who="staff_a", expect=403)
    ops_world.call("super", "DELETE", f"{API}/{sid}", {"how": "panel"}, expect=409)
    assert remove(ops_world, sid, "panel") == {"removed": True, "command": None}
    for table in ("servers", "passports"):
        assert query_scalar(ops_world.url, f"SELECT count(*) FROM {table}") == 0, table
    # changed by DM-310 (the owner's word 14.12): the secrets outlive their
    # server -- kept, of no server, offered to a new server of the project
    kept = "SELECT count(*) FROM passport_secrets WHERE server_id IS NULL"
    assert query_scalar(ops_world.url, kept) == 1
    assert (
        query_scalar(
            ops_world.url, "SELECT count(*) FROM audit WHERE action = 'server.remove'"
        )
        == 1
    )
    assert ops_side.head() == head  # the copy in GitHub stays its history
    # the name is free: the same passport makes the server again
    again = server(ops_world, age=ops_side.box_public)
    assert read(ops_world, again)["state"] == "ready"
    remove(ops_world, uuid.uuid4(), "panel", expect=404)


def test_a_box_removed_from_the_panel_is_unknown(world: World) -> None:
    box = registered(world)
    sid = server_of(world, box)
    remove(world, sid, "panel")
    answer = box.send("POST", "/heartbeat", {})
    assert answer.status_code == 403 and answer.json() == {"code": "box-unknown"}


def _verdict_of(
    box: FakeBox, command: str, result: str, good: bool = True, verb: str = "destroy"
) -> VerdictEnvelope:
    raw = verdict(RUN_ID, command)
    raw["verb"] = verb
    raw["result"] = result
    raw["exit_code"] = 0 if result == "green" else 1
    signed = verdict_bytes(raw) if good else verdict_bytes(raw) + b" "
    return VerdictEnvelope(
        verdict=Verdict.model_validate(raw),
        signature=box.sign(signed),
        report_llm="a report",
        signed_on_send=False,
    )


def test_destroy_first_then_the_panel_removes_by_the_green_verdict(
    world: World,
) -> None:
    box = registered(world)
    sid = server_of(world, box)
    made = remove(world, sid, "destroy")
    assert isinstance(made, dict) and made["removed"] is False
    command = made["command"]
    assert (command["verb"], command["args"]) == (
        "destroy",
        {"all": True, "confirm": "alpha-test-1"},
    )
    taken = box.send("GET", "/commands/next")
    assert taken.json()["id"] == command["id"]
    # red: the server stays
    red = _verdict_of(box, command["id"], "red")
    assert box.send("POST", f"/runs/{RUN_ID}/verdict", red).status_code == 204
    assert (
        query_scalar(world.url, f"SELECT count(*) FROM servers WHERE id = '{sid}'") == 1
    )


def test_a_green_verdict_of_the_waited_destroy_removes_the_server(world: World) -> None:
    box = registered(world)
    sid = server_of(world, box)
    made = remove(world, sid, "destroy")
    assert isinstance(made, dict)
    command = made["command"]["id"]
    box.send("GET", "/commands/next")
    # unverified -- stays; another command's green -- stays
    bad = _verdict_of(box, command, "green", good=False)
    assert box.send("POST", f"/runs/{RUN_ID}/verdict", bad).status_code == 204
    assert (
        query_scalar(world.url, f"SELECT count(*) FROM servers WHERE id = '{sid}'") == 1
    )


def test_the_green_verified_verdict_removes(world: World) -> None:
    box = registered(world)
    sid = server_of(world, box)
    made = remove(world, sid, "destroy")
    assert isinstance(made, dict)
    command = made["command"]["id"]
    box.send("GET", "/commands/next")
    green = _verdict_of(box, command, "green")
    assert box.send("POST", f"/runs/{RUN_ID}/verdict", green).status_code == 204
    assert (
        query_scalar(world.url, f"SELECT count(*) FROM servers WHERE id = '{sid}'") == 0
    )
    assert query_scalar(world.url, "SELECT count(*) FROM runs") == 0
    assert (
        query_scalar(
            world.url,
            "SELECT details->>'how' FROM audit WHERE action = 'server.remove'",
        )
        == "destroy"
    )


def test_the_removal_goes_leaves_first_by_every_foreign_key(migrated_db: str) -> None:
    """Every foreign key of the schema into a table the removal empties --
    read from the database -- is emptied on its referencing side first, or
    goes by its CASCADE."""
    import re

    async def keys() -> list[tuple[str, str, str]]:
        engine = make_engine(migrated_db)
        try:
            async with engine.connect() as conn:
                rows = await conn.execute(
                    text(
                        "SELECT conrelid::regclass::text, confrelid::regclass::text, "
                        "confdeltype::text FROM pg_constraint WHERE contype = 'f'"
                    )
                )
                return [(str(a), str(b), str(c)) for a, b, c in rows]
        finally:
            await engine.dispose()

    order = [re.match(r"DELETE FROM (\w+)", s).group(1) for s in _GOES]  # type: ignore[union-attr]
    emptied = set(order)
    checked = 0
    for child, parent, on_delete in asyncio.run(keys()):
        if parent in emptied and child != parent:
            # CASCADE; changed by DM-310: SET NULL -- the secrets outlive
            # their server
            if on_delete in ("c", "n"):
                continue
            assert child in emptied, (child, parent)
            assert order.index(child) < order.index(parent), (child, parent)
            checked += 1
    assert checked >= 9


def test_a_green_verdict_of_another_command_removes_nothing(world: World) -> None:
    """The removal waits for its own destroy --all: a green verdict of an
    older command of the server leaves it."""
    from tests.test_agent import queue_command

    box = registered(world)
    sid = server_of(world, box)
    older = queue_command(world, sid, "gc")
    assert isinstance(older, dict)
    remove(world, sid, "destroy")
    taken = box.send("GET", "/commands/next")
    assert taken.json()["id"] == older["id"]
    green = _verdict_of(box, str(older["id"]), "green", verb="gc")
    assert box.send("POST", f"/runs/{RUN_ID}/verdict", green).status_code == 204
    kept = f"SELECT count(*) FROM servers WHERE id = '{sid}'"
    assert query_scalar(world.url, kept) == 1
