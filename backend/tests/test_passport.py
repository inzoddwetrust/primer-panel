"""A server's passport in the Panel, on the grid of DM-158; changed by
DM-246: the passport and its secrets are kept in the Panel's base -- reading,
an edit of a field and of a secret, the refusals, "apply" and its state call
no git nor sops; the box's file and the copy in primer-ops come from the
background work (``work``), which the tests run themselves.

The ops repository is a real bare repository of the test, the passports are
encrypted by the real ``sops`` (tests/ops.py); nothing of ``git`` or ``sops`` is
faked but where a test says so.
"""
# ruff: noqa: S608, S105 -- the SQL and the stand-in secrets are the tests' own

import base64
import hashlib
import json
import uuid
from collections.abc import Mapping

import pytest

from app.ops.passport import age_public_key
from app.ops.repo import OpsRepo, known_hosts
from tests.conftest import execute, query_scalar
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World, work

API = "/api/v1/servers"
SECRET = "stand-in-telegram-token-of-the-tests"


def server(
    world: World,
    name: str = SERVER,
    role: str = "test",
    project: str = "a",
    age: str | None = None,
) -> uuid.UUID:
    """A server registered (its box's age key ``age``), its passport moved
    from primer-ops into the Panel's base by one round of the background work
    (changed by DM-246: the base keeps it), its file and copy made."""
    server_id = uuid.uuid4()
    age_value = "NULL" if age is None else f"'{age}'"
    execute(
        world.url,
        "INSERT INTO servers (id, project_id, name, role, box_id, box_key_public, "
        "age_key_public, registered_at) "
        f"VALUES ('{server_id}', '{world.projects[project]}', '{name}', '{role}', "
        f"'{uuid.uuid4()}', 'key', {age_value}, now())",
    )
    work(world)
    return server_id


def read(
    world: World, server_id: uuid.UUID, who: str = "super", expect: int = 200
) -> dict[str, object]:
    found = world.call(who, "GET", f"{API}/{server_id}/passport", expect=expect)
    assert isinstance(found, dict)
    return found


def put_field(
    world: World,
    server_id: uuid.UUID,
    base: object,
    path: list[str],
    value: object,
    who: str = "super",
    expect: int = 200,
) -> dict[str, object]:
    body = {"base": base, "path": path, "value": value}
    found = world.call(
        who, "PUT", f"{API}/{server_id}/passport/field", body, expect=expect
    )
    assert isinstance(found, dict)
    return found


def put_secret(
    world: World,
    server_id: uuid.UUID,
    base: object,
    value: str,
    *,
    stack: str | None = None,
    key: str | None = None,
    tls: str | None = None,
    who: str = "super",
    expect: int = 200,
) -> dict[str, object]:
    body: dict[str, object] = {"base": base, "value": value}
    for name, given in (("stack", stack), ("key", key), ("tls", tls)):
        if given is not None:
            body[name] = given
    found = world.call(
        who, "PUT", f"{API}/{server_id}/passport/secret", body, expect=expect
    )
    assert isinstance(found, dict)
    return found


def apply(
    world: World,
    server_id: uuid.UUID,
    who: str = "super",
    confirmed: bool = False,
    expect: int = 201,
) -> dict[str, object]:
    found = world.call(
        who,
        "POST",
        f"{API}/{server_id}/passport/apply",
        {"confirmed": confirmed},
        expect=expect,
    )
    assert isinstance(found, dict)
    return found


def verdict_row(
    world: World,
    server_id: uuid.UUID,
    run_id: str,
    fact: Mapping[str, object],
    *,
    result: str = "green",
    verified: bool = True,
) -> None:
    """A verdict of the server whose ``fetch_passport`` read ``fact``."""
    step = {
        "stack": "pridem-passport",
        "name": "fetch_passport",
        "phase": "main",
        "order": 3,
        "status": "ok",
        "verify": fact,
    }
    # changed by DM-246: with its verb and end -- the fleet's card reads them
    body = json.dumps(
        {
            "run_id": run_id,
            "verb": "update",
            "result": result,
            "finished": run_id[:20],
            "steps": [step],
        }
    )
    execute(
        world.url,
        f"INSERT INTO runs (run_id, server_id) VALUES ('{run_id}', '{server_id}')",
    )
    execute(
        world.url,
        "INSERT INTO verdicts (run_id, server_id, body, envelope_signature, "
        "verified, signed_on_send, report_llm) VALUES "
        f"('{run_id}', '{server_id}', $${body}$$::jsonb, 'sig', {verified}, "
        "false, '')",
    )


