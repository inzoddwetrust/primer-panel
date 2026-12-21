"""Probes of DM-323 (the Panel's side, package 16.12): what a version of the
product declares (the machine's ``declared``, on fixtures: the machine's
DM-324 is not out) and a field it does not read removed; "Copy for AI"
without a secret; the product's tags now; one truth after "up"; "was -> will
be" before a passport is replaced; the checks of the machine as switches; a
secret with a space kept.

The names are neutral (the owner's rule). The SQL carries the tests' values."""

# ruff: noqa: S608 -- the SQL is the tests' own

import json
import uuid
from datetime import timedelta

import pytest

import app.agent.declared as declared_module
import app.fleet.card as card_module
from app.agent.declared import installed_ref
from app.fleet.card import github_of, ordered
from app.fleet.router import Stale, stale_of
from tests.conftest import execute, query_scalar
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World
from tests.test_dm_238 import new_machine
from tests.test_fleet import server as fleet_server
from tests.test_passport import SECRET, put_field, put_secret, read, server
from tests.test_replace import KNOWN, new_file

API = "/api/v1/servers"
FACT: dict[str, object] = {
    "ref": "main",
    "commit": "0123456789abcdef0123456789abcdef01234567",
    # changed by DM-325 (the pin v0.1.28): the machine's form -- a domain has
    # its ``when``
    "domains": [
        {"name": "frontend", "stack": "alpha", "when": None},
        {"name": "auth", "stack": "alpha", "when": "login"},
    ],
    "options": [{"name": "login", "required": False}],
    "asked": [{"stack": "comms", "key": "TELEGRAM_BOT_TOKEN", "when": None}],
    "params": [{"stack": "alpha", "key": "TIMEZONE", "when": None}],
    "verbs": [
        {
            "stack": "alpha",
            "name": "setrole",
            "args": ["user", "role"],
            "roles": ["test"],
            "destructive": False,
        }
    ],
}


def _state(world: World, sid: uuid.UUID, version: str, snap: object = None) -> None:
    body = "NULL" if snap is None else f"'{json.dumps(snap)}'::jsonb"
    execute(
        world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, journals_without_verdict, "
        f"snapshot) VALUES ('{sid}', now(), '2026-12-16T10:00:00Z', '{version}', 1, "
        f"'[]', '[]', {body})",
    )


def _declared_verdict(world: World, sid: uuid.UUID, fact: dict[str, object]) -> str:
    run_id = f"2026-12-16T11:00:00Z-{uuid.uuid4().hex[:4]}"
    body = {
        "run_id": run_id,
        "verb": "declared",
        "result": "green",
        "finished": "2026-12-16T11:00:05Z",
        "steps": [
            {"stack": "pridem", "name": "declared", "status": "ok", "verify": fact}
        ],
    }
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id}', '{sid}')",
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        f"verified, signed_on_send, report_llm) VALUES ('{run_id}', '{sid}', "
        f"$${json.dumps(body)}$$::jsonb, 'sig', true, false, '')",
    )
    return run_id


def _ask(world: World, sid: uuid.UUID, ref: str = "main") -> dict[str, object]:
    found = world.call(
        "super", "POST", f"{API}/{sid}/declared", {"ref": ref}, expect=200
    )
    assert isinstance(found, dict)
    return found


def _queued(world: World, sid: uuid.UUID) -> object:
    return query_scalar(
        world.url,
        "SELECT json_agg(args) FROM commands "
        f"WHERE server_id = '{sid}' AND verb = 'declared'",
    )


