"""Probes of DM-380: what a branch declares is read anew -- the fact of a
branch grows old with each of its commits (the owner's word 23.12). The
passport's page, opening, is given the fact held and the reading anew
queued, once; the page follows it to its end -- a green verdict, the new
fact; a red one or a command that did not run, the reason; a release and a
commit are read once, as before. The card reads by the commit the box runs.

The machine's ``declared`` on fixtures (its verdicts written as the box sends
them); the names are neutral (the owner's rule)."""

# ruff: noqa: S608 -- the SQL is the tests' own

import asyncio
import json
import uuid

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

import app.agent.declared as declared_module
from app.agent.declared import is_branch
from tests.conftest import FRONTEND, execute, query_scalar
from tests.ops import OpsSide
from tests.people import World
from tests.test_passport import server
from tests.test_probe_dm_323 import FACT

API = "/api/v1/servers"
OLD = "0123456789abcdef0123456789abcdef01234567"
NEW = "89abcdef0123456789abcdef0123456789abcdef"
BRANCH = "deploy-next"


def _fact(ref: str, commit: str, *options: str) -> dict[str, object]:
    return {
        **FACT,
        "ref": ref,
        "commit": commit,
        "options": [{"name": name, "required": False} for name in options],
    }


def _box(world: World, sid: uuid.UUID, snap: object = None) -> None:
    body = "NULL" if snap is None else f"'{json.dumps(snap)}'::jsonb"
    execute(
        world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict, "
        f"snapshot) VALUES ('{sid}', now(), '2026-12-23T10:00:00Z', '0.1.33', 1, "
        f"'[]', '[]', {body})",
    )


def _verdict(
    world: World,
    sid: uuid.UUID,
    fact: dict[str, object] | None,
    at: str,
    *,
    command: object = None,
) -> str:
    """A verdict of ``declared`` as the box sends it: green with the fact,
    or red (``fact`` None) by the machine's reason; the command it answers
    done by it."""
    run_id = f"{at}-{uuid.uuid4().hex[:4]}"
    step: dict[str, object] = (
        {"stack": "pridem", "name": "declared", "status": "ok", "verify": fact}
        if fact is not None
        else {
            "stack": "pridem",
            "name": "declared",
            "status": "failed",
            "reason": {"code": "declared:ref-missing", "ref": BRANCH},
        }
    )
    body = {
        "run_id": run_id,
        "verb": "declared",
        "result": "green" if fact is not None else "red",
        "finished": at,
        "steps": [step],
    }
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id}', '{sid}')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
        f"$${json.dumps(body)}$$::jsonb, 'sig', true, false, '')",
    )
    if command is not None:
        execute(
            world.url,
            f"UPDATE commands SET state = 'done', run_id = '{run_id}' "
            f"WHERE id = '{command}'",
        )
    return run_id


def _ask(world: World, sid: uuid.UUID, ref: str, **more: object) -> dict[str, object]:
    found = world.call(
        "super", "POST", f"{API}/{sid}/declared", {"ref": ref, **more}, expect=200
    )
    assert isinstance(found, dict)
    return found


def _commands(world: World, sid: uuid.UUID) -> int:
    found = query_scalar(
        world.url,
        "SELECT count(*) FROM commands "
        f"WHERE server_id = '{sid}' AND verb = 'declared'",
    )
    assert isinstance(found, int)
    return found


def test_probe_DM_380_branch_read_anew(ops_world: World, ops_side: OpsSide) -> None:
    """A test server on a branch, its fact held: the page opening is given
    the fact held and the reading anew -- one command, however many pages
    open (a second page follows the same); asked without ``fresh`` (the
    following) -- nothing more queued. The pair: no fact held -- queued as
    before, ``reading``."""
    sid = server(ops_world, age=ops_side.box_public)
    _box(ops_world, sid)
    _verdict(ops_world, sid, _fact(BRANCH, OLD), "2026-12-21T10:00:00Z")
    first = _ask(ops_world, sid, BRANCH, fresh=True)
    assert first["state"] == "read"
    assert isinstance(first["fact"], dict) and first["fact"]["commit"] == OLD
    again = first["again"]
    assert isinstance(again, dict) and again["state"] == "reading"
    assert again["command_id"] is not None and again["why"] is None
    second = _ask(ops_world, sid, BRANCH, fresh=True)
    assert isinstance(second["again"], dict)
    assert second["again"]["command_id"] == again["command_id"]
    assert _commands(ops_world, sid) == 1
    plain = _ask(ops_world, sid, BRANCH)
    assert plain["state"] == "read" and plain["again"] is None
    assert _commands(ops_world, sid) == 1
    assert _ask(ops_world, sid, "other-branch", fresh=True)["state"] == "reading"
    assert _commands(ops_world, sid) == 2


