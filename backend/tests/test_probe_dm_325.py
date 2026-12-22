"""Probes of DM-325 (the Panel's side): a test server updated to the head of
its branch by an address with a token and once a day, without the Panel's
screen; its answer; one update at a time.

The machine's side (v0.1.28: the head of the branch, "nothing new", the
passport against the new commit) is the machine's DM-325: here the verdicts
are of its declared form."""

# ruff: noqa: S608 -- the SQL is the tests' own

import asyncio
import json
import uuid
from datetime import UTC, date, datetime, timedelta

import httpx2

from app.agent.autoupdate import busy_round, daily_round, update_now
from app.agent.models import AutoUpdate
from app.core.state import Core
from tests.conftest import execute, query_scalar
from tests.failing import inner_app
from tests.ops import OpsSide
from tests.people import World
from tests.test_passport import read, server

API = "/api/v1/servers"
HOOK = "/hook/update"
BRANCH = "deploy-machine"


def _block(
    world: World,
    sid: uuid.UUID,
    who: str = "staff_a",
    daily: str | None = None,
    expect: int = 200,
) -> dict[str, object]:
    body = {"branch": BRANCH, "daily_at": daily}
    found = world.call(who, "PUT", f"{API}/{sid}/auto-update", body, expect=expect)
    assert isinstance(found, dict)
    return found


def _hook(world: World, token: str | None, method: str = "POST") -> httpx2.Response:
    # changed by DM-249: Starlette's TestClient runs on httpx2 once `mcp`
    # brings it -- its answer is httpx2's
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    answer: httpx2.Response = world.client.request(method, HOOK, headers=headers)
    return answer


def _commands(world: World, sid: uuid.UUID) -> object:
    return query_scalar(
        world.url,
        "SELECT json_agg(json_build_object('verb', verb, 'args', args, "
        "'state', state) ORDER BY requested_at) FROM commands "
        f"WHERE server_id = '{sid}'",
    )


def _core(world: World) -> Core:
    core = inner_app(world.client.app).state.core
    assert isinstance(core, Core)
    return core


def _verdict(world: World, sid: uuid.UUID, result: str, steps: list[object]) -> None:
    command = query_scalar(
        world.url,
        f"SELECT id FROM commands WHERE server_id = '{sid}' AND state = 'queued'",
    )
    run_id = f"2026-12-17T06:00:00Z-{uuid.uuid4().hex[:4]}"
    body = {
        "run_id": run_id,
        "verb": "update",
        "result": result,
        "finished": "2026-12-17T06:03:00Z",
        "steps": steps,
    }
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id, command_id) VALUES "
        f"('{run_id}', '{sid}', '{command}')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
        f"$${json.dumps(body)}$$::jsonb, 'sig', true, false, '')",
        f"UPDATE commands SET state = 'done', run_id = '{run_id}' "
        f"WHERE id = '{command}'",
    )


