"""DM-312: the Panel on the machine's DM-309 -- a search in the logs of a
server and the last lines of a container, "Run tests" on a test server, "I
added the key" (the run again once the keys work), the whole output of a
product's command, and "Stop the run".

The answers are the facts of a run's steps, in its verdict: the box below is
a stand-in (``FakeBox``) that sends what the machine sends. The SQL of these
tests carries the tests' own values only."""
# ruff: noqa: S608

import asyncio
import json
import uuid
from collections.abc import Mapping
from pathlib import Path

import httpx
import pytest
from pridem.protocol import VerdictEnvelope, verdict_bytes
from pridem.report.schema import Verdict
from pridem.stacks.routes import _paths
from pridem.stacks.schema import load_primer_yaml

from app.agent import queue
from tests.conftest import FRONTEND, execute, query_scalar
from tests.failing import inner_app
from tests.fake_box import AGENT, FakeBox, header_line, verdict
from tests.people import World, access_app
from tests.test_agent import queue_command, registered, server_of, token_for, waiting

API = "/api/v1/servers"
R1 = "2026-12-15T12:00:00Z-aa01"
R2 = "2026-12-15T12:05:00Z-aa02"


@pytest.fixture(autouse=True)
def short_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(queue, "POLL_WINDOW_S", 0.3)
    monkeypatch.setattr(queue, "POLL_PAUSE_S", 0.05)


def on_prod(world: World, name: str = "alpha-prod-1") -> FakeBox:
    box = FakeBox(world.client)
    answer = box.register(token_for(world, waiting(world, name, "a", role="prod")))
    assert answer.status_code == 201, answer.text
    return box


def step(
    name: str,
    fact: Mapping[str, object],
    status: str = "ok",
    stack: str = "pridem-logs",
) -> dict[str, object]:
    found: dict[str, object] = {
        "stack": stack,
        "name": name,
        "phase": "main",
        "order": 1,
        "status": status,
        "verify": dict(fact),
    }
    if status == "failed":
        found["reason"] = {"code": f"{name}:no-access"}
    return found


def ran(
    box: FakeBox,
    run_id: str,
    verb: str,
    command: str,
    steps: list[dict[str, object]],
    *,
    green: bool = True,
) -> None:
    """The run of ``command`` as the box sends it: its header, then its signed
    verdict with ``steps``."""
    header = header_line(run_id, verb=verb, command=command)
    sent = box.send(
        "POST", f"/runs/{run_id}/events", {"from_seq": 1, "events": [header]}
    )
    assert sent.status_code == 200, sent.text
    raw = verdict(run_id, command)
    raw.update(
        {
            "verb": verb,
            "steps": steps,  # type: ignore[dict-item]
            "exit_code": 0 if green else 1,
            "result": "green" if green else "red",
        }
    )
    envelope = VerdictEnvelope(
        verdict=Verdict.model_validate(raw),
        signature=box.sign(verdict_bytes(raw)),
        report_llm="a report",
        signed_on_send=False,
    )
    body = json.loads(envelope.model_dump_json(exclude_none=True))
    body["verdict"] = raw
    answer = box.send("POST", f"/runs/{run_id}/verdict", body)
    assert answer.status_code == 204, answer.text


def take(box: FakeBox) -> dict[str, object] | None:
    given = box.send("GET", "/commands/next")
    if given.status_code == 204:
        return None
    assert given.status_code == 200, given.text
    found = given.json()
    assert isinstance(found, dict)
    return found


def page(world: World, server: uuid.UUID, run_id: str, who: str = "admin_a") -> dict:  # type: ignore[type-arg]
    found = world.call(who, "GET", f"{API}/{server}/runs/{run_id}", expect=200)
    assert isinstance(found, dict)
    return found


def commands(world: World, server: uuid.UUID, verb: str, state: str) -> object:
    return query_scalar(
        world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{server}' "
        f"AND verb = '{verb}' AND state = '{state}'",
    )


# --- the probes ---------------------------------------------------------------