def passer(world: World) -> str:
    """A person of project A with ``passport`` alone."""
    world.person("pass_a", 7000000777)
    world.join("pass_a", world.invite("super", "a", ["passport"]))
    return "pass_a"


def message_of(side: OpsSide) -> str:
    import subprocess

    return subprocess.run(
        ["git", "--git-dir", str(side.remote), "log", "-1", "--format=%B", "main"],
        capture_output=True,
        check=True,
        text=True,
    ).stdout


# --- reading ----------------------------------------------------------------------


def test_reading_names_the_secrets_and_shows_their_values(
    ops_world: World, ops_side: OpsSide
) -> None:
    sid = server(ops_world, age=ops_side.box_public)
    found = read(ops_world, sid)
    assert found["state"] == "ready"
    assert found["base"] == 7 and found["version"] == 7
    # changed by DM-310 (the owner's word 08.12, 09.12: secrets in the open):
    # a set secret's value beside its state, none of a switched-off one
    assert found["secrets"] == [
        {
            "stack": "comms",
            "key": "TELEGRAM_BOT_TOKEN",
            "state": "set",
            "value": SECRET,
        },
        {
            "stack": "comms",
            "key": "MAILGUN_API_KEY",
            "state": "switched_off",
            "value": None,
        },
    ]
    assert found["tls"] == []
    assert found["problems"] == []
    assert {"path": ["domains", "frontend"], "value": "test.alpha.example"} in (
        found["fields"]  # type: ignore[operator]
    )
    assert found["rules"] == [
        {"path": ["policies", "gc", "keep_releases"], "rule": "keep_releases"}
    ]
    assert found["apply"] == {"version": None, "state": "unknown"}
    assert found["copy"] == {
        "version": 7,
        "behind": False,
        "error": None,
        "next_at": None,
    }
    assert found["store"] == "primer-ops"
    assert found["panel_key"] == ops_side.panel_public


def test_any_member_reads_a_stranger_does_not(
    ops_world: World, ops_side: OpsSide
) -> None:
    sid = server(ops_world)
    read(ops_world, sid, who="people_a")
    for who in ("admin_b", "outsider"):
        read(ops_world, sid, who=who, expect=404)


@pytest.mark.parametrize("how", ["absent", "not-recipient", "sops-damaged"])
def test_a_passport_that_did_not_move_says_why(
    ops_world: World, ops_side: OpsSide, how: str
) -> None:
    """The move from primer-ops (DM-246, after migration 0007): a file that is
    not there, not for the Panel's key or not sops -- the server has no
    passport in the base, the screen says why; an edit is "not found"."""
    name = SERVER
    if how == "absent":
        name = "alpha-test-2"
    elif how == "not-recipient":
        text = PASSPORT.format(name=SERVER)
        ops_side.put(SERVER, ops_side.encrypt(text, [ops_side.box_public]))
    else:
        ops_side.put(SERVER, b"not: a sops file\n")
    sid = server(ops_world, name=name)
    found = read(ops_world, sid)
    assert found["state"] == "not-moved"
    assert isinstance(found["said"], str) and found["said"]
    assert found["store"] == "primer-ops"
    put_field(ops_world, sid, 7, ["domains", "frontend"], "x.example", expect=404)
    apply(ops_world, sid, expect=409)


def test_a_passport_the_machine_refuses_is_shown_and_mended(
    ops_world: World, ops_side: OpsSide
) -> None:
    broken = PASSPORT.format(name=SERVER).replace(
        "keep_releases: 2", "keep_releases: 0"
    )
    ops_side.put(SERVER, ops_side.encrypt(broken))
    sid = server(ops_world)
    found = read(ops_world, sid)
    assert found["state"] == "invalid"
    problems = found["problems"]
    assert isinstance(problems, list) and problems
    assert all(p.startswith("policies.gc.keep_releases [") for p in problems)
    # changed by DM-310: the value in the open, the problems name no value
    assert SECRET not in json.dumps(problems)
    refused = apply(ops_world, sid, expect=409)
    assert "the machine refuses" in refused["error"]["message"]  # type: ignore[index]
    # an edit that leaves it refused is refused; the one that mends it passes
    base = found["base"]
    put_field(ops_world, sid, base, ["domains", "api"], "a.example", expect=422)
    put_field(ops_world, sid, base, ["policies", "gc", "keep_releases"], 1)
    assert read(ops_world, sid)["state"] == "ready"
    assert apply(ops_world, sid)["verb"] == "update"