def test_probe_DM_325_a_token_queues_an_update(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The token, made with the block, queues ``update`` of its server -- the
    command of "Apply" -- with its branch in the passport first, on behalf of
    its maker; the pair: the block and the address of another server are its
    own. Changed by DM-325's fix (the dispatcher's word 21.12): the answer
    names the update's command, ``id``."""
    sid = server(ops_world, age=ops_side.box_public)
    other = server(ops_world, "alpha-test-2", age=ops_side.box_public)
    made = _block(ops_world, sid)
    token = made["token"]
    assert isinstance(token, str) and token.startswith("pu_")
    assert made["branch"] == BRANCH and made["daily_at"] is None
    assert str(made["address"]).endswith(HOOK)
    assert made["last"] == {
        "id": None,
        "state": "none",
        "reason": None,
        "commit": None,
        "run_url": None,
    }
    seen = ops_world.call("people_a", "GET", f"{API}/{sid}/auto-update", expect=200)
    assert isinstance(seen, dict) and seen["token"] == token  # in the open (0.3)
    version = read(ops_world, sid)["version"]
    answer = _hook(ops_world, token)
    assert answer.status_code == 202, answer.text
    said = answer.json()
    assert said["state"] == "running"
    queued_id = query_scalar(
        ops_world.url, f"SELECT id::text FROM commands WHERE server_id = '{sid}'"
    )
    assert said["id"] == queued_id
    assert (
        said["run_url"].startswith("https://")
        and f"/servers/{sid}/commands/" in said["run_url"]
    )
    assert _commands(ops_world, sid) == [
        {"verb": "update", "args": {}, "state": "queued"}
    ]
    assert _commands(ops_world, other) is None
    fields = read(ops_world, sid)["fields"]
    assert isinstance(fields, list)
    assert {"path": ["product", "ref"], "value": BRANCH} in fields
    assert read(ops_world, sid)["version"] == version + 1  # type: ignore[operator]
    maker = query_scalar(
        ops_world.url, f"SELECT requested_by FROM commands WHERE server_id = '{sid}'"
    )
    assert str(maker) == str(ops_world.people["staff_a"].id)
    via = query_scalar(
        ops_world.url,
        "SELECT details->>'via' FROM audit WHERE action = 'auto-update.queue'",
    )
    assert via == "token"
    assert query_scalar(ops_world.url, "SELECT count(*) FROM auto_updates") == 1


def test_probe_DM_325_a_foreign_or_revoked_token_is_401(
    ops_world: World, ops_side: OpsSide
) -> None:
    """No token, a token of no form, an unknown one, one replaced by "New",
    one revoked -- 401, nothing queued; the pair -- the new one works. Only
    the update's permission makes, renews and revokes."""
    sid = server(ops_world, age=ops_side.box_public)
    _block(ops_world, sid, who="people_a", expect=403)
    old = _block(ops_world, sid)["token"]
    assert isinstance(old, str)
    for token in (None, "not-a-token", "pu_" + "x" * 43):
        assert _hook(ops_world, token).status_code == 401
    renewed = ops_world.call("staff_a", "POST", f"{API}/{sid}/auto-update/token", {})
    assert isinstance(renewed, dict)
    new = renewed["token"]
    assert new != old
    assert _hook(ops_world, old).status_code == 401
    assert _hook(ops_world, old, "GET").status_code == 401
    assert _hook(ops_world, new, "GET").json()["state"] == "none"
    ops_world.call("people_a", "DELETE", f"{API}/{sid}/auto-update", expect=403)
    ops_world.call("staff_a", "DELETE", f"{API}/{sid}/auto-update", expect=204)
    assert _hook(ops_world, new).status_code == 401
    assert _commands(ops_world, sid) is None
    gone = ops_world.call("staff_a", "GET", f"{API}/{sid}/auto-update", expect=200)
    assert gone is None


def test_probe_DM_325_test_role_alone(ops_world: World, ops_side: OpsSide) -> None:
    """No block on a server of another role; a token whose server became prod
    is refused with its reason, nothing queued; the pair -- test again, queued."""
    prod = server(ops_world, "alpha-prod", role="prod", age=ops_side.box_public)
    _block(ops_world, prod, who="super", expect=409)
    sid = server(ops_world, age=ops_side.box_public)
    token = _block(ops_world, sid)["token"]
    execute(ops_world.url, f"UPDATE servers SET role = 'prod' WHERE id = '{sid}'")
    refused = _hook(ops_world, str(token))
    assert refused.status_code == 409
    assert refused.json()["reason"]["code"] == "not-test"
    assert _commands(ops_world, sid) is None
    execute(ops_world.url, f"UPDATE servers SET role = 'test' WHERE id = '{sid}'")
    assert _hook(ops_world, str(token)).status_code == 202