def test_probe_DM_312_a_search_shows_time_container_and_line(world: World) -> None:
    """``logs-find`` with the person's text, window and count goes to the box
    as it was typed; the lines it found -- in two containers -- are on the
    run's page, each with its time, its entry and service, its line. On prod
    a search asks no "are you sure?": it changes nothing on the box. Changed by
    DM-325 (the pin v0.1.28, the machine's DM-322): the text is a pattern, and
    the containers to read go with it."""
    box = registered(world)
    server = server_of(world, box)
    args = {
        "pattern": "b08799b2",
        "since": "24h",
        "lines": "200",
        "containers": ["shop:app"],
    }
    made = queue_command(world, server, "logs-find", args)
    assert isinstance(made, dict)
    given = take(box)
    assert given is not None and (given["verb"], given["args"]) == ("logs-find", args)
    lines = [
        {
            "time": "2026-12-15T11:00:01Z",
            "stack": "pay",
            "service": "app",
            "line": "x b08799b2",
        },
        {
            "time": "2026-12-15T11:00:02Z",
            "stack": "pay",
            "service": "worker",
            "line": "y b08799b2",
        },
        {
            "time": "2026-12-15T11:00:03Z",
            "stack": "shop",
            "service": "app",
            "line": "z b08799b2",
        },
    ]
    fact = {"text": "b08799b2", "found": 3, "lines": lines, "truncated": False}
    ran(box, R1, "logs-find", str(made["id"]), [step("logs_find", fact)])
    seen = page(world, server, R1)
    [found] = [s for s in seen["findings"]["steps"] if s["name"] == "logs_find"]
    assert found["verify"] == fact
    # prod: a button of who deploys there, no "are you sure?"
    prod = on_prod(world)
    buttons = world.call("super", "GET", f"{API}/{server_of(world, prod)}/verbs")
    assert isinstance(buttons, list)
    [search] = [b for b in buttons if b["verb"] == "logs-find"]
    assert search["sure"] is False
    assert (
        queue_command(world, server_of(world, prod), "logs-find", args, who="super")
        is not None
    )
    # who does not deploy on the role reads no logs
    queue_command(world, server, "logs-find", args, who="people_a", expect=403)


def test_probe_DM_312_every_container_has_its_logs(world: World) -> None:
    """``logs-tail`` of an entry's service with the person's count; the count
    is the machine's form (no number of the Panel): none, or not a count, is
    refused before the queue."""
    box = registered(world)
    server = server_of(world, box)
    good = {"entry": "shop", "service": "auth", "lines": "300"}
    made = queue_command(world, server, "logs-tail", good)
    assert isinstance(made, dict)
    for bad in ({"entry": "shop", "service": "auth"}, {**good, "lines": "0"}):
        queue_command(world, server, "logs-tail", bad, expect=422)
    given = take(box)
    assert given is not None and given["args"] == good
    fact = {
        "entry": "shop",
        "service": "auth",
        "count": 2,
        "lines": [
            {"time": "2026-12-15T11:00:01Z", "line": "one"},
            {"time": "2026-12-15T11:00:02Z", "line": "two"},
        ],
    }
    ran(box, R1, "logs-tail", str(made["id"]), [step("logs_tail", fact)])
    [found] = page(world, server, R1)["findings"]["steps"]
    assert found["verify"] == fact


def test_probe_DM_312_tests_on_a_test_server_only(world: World) -> None:
    """ "Run tests" is a button of a test server and queued there; on prod
    there is no button, and the command is refused before the queue."""
    test_box = registered(world)
    prod_box = on_prod(world)
    on_test = world.call("super", "GET", f"{API}/{server_of(world, test_box)}/verbs")
    on_prodn = world.call("super", "GET", f"{API}/{server_of(world, prod_box)}/verbs")
    assert isinstance(on_test, list) and isinstance(on_prodn, list)
    assert "test" in {b["verb"] for b in on_test}
    assert "test" not in {b["verb"] for b in on_prodn}
    assert queue_command(world, server_of(world, test_box), "test") is not None
    refused = queue_command(
        world, server_of(world, prod_box), "test", who="super", expect=422
    )
    assert "role test alone" in json.dumps(refused)


def _red_update(world: World, box: FakeBox, server: uuid.UUID) -> str:
    """An ``update`` whose key has no access: red at once (DM-309)."""
    made = queue_command(world, server, "update")
    assert isinstance(made, dict)
    assert take(box) is not None
    fact = {"repo": "git@github.com:o/a.git"}
    ran(
        box,
        R1,
        "update",
        str(made["id"]),
        [step("deploy_key", fact, "failed", "a")],
        green=False,
    )
    return str(made["id"])


