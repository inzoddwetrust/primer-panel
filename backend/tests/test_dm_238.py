"""What the server's card reads of the new heartbeat (DM-238): the components
and the machine's parts as the machine says them, each entry's database and
jobs; a box of an older machine, which says none of them, is read all the
same. And a line of the history carries what its run acted on and found."""
# ruff: noqa: S608

import json

from tests.conftest import execute
from tests.people import World
from tests.test_fleet import server as fleet_server
from tests.test_fleet import snapshot

API = "/api/v1/servers"
HEAD = "0123456789abcdef0123456789abcdef01234567"

COMPONENTS: dict[str, object] = {
    "machine": {"version": "0.1.14"},
    "product": {
        "stack": "alpha",
        "release": HEAD,
        "ref": "dev",
        "kind": "branch",
        "instance": "beta",
        "remote": {
            "head": {"commit": HEAD, "committed_at": "2026-11-29T10:00:00Z"},
            "tags": [
                {"tag": "v1.2.0", "commit": HEAD, "tagged_at": "2026-11-29T10:00:00Z"}
            ],
        },
    },
    "brand": [
        {
            "slot": "skin",
            "repo": "git@github.com:o/brand.git",
            "ref": "main",
            "kind": "branch",
            "release": "fedcba987654",
            "remote": {"unmeasured": "no-key"},
        }
    ],
    "services": [
        {"stack": "store", "release": "v4.2.0", "locked": "v4.2.0", "tried": False}
    ],
}
PARTS: list[dict[str, object]] = [
    {"part": "agent", "state": "active"},
    {"part": "timer:gc", "state": "active", "next_at": "2026-11-30T02:00:00Z"},
]


def new_machine() -> dict[str, object]:
    state = snapshot()
    stacks = state["stacks"]
    assert isinstance(stacks, list)
    entry = stacks[0]["entries"][0]
    entry["database"] = True
    # changed by DM-241: a job names the compose service it runs as
    entry["jobs"] = [
        {
            "job": "migrate",
            "service": "migrate",
            "last": {"result": "ok", "at": "2026-11-28T10:00:00Z"},
        },
        {"job": "seed", "service": "seed"},
    ]
    return {**state, "components": COMPONENTS, "machine_parts": PARTS}


def test_the_card_has_the_components_and_parts_as_the_machine_says(
    world: World,
) -> None:
    sid = fleet_server(world, "alpha-test", state=new_machine())
    card = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict)
    # changed by DM-326 (the pin v0.1.29): a box of a machine before it says
    # no `by_passport` -- the card reads its absence, no service held;
    # changed by DM-338 (the pin v0.1.30): nor `newest` -- not known
    services = COMPONENTS["services"]
    assert isinstance(services, list)
    assert card["components"] == {
        **COMPONENTS,
        "services": [
            {**service, "by_passport": False, "newest": None} for service in services
        ],
    }
    assert card["machine_parts"] == PARTS
    [entry] = card["stacks"][0]["entries"]
    assert entry["database"] is True
    assert entry["jobs"] == [
        {
            "job": "migrate",
            "service": "migrate",
            "last": {"result": "ok", "at": "2026-11-28T10:00:00Z"},
        },
        {"job": "seed", "service": "seed"},
    ]


def test_an_older_machine_s_box_is_read_all_the_same(world: World) -> None:
    """Its heartbeat says no components: the card has none, and the rest."""
    sid = fleet_server(world, "alpha-test", state=snapshot())
    card = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict)
    assert card["components"] is None and card["machine_parts"] is None
    [entry] = card["stacks"][0]["entries"]
    assert entry["database"] is None and entry["jobs"] is None
    # the pair: the stacks are there
    assert entry["services"][0]["service"] == "app"


def test_unmeasured_parts_and_database_are_said_so(world: World) -> None:
    state = new_machine()
    state["machine_parts"] = {"unmeasured": "docker-unreachable"}
    stacks = state["stacks"]
    assert isinstance(stacks, list)
    stacks[0]["entries"][0]["database"] = {"unmeasured": "compose-unread"}
    sid = fleet_server(world, "alpha-test", state=state)
    card = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict)
    assert card["machine_parts"] == {"unmeasured": "docker-unreachable"}
    assert card["stacks"][0]["entries"][0]["database"] is None


def test_a_line_of_the_history_has_its_arguments_and_findings(world: World) -> None:
    sid = fleet_server(world, "alpha-test", state=snapshot())
    run_id = "2026-11-28T10:00:00Z-ab01"
    body = {
        "run_id": run_id,
        "verb": "db dump",
        "args": {"action": "dump", "stack": "alpha"},
        "result": "green",
        "finished": "2026-11-28T10:00:05Z",
        "steps": [
            {
                "stack": "alpha",
                "name": "db_dump",
                "phase": "data",
                "order": 1,
                "status": "ok",
                "verify": {"stack": "alpha", "path": "/p", "bytes": 1},
            }
        ],
        "report": {"failures": [], "incomplete": []},
    }
    text = json.dumps(body).replace("'", "''")
    execute(
        world.url,
        "INSERT INTO runs (run_id, server_id, verb) VALUES "
        f"('{run_id}', '{sid}', 'db dump')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, verified, "
        f"signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', '{text}'::jsonb, "
        "'sig', true, true, 'r')",
        "INSERT INTO runs (run_id, server_id) VALUES "
        f"('2026-11-28T11:00:00Z-ab02', '{sid}')",
    )
    rows = world.call("super", "GET", f"{API}/{sid}/runs", expect=200)
    assert isinstance(rows, list)
    by_id = {row["run_id"]: row for row in rows}
    done = by_id[run_id]
    assert done["args"] == {"action": "dump", "stack": "alpha"}
    assert done["findings"]["steps"][0]["verify"] == {
        "stack": "alpha",
        "path": "/p",
        "bytes": 1,
    }
    assert done["verdict"] == {"result": "green", "verified": True}
    # a run with no verdict yet: neither
    running = by_id["2026-11-28T11:00:00Z-ab02"]
    assert running["args"] is None and running["findings"] is None
    assert running["running"] is True
