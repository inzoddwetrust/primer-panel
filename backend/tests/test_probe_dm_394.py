"""Probes of DM-394: one ``update`` of a server at a time, whichever way it
comes (the owner's word 24.12) -- "Apply", a button, an AI assistant (MCP),
the auto-update by its address and by its time, the run again after its key.
The second is refused with the ``id`` and the page of the first (a person's
way), or answered by it (the auto-update's); the one going over, refused or
expired -- the next is queued; two at once -- one command. Another server's
update and the reading commands are none of it.

The ways are the Panel's own code: the routes, the MCP tool, the round of the
time and ``run_again`` as the verdict of a ``key-check`` calls it. The SQL of
these tests carries the tests' own values only; the names are neutral."""
# ruff: noqa: S608

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast

import httpx
import pytest
from mcp.types import TextContent
from pridem.verbs import VERBS
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

import app.agent.queue as queue_module
from app.access.actor import Actor
from app.agent.again import run_again
from app.agent.autoupdate import daily_round
from app.agent.models import Run
from app.agent.queue import ALREADY_RUNNING, UPDATE, Running
from app.agent.runs import _run_of
from app.agent.verbs import MACHINE_PIN
from app.mcp.server import Ctx, _answer
from app.mcp.token import Access
from app.projects.models import Server
from tests.conftest import FRONTEND, SUPERADMIN_ID, execute, query_scalar
from tests.ops import OpsSide
from tests.people import World
from tests.test_passport import server
from tests.test_probe_dm_325 import _block, _core, _hook

API = "/api/v1/servers"
DAY = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
OLD_RUN = "2026-12-24T05:00:00Z-0a01"
CHECK_RUN = "2026-12-24T05:10:00Z-0c02"

Outcome = tuple[str, str | None]
"""What a way said: ``queued`` and its command; ``refused`` and the ``id``
it named; ``answered`` (the auto-update's) and the command it answered by;
``none`` -- nothing queued, nothing said (the time's round, the run again)."""


def _strip(world: World, sid: uuid.UUID) -> object:
    """What the server's page says is going (``changes``' ``running``) --
    read alone, nothing expired by it."""
    said = world.call("super", "GET", f"{API}/{sid}/passport/changes")
    assert isinstance(said, dict), said
    return said["running"]