def test_probe_DM_312_the_key_added_runs_the_deploy_again(world: World) -> None:
    """ "I added the key": ``key-check`` names the red run; its green verdict
    puts that run's command in the queue again -- its verb and arguments,
    asked by the same person -- once, whatever comes again; a red one puts
    nothing (the pair)."""
    box = registered(world)
    server = server_of(world, box)
    _red_update(world, box, server)
    seen = page(world, server, R1)
    assert seen["can_key_check"] is True and seen["can_stop"] is False
    body = {"verb": "key-check", "args": {}, "confirmed": True, "repeat_run": R1}
    made = world.call("staff_a", "POST", f"{API}/{server}/commands", body, expect=201)
    assert isinstance(made, dict)
    assert take(box) is not None
    keys = {
        "repos": [{"repo": "git@github.com:o/a.git", "access": True, "answer": []}],
        "ok": 1,
        "total": 1,
    }
    ran(
        box,
        R2,
        "key-check",
        str(made["id"]),
        [step("key_check", keys, stack="pridem-keys")],
    )
    assert commands(world, server, "update", "queued") == 1
    by = query_scalar(
        world.url,
        f"SELECT requested_by FROM commands WHERE server_id = '{server}' "
        "AND verb = 'update' AND state = 'queued'",
    )
    assert by == world.people["staff_a"].id  # who pressed, not who updated
    # the verdict sent again (the agent's history): nothing more
    ran(
        box,
        R2,
        "key-check",
        str(made["id"]),
        [step("key_check", keys, stack="pridem-keys")],
    )
    assert commands(world, server, "update", "queued") == 1


def test_a_red_key_check_runs_nothing_again(world: World) -> None:
    box = registered(world)
    server = server_of(world, box)
    _red_update(world, box, server)
    body = {"verb": "key-check", "args": {}, "confirmed": True, "repeat_run": R1}
    made = world.call("admin_a", "POST", f"{API}/{server}/commands", body, expect=201)
    assert isinstance(made, dict) and take(box) is not None
    keys = {
        "repos": [{"repo": "git@github.com:o/a.git", "access": False, "answer": []}],
        "ok": 0,
        "total": 1,
    }
    ran(
        box,
        R2,
        "key-check",
        str(made["id"]),
        [step("key_check", keys, "failed", "pridem-keys")],
        green=False,
    )
    assert commands(world, server, "update", "queued") == 0


def test_a_key_check_names_a_run_of_its_server_that_is_over(world: World) -> None:
    box = registered(world)
    server = server_of(world, box)
    path = f"{API}/{server}/commands"
    # repeat_run with another verb; a run that is not there
    world.call(
        "admin_a",
        "POST",
        path,
        {"verb": "doctor", "args": {}, "repeat_run": R1},
        expect=422,
    )
    world.call(
        "admin_a",
        "POST",
        path,
        {"verb": "key-check", "args": {}, "repeat_run": R1},
        expect=422,
    )
    made = queue_command(world, server, "update")
    assert isinstance(made, dict) and take(box) is not None
    header = header_line(R1, verb="update", command=str(made["id"]))
    box.send("POST", f"/runs/{R1}/events", {"from_seq": 1, "events": [header]})
    world.call(
        "admin_a",
        "POST",
        path,
        {"verb": "key-check", "args": {}, "repeat_run": R1},
        expect=409,
    )
    # the run over: key-check names it; another verb never does
    ran(box, R1, "update", str(made["id"]), [], green=False)
    world.call(
        "admin_a",
        "POST",
        path,
        {"verb": "doctor", "args": {}, "repeat_run": R1},
        expect=422,
    )
    queue_command(world, server, "doctor")  # the pair: doctor alone is queued


