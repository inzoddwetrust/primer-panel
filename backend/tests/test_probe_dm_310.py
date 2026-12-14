"""Probes of DM-310 (the Panel's side): the server's address on its card and
in the fleet; the passport's secrets in the open; the secrets outlive their
server and are offered to a new server of the project; what applying the
passport changes, for the one window "Apply on the server".

The names are neutral (the owner's rule). The SQL carries the tests' values."""

# ruff: noqa: S608 -- the SQL is the tests' own

import json

import pytest

from tests.conftest import execute, query_scalar
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World
from tests.test_agent import registered, server_of
from tests.test_manage import remove
from tests.test_passport import SECRET, read, server
from tests.test_probe_dm_218 import beat, row


def test_probe_DM_310_the_server_s_ip_is_shown(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A heartbeat through the Panel's own nginx (a private peer, X-Real-IP):
    its address on the fleet's row and the card; the pair -- a public peer's
    X-Real-IP is its own word, never taken: the peer is the address."""
    box = registered(world)
    sid = server_of(world, box)
    transport = world.client._transport
    monkeypatch.setattr(transport, "client", ("172.18.0.5", 40000))
    original = box.headers

    def with_real_ip(*given: object, **named: object) -> dict[str, str]:
        found: dict[str, str] = original(*given, **named)  # type: ignore[arg-type]
        return {**found, "X-Real-IP": "38.180.114.142"}

    monkeypatch.setattr(box, "headers", with_real_ip)
    beat(box, "0.1.25")
    assert row(world, "alpha-test-1")["ip"] == "38.180.114.142"
    card = world.call("super", "GET", f"/api/v1/servers/{sid}")
    assert isinstance(card, dict) and card["ip"] == "38.180.114.142"
    # the pair: from a public peer the header is not followed
    monkeypatch.setattr(transport, "client", ("81.2.69.160", 40000))
    beat(box, "0.1.25")
    assert row(world, "alpha-test-1")["ip"] == "81.2.69.160"


def test_probe_DM_310_secrets_are_read_in_the_open(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The reading of the passport gives each set secret's value; the pair --
    a switched-off one has none."""
    sid = server(ops_world, age=ops_side.box_public)
    secrets = read(ops_world, sid)["secrets"]
    assert isinstance(secrets, list)
    values = {f"{s['stack']}.{s['key']}": s["value"] for s in secrets}
    assert values == {
        "comms.TELEGRAM_BOT_TOKEN": SECRET,
        "comms.MAILGUN_API_KEY": None,
    }


def test_probe_DM_310_secrets_outlive_their_server(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A server removed: its secrets stay, of no server; a new server of the
    project is offered them, the removed named so; a member of another
    project sees none. The pair: before the removal the offer names the
    server alive."""
    sid = server(ops_world, age=ops_side.box_public)
    project = ops_world.projects["a"]
    path = f"/api/v1/projects/{project}/secrets"
    alive = ops_world.call("super", "GET", f"{path}?role=test")
    assert alive == [
        {
            "path": "comms.TELEGRAM_BOT_TOKEN",
            "value": SECRET,
            "server": SERVER,
            "role": "test",
            "deleted": False,
        }
    ]
    remove(ops_world, sid, "panel")
    kept = "SELECT count(*) FROM passport_secrets WHERE server_id IS NULL"
    assert query_scalar(ops_world.url, kept) == 1
    offered = ops_world.call("super", "GET", f"{path}?role=test")
    assert isinstance(offered, list) and len(offered) == 1
    assert offered[0]["value"] == SECRET and offered[0]["deleted"] is True
    assert offered[0]["role"] is None
    # a new server of the project takes it with "Use": its passport has it
    from tests.test_connect import create

    made = create(
        ops_world,
        PASSPORT.format(name="alpha-test-2"),
        secrets={"comms.TELEGRAM_BOT_TOKEN": str(offered[0]["value"])},
    )
    assert isinstance(made, dict)
    new = made["server"]
    assert isinstance(new, dict)
    taken = read(ops_world, new["id"])["secrets"]
    assert SECRET in json.dumps(taken)
    # another project's member: not found
    ops_world.call("staff_b", "GET", path, expect=404)


def _runs(world: World, sid: object, release: str, head: str) -> None:
    """The box's last full snapshot: the product on branch main, its release
    and the head of main in the box's mirror."""
    snapshot = {
        "components": {
            "product": {
                "stack": "alpha",
                "ref": "main",
                "kind": "branch",
                "release": release,
                "remote": {"head": {"commit": head, "committed_at": "x"}, "tags": []},
            },
            "brand": [],
        }
    }
    execute(
        world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict, "
        f"snapshot) VALUES ('{sid}', now(), 'x', '0.1.25', 1, '[]', '[]', "
        f"'{json.dumps(snapshot)}') ON CONFLICT (server_id) DO UPDATE "
        "SET snapshot = EXCLUDED.snapshot",
    )


def test_probe_DM_310_apply_says_what_changes(
    ops_world: World, ops_side: OpsSide
) -> None:
    """What applying the passport changes, a component a line: the branch's
    newer commit the box's mirror sees; a version put into the passport; the
    pair -- the head is what stands and the passport asks it: nothing."""
    sid = server(ops_world, age=ops_side.box_public)
    path = f"/api/v1/servers/{sid}/passport/changes"
    _runs(ops_world, sid, "aaaaaaa1111", "aaaaaaa1111ffff")
    same = ops_world.call("super", "GET", path, expect=200)
    assert isinstance(same, dict) and same["changes"] == []
    _runs(ops_world, sid, "aaaaaaa1111", "bbbbbbb2222ffff")
    newer = ops_world.call("super", "GET", path, expect=200)
    assert isinstance(newer, dict)
    assert newer["changes"] == [
        {
            "component": "product",
            "now": "main @ aaaaaaa1111",
            "will": "main @ bbbbbbb2222f",
        }
    ]
    base = read(ops_world, sid)["base"]
    ops_world.call(
        "super",
        "PUT",
        f"/api/v1/servers/{sid}/passport/field",
        {"base": base, "path": ["product", "ref"], "value": "v1.2.0"},
        expect=200,
    )
    put = ops_world.call("super", "GET", path, expect=200)
    assert isinstance(put, dict)
    assert put["changes"] == [{"component": "product", "now": "main", "will": "v1.2.0"}]
    assert put["version"] == base + 1  # type: ignore[operator]
