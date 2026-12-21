"""Probes of DM-344 (the Panel's side): the server's page -- one update at a
time however the person presses, and no reading of what a version declares in
the history of the server.

The names are neutral (the owner's rule)."""

# ruff: noqa: S608 -- the SQL is the tests' own

import asyncio
import json
import uuid

import httpx

from tests.conftest import FRONTEND, execute, query_scalar
from tests.ops import OpsSide
from tests.people import World
from tests.test_passport import read, server
from tests.test_probe_dm_323 import FACT, _ask, _declared_verdict, _state

API = "/api/v1/servers"


def _updates(world: World, sid: uuid.UUID) -> int:
    found = query_scalar(
        world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{sid}' AND verb = 'update'",
    )
    assert isinstance(found, int)
    return found


def test_probe_DM_344_one_update(ops_world: World, ops_side: OpsSide) -> None:
    """Update pressed twice at once -- the version written into the passport
    and the passport applied, twice -- is one command: the other press hears
    that the update is running. The pair: the update done, a press queues
    again."""
    sid = server(ops_world, age=ops_side.box_public)
    passport = read(ops_world, sid)
    ops_world.call(
        "super",
        "PUT",
        f"{API}/{sid}/passport/field",
        {"base": passport["base"], "path": ["product", "ref"], "value": "v1.0.8"},
        expect=200,
    )
    apply = f"{API}/{sid}/passport/apply"
    app = ops_world.client.app
    headers = {**ops_world.people["super"].headers, **FRONTEND}

    async def race() -> list[tuple[int, str]]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:

            async def press() -> tuple[int, str]:
                found = await client.post(
                    apply, json={"confirmed": True}, headers=headers
                )
                return found.status_code, found.text

            return list(await asyncio.gather(press(), press()))

    portal = ops_world.client.portal
    assert portal is not None
    answers = portal.call(asyncio.wait_for, race(), 30)
    assert sorted(code for code, _ in answers) == [201, 409]
    assert any("already running" in text for code, text in answers if code == 409)
    assert _updates(ops_world, sid) == 1
    # the pair: the update done -- a press queues the next
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )
    ops_world.call("super", "POST", apply, {"confirmed": True}, expect=201)
    assert _updates(ops_world, sid) == 2


def _run(world: World, sid: uuid.UUID, run_id: str, verb: str | None) -> None:
    body: dict[str, object] = {
        "run_id": run_id,
        "verb": verb,
        "result": "green",
        "finished": "2026-12-21T10:05:00Z",
        "steps": [],
        "report": {"failures": [], "incomplete": []},
    }
    verb_sql = "NULL" if verb is None else f"'{verb}'"
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id, verb, started_at) VALUES "
        f"('{run_id}', '{sid}', {verb_sql}, '2026-12-21T10:00:00Z')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
        f"$${json.dumps(body)}$$::jsonb, 'sig', true, false, '')",
    )


def test_probe_DM_344_no_service_reads_in_history(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The Panel's own reading of what a version declares (``declared``) is
    no line of the server's history. The pair: an update and a run the box
    did not name stay in it."""
    sid = server(ops_world, age=ops_side.box_public)
    _run(ops_world, sid, "2026-12-21T10:00:00Z-aa01", "declared")
    _run(ops_world, sid, "2026-12-21T10:00:01Z-aa02", "update")
    _run(ops_world, sid, "2026-12-21T10:00:02Z-aa03", None)
    found = ops_world.call("super", "GET", f"{API}/{sid}/runs", expect=200)
    assert isinstance(found, list)
    assert sorted(run["run_id"] for run in found) == [
        "2026-12-21T10:00:01Z-aa02",
        "2026-12-21T10:00:02Z-aa03",
    ]


def test_probe_DM_344_comes_with_it(ops_world: World, ops_side: OpsSide) -> None:
    """What a version installs comes through `declared` as the machine v0.1.32
    says it: ``services`` -- each service of the ref's lock, the version the
    lock pins and the one the box runs (``null`` -- none), without ``v``. The
    pair: a box before 0.1.32 says nothing of it -- ``services`` null, and the
    update window shows no block."""
    sid = server(ops_world, age=ops_side.box_public)
    _state(ops_world, sid, "0.1.32")
    services = [
        {"stack": "comms", "locked": "4.7.0", "installed": "4.6.0"},
        {"stack": "pay", "locked": "0.9.0", "installed": "0.9.1"},
        {"stack": "mail", "locked": "1.0.0", "installed": None},
    ]
    _declared_verdict(ops_world, sid, {**FACT, "ref": "v1.0.8", "services": services})
    said = _ask(ops_world, sid, "v1.0.8")
    assert said["state"] == "read"
    fact = said["fact"]
    assert isinstance(fact, dict) and fact["services"] == services
    # the pair: an older box's fact -- no field, nothing said of it
    _declared_verdict(ops_world, sid, {**FACT, "ref": "v1.0.7"})
    older = _ask(ops_world, sid, "v1.0.7")
    assert isinstance(older["fact"], dict) and older["fact"]["services"] is None