def test_a_destructive_run_is_not_run_again_by_itself(world: World) -> None:
    """A destructive command is confirmed by a person: no repeat by itself --
    its permission is never the one of ``key-check``."""
    box = registered(world)
    server = server_of(world, box)
    execute(
        world.url,
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state, "
        "confirmed_at, run_id) VALUES ('00000000-0000-0000-0000-00000000aa01', "
        f"'{server}', 'reinstall', '{{\"confirm\": \"alpha-test-1\"}}'::jsonb, "
        f"'{world.people['admin_a'].id}', 'done', now(), '{R1}')",
        f"INSERT INTO runs (run_id, server_id, command_id) VALUES ('{R1}', "
        f"'{server}', '00000000-0000-0000-0000-00000000aa01')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, verified, "
        f"signed_on_send, report_llm) VALUES ('{R1}', '{server}', '{{}}'::jsonb, "
        "'s', true, false, 'r')",
    )
    body = {"verb": "key-check", "args": {}, "confirmed": True, "repeat_run": R1}
    made = world.call("admin_a", "POST", f"{API}/{server}/commands", body, expect=201)
    assert isinstance(made, dict) and take(box) is not None
    keys = {"repos": [], "ok": 0, "total": 0}
    ran(
        box,
        R2,
        "key-check",
        str(made["id"]),
        [step("key_check", keys, stack="pridem-keys")],
    )
    assert commands(world, server, "reinstall", "queued") == 0


def test_probe_DM_312_a_verb_s_output_whole(world: World) -> None:
    """The output of a product's command -- every line, as the box gave it --
    is on the run's page, whatever its length."""
    box = registered(world)
    server = server_of(world, box)
    output = [f"line {n} of the report" for n in range(3000)]
    fact = {"verb": "report", "service": "app", "exit_code": 0, "output": output}
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{R1}', '{server}')",
    )
    raw = {
        "steps": [step("project_verb", fact, stack="shop")],
        "result": "green",
        "exit_code": 0,
        "finished": "2026-12-15T12:00:05Z",
    }
    execute(
        world.url,
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, verified, "
        f"signed_on_send, report_llm) VALUES ('{R1}', '{server}', "
        f"'{json.dumps(raw)}'::jsonb, 's', true, false, 'r')",
    )
    [found] = page(world, server, R1)["findings"]["steps"]
    assert found["verify"]["output"] == output


def test_probe_DM_312_a_running_run_is_stopped(world: World) -> None:
    """While the box runs a command, the queue gives its ``stop-run`` alone --
    nothing else -- and the box's ``stopped`` makes it done. The pair: the
    queued command behind it waits for the run's end."""
    box = registered(world)
    server = server_of(world, box)
    made = queue_command(world, server, "update")
    assert isinstance(made, dict) and take(box) is not None
    header = header_line(R1, verb="update", command=str(made["id"]))
    box.send("POST", f"/runs/{R1}/events", {"from_seq": 1, "events": [header]})
    assert page(world, server, R1)["can_stop"] is True
    queue_command(world, server, "doctor")
    stop = queue_command(world, server, "stop-run", {"run_id": R1}, confirmed=True)
    assert isinstance(stop, dict)
    given = take(box)
    assert given is not None and (given["verb"], given["args"]) == (
        "stop-run",
        {"run_id": R1},
    )
    assert take(box) is None  # the doctor waits: a run holds the box
    answer = box.send("POST", f"/commands/{stop['id']}/stopped", {"run_id": R1})
    assert answer.status_code == 204, answer.text
    state = f"SELECT state FROM commands WHERE id = '{stop['id']}'"
    assert query_scalar(world.url, state) == "done"
    again = box.send("POST", f"/commands/{stop['id']}/stopped", {"run_id": R1})
    assert again.status_code == 204
    assert (
        query_scalar(
            world.url,
            "SELECT count(*) FROM audit WHERE action = 'command.stopped'",
        )
        == 1
    )
    ran(box, R1, "update", str(made["id"]), [], green=False)
    assert take(box) is not None  # the doctor, now


def test_a_stop_is_of_a_run_of_the_server_that_runs(world: World) -> None:
    box = registered(world)
    server = server_of(world, box)
    queue_command(world, server, "stop-run", {"run_id": R1}, confirmed=True, expect=422)
    made = queue_command(world, server, "status")
    assert isinstance(made, dict) and take(box) is not None
    ran(box, R1, "status", str(made["id"]), [])
    queue_command(world, server, "stop-run", {"run_id": R1}, confirmed=True, expect=409)
    assert page(world, server, R1)["can_stop"] is False
    # no button of the card: the run's page has it
    buttons = world.call("super", "GET", f"{API}/{server}/verbs")
    assert isinstance(buttons, list)
    assert "stop-run" not in {b["verb"] for b in buttons}


