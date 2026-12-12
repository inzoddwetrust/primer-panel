"""What the server's page and the run's screen read (DM-229): one command of a
server, the copies of its databases and its releases from its verdicts, the
entries of its stacks, the facts of a run's verdict, the person's language.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import json
import uuid

from alembic import command

from tests.conftest import (
    FRONTEND_ORIGIN,
    SUPERADMIN_ID,
    alembic_config,
    execute,
    query_scalar,
)
from tests.people import World
from tests.signin import SignIn
from tests.test_fleet import server as fleet_server
from tests.test_fleet import snapshot
from tests.test_server_card import queue, server

API = "/api/v1/servers"


def verdict(
    world: World,
    server_id: uuid.UUID,
    run_id: str,
    body: dict[str, object],
    *,
    verified: bool = True,
) -> None:
    """A run and its verdict, as the box would have sent them."""
    full = {"run_id": run_id, **body}
    text = json.dumps(full).replace("'", "''")
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id}', '{server_id}')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        "verified, signed_on_send, report_llm) VALUES "
        f"('{run_id}', '{server_id}', '{text}'::jsonb, 'sig', {verified}, "
        "true, 'report')",
    )


def dump(entry: str, path: str, size: int, status: str = "ok") -> dict[str, object]:
    return {
        "stack": entry,
        "name": "db_dump",
        "phase": "data",
        "order": 1,
        "status": status,
        "verify": {"stack": entry, "path": path, "bytes": size, "sha256": "0" * 64},
    }


def run_id(n: int) -> str:
    return f"2026-11-{n:02d}T03:40:00Z-ab{n:02d}"


# --- one command --------------------------------------------------------------


def test_one_command_is_read_with_its_run(world: World) -> None:
    sid = server(world, "alpha-test")
    made = queue(world, sid, "doctor")
    assert isinstance(made, dict) and made["run_id"] is None
    found = world.call("super", "GET", f"{API}/{sid}/commands/{made['id']}", expect=200)
    assert isinstance(found, dict)
    assert (found["state"], found["verb"], found["run_id"]) == (
        "queued",
        "doctor",
        None,
    )
    execute(
        world.url,
        f"UPDATE commands SET state = 'taken', run_id = '{run_id(1)}' "
        f"WHERE id = '{made['id']}'",
    )
    found = world.call("super", "GET", f"{API}/{sid}/commands/{made['id']}", expect=200)
    assert isinstance(found, dict)
    assert (found["state"], found["run_id"]) == ("taken", run_id(1))


def test_a_command_of_another_server_is_not_found(world: World) -> None:
    mine = server(world, "alpha-test")
    other = server(world, "alpha-two")
    made = queue(world, other, "doctor")
    assert isinstance(made, dict)
    world.call("super", "GET", f"{API}/{mine}/commands/{made['id']}", expect=404)
    world.call("super", "GET", f"{API}/{mine}/commands/{uuid.uuid4()}", expect=404)
    # the pair: through its own server it is there
    world.call("super", "GET", f"{API}/{other}/commands/{made['id']}", expect=200)


def test_a_command_of_a_project_not_seen_is_not_found(world: World) -> None:
    sid = server(world, "beta-test", project="b")
    made = queue(world, sid, "doctor")
    assert isinstance(made, dict)
    world.call("admin_a", "GET", f"{API}/{sid}/commands/{made['id']}", expect=404)
    world.call("admin_b", "GET", f"{API}/{sid}/commands/{made['id']}", expect=200)


# --- copies -------------------------------------------------------------------


def test_copies_by_their_verbs_the_newest_first(world: World) -> None:
    sid = server(world, "alpha-test")
    verdict(
        world,
        sid,
        run_id(1),
        {
            "verb": "db dump",
            "result": "green",
            "finished": "2026-11-01T03:41:00Z",
            "steps": [dump("app", "/opt/pridem/backups/r1/app.dump", 1048576)],
        },
    )
    verdict(
        world,
        sid,
        run_id(2),
        {
            "verb": "backup",
            "result": "green",
            "finished": "2026-11-02T03:41:00Z",
            "steps": [
                dump("app", "/opt/pridem/backups/r2/app.dump", 2097152),
                dump("store", "/opt/pridem/backups/r2/store.dump", 4096),
            ],
        },
    )
    verdict(
        world,
        sid,
        run_id(3),
        {
            "verb": "db restore",
            "result": "incomplete",
            "finished": "2026-11-03T03:41:00Z",
            "steps": [dump("app", "/opt/pridem/backups/r3/app.dump", 3)],
        },
    )
    found = world.call("super", "GET", f"{API}/{sid}/copies", expect=200)
    assert found == [
        {
            "entry": "app",
            "path": "/opt/pridem/backups/r3/app.dump",
            "bytes": 3,
            "kind": "before_restore",
            "at": "2026-11-03T03:41:00Z",
            "run_id": run_id(3),
        },
        {
            "entry": "app",
            "path": "/opt/pridem/backups/r2/app.dump",
            "bytes": 2097152,
            "kind": "backup",
            "at": "2026-11-02T03:41:00Z",
            "run_id": run_id(2),
        },
        {
            "entry": "store",
            "path": "/opt/pridem/backups/r2/store.dump",
            "bytes": 4096,
            "kind": "backup",
            "at": "2026-11-02T03:41:00Z",
            "run_id": run_id(2),
        },
        {
            "entry": "app",
            "path": "/opt/pridem/backups/r1/app.dump",
            "bytes": 1048576,
            "kind": "manual",
            "at": "2026-11-01T03:41:00Z",
            "run_id": run_id(1),
        },
    ]


def test_no_copy_from_what_did_not_make_one(world: World) -> None:
    """A red verdict, an unverified one, a failed step, another verb, another
    server: none of them is a copy -- and the pair, a good one is."""
    sid = server(world, "alpha-test")
    other = server(world, "alpha-two")
    good = {"verb": "db dump", "result": "green", "finished": "2026-11-09T03:41:00Z"}
    verdict(
        world, sid, run_id(4), {**good, "result": "red", "steps": [dump("a", "/r", 1)]}
    )
    verdict(
        world, sid, run_id(5), {**good, "steps": [dump("a", "/u", 1)]}, verified=False
    )
    verdict(world, sid, run_id(6), {**good, "steps": [dump("a", "/f", 1, "failed")]})
    verdict(
        world, sid, run_id(7), {**good, "verb": "deploy", "steps": [dump("a", "/d", 1)]}
    )
    verdict(world, other, run_id(8), {**good, "steps": [dump("a", "/o", 1)]})
    verdict(world, sid, run_id(9), {**good, "steps": [dump("a", "/good", 1)]})
    found = world.call("super", "GET", f"{API}/{sid}/copies", expect=200)
    assert isinstance(found, list)
    assert [copy["path"] for copy in found] == ["/good"]


# --- releases -----------------------------------------------------------------


def released(
    verb: str,
    release: str,
    finished: str,
    *,
    result: str = "green",
    finalize: str = "ok",
    ref: str | None = None,
) -> dict[str, object]:
    return {
        "verb": verb,
        "args": {} if ref is None else {"ref": ref},
        "result": result,
        "finished": finished,
        "composition_after": {"shop": release, "store": "v4.2.0"},
        "steps": [
            {"stack": "shop", "name": "fetch_root", "phase": "source", "status": "ok"},
            {
                "stack": "shop",
                "name": "finalize",
                "phase": "finalize",
                "status": finalize,
            },
        ],
    }


def test_the_release_now_and_the_one_before(world: World) -> None:
    sid = server(world, "alpha-prod", role="prod")
    verdict(
        world, sid, run_id(1), released("install", "v1.0.0", "2026-11-01T00:00:00Z")
    )
    verdict(
        world,
        sid,
        run_id(2),
        released("deploy", "v1.1.0", "2026-11-02T00:00:00Z", ref="v1.1.0"),
    )
    # the same release again: not "the one before"
    verdict(
        world,
        sid,
        run_id(3),
        released("deploy", "v1.1.0", "2026-11-03T00:00:00Z", ref="v1.1.0"),
    )
    # a red deploy and one whose finalize failed change nothing
    verdict(
        world,
        sid,
        run_id(4),
        released("deploy", "v9", "2026-11-04T00:00:00Z", result="red", ref="v9"),
    )
    verdict(
        world,
        sid,
        run_id(5),
        released("deploy", "v8", "2026-11-05T00:00:00Z", finalize="failed", ref="v8"),
    )
    found = world.call("super", "GET", f"{API}/{sid}/releases", expect=200)
    assert found == {
        "root": "shop",
        "current": {
            "release": "v1.1.0",
            "at": "2026-11-03T00:00:00Z",
            "run_id": run_id(3),
        },
        "previous": {
            "release": "v1.0.0",
            "at": "2026-11-01T00:00:00Z",
            "run_id": run_id(1),
        },
        "deployed": ["v8", "v1.1.0"],
    }


def test_tags_deployed_on_the_servers_of_the_project_only(world: World) -> None:
    """The tags of green and incomplete deploys of the project's servers, the
    newest first, each once; not another project's, not an unverified one."""
    mine = server(world, "alpha-prod", role="prod")
    sibling = server(world, "alpha-test")
    foreign = server(world, "beta-prod", role="prod", project="b")
    deploy = released
    verdict(
        world, mine, run_id(1), deploy("deploy", "v1", "2026-11-01T00:00:00Z", ref="v1")
    )
    verdict(
        world,
        sibling,
        run_id(2),
        deploy("deploy", "v2", "2026-11-02T00:00:00Z", result="incomplete", ref="v2"),
    )
    verdict(
        world,
        foreign,
        run_id(3),
        deploy("deploy", "v3", "2026-11-03T00:00:00Z", ref="v3"),
    )
    verdict(
        world,
        sibling,
        run_id(4),
        deploy("deploy", "v4", "2026-11-04T00:00:00Z", ref="v4"),
        verified=False,
    )
    found = world.call("super", "GET", f"{API}/{mine}/releases", expect=200)
    assert isinstance(found, dict)
    assert found["deployed"] == ["v2", "v1"]
    assert found["current"]["release"] == "v1"
    assert found["previous"] is None


