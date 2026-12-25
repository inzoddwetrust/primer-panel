"""DM-406: the reinstall against every writer that may run beside it on the same
server -- real transactions, the reinstall held after the project's row
(``FOR NO KEY UPDATE``) and before the server's unused tokens, the other one
let run meanwhile. One truth each: no deadlock (``40P01`` is a 500), the
server the reinstall left -- waiting for its box, nothing of the old box's
queued for the new one.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable

import httpx
import pytest
from pridem.protocol import VerdictEnvelope, verdict_bytes
from pridem.report.schema import Verdict

import app.agent.connect as connect
from app.agent.connect import _queue_install
from app.core.state import Core
from tests.conftest import FRONTEND, execute, query_scalar
from tests.fake_box import AGENT, FakeBox, verdict
from tests.ops import PASSPORT, OpsSide
from tests.people import World
from tests.test_add_server import token_of
from tests.test_connect import create, server_id
from tests.test_probe_dm_325 import _core
from tests.test_probe_dm_406 import NAME, connected

API = "/api/v1/servers"
PAUSE = 0.6
OLD_RUN = "2026-12-25T05:00:00Z-0a01"
CHECK_RUN = "2026-12-25T05:10:00Z-0c02"
DESTROY_RUN = "2026-12-25T05:20:00Z-0d03"


HELD: dict[str, asyncio.Event] = {}
"""Set once the reinstall holds the project's row and waits."""


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reinstall holds the project's row, then waits: ``_is_panel`` is
    asked after the project's row and before the tokens."""
    real = connect._is_panel
    HELD.clear()

    async def slow(*args: object) -> bool:
        HELD["now"].set()
        await asyncio.sleep(PAUSE)
        return await real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(connect, "_is_panel", slow)


def _with(
    world: World, other: Callable[[httpx.AsyncClient], Awaitable[int]], sid: uuid.UUID
) -> tuple[int, int]:
    """The reinstall of ``sid`` (clean, by the superadmin), and ``other``
    once it holds the project's row; their statuses."""

    async def both() -> tuple[int, int]:
        HELD["now"] = asyncio.Event()
        transport = httpx.ASGITransport(app=world.client.app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            headers = {**world.people["super"].headers, **FRONTEND}
            first = asyncio.create_task(
                client.post(
                    f"{API}/{sid}/reinstall",
                    json={"kind": "clean", "restore": None},
                    headers=headers,
                )
            )
            await HELD["now"].wait()
            second = await other(client)
            return (await first).status_code, second

    portal = world.client.portal
    assert portal is not None
    found = portal.call(asyncio.wait_for, both(), 30)
    assert isinstance(found, tuple)
    return found


def _box_post(
    box: FakeBox, path: str, body: object
) -> Callable[[httpx.AsyncClient], Awaitable[int]]:
    raw = json.dumps(body).encode()
    full = AGENT + path

    async def post(client: httpx.AsyncClient) -> int:
        headers = box.headers("POST", full, raw)
        said = await client.post(full, content=raw, headers=headers)
        return said.status_code

    return post


def _signed(box: FakeBox, run_id: str, verb: str, command: str) -> dict[str, object]:
    raw = verdict(run_id, command)
    raw.update({"verb": verb, "result": "green", "exit_code": 0})
    envelope = VerdictEnvelope(
        verdict=Verdict.model_validate(raw),
        signature=box.sign(verdict_bytes(raw)),
        report_llm="a report",
        signed_on_send=False,
    )
    body: dict[str, object] = json.loads(envelope.model_dump_json(exclude_none=True))
    body["verdict"] = raw
    return body


def _waits(world: World, sid: uuid.UUID) -> None:
    """The server the reinstall left: no box, nothing to be done."""
    assert query_scalar(
        world.url, f"SELECT box_id IS NULL FROM servers WHERE id = '{sid}'"
    )
    alive = query_scalar(
        world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{sid}' "
        "AND state IN ('queued', 'taken')",
    )
    assert alive == 0


def test_reinstall_and_a_registration(
    ops_world: World, ops_side: OpsSide, held: None
) -> None:
    """The box registers with the token of before while the reinstall holds
    the project's row: the registration (its audit, its install) goes; the
    reinstall then lets that box go."""
    made = create(ops_world, PASSPORT.format(name=NAME))
    sid = server_id(ops_world, NAME)
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    body = json.dumps(
        {
            "token": token_of(made),
            "machine_version": "0.1.35",
            "box_key_public": box.public,
            "age_key_public": box.age_public,
        }
    ).encode()

    async def register(client: httpx.AsyncClient) -> int:
        said = await client.post(
            f"{AGENT}/register",
            content=body,
            headers={"X-Primer-Protocol": "1", "Content-Type": "application/json"},
        )
        return said.status_code

    assert _with(ops_world, register, sid) == (201, 201)
    _waits(ops_world, sid)


def test_reinstall_and_an_install_queued(
    ops_world: World, ops_side: OpsSide, held: None
) -> None:
    """The install of a registration queued while the reinstall holds the
    project's row: queued, then canceled by the reinstall; asked once the
    server waits for its box -- none."""
    sid, _ = connected(ops_world, ops_side)
    execute(ops_world.url, f"DELETE FROM commands WHERE server_id = '{sid}'")
    core = _core(ops_world)

    async def queue(client: httpx.AsyncClient) -> int:
        await _queue_install(core, sid)
        return 0

    assert _with(ops_world, queue, sid) == (201, 0)
    _waits(ops_world, sid)
    # once the reinstall let the box go: none for a server waiting for its box
    # (the registration's answer done late)
    portal = ops_world.client.portal
    assert portal is not None
    portal.call(_queue_install, core, sid)
    _waits(ops_world, sid)


def test_reinstall_and_a_stop_said(
    ops_world: World, ops_side: OpsSide, held: None
) -> None:
    """The box says its ``stop-run`` stopped the run while the reinstall
    holds the project's row: done (its audit), then the reinstall."""
    sid, box = connected(ops_world, ops_side)
    stop = uuid.uuid4()
    person = ops_world.people["super"].id
    execute(
        ops_world.url,
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state, "
        f"taken_at) VALUES ('{stop}', '{sid}', 'stop-run', '{{}}', '{person}', "
        "'taken', now())",
    )
    said = _with(
        ops_world, _box_post(box, f"/commands/{stop}/stopped", {"run_id": OLD_RUN}), sid
    )
    assert said == (201, 204)
    _waits(ops_world, sid)


def test_reinstall_and_a_key_check_running_again(
    ops_world: World, ops_side: OpsSide, held: None
) -> None:
    """The green verdict of a ``key-check`` that runs an update again, while
    the reinstall holds the project's row: it waits for the project's row
    (before its run), then hears ``box-unknown`` -- nothing queued for the
    new box, its run not kept."""
    sid, box = connected(ops_world, ops_side)
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )
    first, check = uuid.uuid4(), uuid.uuid4()
    person = ops_world.people["super"].id
    execute(
        ops_world.url,
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state, "
        f"run_id) VALUES ('{first}', '{sid}', 'update', '{{}}', '{person}', 'done', "
        f"'{OLD_RUN}')",
        "INSERT INTO runs (run_id, server_id, command_id, verb) VALUES "
        f"('{OLD_RUN}', '{sid}', '{first}', 'update')",
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state, "
        f"repeat_run, taken_at) VALUES ('{check}', '{sid}', 'key-check', '{{}}', "
        f"'{person}', 'taken', '{OLD_RUN}', now())",
    )
    body = _signed(box, CHECK_RUN, "key-check", str(check))
    said = _with(ops_world, _box_post(box, f"/runs/{CHECK_RUN}/verdict", body), sid)
    assert said == (201, 403)
    _waits(ops_world, sid)
    kept = f"SELECT count(*) FROM runs WHERE run_id = '{CHECK_RUN}'"
    assert query_scalar(ops_world.url, kept) == 0