def test_stopped_is_a_stop_run_of_this_box(world: World) -> None:
    box = registered(world)
    other = registered(world, "alpha-test-2")
    server = server_of(world, box)
    made = queue_command(world, server, "update")
    assert isinstance(made, dict) and take(box) is not None
    box.send(
        "POST",
        f"/runs/{R1}/events",
        {"from_seq": 1, "events": [header_line(R1, "update", str(made["id"]))]},
    )
    stop = queue_command(world, server, "stop-run", {"run_id": R1}, confirmed=True)
    assert isinstance(stop, dict) and take(box) is not None
    foreign = other.send("POST", f"/commands/{stop['id']}/stopped", {"run_id": R1})
    assert (foreign.status_code, foreign.json()) == (403, {"code": "run-foreign"})
    not_stop = box.send("POST", f"/commands/{made['id']}/stopped", {"run_id": R1})
    assert not_stop.json() == {"code": "run-foreign"}
    assert (
        query_scalar(world.url, f"SELECT state FROM commands WHERE id = '{stop['id']}'")
        == "taken"
    )


def test_two_polls_give_one_stop_once(
    world: World, migrated_db: str, redis_url: str
) -> None:
    """Two polls of a busy box at once, five rounds: the stop is given once,
    never a 500 -- the index leaves a stop beside the run's command."""
    box = registered(world)
    server = server_of(world, box)
    made = queue_command(world, server, "update")
    assert isinstance(made, dict) and take(box) is not None
    for _ in range(5):
        execute(
            world.url,
            "INSERT INTO commands (id, server_id, verb, args, requested_by, state) "
            f"VALUES ('{uuid.uuid4()}', '{server}', 'stop-run', "
            f'\'{{"run_id": "{R1}"}}\'::jsonb, '
            f"'{world.people['admin_a'].id}', 'queued')",
        )

        async def both() -> list[int]:
            served = access_app(migrated_db, redis_url)
            core = inner_app(served).state.core
            transport = httpx.ASGITransport(app=served)
            path = f"{AGENT}/commands/next"
            try:
                async with httpx.AsyncClient(
                    transport=transport, base_url="http://t", headers=FRONTEND
                ) as client:
                    answers = await asyncio.gather(
                        *(
                            client.get(path, headers=box.headers("GET", path, b""))
                            for _ in range(2)
                        )
                    )
            finally:
                await core.engine.dispose()
                await core.redis.aclose()
            return sorted(answer.status_code for answer in answers)

        assert asyncio.run(both()) == [200, 204]
    assert commands(world, server, "stop-run", "taken") == 5


def test_a_stop_beside_a_run_goes_down_and_up(migrated_db: str) -> None:
    """Migration 0012 goes down -- a stop taken beside a run is expired, the
    old index holds again -- and up."""
    from alembic import command

    from tests.conftest import alembic_config

    project = "00000000-0000-0000-0000-0000000000a1"
    user = "00000000-0000-0000-0000-0000000000c1"
    server = "00000000-0000-0000-0000-0000000000b1"
    execute(
        migrated_db,
        "INSERT INTO projects (id, slug, name, kind, repo) VALUES "
        f"('{project}', 'p', 'P', 'product', 'git@github.com:o/p.git')",
        f"INSERT INTO users (id, telegram_id) VALUES ('{user}', 1)",
        "INSERT INTO servers (id, project_id, name, role) VALUES "
        f"('{server}', '{project}', 'runs', 'test')",
        "INSERT INTO commands (id, server_id, verb, args, requested_by, state, "
        "repeat_run) VALUES "
        f"('00000000-0000-0000-0000-0000000000d1', '{server}', 'update', "
        f"'{{}}'::jsonb, '{user}', 'taken', NULL), "
        f"('00000000-0000-0000-0000-0000000000d2', '{server}', 'stop-run', "
        f"'{{}}'::jsonb, '{user}', 'taken', NULL), "
        f"('00000000-0000-0000-0000-0000000000d3', '{server}', 'key-check', "
        f"'{{}}'::jsonb, '{user}', 'queued', '{R1}')",
    )
    command.downgrade(alembic_config(), "0011")
    assert (
        query_scalar(
            migrated_db,
            "SELECT state FROM commands "
            "WHERE id = '00000000-0000-0000-0000-0000000000d2'",
        )
        == "expired"
    )
    command.upgrade(alembic_config(), "head")
    assert (
        query_scalar(
            migrated_db, "SELECT count(*) FROM commands WHERE repeat_run IS NULL"
        )
        == 3
    )
    command.downgrade(alembic_config(), "0011")
    command.upgrade(alembic_config(), "head")