def test_probe_DM_380_fresh_fact_replaces(ops_world: World, ops_side: OpsSide) -> None:
    """Followed: queued -- ``reading``; done by a green verdict -- the new
    fact, its new option, in place of the old; a red reading -- ``failed``
    by the machine's reason, the fact held stays; a command that did not run
    (expired, refused) -- ``failed`` by its state. A command of another ref
    or server is none of the page's -- 404."""
    sid = server(ops_world, age=ops_side.box_public)
    _box(ops_world, sid)
    _verdict(ops_world, sid, _fact(BRANCH, OLD), "2026-12-21T10:00:00Z")
    opened = _ask(ops_world, sid, BRANCH, fresh=True)
    assert isinstance(opened["again"], dict)
    command = opened["again"]["command_id"]
    waiting = _ask(ops_world, sid, BRANCH, follow=command)
    assert isinstance(waiting["again"], dict) and waiting["again"]["state"] == "reading"
    assert isinstance(waiting["fact"], dict) and waiting["fact"]["commit"] == OLD
    new = _fact(BRANCH, NEW, "meeting")
    _verdict(ops_world, sid, new, "2026-12-23T10:00:00Z", command=command)
    done = _ask(ops_world, sid, BRANCH, follow=command)
    assert isinstance(done["again"], dict) and done["again"]["state"] == "read"
    assert isinstance(done["fact"], dict) and done["fact"]["commit"] == NEW
    assert done["fact"]["options"] == [{"name": "meeting", "required": False}]
    assert _commands(ops_world, sid) == 1  # following queues nothing
    # a red reading: the reason; the fact held stays
    red = _ask(ops_world, sid, BRANCH, fresh=True)
    assert isinstance(red["again"], dict)
    red_command = red["again"]["command_id"]
    _verdict(ops_world, sid, None, "2026-12-23T11:00:00Z", command=red_command)
    failed = _ask(ops_world, sid, BRANCH, follow=red_command)
    assert isinstance(failed["again"], dict) and failed["again"]["state"] == "failed"
    assert failed["again"]["why"] == {"code": "declared:ref-missing", "ref": BRANCH}
    assert isinstance(failed["fact"], dict) and failed["fact"]["commit"] == NEW
    # a reading that did not run: its state, its refusal
    late = _ask(ops_world, sid, BRANCH, fresh=True)
    assert isinstance(late["again"], dict)
    late_command = late["again"]["command_id"]
    execute(
        ops_world.url,
        "UPDATE commands SET state = 'refused', refusal = 'box-busy' "
        f"WHERE id = '{late_command}'",
    )
    refused = _ask(ops_world, sid, BRANCH, follow=late_command)
    assert isinstance(refused["again"], dict)
    assert refused["again"]["why"] == {"code": "command-refused", "refusal": "box-busy"}
    gone = _ask(ops_world, sid, BRANCH, fresh=True)
    assert isinstance(gone["again"], dict)
    execute(
        ops_world.url,
        "UPDATE commands SET state = 'expired' "
        f"WHERE id = '{gone['again']['command_id']}'",
    )
    expired = _ask(ops_world, sid, BRANCH, follow=gone["again"]["command_id"])
    assert isinstance(expired["again"], dict)
    assert expired["again"]["why"] == {"code": "command-expired"}
    ops_world.call(
        "super",
        "POST",
        f"{API}/{sid}/declared",
        {"ref": "other-branch", "follow": command},
        expect=404,
    )
    ops_world.call(
        "super",
        "POST",
        f"{API}/{sid}/declared",
        {"ref": BRANCH, "follow": str(uuid.uuid4())},
        expect=404,
    )


