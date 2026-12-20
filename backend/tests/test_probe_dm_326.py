"""Probes of DM-326 (the Panel's side, part 2): the window "Apply on the
server" says only what really changes -- a package's version as the machine
names it, a branch by the commit that stands, a service back to the lock
below what runs warned of; one apply at a time.

The snapshot is of the machine's form (``pridem.report.box_snapshot``, the
pin v0.1.28): a package's release ``<repo>@<commit12>``, its tag's ``ref``
without ``v``. The names are neutral (the owner's rule)."""

# ruff: noqa: S608 -- the SQL is the tests' own

import asyncio
import json
import uuid

import httpx
import yaml

from app.passports.changes import Change, changes_of, services_of, wanted_of
from tests.conftest import FRONTEND, execute, query_scalar
from tests.ops import PASSPORT, OpsSide
from tests.people import World
from tests.test_passport import server

API = "/api/v1/servers"
HEAD = "ceaf412abcd1" + "0" * 28


def _brand(ref: str, kind: str, release: str, head: str | None) -> dict[str, object]:
    remote: dict[str, object] = {"tags": []}
    if head is not None:
        remote["head"] = {"commit": head, "committed_at": "2026-12-20T10:00:00Z"}
    return {
        "slot": "texts",
        "repo": "shop-texts",
        "ref": ref,
        "kind": kind,
        "release": release,
        "remote": remote,
    }


def test_probe_DM_326_version_with_v_is_one() -> None:
    """A package on a tag: the passport's ``0.3.0`` and the box's ``0.3.0``
    are one -- no line. The pair: another version -- its line, the version as
    the passport has it."""
    package: dict[str, object] = {
        "repo": "git@github.com:o/shop-texts.git",
        "version": "0.3.0",
    }
    box = {"brand texts": _brand("0.3.0", "tag", "shop-texts@0.3.0", None)}
    same: dict[str, object] = {"packages": {"texts": package}}
    assert changes_of(wanted_of(same), box) == []
    newer: dict[str, object] = {"packages": {"texts": {**package, "version": "0.4.0"}}}
    assert changes_of(wanted_of(newer), box) == [
        Change(component="brand texts", now="0.3.0", will="0.4.0")
    ]


def test_probe_DM_326_branch_by_its_commit() -> None:
    """A package on a branch: its release ``<repo>@<commit12>`` is the head
    of the branch in the box's mirror -- no line. The pair: the mirror's head
    is another commit -- the line, by the commits."""
    branch: dict[str, object] = {"packages": {"texts": {"repo": "r", "branch": "main"}}}
    wanted = wanted_of(branch)
    stands = {"brand texts": _brand("main", "branch", "shop-texts@ceaf412abcd1", HEAD)}
    assert changes_of(wanted, stands) == []
    newer = {
        "brand texts": _brand("main", "branch", "shop-texts@ceaf412abcd1", "b" * 40)
    }
    assert changes_of(wanted, newer) == [
        Change(
            component="brand texts",
            now="main @ ceaf412abcd1",
            will="main @ bbbbbbbbbbbb",
        )
    ]


def _services(*rows: dict[str, object]) -> dict[str, object]:
    return {"components": {"services": list(rows)}}


def test_probe_DM_326_lower_service_warned() -> None:
    """A service tried past the lock goes back to it with the apply: its
    line, ``lower`` when the lock is below what runs. The pairs: tried below
    the lock -- a line, not lower; at the lock -- no line; the product's ref
    changing -- the lock of the new one is not known here: no ``lower``."""
    above = {"stack": "pay", "release": "0.9.0", "locked": "0.8.0", "tried": True}
    below = {"stack": "mail", "release": "4.2.0", "locked": "4.3.0", "tried": True}
    kept = {"stack": "chat", "release": "1.0.0", "locked": "1.0.0", "tried": False}
    found = services_of(_services(above, below, kept), product_moves=False)
    assert found == [
        Change(component="service pay", now="0.9.0", will="0.8.0", lower=True),
        Change(component="service mail", now="4.2.0", will="4.3.0", lower=False),
    ]
    assert found[0].model_dump() == {
        "component": "service pay",
        "now": "0.9.0",
        "will": "0.8.0",
        "lower": True,
    }
    assert "lower" not in found[1].model_dump()  # the line of DM-310's form
    moving = services_of(_services(above), product_moves=True)
    assert moving == [Change(component="service pay", now="0.9.0", will=None)]


def _commands(world: World, sid: uuid.UUID) -> int:
    found = query_scalar(
        world.url,
        f"SELECT count(*) FROM commands WHERE server_id = '{sid}' AND verb = 'update'",
    )
    assert isinstance(found, int)
    return found