def _pem(kind: str, body: str) -> str:
    """A PEM block of stand-in text, indented as a block scalar of ``tls``."""
    return "".join(
        f"      {line}\n"
        for line in (
            f"-----BEGIN {kind}-----",
            f"{body}-of-the-tests",
            f"-----END {kind}-----",
        )
    )


def test_tls_is_named_and_shown(ops_world: World, ops_side: OpsSide) -> None:
    provided = PASSPORT.format(name=SERVER).replace(
        "  ssl: letsencrypt\n",
        "  ssl: provided\n  tls:\n    cert: |\n"
        + _pem("CERTIFICATE", "stand-in-certificate")
        + "    key: |\n"
        + _pem("PRIVATE KEY", "stand-in-private-key"),
    )
    ops_side.put(SERVER, ops_side.encrypt(provided))
    sid = server(ops_world, age=ops_side.box_public)
    found = read(ops_world, sid)
    # changed by DM-310 (the owner's word 08.12, 09.12): in the open
    tls = found["tls"]
    assert isinstance(tls, list)
    assert [(t["key"], t["state"]) for t in tls] == [("cert", "set"), ("key", "set")]
    assert "stand-in-certificate" in tls[0]["value"]
    assert "stand-in-private-key" in tls[1]["value"]
    cert = (
        "-----BEGIN CERTIFICATE-----\na-new-certificate-0001\n"
        "-----END CERTIFICATE-----\n"
    )
    put_secret(ops_world, sid, found["base"], cert, tls="cert")
    work(ops_world)
    assert "a-new-certificate-0001" in ops_side.as_box(SERVER)
    assert "a-new-certificate-0001" in json.dumps(read(ops_world, sid))


def test_primer_ops_out_of_reach_changes_no_request(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Changed by DM-246: primer-ops is no part of a request -- gone out of
    reach, the passport is read and edited all the same; the copy says it is
    behind, with git's class of refusal, and its next try."""
    sid = server(ops_world, age=ops_side.box_public)
    ops_side.remote.rename(ops_side.remote.with_name("gone.git"))
    assert read(ops_world, sid)["state"] == "ready"
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example")
    work(ops_world)
    copy = read(ops_world, sid)["copy"]
    assert isinstance(copy, dict)
    assert copy["version"] == 7 and copy["behind"] is True
    assert isinstance(copy["error"], str) and copy["error"].startswith("git ")
    assert copy["next_at"] is not None


# --- edits ------------------------------------------------------------------------


def test_an_edit_is_a_version_the_box_reads_and_the_copy_holds(
    ops_world: World, ops_side: OpsSide
) -> None:
    sid = server(ops_world, age=ops_side.box_public)
    made = put_field(ops_world, sid, 7, ["domains", "frontend"], "new.alpha.example")
    assert made == {"version": 8}
    copy = read(ops_world, sid)["copy"]
    assert isinstance(copy, dict) and copy["behind"] is True
    work(ops_world)
    plain = ops_side.as_box(SERVER)
    assert "frontend: new.alpha.example" in plain
    assert "version: 8" in plain
    assert message_of(ops_side) == f"passport {SERVER}: v8, a copy of the Panel\n\n"
    assert read(ops_world, sid)["copy"] == {
        "version": 8,
        "behind": False,
        "error": None,
        "next_at": None,
    }
    assert (
        query_scalar(
            ops_world.url,
            "SELECT details->>'path' FROM audit WHERE action = 'passport.edit'",
        )
        == "domains.frontend"
    )


def test_a_secret_is_replaced_and_given_back_nowhere(
    ops_world: World, ops_side: OpsSide
) -> None:
    sid = server(ops_world, age=ops_side.box_public)
    value = "replaced-telegram-token-0002"
    made = put_secret(ops_world, sid, 7, value, stack="comms", key="TELEGRAM_BOT_TOKEN")
    assert made == {"version": 8}
    # in the base: sealed, never in the clear
    texts = query_scalar(ops_world.url, "SELECT string_agg(text, '') FROM passports")
    assert isinstance(texts, str) and value not in texts
    sealed = query_scalar(
        ops_world.url,
        "SELECT count(*) FROM passport_secrets WHERE "
        f"position(convert_to('{value}', 'UTF8') in value_enc) > 0",
    )
    assert sealed == 0
    work(ops_world)
    assert f"TELEGRAM_BOT_TOKEN: {value}" in ops_side.as_box(SERVER)
    assert value not in message_of(ops_side)
    assert value.encode() not in ops_side.raw(SERVER)  # sops holds it encrypted
    # a key of a stack the passport had none of is added
    put_secret(ops_world, sid, 8, "new-key-of-alpha-0003", stack="alpha", key="K")
    work(ops_world)
    assert "K: new-key-of-alpha-0003" in ops_side.as_box(SERVER)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (["asked", "comms", "TELEGRAM_BOT_TOKEN"], "by-the-field-route-0005"),
        (["policies", "tls", "cert"], "by-the-field-route-0006"),
        (["version"], 99),
        (["domains", "api"], None),
    ],
    ids=["asked", "tls", "version", "null"],
)
def test_what_a_field_is_not(
    ops_world: World, ops_side: OpsSide, path: list[str], value: object
) -> None:
    sid = server(ops_world)
    put_field(ops_world, sid, 7, path, value, expect=422)
    assert read(ops_world, sid)["version"] == 7