def test_no_release_without_a_verdict(world: World) -> None:
    sid = server(world, "alpha-test")
    found = world.call("super", "GET", f"{API}/{sid}/releases", expect=200)
    assert found == {"root": None, "current": None, "previous": None, "deployed": []}


# --- the entries of a stack ---------------------------------------------------


def test_the_card_has_each_entry_with_its_containers(world: World) -> None:
    state = snapshot()
    stacks = state["stacks"]
    assert isinstance(stacks, list)
    stacks[0]["entries"].append(
        {
            "entry": "shop-files",
            "persistent": True,
            "services": {"unmeasured": "docker-unreachable"},
        }
    )
    stacks[0]["entries"].append(
        {
            "entry": "shop-cache",
            "persistent": False,
            "services": [{"service": "redis", "state": "exited", "health": "none"}],
        }
    )
    sid = fleet_server(world, "alpha-test", state=state)
    card = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict)
    [stack] = card["stacks"]
    assert [
        (e["entry"], e["persistent"], e["services"]) for e in stack["entries"][1:]
    ] == [
        ("shop-files", True, None),
        (
            "shop-cache",
            False,
            [{"service": "redis", "state": "exited", "health": "none"}],
        ),
    ]
    assert stack["entries"][0]["services"][0]["service"] == "app"