def test_probe_DM_325_one_at_a_time(ops_world: World, ops_side: OpsSide) -> None:
    """A second call while the first is queued or taken -- "already running",
    nothing more queued; three writers at once (two calls and the daily
    round) -- one command, no deadlock. Changed by DM-325's fix (the
    dispatcher's word 21.12): the box's lock held by another verb is no
    refusal -- the update is queued."""
    sid = server(ops_world, age=ops_side.box_public)
    token = str(_block(ops_world, sid, daily="00:00")["token"])
    execute(
        ops_world.url,
        f"UPDATE auto_updates SET last_day = current_date WHERE server_id = '{sid}'",
    )
    assert _hook(ops_world, token).status_code == 202
    second = _hook(ops_world, token)
    assert second.status_code == 409
    assert second.json()["state"] == "running"
    assert second.json()["reason"]["code"] == "already-running"
    execute(
        ops_world.url,
        "UPDATE commands SET state = 'taken', taken_at = now() "
        f"WHERE server_id = '{sid}'",
    )
    assert _hook(ops_world, token).status_code == 409
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )
    execute(
        ops_world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict) "
        f"VALUES ('{sid}', now(), now(), '0.1.28', 1, '[\"r-console\"]', '[]')",
    )
    assert _hook(ops_world, token).status_code == 202  # another verb's lock
    execute(
        ops_world.url,
        f"UPDATE server_states SET lock_open_by = '[]' WHERE server_id = '{sid}'",
        f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'",
    )
    execute(
        ops_world.url,
        f"UPDATE auto_updates SET last_day = NULL WHERE server_id = '{sid}'",
    )

    core = _core(ops_world)

    async def one() -> str:
        async with core.sessions() as session, session.begin():
            row = await session.get(AutoUpdate, sid)
            assert row is not None
            made = await update_now(session, core, row, "token")
            if made.queued:
                return "queued"
            assert made.answer.reason is not None
            return made.answer.reason.code

    async def race() -> list[object]:
        return list(await asyncio.gather(one(), one(), daily_round(core)))

    portal = ops_world.client.portal
    assert portal is not None
    first, again, daily = portal.call(asyncio.wait_for, race(), 30)
    outcomes = [str(first), str(again), "queued" if daily else "already-running"]
    assert sorted(outcomes) == ["already-running", "already-running", "queued"]
    queued = query_scalar(
        ops_world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{sid}' AND state = 'queued'",
    )
    assert queued == 1


