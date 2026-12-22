"""Probes of DM-221 A, the backend of the canvas' card of a server: "the
machine updated: X -> Y" (X kept when ``self-update`` is queued), who started
a run, and what the box measured of itself -- its disks, its memory, the
containers of each stack."""
# ruff: noqa: S608 -- the SQL is the tests' own

import json
import uuid

from tests.conftest import execute, query_scalar
from tests.people import World
from tests.test_fleet import server, snapshot
from tests.test_probe_dm_218 import keep_releases

API = "/api/v1/servers"
TAG = "v0.1.13"


def _green_self_update(
    world: World, sid: uuid.UUID, command: object, run_id: str
) -> None:
    """The box's run of the command, and its green verified verdict."""
    actor = json.dumps({"type": "owner", "via": "panel"})
    execute(
        world.url,
        "INSERT INTO runs (run_id, server_id, command_id, verb, actor, started_at, "
        f"ended_at) VALUES ('{run_id}', '{sid}', "
        f"{'NULL' if command is None else repr(str(command))}, 'self-update', "
        f"$${actor}$$::jsonb, '2026-11-28T23:18:57Z', '2026-11-28T23:19:55Z')",
    )
    body = json.dumps(
        {
            "run_id": run_id,
            "verb": "self-update",
            "args": {"tag": TAG},
            "result": "green",
            "exit_code": 0,
            "finished": "2026-11-28T23:19:55Z",
        }
    )
    execute(
        world.url,
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, verified, "
        f"signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', $${body}$$::jsonb, "
        "'sig', true, false, '')",
    )


def test_probe_DM_221_the_machine_update_says_from_and_to(world: World) -> None:
    """``self-update`` queued on a box at 0.1.12 keeps 0.1.12; its green run
    says "0.1.12 -> 0.1.13" on the card and on the run's page, with who asked
    it. The pair: an update from the console has no "from" the Panel knows.

    Changed by DM-229, by the dispatcher's word: names of the data are neutral."""
    # Changed by DM-293, by the dispatcher's word: the releases of the machine
    # are the Panel's cache of GitHub's (Redis), kept here -- its tag among them
    keep_releases(("v0.1.12", TAG))
    sid = server(world, "alpha-a", version="0.1.12", state=snapshot())
    made = world.call(
        "super",
        "POST",
        f"{API}/{sid}/commands",
        {"verb": "self-update", "args": {"tag": TAG}},
    )
    assert isinstance(made, dict)
    assert (
        query_scalar(
            world.url, f"SELECT machine_from FROM commands WHERE id = '{made['id']}'"
        )
        == "0.1.12"
    )
    run_id = "2026-11-28T23:18:57Z-a1b2"
    _green_self_update(world, sid, made["id"], run_id)
    card = world.call("super", "GET", f"{API}/{sid}")
    assert isinstance(card, dict)
    assert card["machine_update"] == {
        "from": "0.1.12",
        "to": "0.1.13",
        "run_id": run_id,
    }
    page = world.call("super", "GET", f"{API}/{sid}/runs/{run_id}")
    assert isinstance(page, dict)
    assert page["machine_update"] == {
        "from": "0.1.12",
        "to": "0.1.13",
        "run_id": run_id,
    }
    person = world.people["super"]
    # changed by DM-249: a person's run says how its command came -- a
    # button of the Panel here
    assert page["started_by"] == {
        "kind": "person",
        "user_id": str(person.id),
        "name": "Person 7000000001",
        "via": "panel",
    }

    other = server(world, "alpha-b", version="0.1.12", state=snapshot())
    console = "2026-11-28T22:00:00Z-c3d4"
    _green_self_update(world, other, None, console)
    card = world.call("super", "GET", f"{API}/{other}")
    assert isinstance(card, dict)
    assert card["machine_update"] == {"from": None, "to": "0.1.13", "run_id": console}


def test_a_command_other_than_self_update_keeps_no_version(world: World) -> None:
    sid = server(world, "alpha-a", version="0.1.12", state=snapshot())
    made = world.call(
        "super", "POST", f"{API}/{sid}/commands", {"verb": "status", "args": {}}
    )
    assert isinstance(made, dict)
    assert (
        query_scalar(
            world.url, f"SELECT machine_from FROM commands WHERE id = '{made['id']}'"
        )
        is None
    )


def test_probe_DM_221_who_started_a_run(world: World) -> None:
    """The history says who: the person of the command; by the machine's
    ``via`` otherwise -- by itself, from the console, through the Panel; not
    known without a header.

    Changed by DM-229, by the dispatcher's word: names of the data are neutral."""
    sid = server(world, "alpha-a", state=snapshot())
    cases = {
        "2026-11-28T10:00:01Z-aa01": ("timer", "timer"),
        "2026-11-28T10:00:02Z-aa02": ("local", "console"),
        "2026-11-28T10:00:03Z-aa03": ("panel", "panel"),
        "2026-11-28T10:00:04Z-aa04": (None, "unknown"),
    }
    for run_id, (via, _) in cases.items():
        actor = (
            "NULL"
            if via is None
            else f"$${json.dumps({'type': 'machine', 'via': via})}$$::jsonb"
        )
        execute(
            world.url,
            "INSERT INTO runs (run_id, server_id, verb, actor, started_at) VALUES "
            f"('{run_id}', '{sid}', 'status', {actor}, '{run_id[:20]}')",
        )
    rows = world.call("super", "GET", f"{API}/{sid}/runs")
    assert isinstance(rows, list)
    told = {row["run_id"]: row["started_by"] for row in rows}
    for run_id, (_, kind) in cases.items():
        # changed by DM-249: no person's run -- no way of a command
        assert told[run_id] == {
            "kind": kind,
            "user_id": None,
            "name": None,
            "via": None,
        }, run_id


def test_probe_DM_221_the_card_has_the_box_s_own_measure(world: World) -> None:
    """Disk, memory and the containers of each stack, as the box measured
    them. The pair: what it did not measure is ``null``, never a zero.

    Changed by DM-229, by the dispatcher's word: names of the data are neutral."""
    measured = snapshot()
    measured["resources"] = {
        "disk": [{"path": "/", "space": {"total_bytes": 30, "free_bytes": 13}}],
        "memory": {"total_bytes": 38, "available_bytes": 16},
        "swap": {"unmeasured": "meminfo-unreadable"},
        "images": {"unmeasured": "docker-unreachable"},
    }
    sid = server(world, "alpha-a", state=measured)
    card = world.call("super", "GET", f"{API}/{sid}")
    assert isinstance(card, dict)
    assert card["resources"] == {
        "disk": [{"path": "/", "total_bytes": 30, "free_bytes": 13}],
        "memory": {"total_bytes": 38, "available_bytes": 16},
    }
    [stack] = card["stacks"]
    assert stack["services"] == [
        {"service": "app", "state": "running", "health": "healthy"},
        {"service": "frontend", "state": "running", "health": "healthy"},
    ]
    bare = server(world, "alpha-b", state=snapshot())
    card = world.call("super", "GET", f"{API}/{bare}")
    assert isinstance(card, dict)
    assert card["resources"] == {"disk": [], "memory": None}