# --- the findings of a run ----------------------------------------------------


def test_a_run_page_has_its_verdict_s_facts(world: World) -> None:
    sid = server(world, "alpha-test")
    verdict(
        world,
        sid,
        run_id(1),
        {
            "verb": "doctor",
            "result": "incomplete",
            "exit_code": 0,
            "finished": "2026-11-01T03:41:00Z",
            "steps": [
                {
                    "stack": "shop",
                    "name": "ssl_renew",
                    "phase": "edge",
                    "order": 3,
                    "status": "ok",
                    "verify": {"days_left": 40, "renew_due": False},
                }
            ],
            "report": {
                "failures": [],
                "incomplete": [{"stack": "shop", "name": "x", "code": "x:y"}],
                "doctor_diff": [
                    {"stack": "shop", "name": "fetch_root", "code": "fetch_root:fetch"}
                ],
            },
        },
    )
    page = world.call("super", "GET", f"{API}/{sid}/runs/{run_id(1)}", expect=200)
    assert isinstance(page, dict)
    assert page["findings"] == {
        "steps": [
            {
                "phase": "edge",
                "stack": "shop",
                "name": "ssl_renew",
                "status": "ok",
                "reason": None,
                "verify": {"days_left": 40, "renew_due": False},
            }
        ],
        "doctor_diff": [
            {"stack": "shop", "name": "fetch_root", "code": "fetch_root:fetch"}
        ],
        "incomplete": [{"stack": "shop", "name": "x", "code": "x:y"}],
        "acted": None,  # changed by DM-252: a machine before DM-250
        "warnings": None,  # changed by DM-291 fix: none from a machine before it
    }