def test_a_run_s_lines_and_verdict_have_their_own_limit() -> None:
    """The logs of a box and a command's whole output are facts of a verdict,
    and again in its report: the prefix ``/agent/v1/runs/`` takes 16M, the
    rest of the route keeps its 1M. Read as the machine reads it."""
    primer = Path(__file__).parents[2] / "primer.yaml"
    product = load_primer_yaml(primer)
    assert product.host is not None
    api = product.host.routes["api"]
    assert api.max_body == "1M"
    located = {head: rest for head, *rest in _paths("api", api)}
    [head] = [h for h in located if h.endswith("/agent/v1/runs/")]
    assert head.split()[-2] != "="  # a prefix: runs/<run_id>/events, /verdict
    assert located[head] == [None, True, "16M"]


def _green_key_check(world: World, box: FakeBox, server: uuid.UUID) -> None:
    body = {"verb": "key-check", "args": {}, "confirmed": True, "repeat_run": R1}
    made = world.call("admin_a", "POST", f"{API}/{server}/commands", body, expect=201)
    assert isinstance(made, dict) and take(box) is not None
    keys = {"repos": [], "ok": 0, "total": 0}
    checked = [step("key_check", keys, stack="pridem-keys")]
    ran(box, R2, "key-check", str(made["id"]), checked)


def test_a_person_who_lost_the_permission_runs_nothing_again(world: World) -> None:
    """The person pressed, then lost the permission before the verdict: no
    repeat in their name."""
    box = registered(world)
    server = server_of(world, box)
    _red_update(world, box, server)
    body = {"verb": "key-check", "args": {}, "confirmed": True, "repeat_run": R1}
    made = world.call("staff_a", "POST", f"{API}/{server}/commands", body, expect=201)
    assert isinstance(made, dict) and take(box) is not None
    execute(
        world.url,
        "UPDATE memberships SET revoked_at = now() "
        f"WHERE user_id = '{world.people['staff_a'].id}'",
    )
    keys = {"repos": [], "ok": 0, "total": 0}
    checked = [step("key_check", keys, stack="pridem-keys")]
    ran(box, R2, "key-check", str(made["id"]), checked)
    assert commands(world, server, "update", "queued") == 0


def test_a_run_of_another_permission_is_not_run_again_by_itself(world: World) -> None:
    """``seed`` needs ``seeds``, not what ``key-check`` needed: the person
    showed no right to it by the button -- no repeat by itself."""
    box = registered(world)
    server = server_of(world, box)
    made = queue_command(world, server, "seed", {"profile": "demo"})
    assert isinstance(made, dict) and take(box) is not None
    ran(box, R1, "seed", str(made["id"]), [], green=False)
    _green_key_check(world, box, server)
    assert commands(world, server, "seed", "queued") == 0


def test_the_index_of_the_model_is_the_migration_s(migrated_db: str) -> None:
    """The model's index of "one taken per server" leaves ``stop-run`` out as
    the migrated base does -- read from the base, not from the migration.
    Changed by DM-377, by the dispatcher's word: and ``key-look``."""
    from sqlalchemy import Index

    from app.agent.models import Command

    [index] = [
        i
        for i in Command.__table_args__
        if isinstance(i, Index) and i.name == "uq_commands_one_taken"
    ]
    model = str(index.dialect_options["postgresql"]["where"])
    assert model == "state = 'taken' AND verb NOT IN ('stop-run', 'key-look')"
    base = query_scalar(
        migrated_db,
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_commands_one_taken'",
    )
    assert isinstance(base, str)
    assert "((state)::text = 'taken'::text)" in base, base
    assert "<> ALL" in base and "'stop-run'" in base and "'key-look'" in base, base