def test_a_secret_is_one_place(ops_world: World, ops_side: OpsSide) -> None:
    sid = server(ops_world)
    put_secret(ops_world, sid, 7, "value-of-the-test-0007", expect=422)
    put_secret(
        ops_world,
        sid,
        7,
        "value-of-the-test-0007",
        stack="comms",
        key="K",
        tls="cert",
        expect=422,
    )
    put_secret(ops_world, sid, 7, "value-of-the-test-0007", stack="comms", expect=422)


def test_an_edit_the_machine_refuses_keeps_nothing(
    ops_world: World, ops_side: OpsSide
) -> None:
    sid = server(ops_world)
    refused = put_secret(
        ops_world,
        sid,
        7,
        "tiny-0008",
        stack="comms",
        key="TELEGRAM_BOT_TOKEN",
        expect=422,
    )
    message = refused["error"]["message"]  # type: ignore[index]
    assert "asked.comms.TELEGRAM_BOT_TOKEN [" in message
    assert "tiny-0008" not in message
    assert read(ops_world, sid)["version"] == 7


@pytest.mark.parametrize(
    ("path", "value", "why"),
    [
        (["server", "name"], "alpha-test-9", "server.name is the server's name"),
        (["server", "role"], "prod", "server.role is the owner's to change"),
        (["server"], {"name": SERVER}, "server.name is the server's name"),
    ],
    ids=["name", "role", "server"],
)
def test_the_name_and_the_role_are_not_fields(
    ops_world: World, ops_side: OpsSide, path: list[str], value: object, why: str
) -> None:
    """The name the box reads its passport by and the role that decides the
    permission of a deploy are no fields, by their path or by one above."""
    sid = server(ops_world)
    refused = put_field(ops_world, sid, 7, path, value, expect=422)
    assert refused["error"]["message"].startswith(why)  # type: ignore[index]
    assert read(ops_world, sid)["version"] == 7
    # the pair: another field of server goes
    put_field(ops_world, sid, 7, ["server", "os"], "ubuntu-24.04")


def test_an_edit_needs_passport(ops_world: World, ops_side: OpsSide) -> None:
    sid = server(ops_world)
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example", "staff_a", 403)
    put_field(ops_world, sid, 7, ["domains", "api"], "b.example", "admin_b", 404)
    who = passer(ops_world)
    put_field(ops_world, sid, 7, ["domains", "api"], "c.example", who)


def test_a_stale_base_is_refused(ops_world: World, ops_side: OpsSide) -> None:
    sid = server(ops_world, age=ops_side.box_public)
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example")
    put_field(ops_world, sid, 7, ["domains", "api"], "b.example", expect=409)
    put_field(ops_world, sid, 99, ["domains", "api"], "b.example", expect=409)
    work(ops_world)
    assert "api: a.example" in ops_side.as_box(SERVER)