def test_a_run_without_a_verdict_has_no_findings(world: World) -> None:
    sid = server(world, "alpha-test")
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id(2)}', '{sid}')",
    )
    page = world.call("super", "GET", f"{API}/{sid}/runs/{run_id(2)}", expect=200)
    assert isinstance(page, dict)
    assert page["findings"] is None


def test_a_verdict_that_is_no_doctor_has_no_doctor_diff(world: World) -> None:
    sid = server(world, "alpha-test")
    verdict(
        world,
        sid,
        run_id(3),
        {
            "verb": "gc",
            "result": "green",
            "exit_code": 0,
            "finished": "2026-11-01T03:41:00Z",
            "steps": [],
            "report": {"failures": [], "incomplete": []},
        },
    )
    page = world.call("super", "GET", f"{API}/{sid}/runs/{run_id(3)}", expect=200)
    assert isinstance(page, dict)
    # changed by DM-252: "acted" -- none from a machine before DM-250
    assert page["findings"] == {
        "steps": [],
        "doctor_diff": None,
        "incomplete": [],
        "acted": None,
        "warnings": None,  # changed by DM-291 fix: none from a machine before it
    }


# --- the person's language ----------------------------------------------------


def test_the_person_s_language_is_kept(world: World) -> None:
    me = world.call("staff_a", "GET", "/api/v1/me", expect=200)
    assert isinstance(me, dict) and me["language"] is None
    made = world.call("staff_a", "PATCH", "/api/v1/me", {"language": "ru"}, expect=200)
    assert isinstance(made, dict) and made["language"] == "ru"
    me = world.call("staff_a", "GET", "/api/v1/me", expect=200)
    assert isinstance(me, dict) and me["language"] == "ru"
    # another person's is not touched
    other = world.call("admin_a", "GET", "/api/v1/me", expect=200)
    assert isinstance(other, dict) and other["language"] is None
    # back to none: the browser's
    world.call("staff_a", "PATCH", "/api/v1/me", {"language": None}, expect=200)
    me = world.call("staff_a", "GET", "/api/v1/me", expect=200)
    assert isinstance(me, dict) and me["language"] is None


def test_a_language_that_is_no_code_is_refused(world: World) -> None:
    for bad in ("", "RU", "russian", "r", "ru-RU", 5):
        world.call("staff_a", "PATCH", "/api/v1/me", {"language": bad}, expect=422)
    world.call("staff_a", "PATCH", "/api/v1/me", {"other": "x"}, expect=422)
    assert (
        query_scalar(world.url, "SELECT count(*) FROM users WHERE language IS NOT NULL")
        == 0
    )


def test_a_sign_in_after_the_choice_keeps_it(signin: SignIn) -> None:
    """The sign-in writes the person's name and username; the language, a
    column of the same row, stays."""
    assert signin.login("laptop", SUPERADMIN_ID) == {"signed_in": "yes"}
    chosen = signin.request(
        "laptop",
        "PATCH",
        "/api/v1/me",
        json={"language": "en"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert chosen.status_code == 200, chosen.text
    assert signin.login("phone", SUPERADMIN_ID) == {"signed_in": "yes"}
    assert signin.me("phone").json()["language"] == "en"
    assert signin.me("laptop").json()["language"] == "en"


def test_the_language_column_goes_down_and_up(migrated_db: str) -> None:
    command.downgrade(alembic_config(), "0004")
    assert (
        query_scalar(
            migrated_db,
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'users' AND column_name = 'language'",
        )
        == 0
    )
    command.upgrade(alembic_config(), "head")
    execute(
        migrated_db,
        "INSERT INTO users (id, telegram_id, language) VALUES "
        "('00000000-0000-0000-0000-000000000001', 1, 'en')",
    )
    assert query_scalar(migrated_db, "SELECT language FROM users") == "en"