def test_probe_DM_326_apply_already_running(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The passport applied: while its update is queued, taken or its run
    holds the box, the changes say it running and another apply is refused,
    nothing queued; two applies at once -- one command. The pair: the update
    done -- an apply queues again."""
    sid = server(ops_world, age=ops_side.box_public)
    apply = f"{API}/{sid}/passport/apply"
    changes = f"{API}/{sid}/passport/changes"
    made = ops_world.call("super", "POST", apply, {"confirmed": True}, expect=201)
    assert isinstance(made, dict)
    said = ops_world.call("super", "GET", changes, expect=200)
    assert isinstance(said, dict)
    assert said["running"] == {"command_id": made["id"], "run_id": None}
    refused = ops_world.call("super", "POST", apply, {"confirmed": True}, expect=409)
    assert isinstance(refused, dict) and "already running" in json.dumps(refused)
    run_id = "2026-12-20T10:00:00Z-ab12"
    execute(
        ops_world.url,
        f"INSERT INTO runs (run_id, server_id, command_id, verb) VALUES "
        f"('{run_id}', '{sid}', '{made['id']}', 'update')",
        f"UPDATE commands SET state = 'taken', taken_at = now(), run_id = '{run_id}' "
        f"WHERE id = '{made['id']}'",
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict) "
        f"VALUES ('{sid}', now(), now(), '0.1.28', 1, '[\"{run_id}\"]', '[]')",
    )
    said = ops_world.call("super", "GET", changes, expect=200)
    assert isinstance(said, dict)
    assert said["running"] == {"command_id": made["id"], "run_id": run_id}
    ops_world.call("super", "POST", apply, {"confirmed": True}, expect=409)
    assert _commands(ops_world, sid) == 1
    # the pair: the run ended, the command done -- nothing running
    execute(
        ops_world.url,
        f"UPDATE commands SET state = 'done' WHERE id = '{made['id']}'",
        f"UPDATE server_states SET lock_open_by = '[]' WHERE server_id = '{sid}'",
    )
    said = ops_world.call("super", "GET", changes, expect=200)
    assert isinstance(said, dict) and said["running"] is None

    # two at once: the project's lock holds them one after the other
    app = ops_world.client.app
    headers = {**ops_world.people["super"].headers, **FRONTEND}

    async def race() -> list[int]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:

            async def one() -> int:
                found = await client.post(
                    apply, json={"confirmed": True}, headers=headers
                )
                return found.status_code

            return list(await asyncio.gather(one(), one()))

    portal = ops_world.client.portal
    assert portal is not None
    codes = portal.call(asyncio.wait_for, race(), 30)
    assert sorted(codes) == [201, 409]
    assert _commands(ops_world, sid) == 2


def _passport_fields(world: World, sid: uuid.UUID) -> dict[str, object]:
    found = world.call("super", "GET", f"{API}/{sid}/passport", expect=200)
    assert isinstance(found, dict)
    fields = found["fields"]
    assert isinstance(fields, list)
    return {".".join(f["path"]): f["value"] for f in fields}


def _lock_verdict(world: World, sid: uuid.UUID, verified: bool = True) -> None:
    run_id = f"2026-12-20T12:00:00Z-{uuid.uuid4().hex[:4]}"
    body = {
        "run_id": run_id,
        "verb": "update",
        "result": "green",
        "finished": "2026-12-20T12:05:00Z",
        "steps": [
            {"stack": "pridem-sources", "name": "check_lock", "status": "ok"},
        ],
        "report": {
            "failures": [],
            "incomplete": [],
            "warnings": [
                {
                    "stack": "pridem-sources",
                    "name": "check_lock",
                    "code": "check_lock:lock-reached",
                    "service": "pay",
                    "version": "0.9.0",
                }
            ],
        },
    }
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id}', '{sid}')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
        f"$${json.dumps(body)}$$::jsonb, 'sig', {str(verified).lower()}, false, '')",
    )


def test_probe_DM_326_service_up_into_passport(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A service's version goes into the passport of a test server
    (``services.<stack>.version``, the machine v0.1.29, rule 20) and the window
    says it -- the lock below it; the machine's green verdict that the lock
    reached it takes it away (a version of the passport, no apply), and the
    changes say so. The pairs: on prod the loader refuses it; a version above
    what the lock reached stays; an unverified verdict changes nothing."""
    from app.ops.passport import checked
    from app.passports.pins import drop_round
    from app.passports.store import text_of
    from app.passports.work import secrets_key
    from tests.test_probe_dm_325 import _core

    sid = server(ops_world, age=ops_side.box_public)
    field = f"{API}/{sid}/passport/field"
    base = _passport_fields(ops_world, sid)  # read: the field is new
    version = ops_world.call("super", "GET", f"{API}/{sid}/passport", expect=200)
    assert isinstance(version, dict) and base
    ops_world.call(
        "super",
        "PUT",
        field,
        {
            "base": version["base"],
            "path": ["services", "pay", "version"],
            "value": "0.9.0",
        },
        expect=200,
    )
    assert _passport_fields(ops_world, sid)["services.pay.version"] == "0.9.0"
    snapshot = {
        "components": {
            "services": [
                {
                    "stack": "pay",
                    "release": "v0.8.0",
                    "locked": "v0.8.0",
                    "tried": False,
                    "by_passport": False,
                }
            ]
        }
    }
    execute(
        ops_world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict, "
        f"snapshot) VALUES ('{sid}', now(), now(), '0.1.29', 1, '[]', '[]', "
        f"'{json.dumps(snapshot)}')",
    )
    said = ops_world.call("super", "GET", f"{API}/{sid}/passport/changes", expect=200)
    assert isinstance(said, dict) and isinstance(said["changes"], list)
    services = [c for c in said["changes"] if c["component"].startswith("service ")]
    assert services == [{"component": "service pay", "now": "v0.8.0", "will": "v0.9.0"}]
    # the pair: on prod the machine's loader refuses the field
    whole = yaml.safe_load(PASSPORT.format(name="alpha-prod"))
    whole["server"]["role"] = "prod"
    whole["product"]["ref"] = "v1.0.0"
    whole["services"] = {"pay": {"version": "0.9.0"}}
    prod = checked(text_of(whole).encode())
    assert prod.problems == ["services.pay [R20.service-version-role]"]
    del whole["services"]
    assert checked(text_of(whole).encode()).problems == []

    core = _core(ops_world)
    portal = ops_world.client.portal
    assert portal is not None

    async def round_() -> list[uuid.UUID]:
        return await drop_round(core, await secrets_key(core))

    # an unverified verdict changes nothing
    _lock_verdict(ops_world, sid, verified=False)
    assert portal.call(round_) == []
    _lock_verdict(ops_world, sid)
    assert portal.call(round_) == [sid]
    after = _passport_fields(ops_world, sid)
    assert not any(path.startswith("services.") for path in after)
    dropped = query_scalar(
        ops_world.url,
        "SELECT details::text FROM audit WHERE action = 'passport.pin_dropped' "
        f"AND object_id = '{sid}'",
    )
    assert isinstance(dropped, str) and '"pay": "0.9.0"' in dropped
    said = ops_world.call("super", "GET", f"{API}/{sid}/passport/changes", expect=200)
    assert isinstance(said, dict) and said["reached"] == {"pay": "0.9.0"}
    # the pair: a version above what the lock reached stays
    now = ops_world.call("super", "GET", f"{API}/{sid}/passport", expect=200)
    assert isinstance(now, dict)
    ops_world.call(
        "super",
        "PUT",
        field,
        {"base": now["base"], "path": ["services", "pay", "version"], "value": "1.0.0"},
        expect=200,
    )
    assert portal.call(round_) == []
    assert _passport_fields(ops_world, sid)["services.pay.version"] == "1.0.0"
    said = ops_world.call("super", "GET", f"{API}/{sid}/passport/changes", expect=200)
    assert isinstance(said, dict) and said["reached"] == {}


def test_probe_DM_326_an_older_box_keeps_its_card() -> None:
    """A box of a machine before v0.1.29 sends its services without
    ``by_passport``: read as none held -- its card stays. The pair: another
    key it does not send is a refusal, as before."""
    from pridem.report.box_snapshot import BoxSnapshot
    from pydantic import ValidationError

    from app.agent.tolerant import known_of
    from tests.test_dm_238 import new_machine

    old = new_machine()
    read = known_of(BoxSnapshot, old)
    assert read.components is not None
    services = read.components.services
    assert isinstance(services, list) and services
    assert [service.by_passport for service in services] == [False]
    components = old["components"]
    assert isinstance(components, dict)
    broken = {
        **old,
        "components": {
            **components,
            "services": [{"stack": "store", "release": "v1.0.0", "tried": False}],
        },
    }
    try:
        known_of(BoxSnapshot, broken)
    except ValidationError as error:
        assert any(e["loc"][-1] == "locked" for e in error.errors())
    else:
        raise AssertionError("a service without its lock is read")
