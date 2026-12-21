"""Probes of FIX DM-344 (the Panel's side): a second "Apply on the server"
while one is queued or going answers ``409`` with the ``id`` and the
``run_url`` of what is going and queues nothing; what is going is read from
the commands of the base, so a Panel started anew says the same.

The names are neutral (the owner's rule)."""

# ruff: noqa: S608 -- the SQL is the tests' own

import asyncio
import uuid

import httpx

from tests.conftest import FRONTEND, FRONTEND_ORIGIN, client_for, execute, query_scalar
from tests.ops import OpsSide
from tests.people import World, access_app
from tests.test_passport import server

API = "/api/v1/servers"
BODY = {"confirmed": True}


def _updates(world: World, sid: uuid.UUID) -> int:
    found = query_scalar(
        world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{sid}' AND verb = 'update'",
    )
    assert isinstance(found, int)
    return found


def _first(world: World, sid: uuid.UUID) -> str:
    made = world.call("super", "POST", f"{API}/{sid}/passport/apply", BODY, expect=201)
    assert isinstance(made, dict)
    return str(made["id"])


def _refused(world: World, sid: uuid.UUID) -> dict[str, object]:
    said = world.call("super", "POST", f"{API}/{sid}/passport/apply", BODY, expect=409)
    assert isinstance(said, dict)
    return said


def _command_page(sid: uuid.UUID, command: str) -> str:
    return f"{FRONTEND_ORIGIN}/servers/{sid}/commands/{command}"


def _open_run(world: World, sid: uuid.UUID, run_id: str, command: str | None) -> None:
    command_sql = "NULL" if command is None else f"'{command}'"
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id, command_id, verb) VALUES "
        f"('{run_id}', '{sid}', {command_sql}, 'update')",
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict) "
        f"VALUES ('{sid}', now(), now(), '0.1.32', 1, '[\"{run_id}\"]', '[]')",
    )