def test_probe_DM_325_the_schedule_queues_the_same(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Before the time -- nothing; at it -- the same update, once that day; a
    day whose update could not be queued (a run going) -- the next round; a
    new day -- again; the time off -- never."""
    sid = server(ops_world, age=ops_side.box_public)
    _block(ops_world, sid, daily="06:00")
    core = _core(ops_world)
    portal = ops_world.client.portal
    assert portal is not None
    day = datetime(2026, 12, 18, tzinfo=UTC)
    assert portal.call(daily_round, core, day + timedelta(hours=5, minutes=59)) == []
    assert portal.call(daily_round, core, day + timedelta(hours=6)) == [sid]
    assert portal.call(daily_round, core, day + timedelta(hours=7)) == []
    assert _commands(ops_world, sid) == [
        {"verb": "update", "args": {}, "state": "queued"}
    ]
    last = query_scalar(ops_world.url, "SELECT last_day FROM auto_updates")
    assert last == date(2026, 12, 18)
    via = query_scalar(
        ops_world.url,
        "SELECT details->>'via' FROM audit WHERE action = 'auto-update.queue'",
    )
    assert via == "schedule"
    # the next day, the first still queued: not queued, the day still open
    next_day = day + timedelta(days=1, hours=6)
    assert portal.call(daily_round, core, next_day) == []
    assert query_scalar(ops_world.url, "SELECT last_day FROM auto_updates") == last
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )
    assert portal.call(daily_round, core, next_day + timedelta(minutes=1)) == [sid]
    # off
    _block(ops_world, sid, daily=None)
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}'"
    )
    assert portal.call(daily_round, core, day + timedelta(days=5, hours=6)) == []


def test_probe_DM_325_the_answer_says_state_and_commit(
    ops_world: World, ops_side: OpsSide
) -> None:
    """``GET`` with the token: running while queued; done with the commit the
    run stood up (nothing new -- the same, green); failed with the machine's
    code and words of the refused passport, whole. Changed by DM-325's fix:
    ``run_url`` is the command's page, before the run and after."""
    sid = server(ops_world, age=ops_side.box_public)
    token = str(_block(ops_world, sid)["token"])
    assert _hook(ops_world, token, "GET").json()["state"] == "none"
    _hook(ops_world, token)
    assert _hook(ops_world, token, "GET").json()["state"] == "running"
    commit = "0123456789abcdef0123456789abcdef01234567"
    _verdict(
        ops_world,
        sid,
        "green",
        # the machine's form (v0.1.28): ``head`` of ``fetch_root``; another
        # step's commit is not the release's
        [
            {
                "stack": "pridem-sources",
                "name": "fetch_root",
                "status": "ok",
                "verify": {"head": commit, "release": "r1", "new": False},
            },
            {
                "stack": "shop",
                "name": "checkout",
                "status": "ok",
                "verify": {"head": "f" * 40},
            },
        ],
    )
    done = _hook(ops_world, token, "GET").json()
    assert done["state"] == "done" and done["commit"] == commit
    assert f"/servers/{sid}/commands/" in done["run_url"]
    assert done["reason"] is None
    _hook(ops_world, token)
    _verdict(
        ops_world,
        sid,
        "red",
        [
            {
                "stack": "pridem-fit",
                "name": "product_fit",
                "status": "failed",
                "reason": {
                    "code": "product_fit:product-fit",
                    "ref": BRANCH,
                    "domains": ["auth"],
                    "options": ["login"],
                    "asked": [],
                    "params": [],
                },
            }
        ],
    )
    failed = _hook(ops_world, token, "GET").json()
    assert failed["state"] == "failed" and failed["commit"] is None
    assert failed["reason"]["code"] == "product_fit:product-fit"
    assert failed["reason"]["step"] == "pridem-fit/product_fit"
    words = failed["reason"]["words"]
    assert words.startswith(f"the passport lacks what {BRANCH} declares")
    assert "auth" in words and "login" in words
    # a second update the box refused at once (the agent of v0.1.28): failed,
    # the machine's ``box-busy`` and its words
    _hook(ops_world, token)
    busy = {"refused": "box-busy", "holder_unread": "starting", "processes": []}
    execute(
        ops_world.url,
        "UPDATE commands SET state = 'refused', refusal = 'refused-before-run', "
        f"refusal_reason = '{json.dumps(busy)}'::jsonb "
        f"WHERE server_id = '{sid}' AND state = 'queued'",
    )
    # changed by DM-325's fix (item 5, the dispatcher's word 21.12): the box
    # busy is no failure -- running while the Panel queues it again; failed
    # after 30 minutes, in the Panel's words
    waiting = _hook(ops_world, token, "GET").json()
    assert waiting["state"] == "running" and waiting["reason"] is None
    execute(
        ops_world.url,
        "UPDATE commands SET requested_at = now() - interval '31 minutes' "
        f"WHERE server_id = '{sid}' AND state = 'refused'",
    )
    refused = _hook(ops_world, token, "GET").json()
    assert refused["state"] == "failed"
    assert refused["reason"] == {
        "code": "box-busy",
        "step": None,
        "words": "the server was busy for 30 minutes",
    }
    # the agent's own refusal, nothing said by the machine: its code
    _hook(ops_world, token)
    execute(
        ops_world.url,
        "UPDATE commands SET state = 'refused', refusal = 'expired' "
        f"WHERE server_id = '{sid}' AND state = 'queued'",
    )
    expired = _hook(ops_world, token, "GET").json()
    assert expired["state"] == "failed" and expired["reason"]["code"] == "expired"


def test_probe_DM_325_the_auto_update_block(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The block keeps the branch and the daily time (UTC); a new time opens
    the day again; a branch of no form is refused; a person outside the
    project sees nothing."""
    sid = server(ops_world, age=ops_side.box_public)
    made = _block(ops_world, sid, daily="06:00")
    assert made["daily_at"] == "06:00"
    execute(ops_world.url, "UPDATE auto_updates SET last_day = current_date")
    again = _block(ops_world, sid, daily="07:30")
    assert again["daily_at"] == "07:30" and again["token"] == made["token"]
    assert query_scalar(ops_world.url, "SELECT last_day FROM auto_updates") is None
    bad = {"branch": "-x y", "daily_at": None}
    ops_world.call("staff_a", "PUT", f"{API}/{sid}/auto-update", bad, expect=422)
    late = {"branch": BRANCH, "daily_at": "25:00"}
    ops_world.call("staff_a", "PUT", f"{API}/{sid}/auto-update", late, expect=422)
    ops_world.call("outsider", "GET", f"{API}/{sid}/auto-update", expect=404)


def test_a_refused_argument_is_said(ops_world: World, ops_side: OpsSide) -> None:
    """DM-312 (reopened): the machine's model refuses an argument -- the
    answer names it and says why (a pattern grep -E does not take is the
    machine's words on the screen); no value is repeated."""
    sid = server(ops_world, age=ops_side.box_public)
    body = {
        "verb": "logs-find",
        "args": {
            "pattern": "x",
            "since": "24h",
            "lines": "40",
            "nonsense": "secret-ish",
        },
        "confirmed": True,
    }
    found = ops_world.call("super", "POST", f"{API}/{sid}/commands", body, expect=422)
    assert isinstance(found, dict)
    said = json.dumps(found)
    assert "the arguments of logs-find: nonsense:" in said
    assert "secret-ish" not in said


def test_probe_DM_325_declared_lives_on_v0_1_28(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The pin v0.1.28: the Panel asks ``declared`` in the form the machine
    takes (its own arguments' model), and reads the fact by the machine's own
    model (``declared.v1``) -- the step's other keys aside; the card has the
    version's commands. The pair: a fact the machine's model refuses (no
    ``commit``) is no fact -- the reading goes on."""
    from pridem.stacks.declared import Declared
    from pridem.verbs import VERBS

    sid = server(ops_world, age=ops_side.box_public)
    execute(
        ops_world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict, "
        "snapshot) VALUES "
        f"('{sid}', now(), now(), '0.1.28', 1, '[]', '[]', "
        """'{"components": {"product": {"release": "v1.2.0"}}}')""",
    )
    asked = ops_world.call("super", "POST", f"{API}/{sid}/declared", {"ref": "v1.2.0"})
    assert isinstance(asked, dict) and asked["state"] == "reading"
    args = query_scalar(
        ops_world.url,
        f"SELECT args FROM commands WHERE server_id = '{sid}' AND verb = 'declared'",
    )
    assert args == {"ref": "v1.2.0"}
    VERBS["declared"].args.model_validate(args)  # the machine takes it

    fact = Declared.model_validate(
        {
            "ref": "v1.2.0",
            "commit": "0123456789abcdef0123456789abcdef01234567",
            "domains": [{"name": "auth", "stack": "shop", "when": "login"}],
            "options": [{"name": "login", "required": False}],
            "asked": [{"stack": "shop", "key": "OAUTH_SECRET", "when": "login"}],
            "params": [{"stack": "shop", "key": "TIMEZONE", "when": None}],
            "verbs": [
                {
                    "stack": "shop",
                    "name": "setrole",
                    "args": ["user", "role"],
                    "roles": ["test"],
                    "destructive": False,
                }
            ],
        }
    ).model_dump(mode="json")

    def verdict(verify: dict[str, object]) -> None:
        run_id = f"2026-12-17T12:00:00Z-{uuid.uuid4().hex[:4]}"
        body = {
            "run_id": run_id,
            "verb": "declared",
            "result": "green",
            "finished": "2026-12-17T12:00:05Z",
            "steps": [
                {
                    "stack": "pridem-declared",
                    "name": "declared",
                    "status": "ok",
                    "verify": verify,
                }
            ],
        }
        execute(
            ops_world.url,
            f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id}', '{sid}')",
            "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
            f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
            f"$${json.dumps(body)}$$::jsonb, 'sig', true, false, '')",
        )

    verdict({k: v for k, v in fact.items() if k != "commit"})
    card = ops_world.call("super", "GET", f"{API}/{sid}/declared", expect=200)
    assert isinstance(card, dict) and card["state"] == "reading"
    verdict({**fact, "stack": "pridem-declared"})
    card = ops_world.call("super", "GET", f"{API}/{sid}/declared", expect=200)
    assert isinstance(card, dict) and card["state"] == "read"
    assert card["fact"] == fact
    assert [verb["name"] for verb in card["fact"]["verbs"]] == ["setrole"]


# --- DM-325's fix (21.12): one answer to one update ---------------------------


def test_probe_DM_325_fix_one_address_from_queue_to_verdict(
    ops_world: World, ops_side: OpsSide
) -> None:
    """``202`` -> its run begun -> its verdict come: ``id`` and ``run_url``
    the same in every answer -- the command's page. The pair: a done command
    whose verdict has not come is ``running``, not ``failed``."""
    sid = server(ops_world, age=ops_side.box_public)
    token = str(_block(ops_world, sid)["token"])
    made = _hook(ops_world, token)
    assert made.status_code == 202
    first = made.json()
    seen = [first]
    run_id = "2026-12-21T06:00:00Z-ab12"
    execute(
        ops_world.url,
        f"INSERT INTO runs (run_id, server_id, command_id) VALUES "
        f"('{run_id}', '{sid}', '{first['id']}')",
        f"UPDATE commands SET state = 'taken', taken_at = now(), run_id = '{run_id}' "
        f"WHERE id = '{first['id']}'",
    )
    seen.append(_hook(ops_world, token, "GET").json())
    execute(
        ops_world.url, f"UPDATE commands SET state = 'done' WHERE id = '{first['id']}'"
    )
    pending = _hook(ops_world, token, "GET").json()
    assert pending["state"] == "running" and pending["reason"] is None
    seen.append(pending)
    body = {
        "run_id": run_id,
        "verb": "update",
        "result": "green",
        "finished": "2026-12-21T06:03:00Z",
        "steps": [],
    }
    execute(
        ops_world.url,
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
        f"$${json.dumps(body)}$$::jsonb, 'sig', true, false, '')",
    )
    done = _hook(ops_world, token, "GET").json()
    assert done["state"] == "done"
    seen.append(done)
    assert {(said["id"], said["run_url"]) for said in seen} == {
        (
            first["id"],
            f"https://panel.example.test/servers/{sid}/commands/{first['id']}",
        )
    }


def test_probe_DM_325_fix_another_command_is_no_refusal(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A ``declared`` going (the server's page read) and the box's lock held
    by it -- the update is queued, ``202``. The pair: an update going --
    ``409`` with its ``id``, and ``GET`` says it running, the same ``id``."""
    sid = server(ops_world, age=ops_side.box_public)
    token = str(_block(ops_world, sid)["token"])
    execute(
        ops_world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict) "
        f"VALUES ('{sid}', now(), now(), '0.1.30', 1, '[\"r-declared\"]', '[]')",
    )
    reading = ops_world.call("super", "POST", f"{API}/{sid}/declared", {"ref": "main"})
    assert isinstance(reading, dict) and reading["state"] == "reading"
    execute(
        ops_world.url,
        "UPDATE commands SET state = 'taken', taken_at = now() "
        f"WHERE server_id = '{sid}' AND verb = 'declared'",
    )
    queued = _hook(ops_world, token)
    assert queued.status_code == 202, queued.text
    going = queued.json()
    again = _hook(ops_world, token)
    assert again.status_code == 409
    said = again.json()
    assert (said["id"], said["state"], said["run_url"]) == (
        going["id"],
        "running",
        going["run_url"],
    )
    assert said["reason"]["code"] == "already-running"
    read = _hook(ops_world, token, "GET").json()
    assert (read["id"], read["state"]) == (going["id"], "running")


def test_probe_DM_325_fix_a_person_s_update_is_the_answer(
    ops_world: World, ops_side: OpsSide
) -> None:
    """An update a person queued ("Apply") going: the token's call is ``409``
    with that update, and the token's ``GET`` follows it to its verdict. The
    pair: once it is done, a call queues anew -- ``202``, another ``id``."""
    sid = server(ops_world, age=ops_side.box_public)
    token = str(_block(ops_world, sid)["token"])
    applied = ops_world.call(
        "super",
        "POST",
        f"{API}/{sid}/passport/apply",
        {"confirmed": True},
        expect=201,
    )
    assert isinstance(applied, dict)
    refused = _hook(ops_world, token)
    assert refused.status_code == 409
    assert refused.json()["id"] == applied["id"]
    assert _hook(ops_world, token, "GET").json()["id"] == applied["id"]
    execute(
        ops_world.url,
        f"UPDATE commands SET state = 'expired' WHERE id = '{applied['id']}'",
    )
    expired = _hook(ops_world, token, "GET").json()
    assert (expired["id"], expired["state"]) == (applied["id"], "failed")
    anew = _hook(ops_world, token)
    assert anew.status_code == 202 and anew.json()["id"] != applied["id"]


def test_probe_DM_325_fix_the_box_busy_is_tried_again(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The box refused the update ``box-busy``: ``running``, the same ``id``;
    a minute after, the Panel queues the same command again; its run green --
    ``done``, the same ``id``. The pairs: before the minute -- not yet; 30
    minutes from the call -- no more, ``failed``; another update queued
    meanwhile -- it waits."""
    sid = server(ops_world, age=ops_side.box_public)
    token = str(_block(ops_world, sid)["token"])
    first = _hook(ops_world, token).json()
    busy = {"refused": "box-busy", "holder_unread": "starting", "processes": []}

    def refuse(command_id: str, minutes_ago: int) -> None:
        execute(
            ops_world.url,
            "UPDATE commands SET state = 'refused', refusal = 'refused-before-run', "
            f"refusal_reason = '{json.dumps(busy)}'::jsonb, "
            f"taken_at = now() - interval '{minutes_ago} minutes' "
            f"WHERE id = '{command_id}'",
        )

    core = _core(ops_world)
    portal = ops_world.client.portal
    assert portal is not None
    refuse(first["id"], 0)
    said = _hook(ops_world, token, "GET").json()
    assert (said["id"], said["state"]) == (first["id"], "running")
    assert portal.call(busy_round, core) == []  # not a minute yet
    refuse(first["id"], 2)
    again = portal.call(busy_round, core)
    assert [str(found) for found in again] == [first["id"]]
    assert _commands(ops_world, sid) == [
        {"verb": "update", "args": {}, "state": "queued"}
    ]
    _verdict(ops_world, sid, "green", [])
    done = _hook(ops_world, token, "GET").json()
    assert (done["id"], done["state"], done["run_url"]) == (
        first["id"],
        "done",
        first["run_url"],
    )
    # 30 minutes from the call: no more
    second = _hook(ops_world, token).json()
    assert second["id"] != first["id"]
    refuse(second["id"], 2)
    execute(
        ops_world.url,
        "UPDATE commands SET requested_at = now() - interval '30 minutes' "
        f"WHERE id = '{second['id']}'",
    )
    assert portal.call(busy_round, core) == []
    said = _hook(ops_world, token, "GET").json()
    assert said["state"] == "failed" and said["id"] == second["id"]
    # another update queued meanwhile: the refused one waits
    third = _hook(ops_world, token).json()
    refuse(third["id"], 2)
    ops_world.call(
        "super", "POST", f"{API}/{sid}/passport/apply", {"confirmed": True}, expect=201
    )
    assert portal.call(busy_round, core) == []
    waits = _hook(ops_world, token, "GET").json()
    assert (waits["id"], waits["state"]) == (third["id"], "running")