# --- apply --------------------------------------------------------------------------


def test_apply_is_the_command_update(ops_world: World, ops_side: OpsSide) -> None:
    sid = server(ops_world)
    who = passer(ops_world)
    made = apply(ops_world, sid, who)
    assert (made["verb"], made["args"]) == ("update", {})
    apply(ops_world, sid, "staff_a", expect=403)  # deploy_test, not passport
    apply(ops_world, sid, "admin_b", expect=404)
    assert (
        query_scalar(
            ops_world.url, "SELECT count(*) FROM audit WHERE action = 'passport.apply'"
        )
        == 1
    )


def test_apply_on_prod_is_confirmed_first(ops_world: World, ops_side: OpsSide) -> None:
    sid = server(ops_world, role="prod")
    apply(ops_world, sid, expect=409)
    apply(ops_world, sid, confirmed=True)


def test_the_state_of_apply(ops_world: World, ops_side: OpsSide) -> None:
    """Changed by DM-246: by the version the box took from the Panel."""
    sid = server(ops_world)
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example")
    verdict_row(
        ops_world, sid, "2026-11-26T10:00:00Z-aa01", {"source": "panel", "version": 7}
    )
    assert read(ops_world, sid)["apply"] == {"version": 7, "state": "pending"}
    # a red verdict and an unverified one do not apply it
    fact = {"source": "panel", "version": 8}
    verdict_row(ops_world, sid, "2026-11-26T11:00:00Z-aa02", fact, result="red")
    verdict_row(ops_world, sid, "2026-11-26T11:30:00Z-aa03", fact, verified=False)
    assert read(ops_world, sid)["apply"] == {"version": 7, "state": "pending"}
    # a copy taken by the box (source: copy) applies nothing
    verdict_row(
        ops_world, sid, "2026-11-26T11:45:00Z-aa05", {"source": "copy", "version": 8}
    )
    assert read(ops_world, sid)["apply"] == {"version": 7, "state": "pending"}
    verdict_row(ops_world, sid, "2026-11-26T12:00:00Z-aa04", fact)
    assert read(ops_world, sid)["apply"] == {"version": 8, "state": "applied"}


# --- the parts ----------------------------------------------------------------------


def test_the_panel_s_age_key_is_shown_by_its_recipient(ops_side: OpsSide) -> None:
    secret = ops_side.places.age_key.read_text()
    assert age_public_key(secret) == ops_side.panel_public
    assert age_public_key(ops_side.box_key.read_text()) == ops_side.box_public
    with pytest.raises(ValueError, match="not a key of age"):
        age_public_key(secret.replace("AGE-SECRET-KEY-1", "AGE-SECRET-KEY-2"))


# GitHub's published SHA256 fingerprints, written out (not the code's keys).
GITHUB_FINGERPRINTS = {
    "ssh-rsa": "uNiVztksCsDhcc0u9e8BujQXVUpKZIDTMczCvj3tD2s",
    "ecdsa-sha2-nistp256": "p2QAMXNIC1TJYWeIOttrVc98/R1BUFWu3/LiyKgUfQM",
    "ssh-ed25519": "+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU",
}


def test_the_host_keys_are_github_s_on_port_443() -> None:
    found: dict[str, str] = {}
    for line in known_hosts().splitlines():
        host, kind, blob = line.split()
        assert host == "[ssh.github.com]:443"
        digest = hashlib.sha256(base64.b64decode(blob)).digest()
        found[kind] = base64.b64encode(digest).decode().rstrip("=")
    assert found == GITHUB_FINGERPRINTS


def test_the_ssh_of_git(ops_side: OpsSide) -> None:
    """The form of ssh's command: the host's keys strictly, the Panel's file
    only, its write key only, out through the proxy."""
    places = ops_side.places
    env = OpsRepo("file:///x", places).env()
    ssh = env["GIT_SSH_COMMAND"]
    for part in (
        "ssh -F none ",
        f"-i {places.write_key} ",
        "-o IdentitiesOnly=yes ",
        "-o BatchMode=yes ",
        "-o StrictHostKeyChecking=yes ",
        "-o GlobalKnownHostsFile=none ",
        f"-o UserKnownHostsFile={places.home / 'known_hosts'} ",
        "-m app.ops.connect %h %p",
    ):
        assert part in ssh, part
    assert "accept-new" not in ssh