def test_probe_DM_380_release_and_commit_as_before(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A release (``vX.Y.Z``, ``X.Y.Z``) and a whole commit, and any ref of a
    prod or preview server, are read once: the fact held, ``fresh`` queues
    nothing. The pair: a branch of a test server -- queued."""
    for ref in ("v1.2.0", "1.2.0", OLD):
        assert not is_branch(ref, "test"), ref
    for role in ("prod", "preview"):
        assert not is_branch(BRANCH, role), role
    assert is_branch(BRANCH, "test") and is_branch("abc1234", "test")
    test = server(ops_world, age=ops_side.box_public)
    _box(ops_world, test)
    for ref in ("v1.2.0", "1.2.0", OLD):
        _verdict(ops_world, test, _fact(ref, OLD), "2026-12-21T10:00:00Z")
        found = _ask(ops_world, test, ref, fresh=True)
        assert found["state"] == "read" and found["again"] is None, ref
    assert _commands(ops_world, test) == 0
    prod = server(ops_world, "alpha-prod-1", role="prod", age=ops_side.box_public)
    _box(ops_world, prod)
    _verdict(ops_world, prod, _fact(BRANCH, OLD), "2026-12-21T10:00:00Z")
    held = _ask(ops_world, prod, BRANCH, fresh=True)
    assert held["state"] == "read" and held["again"] is None
    assert _commands(ops_world, prod) == 0
    _verdict(ops_world, test, _fact(BRANCH, OLD), "2026-12-21T10:00:00Z")
    _ask(ops_world, test, BRANCH, fresh=True)
    assert _commands(ops_world, test) == 1  # the pair


def test_probe_DM_380_card_same_rule(ops_world: World, ops_side: OpsSide) -> None:
    """The card of a server on a branch reads by the commit the box runs:
    a new commit -- no fact of it (``absent``), never the old commit's; asked
    by that commit, the reading queued; its green verdict -- the card's
    commands. The pair: the old commit's fact stays the old commit's."""
    sid = server(ops_world, age=ops_side.box_public)
    product = {"stack": "alpha", "ref": BRANCH, "kind": "branch", "release": OLD}
    _box(ops_world, sid, {"components": {"product": product}})
    _verdict(ops_world, sid, _fact(OLD, OLD), "2026-12-21T10:00:00Z")
    card = ops_world.call("super", "GET", f"{API}/{sid}/declared", expect=200)
    assert isinstance(card, dict) and card["state"] == "read" and card["ref"] == OLD
    execute(
        ops_world.url,
        "UPDATE server_states SET snapshot = jsonb_set(snapshot, "
        f"'{{components,product,release}}', '\"{NEW}\"') WHERE server_id = '{sid}'",
    )
    card = ops_world.call("super", "GET", f"{API}/{sid}/declared", expect=200)
    assert isinstance(card, dict) and (card["ref"], card["state"]) == (NEW, "absent")
    asked = _ask(ops_world, sid, NEW)
    assert asked["state"] == "reading" and _commands(ops_world, sid) == 1
    _verdict(ops_world, sid, _fact(NEW, NEW), "2026-12-23T10:00:00Z")
    card = ops_world.call("super", "GET", f"{API}/{sid}/declared", expect=200)
    assert isinstance(card, dict) and card["state"] == "read"
    assert (
        isinstance(card["fact"], dict) and card["fact"]["verbs"][0]["name"] == "setrole"
    )


def test_two_pages_at_once_read_anew_once(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two pages of a server on a branch opened at once: the server's row
    holds them one after the other -- one reading anew, both follow it. The
    pair: the fact held is given to both. The look for a reading going is
    slowed, so that both pages are past it before either queues, but for the
    lock."""
    pending = declared_module._pending

    async def slow(
        session: AsyncSession, server_id: uuid.UUID, ref: str
    ) -> uuid.UUID | None:
        found = await pending(session, server_id, ref)
        await asyncio.sleep(0.3)
        return found

    monkeypatch.setattr(declared_module, "_pending", slow)
    sid = server(ops_world, age=ops_side.box_public)
    _box(ops_world, sid)
    _verdict(ops_world, sid, _fact(BRANCH, OLD), "2026-12-21T10:00:00Z")
    app = ops_world.client.app
    headers = {**ops_world.people["super"].headers, **FRONTEND}
    path = f"{API}/{sid}/declared"

    async def race() -> list[dict[str, object]]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:

            async def one() -> dict[str, object]:
                found = await client.post(
                    path, json={"ref": BRANCH, "fresh": True}, headers=headers
                )
                assert found.status_code == 200, found.text
                said = found.json()
                assert isinstance(said, dict)
                return said

            return list(await asyncio.gather(one(), one()))

    portal = ops_world.client.portal
    assert portal is not None
    both = portal.call(asyncio.wait_for, race(), 30)
    assert _commands(ops_world, sid) == 1
    commands = set()
    for said in both:
        again = said["again"]
        assert isinstance(again, dict)
        commands.add(again["command_id"])
        assert said["state"] == "read"
    assert len(commands) == 1