def test_reinstall_and_the_destroy_of_a_removal(
    ops_world: World, ops_side: OpsSide, held: None
) -> None:
    """The green verdict of the ``destroy`` the server's removal waits for,
    while the reinstall holds the project's row: it waits for the project's
    row, then hears ``box-unknown`` -- the server stays, reinstalled."""
    sid, box = connected(ops_world, ops_side)
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )
    removal = ops_world.call(
        "super",
        "DELETE",
        f"{API}/{sid}",
        {"how": "destroy", "confirmed": True},
        expect=200,
    )
    assert isinstance(removal, dict)
    command = removal["command"]
    assert isinstance(command, dict)
    body = _signed(box, DESTROY_RUN, "destroy", str(command["id"]))
    said = _with(ops_world, _box_post(box, f"/runs/{DESTROY_RUN}/verdict", body), sid)
    assert said == (201, 403)
    _waits(ops_world, sid)
    assert query_scalar(
        ops_world.url, f"SELECT removal_command IS NULL FROM servers WHERE id = '{sid}'"
    )


def test_reinstall_and_an_update_pressed(
    ops_world: World, ops_side: OpsSide, held: None
) -> None:
    """ "Update" pressed while the reinstall holds the project's row: it waits
    for the row, then hears the server waits for its box."""
    sid, _ = connected(ops_world, ops_side)
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )

    async def press(client: httpx.AsyncClient) -> int:
        headers = {**ops_world.people["super"].headers, **FRONTEND}
        said = await client.post(
            f"{API}/{sid}/commands",
            json={"verb": "update", "args": {}, "confirmed": True},
            headers=headers,
        )
        return said.status_code

    assert _with(ops_world, press, sid) == (201, 409)
    _waits(ops_world, sid)


def test_reinstall_twice_at_once(
    ops_world: World, ops_side: OpsSide, held: None
) -> None:
    """Two reinstalls at once: one after the other -- one command holds."""
    sid, _ = connected(ops_world, ops_side)

    async def again(client: httpx.AsyncClient) -> int:
        headers = {**ops_world.people["super"].headers, **FRONTEND}
        said = await client.post(
            f"{API}/{sid}/reinstall",
            json={"kind": "clean", "restore": None},
            headers=headers,
        )
        return said.status_code

    assert _with(ops_world, again, sid) == (201, 201)
    _waits(ops_world, sid)
    holds = query_scalar(
        ops_world.url,
        f"SELECT count(*) FROM registration_tokens WHERE server_id = '{sid}' "
        "AND used_at IS NULL AND expires_at > now()",
    )
    assert holds == 1


def test_one_install_of_two_at_once(ops_world: World, ops_side: OpsSide) -> None:
    """``connect_box`` twice at once for one registration (its answer and the
    box's GET passport): one ``install``."""
    sid, _ = connected(ops_world, ops_side)
    execute(ops_world.url, f"DELETE FROM commands WHERE server_id = '{sid}'")
    core: Core = _core(ops_world)

    async def twice() -> None:
        await asyncio.gather(_queue_install(core, sid), _queue_install(core, sid))

    portal = ops_world.client.portal
    assert portal is not None
    portal.call(asyncio.wait_for, twice(), 30)
    found = query_scalar(
        ops_world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{sid}' AND verb = 'install'",
    )
    assert found == 1