def _all_done(world: World, sid: uuid.UUID) -> None:
    execute(world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'")


def _updates(world: World, sid: uuid.UUID) -> list[str]:
    found = query_scalar(
        world.url,
        "SELECT json_agg(id ORDER BY requested_at) FROM commands "
        f"WHERE server_id = '{sid}' AND verb = 'update' AND state = 'queued'",
    )
    return [str(i) for i in found] if isinstance(found, list) else []


def _said(answer: object) -> Outcome:
    assert isinstance(answer, httpx.Response) or hasattr(answer, "status_code")
    status = getattr(answer, "status_code")  # noqa: B009
    body = getattr(answer, "json")()  # noqa: B009
    if status in (201, 202):
        return "queued", str(body["id"])
    assert status == 409, getattr(answer, "text")  # noqa: B009
    if "reason" in body:  # the auto-update's answer
        return "answered", None if body["id"] is None else str(body["id"])
    assert body["error"]["message"] == ALREADY_RUNNING
    return "refused", body["id"]


class Ways:
    """The six ways of an update to one server of ``world``."""

    def __init__(self, world: World, sid: uuid.UUID) -> None:
        self.world, self.sid = world, sid
        self.token = str(_block(world, sid, daily="06:00")["token"])
        self.days = 0
        portal = world.client.portal
        assert portal is not None
        self.portal = portal
        self.core = _core(world)

    def apply(self) -> Outcome:
        return _said(
            self._post(f"{API}/{self.sid}/passport/apply", {"confirmed": True})
        )

    def button(self) -> Outcome:
        body = {"verb": "update", "args": {}, "confirmed": True}
        return _said(self._post(f"{API}/{self.sid}/commands", body))

    def mcp_answer(self) -> tuple[bool, dict[str, object]]:
        """The answer the assistant reads -- the tool's, through the MCP
        server: refused or not, and its JSON."""
        person = self.world.people["super"]
        access = Access(
            actor=Actor(
                user_id=person.id, telegram_id=SUPERADMIN_ID, is_superadmin=True
            ),
            client_id="https://assistant.example/client",
            scopes=frozenset({"read", "act"}),
        )
        args: dict[str, object] = {"server_id": str(self.sid), "verb": "update"}
        request = Request({"type": "http", "state": {"mcp_access": access}})
        gate = SimpleNamespace(request=request)
        ctx = cast("Ctx", SimpleNamespace(request_context=gate))
        answer = self.portal.call(_answer, self.core, ctx, "do_action", args)
        [content] = answer.content
        assert isinstance(content, TextContent)
        return answer.is_error, json.loads(content.text)

    def mcp(self) -> Outcome:
        refused, said = self.mcp_answer()
        if not refused:
            return "queued", str(said["id"])
        assert said["refused"] == ALREADY_RUNNING  # a refusal of the tool, in words
        assert set(said) == {"refused", "id", "run_url"}
        named = said["id"]
        assert named is None or isinstance(named, str)
        return "refused", named

    def address(self) -> Outcome:
        return _said(_hook(self.world, self.token))

    def time(self) -> Outcome:
        before = set(_updates(self.world, self.sid))
        moment = DAY + timedelta(days=self.days)
        self.days += 1
        queued = self.portal.call(daily_round, self.core, moment)
        if queued == [self.sid]:
            [made] = set(_updates(self.world, self.sid)) - before
            return "queued", made
        return "none", None

    def again(self) -> Outcome:
        """The verdict of a green ``key-check`` that names the red run of an
        earlier update: ``run_again``, as ``keep_verdict`` calls it."""
        before = set(_updates(self.world, self.sid))
        _key_checked(self.world, self.sid)

        async def go() -> object:
            async with self.core.sessions() as session, session.begin():
                found = await session.get(Server, self.sid)
                run = await session.get(Run, CHECK_RUN)
                assert found is not None and run is not None
                return await run_again(session, found, run, True, SUPERADMIN_ID)

        made = self.portal.call(go)
        if made is None:
            assert set(_updates(self.world, self.sid)) == before
            return "none", None
        return "queued", str(getattr(made, "id"))  # noqa: B009

    def _post(self, path: str, body: object) -> object:
        return self.world.client.request(
            "POST", path, json=body, headers=self.world.people["super"].headers
        )

    def by(self, name: str) -> Callable[[], Outcome]:
        found: Callable[[], Outcome] = getattr(self, name)
        return found


WAYS = ("apply", "button", "mcp", "address", "time", "again")
PERSON = {"apply", "button", "mcp"}


def _key_checked(world: World, sid: uuid.UUID) -> None:
    """An earlier update red (its key had no access) and a ``key-check``
    naming its run, done: what ``run_again`` reads -- once a server."""
    if query_scalar(world.url, f"SELECT count(*) FROM runs WHERE run_id = '{OLD_RUN}'"):
        return
    first, check = uuid.uuid4(), uuid.uuid4()
    person = world.people["super"].id
    execute(
        world.url,
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state, "
        f"run_id, requested_at) VALUES ('{first}', '{sid}', 'update', '{{}}', "
        f"'{person}', 'done', '{OLD_RUN}', now() - interval '1 hour')",
        "INSERT INTO runs (run_id, server_id, command_id, verb) VALUES "
        f"('{OLD_RUN}', '{sid}', '{first}', 'update')",
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state, "
        f"run_id, repeat_run, requested_at) VALUES ('{check}', '{sid}', 'key-check', "
        f"'{{}}', '{person}', 'done', '{CHECK_RUN}', '{OLD_RUN}', "
        "now() - interval '30 minutes')",
        "INSERT INTO runs (run_id, server_id, command_id, verb) VALUES "
        f"('{CHECK_RUN}', '{sid}', '{check}', 'key-check')",
    )


# --- the probes ---------------------------------------------------------------------


def test_probe_DM_394_apply_then_mcp(ops_world: World, ops_side: OpsSide) -> None:
    """The case of 23.12: "Apply" pressed, an assistant asks ``update`` 18
    seconds after -- refused in words, with the ``id`` and the page of the
    one "Apply" queued; one update in the queue. The pair: "Apply" queued."""
    sid = server(ops_world, age=ops_side.box_public)
    ways = Ways(ops_world, sid)
    kind, first = ways.apply()
    assert kind == "queued" and first is not None
    execute(
        ops_world.url,
        "UPDATE commands SET requested_at = requested_at - interval '18 seconds' "
        f"WHERE id = '{first}'",
    )
    refused, said = ways.mcp_answer()
    assert refused  # the tool's refusal (``isError``), not a success
    assert said == {
        "refused": ALREADY_RUNNING,
        "id": first,
        "run_url": f"{FRONTEND['Origin']}/servers/{sid}/commands/{first}",
    }
    assert _updates(ops_world, sid) == [first]


@pytest.mark.parametrize(("first", "second"), [(a, b) for a in WAYS for b in WAYS])
def test_probe_DM_394_every_pair_of_ways(
    ops_world: World,
    ops_side: OpsSide,
    first: str,
    second: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Every way after every way: one update in the queue. A person's way
    second -- refused with the first's ``id``; the address -- answered by the
    first, nothing queued; the time's round and the run again -- nothing
    queued (the run again says so in the Panel's log). The pair: the first
    is queued."""
    caplog.set_level("INFO", logger="app.agent.again")
    sid = server(ops_world, age=ops_side.box_public)
    ways = Ways(ops_world, sid)
    kind, made = ways.by(first)()
    assert kind == "queued" and made is not None, first
    kind, named = ways.by(second)()
    if second in PERSON:
        assert (kind, named) == ("refused", made), second
    elif second == "address":
        assert (kind, named) == ("answered", made)
    else:
        assert (kind, named) == ("none", None), second
    if second == "again":  # a line in the Panel's log, naming the one going
        said = [
            r for r in caplog.records if getattr(r, "event", "") == "agent.again_going"
        ]
        assert [getattr(r, "ctx", {}).get("going") for r in said] == [made]
    assert _updates(ops_world, sid) == [made]


@pytest.mark.parametrize(
    ("state", "taken", "lets"),
    [
        ("done", None, True),
        ("refused", None, True),
        ("expired", None, True),
        ("canceled", None, True),
        ("taken", "11 minutes", True),
        ("taken", "9 minutes", False),
    ],
)
def test_probe_DM_394_over_or_stale_lets_the_next(
    ops_world: World, ops_side: OpsSide, state: str, taken: str | None, lets: bool
) -> None:
    """The update before: over, refused, expired, canceled, or taken longer
    than ``EXPIRE_AFTER`` ago with no run -- the next one is queued; taken
    within it -- refused (the pair)."""
    sid = server(ops_world, age=ops_side.box_public)
    ways = Ways(ops_world, sid)
    _, first = ways.button()
    when = "NULL" if taken is None else f"now() - interval '{taken}'"
    execute(
        ops_world.url,
        f"UPDATE commands SET state = '{state}', taken_at = {when} "
        f"WHERE id = '{first}'",
    )
    # the question alone, before a way writes the expiry: the page says it
    going = None if lets else {"command_id": first, "run_id": None}
    assert _strip(ops_world, sid) == going
    kind, named = ways.button()
    if lets:
        assert kind == "queued" and named != first
    else:
        assert (kind, named) == ("refused", first)


def _box(world: World, sid: uuid.UUID, lock: list[str], journals: list[str]) -> None:
    execute(
        world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict) "
        f"VALUES ('{sid}', now(), now(), '0.1.35', 1, "
        f"'{json.dumps(lock)}', '{json.dumps(journals)}') "
        "ON CONFLICT (server_id) DO UPDATE SET lock_open_by = EXCLUDED.lock_open_by, "
        "journals_without_verdict = EXCLUDED.journals_without_verdict",
    )


def test_probe_DM_394_runs_and_the_console(ops_world: World, ops_side: OpsSide) -> None:
    """The update's run on the box: open -- it holds (refused, its command's
    page); dead (its journal left without a verdict, nobody holds the lock)
    -- it does not. A run of ``update`` the console began, no command: a
    person's way refused with no ``id`` and the run's page; the address
    queues as before (the box refuses it busy), its answer the new command."""
    sid = server(ops_world, age=ops_side.box_public)
    ways = Ways(ops_world, sid)
    run = "2026-12-24T07:00:00Z-0b0b"
    _, first = ways.button()
    execute(
        ops_world.url,
        f"INSERT INTO runs (run_id, server_id, command_id, verb) VALUES "
        f"('{run}', '{sid}', '{first}', 'update')",
        "UPDATE commands SET state = 'taken', taken_at = now() - interval '1 hour', "
        f"run_id = '{run}' WHERE id = '{first}'",
    )
    _box(ops_world, sid, [run], [])
    assert _strip(ops_world, sid) == {"command_id": first, "run_id": run}
    assert ways.button() == ("refused", first)
    _box(ops_world, sid, [], [run])  # its journal without a verdict, no lock
    assert _strip(ops_world, sid) is None  # the question alone: dead
    kind, second = ways.button()
    assert kind == "queued" and second != first
    _all_done(ops_world, sid)
    console = "2026-12-24T08:00:00Z-0c0c"
    execute(
        ops_world.url,
        "INSERT INTO runs (run_id, server_id, verb) VALUES "
        f"('{console}', '{sid}', 'update')",
    )
    _box(ops_world, sid, [console], [])
    answer = ops_world.client.request(
        "POST",
        f"{API}/{sid}/commands",
        json={"verb": "update", "args": {}, "confirmed": True},
        headers=ops_world.people["super"].headers,
    )
    assert answer.status_code == 409
    assert answer.json()["id"] is None
    assert (
        answer.json()["run_url"] == f"{FRONTEND['Origin']}/servers/{sid}/runs/{console}"
    )
    assert ways.mcp() == ("refused", None)
    kind, made = ways.address()
    assert kind == "queued" and made is not None
    assert _updates(ops_world, sid) == [made]


def test_probe_DM_394_two_at_once_one_command(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two people press "Update" at once, and one "Apply" while the other
    "Update": one command each time. The look for an update going is
    slowed so that both are past it before either queues -- but for the
    server's row."""
    going = queue_module.going_update

    async def slow(session: AsyncSession, server_id: uuid.UUID) -> Running | None:
        found = await going(session, server_id)
        await asyncio.sleep(0.3)
        return found

    monkeypatch.setattr(queue_module, "going_update", slow)
    for module in ("app.agent.people", "app.agent.autoupdate", "app.agent.again"):
        monkeypatch.setattr(f"{module}.going_update", slow)
    sid = server(ops_world, age=ops_side.box_public)
    app = ops_world.client.app

    async def at_once(*asks: tuple[str, str, object]) -> list[int]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:

            async def one(who: str, path: str, body: object) -> int:
                headers = {**ops_world.people[who].headers, **FRONTEND}
                said = await client.post(path, json=body, headers=headers)
                return said.status_code

            return list(await asyncio.gather(*(one(*ask) for ask in asks)))

    portal = ops_world.client.portal
    assert portal is not None
    button = {"verb": "update", "args": {}, "confirmed": True}
    path = f"{API}/{sid}/commands"
    said = portal.call(
        asyncio.wait_for,
        at_once(("super", path, button), ("admin_a", path, button)),
        30,
    )
    assert sorted(said) == [201, 409] and len(_updates(ops_world, sid)) == 1
    _all_done(ops_world, sid)
    apply = f"{API}/{sid}/passport/apply"
    said = portal.call(
        asyncio.wait_for,
        at_once(("super", apply, {"confirmed": True}), ("admin_a", path, button)),
        30,
    )
    assert sorted(said) == [201, 409] and len(_updates(ops_world, sid)) == 1


def test_probe_DM_394_a_verdict_and_a_button_at_once(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The verdict of a ``key-check`` runs the update again while a person
    presses "Update": no deadlock (the button holds the project's row and
    waits for the server's; the run again takes the project's first, as
    every writer does), one command; the other is refused or says nothing."""
    sid = server(ops_world, age=ops_side.box_public)
    _key_checked(ops_world, sid)
    core, app = _core(ops_world), ops_world.client.app
    button = {"verb": "update", "args": {}, "confirmed": True}
    headers = {**ops_world.people["super"].headers, **FRONTEND}

    async def verdict() -> int:
        async with core.sessions() as session, session.begin():
            run = await session.get(Run, CHECK_RUN)
            found = await session.get(Server, sid)
            assert run is not None and found is not None
            again = await run_again(session, found, run, True, SUPERADMIN_ID)
            return 409 if again is None else 201

    async def press() -> int:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            said = await client.post(
                f"{API}/{sid}/commands", json=button, headers=headers
            )
            return said.status_code

    async def together() -> list[int]:
        return list(await asyncio.gather(verdict(), press()))

    portal = ops_world.client.portal
    assert portal is not None
    said = portal.call(asyncio.wait_for, together(), 30)
    assert sorted(said) == [201, 409], said
    assert len(_updates(ops_world, sid)) == 1


def _held_while(
    world: World, sid: uuid.UUID, during: Callable[[AsyncSession], Awaitable[None]]
) -> httpx.Response:
    """ "Update" pressed while the probe holds the server's row: the button
    past its first reads, waiting; ``during`` done in the holder's
    transaction, which then commits -- the button's answer."""
    core, app = _core(world), world.client.app
    body = {"verb": "update", "args": {}, "confirmed": True}
    headers = {**world.people["super"].headers, **FRONTEND}

    async def press() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            async with core.sessions() as session, session.begin():
                await queue_module.hold_server(session, sid)
                pressed = asyncio.create_task(
                    client.post(f"{API}/{sid}/commands", json=body, headers=headers)
                )
                await asyncio.sleep(0.5)  # the button past its first reads
                await during(session)
            return await pressed

    portal = world.client.portal
    assert portal is not None
    said = portal.call(asyncio.wait_for, press(), 30)
    assert isinstance(said, httpx.Response)
    return said


async def _nothing(session: AsyncSession) -> None:
    return None


def test_probe_DM_394_the_row_held_one_at_a_time(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The server's row is the one place: a button waits while another holds
    it; the other queues an update and commits -- the button refused, its
    ``id`` named. The pair: the other queues nothing -- queued."""
    sid = server(ops_world, age=ops_side.box_public)
    person = ops_world.people["super"].id
    other = uuid.uuid4()

    async def queues(session: AsyncSession) -> None:
        await session.execute(
            text(
                "INSERT INTO commands (id, server_id, verb, args, requested_by, "
                "state) VALUES (:id, :sid, 'update', '{}', :person, 'queued')"
            ),
            {"id": other, "sid": sid, "person": person},
        )

    said = _held_while(ops_world, sid, queues)
    assert said.status_code == 409, said.text
    assert said.json()["id"] == str(other)
    assert _updates(ops_world, sid) == [str(other)]
    _all_done(ops_world, sid)
    said = _held_while(ops_world, sid, _nothing)
    assert said.status_code == 201, said.text


def test_probe_DM_394_the_box_read_under_the_lock(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The box's fields are read anew once the server's row is held: a
    button waits for the row; meanwhile the box says a run of ``update`` of
    the console opened; the row let go -- refused, the console's run named.
    The pair: the box says nothing open -- queued."""
    sid = server(ops_world, age=ops_side.box_public)
    _box(ops_world, sid, [], [])
    console = "2026-12-24T09:00:00Z-0d0d"
    execute(
        ops_world.url,
        "INSERT INTO runs (run_id, server_id, verb) VALUES "
        f"('{console}', '{sid}', 'update')",
    )

    async def opens(session: AsyncSession) -> None:
        await asyncio.to_thread(_box, ops_world, sid, [console], [])

    said = _held_while(ops_world, sid, _nothing)
    assert said.status_code == 201, said.text
    _all_done(ops_world, sid)
    said = _held_while(ops_world, sid, opens)
    assert said.status_code == 409, said.text
    assert said.json()["id"] is None
    assert said.json()["run_url"].endswith(f"/runs/{console}")


def test_probe_DM_394_a_verdict_and_an_address_at_once(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The verdict of a ``key-check`` whose run is new (its row made by the
    verdict -- ``KEY SHARE`` on the server) runs the update again while the
    address changes the branch of the passport (its secrets' rows -- ``KEY
    SHARE`` too) and queues: no deadlock, one update. The server's row is
    held ``FOR NO KEY UPDATE`` -- ``FOR UPDATE`` would wait for the other's
    ``KEY SHARE`` and the other for it."""
    sid = server(ops_world, age=ops_side.box_public)
    ways = Ways(ops_world, sid)
    _key_checked(ops_world, sid)
    execute(ops_world.url, f"DELETE FROM runs WHERE run_id = '{CHECK_RUN}'")
    core, app = ways.core, ops_world.client.app
    check = uuid.UUID(
        str(
            query_scalar(
                ops_world.url,
                "SELECT id FROM commands WHERE verb = 'key-check' "
                f"AND server_id = '{sid}'",
            )
        )
    )

    async def verdict() -> object:
        async with core.sessions() as session, session.begin():
            run = await _run_of(session, sid, CHECK_RUN)
            run.command_id = check
            await asyncio.sleep(0.4)
            found = await session.get(Server, sid)
            assert found is not None
            return await run_again(session, found, run, True, SUPERADMIN_ID)

    async def address() -> int:
        await asyncio.sleep(0.1)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            said = await client.post(
                "/hook/update", headers={"Authorization": f"Bearer {ways.token}"}
            )
            return said.status_code

    async def both() -> list[object]:
        return list(await asyncio.gather(verdict(), address()))

    again, status = ways.portal.call(asyncio.wait_for, both(), 30)
    assert status in (202, 409)
    assert len(_updates(ops_world, sid)) == 1
    assert (again is None) == (status == 202)


def test_probe_DM_394_others_untouched(ops_world: World, ops_side: OpsSide) -> None:
    """An update going holds that server's update alone: another server's
    update is queued; ``restart``, ``doctor`` and ``logs-find`` (a reading)
    are queued beside it; an update with arguments (a part of it) is an
    update -- refused. The pair: the first update queued."""
    sid = server(ops_world, age=ops_side.box_public)
    other = server(ops_world, "alpha-test-2", age=ops_side.box_public)
    ways = Ways(ops_world, sid)
    kind, first = ways.button()
    assert kind == "queued"
    assert Ways(ops_world, other).button()[0] == "queued"
    for verb, args in (
        ("restart", {}),
        (
            "logs-find",
            {"pattern": "boom", "since": "24h", "lines": "200", "containers": []},
        ),
        ("doctor", {}),
    ):
        assert verb in VERBS
        answer = ops_world.call(
            "super",
            "POST",
            f"{API}/{sid}/commands",
            {"verb": verb, "args": args, "confirmed": True},
        )
        assert isinstance(answer, dict) and answer.get("verb") == verb, answer
    tried = ops_world.client.request(
        "POST",
        f"{API}/{sid}/commands",
        json={"verb": "update", "args": {"component": "brand"}, "confirmed": True},
        headers=ops_world.people["super"].headers,
    )
    assert tried.status_code == 409 and tried.json()["id"] == first


def _going_said(caplog: pytest.LogCaptureFixture) -> list[object]:
    """The lines ``agent.again_going`` of the Panel's log, their ``ctx``."""
    return [
        getattr(r, "ctx", {})
        for r in caplog.records
        if getattr(r, "event", "") == "agent.again_going"
    ]


@pytest.mark.parametrize("verb", ["update", "restart"])
def test_probe_DM_394_fix_again_waits_for_the_console(
    ops_world: World, ops_side: OpsSide, caplog: pytest.LogCaptureFixture, verb: str
) -> None:
    """FIX DM-394: a run of ``update`` the console began on the box, no
    command of the Panel, and a green ``key-check`` running an update again
    -- nothing queued, the Panel's log names the console's run. The pair: the
    run of the console over (the box's lock empty) -- the same verdict's run
    again queued. A run of the console of another verb (``restart``) is no
    update -- queued at once (the box refuses it busy)."""
    caplog.set_level("INFO", logger="app.agent.again")
    sid = server(ops_world, age=ops_side.box_public)
    ways = Ways(ops_world, sid)
    console = "2026-12-24T10:00:00Z-0e0e"
    execute(
        ops_world.url,
        "INSERT INTO runs (run_id, server_id, verb) VALUES "
        f"('{console}', '{sid}', '{verb}')",
    )
    _box(ops_world, sid, [console], [])
    if verb == UPDATE:
        assert ways.again() == ("none", None)
        assert _updates(ops_world, sid) == []
        assert _going_said(caplog) == [
            {"server_id": str(sid), "run_id": OLD_RUN, "going": console}
        ]
        caplog.clear()
        _box(ops_world, sid, [], [])  # the pair: the console's run over
    kind, made = ways.again()
    assert kind == "queued" and made is not None
    assert _updates(ops_world, sid) == [made] and _going_said(caplog) == []


def test_probe_DM_394_machine_pin() -> None:
    """The Panel speaks the machine v0.1.35. Changed by DM-406, by the
    dispatcher's word: v0.1.36."""
    assert MACHINE_PIN == "v0.1.36"