def test_probe_DM_323_the_fields_of_the_version_in_the_passport(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A box below the first release with ``declared`` -- asked nothing
    (``unavailable``); on it -- asked once, however many pages ask
    (``reading``); changed by DM-325 (the pin v0.1.28): the first release is
    v0.1.28; its green verdict -- the fact, for the passport's
    page and for the card's commands (the release the box measured). A field
    the version does not read is removed by a person, one version up; the
    pair -- a path the passport has not, a root no removal reaches. Changed by
    DM-344 (Б7), by the dispatcher's word: the pin v0.1.32 -- ``services``,
    null of a box that says nothing of it."""
    sid = server(ops_world, age=ops_side.box_public)
    _state(ops_world, sid, "0.1.27", {"components": {"product": {"release": "main"}}})
    assert declared_module.FIRST_DECLARED == "v0.1.28"
    assert _ask(ops_world, sid)["state"] == "unavailable"
    assert _queued(ops_world, sid) is None
    execute(
        ops_world.url,
        "UPDATE server_states SET machine_version = '0.1.28' "
        f"WHERE server_id = '{sid}'",
    )
    assert _ask(ops_world, sid)["state"] == "reading"
    assert _ask(ops_world, sid)["state"] == "reading"
    assert _queued(ops_world, sid) == [{"ref": "main"}]  # once
    card = ops_world.call("super", "GET", f"{API}/{sid}/declared", expect=200)
    assert isinstance(card, dict) and card["state"] == "reading"
    run_id = _declared_verdict(ops_world, sid, FACT)
    found = _ask(ops_world, sid)
    assert found["state"] == "read" and found["run_id"] == run_id
    assert found["fact"] == {**FACT, "services": None}
    card = ops_world.call("super", "GET", f"{API}/{sid}/declared", expect=200)
    assert isinstance(card, dict) and card["fact"] == {**FACT, "services": None}
    # another ref: its own reading, the fact of "main" is not its
    assert _ask(ops_world, sid, "v1.2.0")["state"] == "reading"
    # a box below the first release with the verb is asked nothing
    assert _ask(ops_world, sid, "dev")["state"] == "reading"
    monkeypatch.setattr(declared_module, "FIRST_DECLARED", "v0.1.29")
    assert _ask(ops_world, sid, "other")["state"] == "unavailable"

    # "Remove": a parameter the version does not read
    base = read(ops_world, sid)["base"]
    assert isinstance(base, int)
    body = {"base": base, "path": ["params", "comms", "MAIL_DOMAIN"]}
    made = ops_world.call("super", "POST", f"{API}/{sid}/passport/remove", body)
    assert made == {"version": base + 1}
    fields = read(ops_world, sid)["fields"]
    assert isinstance(fields, list)
    # the empty level goes too; the root stays, empty
    assert [f for f in fields if f["path"][0] == "params"] == [
        {"path": ["params"], "value": {}}
    ]
    again = {"base": base + 1, **{"path": body["path"]}}
    ops_world.call("super", "POST", f"{API}/{sid}/passport/remove", again, expect=404)
    name = {"base": base + 1, "path": ["server", "name"]}
    ops_world.call("super", "POST", f"{API}/{sid}/passport/remove", name, expect=422)
    # a secret goes the same way, its value with it
    secret = {"base": base + 1, "path": ["asked", "comms", "TELEGRAM_BOT_TOKEN"]}
    ops_world.call("super", "POST", f"{API}/{sid}/passport/remove", secret, expect=200)
    secrets = read(ops_world, sid)["secrets"]
    assert isinstance(secrets, list)
    assert [s["key"] for s in secrets] == ["MAILGUN_API_KEY"]
    assert SECRET not in json.dumps(read(ops_world, sid))


def test_the_ref_of_the_version_installed() -> None:
    assert (
        installed_ref({"components": {"product": {"release": "abc", "ref": "dev"}}})
        == "abc"
    )
    assert (
        installed_ref(
            {"components": {"product": {"release": {"unmeasured": "x"}, "ref": "dev"}}}
        )
        == "dev"
    )
    assert installed_ref({"components": {"product": {"unmeasured": "x"}}}) is None
    assert installed_ref(None) is None


def test_probe_DM_323_copy_for_ai_has_no_secret(
    ops_world: World, ops_side: OpsSide
) -> None:
    """One text: the server, what is installed, the passport with each
    secret ``SECRET``, the last runs, what is offered -- and no secret's
    value; the pair: the passport's reading gives it."""
    sid = server(ops_world, age=ops_side.box_public)
    _state(ops_world, sid, "0.1.27")
    _declared_verdict(ops_world, sid, FACT)
    answer = ops_world.client.get(
        f"{API}/{sid}/ai", headers=ops_world.people["super"].headers
    )
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("text/plain")
    text = answer.text
    for part in (f"# Server {SERVER}", "## Installed", "## Passport", "## Last runs"):
        assert part in text
    assert "TELEGRAM_BOT_TOKEN: SECRET" in text
    assert "declared: green" in text
    assert SECRET not in text
    assert SECRET in json.dumps(read(ops_world, sid))


def test_probe_DM_323_the_product_s_tags_now(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GitHub's tags of the project's repository, the newest version first;
    GitHub not answering -- no refusal, ``live: false`` and why."""
    sid = fleet_server(world, "alpha-test")
    monkeypatch.setattr(card_module, "FRESH", timedelta(0))
    asked: list[str] = []

    async def tags_of(name: str) -> list[str]:
        asked.append(name)
        return ["v0.1.2", "main-build", "v0.1.21", "v0.1.10"]

    monkeypatch.setattr(card_module, "ask_github", tags_of)
    found = world.call("super", "GET", f"{API}/{sid}/tags", expect=200)
    assert found == {
        "tags": ["v0.1.21", "v0.1.10", "v0.1.2", "main-build"],
        "live": True,
        "said": None,
    }
    assert asked == ["o/a"]

    async def silent(name: str) -> list[str]:
        raise ValueError("no answer")

    monkeypatch.setattr(card_module, "ask_github", silent)
    found = world.call("super", "GET", f"{API}/{sid}/tags", expect=200)
    assert isinstance(found, dict)
    assert found["live"] is False and found["tags"] == [] and found["said"]


def test_the_repositories_of_github() -> None:
    assert github_of("git@github.com:o/a.git") == "o/a"
    assert github_of("https://github.com/o/a") == "o/a"
    assert github_of("ssh://git@ssh.github.com:443/o/a.git") == "o/a"
    assert github_of("git@gitlab.com:o/a.git") is None
    assert ordered(["b", "v1.0.0", "v2.0.0"]) == ["v2.0.0", "v1.0.0", "b"]


def test_probe_DM_323_one_truth_after_an_update(world: World) -> None:
    """A green update that ended after the box's last measure: the card says
    it ``stale`` -- its components updating; the pair -- a measure after it,
    and a red one, say nothing."""
    state = new_machine()
    sid = fleet_server(
        world,
        "alpha-test",
        state=state,
        verdicts=[("2099-01-01T00:00:00Z", "green", True)],
    )
    card = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict)
    assert card["stale"] == {"until": "2099-01-01T00:00:00Z", "verb": "update"}
    red = fleet_server(
        world,
        "alpha-red",
        state=state,
        verdicts=[("2099-01-01T00:00:00Z", "red", True)],
    )
    card = world.call("super", "GET", f"{API}/{red}", expect=200)
    assert isinstance(card, dict) and card["stale"] is None
    old = fleet_server(
        world,
        "alpha-old",
        state=state,
        verdicts=[("2020-01-01T00:00:00Z", "green", True)],
    )
    card = world.call("super", "GET", f"{API}/{old}", expect=200)
    assert isinstance(card, dict) and card["stale"] is None
    ended = Stale(until="2026-12-16T10:00:00Z", verb="self-update")
    assert stale_of(ended, None) == ended
    assert stale_of(ended, "2026-12-16T10:00:01Z") is None
    assert stale_of(ended, "2026-12-16T09:59:59Z") == ended


def test_probe_DM_323_was_and_will_be_before_save(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The check of a new file says what it changes: a field by its values,
    a secret by its change alone -- never a value; the pair -- the same file
    changes nothing."""
    sid = server(ops_world, age=ops_side.box_public)
    path = f"{API}/{sid}/passport/file/check"
    text = new_file().replace("ref: main", "ref: v1.2.0")
    said = ops_world.call("super", "POST", path, {"passport": text}, expect=200)
    assert isinstance(said, dict)
    assert said["fields"] == [
        {"path": "product.ref", "panel": "main", "store": "v1.2.0"}
    ]
    assert said["secret_changes"] == [
        {"path": "comms.MAIL_RELAY_TOKEN", "change": "added"}
    ]
    assert KNOWN not in json.dumps(said)
    same = ops_world.call(
        "super", "POST", path, {"passport": new_file(extra=False)}, expect=200
    )
    assert isinstance(same, dict)
    assert same["fields"] == [] and same["secret_changes"] == []
    # a secret the file writes itself, another value: changed, no value
    other = PASSPORT.format(name=SERVER).replace(
        KNOWN, "another-token-of-the-tests-0123"
    )
    changed = ops_world.call("super", "POST", path, {"passport": other}, expect=200)
    assert isinstance(changed, dict)
    assert changed["secret_changes"] == [
        {"path": "comms.TELEGRAM_BOT_TOKEN", "change": "changed"}
    ]
    assert "another-token" not in json.dumps(changed["secret_changes"])


def test_probe_DM_323_checks_switch_policies(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Every check of the pinned machine is in the passport's reading, on
    while the passport has no key; a switch is the field
    ``policies.checks.<name>``; the card names the checks turned off."""
    sid = server(ops_world, age=ops_side.box_public)
    _state(ops_world, sid, "0.1.27")
    checks = read(ops_world, sid)["checks"]
    assert isinstance(checks, list) and len(checks) > 10
    assert all(check["on"] for check in checks)
    dns = next(check for check in checks if check["name"] == "dns")
    assert dns["holds"]
    base = read(ops_world, sid)["base"]
    put_field(ops_world, sid, base, ["policies", "checks", "dns"], "off")
    found = read(ops_world, sid)
    switches = found["checks"]
    assert isinstance(switches, list)
    after = {c["name"]: c["on"] for c in switches}
    assert after["dns"] is False and after["os"] is True
    card = ops_world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict) and card["checks_off"] == ["dns"]
    # the pair: a value no switch has is refused by the machine's loader
    put_field(
        ops_world, sid, found["base"], ["policies", "checks", "os"], "maybe", expect=422
    )


def test_probe_DM_323_a_spaced_secret_is_kept_and_warned(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A value with a space and a line break inside is kept as typed, never
    refused (the page warns of it)."""
    sid = server(ops_world, age=ops_side.box_public)
    base = read(ops_world, sid)["base"]
    spaced = "abc-0123456789 SUPPORT_LANGUAGE=en\nx"
    put_secret(ops_world, sid, base, spaced, stack="comms", key="TELEGRAM_BOT_TOKEN")
    secrets = read(ops_world, sid)["secrets"]
    assert isinstance(secrets, list)
    values = {s["key"]: s["value"] for s in secrets}
    assert values["TELEGRAM_BOT_TOKEN"] == spaced