def test_probe_DM_344_fix_second_apply_names_the_queued(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A second apply while the first is queued: ``409``, the ``id`` of the
    first command and the address of its page beside the error, one command
    in the queue. The pair: the first done -- an apply queues the next and
    its answer is that new command's."""
    sid = server(ops_world, age=ops_side.box_public)
    first = _first(ops_world, sid)
    said = _refused(ops_world, sid)
    assert said["id"] == first
    assert said["run_url"] == _command_page(sid, first)
    error = said["error"]
    assert isinstance(error, dict) and "already running" in str(error["message"])
    assert _updates(ops_world, sid) == 1
    # the pair: nothing going -- a new command, not the old one's refusal
    execute(ops_world.url, f"UPDATE commands SET state = 'done' WHERE id = '{first}'")
    second = _first(ops_world, sid)
    assert second != first
    assert _updates(ops_world, sid) == 2


def test_probe_DM_344_fix_second_apply_names_the_taken(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The same while the box has taken the command and not answered yet:
    ``409`` with the same ``id``, nothing queued. The pair: a command taken
    long ago and never answered holds nothing -- an apply queues."""
    sid = server(ops_world, age=ops_side.box_public)
    first = _first(ops_world, sid)
    execute(
        ops_world.url,
        f"UPDATE commands SET state = 'taken', taken_at = now() WHERE id = '{first}'",
    )
    said = _refused(ops_world, sid)
    assert said["id"] == first
    assert said["run_url"] == _command_page(sid, first)
    assert _updates(ops_world, sid) == 1
    # the pair: taken a week ago -- it expired, the next apply is a command
    execute(
        ops_world.url,
        "UPDATE commands SET taken_at = now() - interval '7 days' "
        f"WHERE id = '{first}'",
    )
    assert _first(ops_world, sid) != first


def test_probe_DM_344_fix_second_apply_names_the_run(
    ops_world: World, ops_side: OpsSide
) -> None:
    """While the command's run holds the box: ``409`` with the command's
    ``id`` and its page. An update the box runs with no command of the Panel:
    ``id`` null and the address of the run. The pair: the run closed, the
    command done -- an apply queues."""
    sid = server(ops_world, age=ops_side.box_public)
    first = _first(ops_world, sid)
    run_id = "2026-12-21T10:00:00Z-ab12"
    _open_run(ops_world, sid, run_id, first)
    execute(
        ops_world.url,
        f"UPDATE commands SET state = 'taken', taken_at = now(), run_id = '{run_id}' "
        f"WHERE id = '{first}'",
    )
    said = _refused(ops_world, sid)
    assert said["id"] == first
    assert said["run_url"] == _command_page(sid, first)
    # a run of the box alone: no command to name, the run's page
    execute(ops_world.url, f"UPDATE commands SET state = 'done' WHERE id = '{first}'")
    said = _refused(ops_world, sid)
    assert said["id"] is None
    assert said["run_url"] == f"{FRONTEND_ORIGIN}/servers/{sid}/runs/{run_id}"
    assert _updates(ops_world, sid) == 1
    # the pair: the run closed -- nothing going
    execute(
        ops_world.url,
        f"UPDATE server_states SET lock_open_by = '[]' WHERE server_id = '{sid}'",
    )
    assert _first(ops_world, sid) != first


def test_probe_DM_344_fix_known_after_the_panel_starts_anew(
    ops_world: World,
    ops_side: OpsSide,
    migrated_db: str,
    redis_url: str,
) -> None:
    """The Panel started anew in the middle of an update -- another app on
    the same base, nothing of the first one's memory: the changes say the
    command running, and an apply is ``409`` with its ``id``. The pair: on
    that new Panel, the command done -- nothing running, an apply queues."""
    sid = server(ops_world, age=ops_side.box_public)
    first = _first(ops_world, sid)
    execute(
        ops_world.url,
        f"UPDATE commands SET state = 'taken', taken_at = now() WHERE id = '{first}'",
    )
    anew = access_app(
        migrated_db,
        redis_url,
        ops=(ops_side.url, ops_side.places),
        owner_age=ops_side.owner_public,
    )
    headers = ops_world.people["super"].headers
    changes = f"{API}/{sid}/passport/changes"
    apply = f"{API}/{sid}/passport/apply"
    for client in client_for(anew):
        assert client.app is not ops_world.client.app
        said = client.get(changes, headers=headers)
        assert said.status_code == 200, said.text
        assert said.json()["running"] == {"command_id": first, "run_id": None}
        refused = client.post(apply, json=BODY, headers=headers)
        assert refused.status_code == 409, refused.text
        assert refused.json()["id"] == first
        assert refused.json()["run_url"] == _command_page(sid, first)
        assert _updates(ops_world, sid) == 1
        # the pair: the command done -- the new Panel says nothing running
        execute(
            ops_world.url, f"UPDATE commands SET state = 'done' WHERE id = '{first}'"
        )
        assert client.get(changes, headers=headers).json()["running"] is None
        made = client.post(apply, json=BODY, headers=headers)
        assert made.status_code == 201, made.text
        assert made.json()["id"] != first


def test_probe_DM_344_fix_two_presses_one_command(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Apply pressed twice at once: one command, and the press refused hears
    the ``id`` of the one made. The pair: that one done, a press alone is a
    command of its own."""
    sid = server(ops_world, age=ops_side.box_public)
    apply = f"{API}/{sid}/passport/apply"
    app = ops_world.client.app
    headers = {**ops_world.people["super"].headers, **FRONTEND}

    async def race() -> list[tuple[int, dict[str, object]]]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:

            async def press() -> tuple[int, dict[str, object]]:
                found = await client.post(apply, json=BODY, headers=headers)
                return found.status_code, found.json()

            return list(await asyncio.gather(press(), press()))

    portal = ops_world.client.portal
    assert portal is not None
    answers = dict(portal.call(asyncio.wait_for, race(), 30))
    assert sorted(answers) == [201, 409]
    assert answers[409]["id"] == answers[201]["id"]
    assert answers[409]["run_url"] == _command_page(sid, str(answers[201]["id"]))
    assert _updates(ops_world, sid) == 1
    # the pair: the one made is done -- a press alone queues
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )
    ops_world.call("super", "POST", apply, BODY, expect=201)
    assert _updates(ops_world, sid) == 2
