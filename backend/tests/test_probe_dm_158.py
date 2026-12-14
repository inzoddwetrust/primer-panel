"""Probes of DM-158: a server's passport in the Panel -- an edit is a commit of
primer-ops the box decrypts; no answer of the API gives a secret's value;
"apply" is the command ``update`` whose green verdict read the edit's commit.

Changed by DM-246, by the dispatcher's word: the passport is kept in the
Panel's base -- an edit is a version of the base, the box reads it from the
Panel (``GET passport``), the copy in primer-ops follows (``work``); "apply"
is applied by the version the box took.

primer-ops is a bare repository of the test, the passports are encrypted by
the real ``sops`` for the Panel's key and a box's (tests/ops.py)."""

import json
import logging
import re
import subprocess
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from pridem.protocol import verdict_bytes
from pridem.stacks.passport import load_passport
from starlette.routing import BaseRoute

from tests.conftest import execute, query_scalar
from tests.failing import inner_app
from tests.fake_box import RUN_ID, verdict
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World, work
from tests.test_agent import registered, server_of
from tests.test_passport import apply, put_field, put_secret, read, server

MARKER = "MARKER-of-a-secret-DM158-0001"
TLS_MARKER = "MARKER-of-a-tls-key-DM158-0002"


def test_probe_DM_158_edit_is_an_ops_commit_the_box_decrypts(
    ops_world: World, ops_side: OpsSide, tmp_path: Path
) -> None:
    """An edit of a field is one new commit of primer-ops; the box, with its
    own key, reads the new value, the version one up, and the machine's loader
    passes what it reads. The pair: before the edit the box reads the old.

    Changed by DM-229, by the dispatcher's word: names of the data are neutral.

    Changed by DM-246, by the dispatcher's word: the edit is a new version in
    the Panel's base; the box, with its own key, reads it from the Panel --
    the new value, the version one up, passed by the machine's loader -- and
    the copy in primer-ops is that version. The pair: before the edit the box
    reads the old."""
    box = registered(ops_world, name=SERVER)
    box.age_public = ops_side.box_public
    execute(
        ops_world.url,
        f"UPDATE servers SET age_key_public = '{ops_side.box_public}' "  # noqa: S608
        f"WHERE name = '{SERVER}'",
    )
    work(ops_world)  # the move from primer-ops, the box's file, the copy
    sid = server_of(ops_world, box)

    def taken() -> str:
        got = box.send("GET", "/passport")
        assert got.status_code == 200, got.text
        return ops_side.opened(got.json()["passport"].encode(), ops_side.box_key)

    assert "frontend: test.alpha.example" in taken()
    made = put_field(ops_world, sid, 7, ["domains", "frontend"], "new.alpha.example")
    assert made == {"version": 8}
    plain = taken()
    assert "frontend: new.alpha.example" in plain
    copy = tmp_path / "passport.yaml"
    copy.write_text(plain)
    passport = load_passport(copy)
    assert passport.version == 8
    assert passport.domains["frontend"] == "new.alpha.example"
    work(ops_world)
    assert ops_side.as_box(SERVER) == plain


def _api_routes(routes: list[BaseRoute]) -> list[APIRoute]:
    """Every route of the application, through the routers it includes."""
    found: list[APIRoute] = []
    for route in routes:
        if isinstance(route, APIRoute):
            found.append(route)
        inner = getattr(route, "original_router", None)
        if inner is not None:
            found += _api_routes(inner.routes)
    return found


def _value(name: str, found: dict[str, str]) -> str:
    if "server" in name:
        return found["server"]
    if "project" in name:
        return found["project"]
    if "user" in name:
        return found["user"]
    if "run" in name:
        return RUN_ID
    return "00000000-0000-0000-0000-000000000000"


def test_probe_DM_158_no_answer_gives_a_secret(
    ops_world: World, ops_side: OpsSide, caplog: pytest.LogCaptureFixture
) -> None:
    """A secret and a tls key written through the Panel: every GET route of the
    application, its path filled, as the superadmin and as a member with
    ``passport``, answers without either value -- body and headers -- and
    neither is in the answers of the edits, a log line, the audit or the
    message of the commit. The pair: the box decrypts both.

    Changed by DM-229, by the dispatcher's word: names of the data are neutral.

    Changed by DM-310 (the owner's word 08.12, 09.12: secrets in the open): the
    reading of the passport gives them -- it and the project's known secrets
    (offered to a new server of the project, DM-310) are the only GET routes
    that do; every other route, the answers of the edits, a log line, the
    audit, the copy and its commit message -- still without them."""
    caplog.set_level(logging.DEBUG)
    provided = PASSPORT.format(name=SERVER).replace(
        "  ssl: letsencrypt\n",
        "  ssl: provided\n  tls:\n    cert: |\n"
        "      -----BEGIN CERTIFICATE-----\n      stand-in-certificate-0003\n"
        "      -----END CERTIFICATE-----\n    key: |\n"
        "      -----BEGIN PRIVATE KEY-----\n      stand-in-private-key-0004\n"
        "      -----END PRIVATE KEY-----\n",
    )
    ops_side.put(SERVER, ops_side.encrypt(provided))
    sid = server(ops_world, age=ops_side.box_public)
    ops_world.person("pass_a", 7000000777)
    ops_world.join("pass_a", ops_world.invite("super", "a", ["passport"]))
    answers: list[str] = []
    made = put_secret(
        ops_world, sid, 7, MARKER, stack="comms", key="TELEGRAM_BOT_TOKEN"
    )
    answers.append(json.dumps(made))
    key = f"-----BEGIN PRIVATE KEY-----\n{TLS_MARKER}\n-----END PRIVATE KEY-----\n"
    made = put_secret(ops_world, sid, 8, key, tls="key", who="pass_a")
    answers.append(json.dumps(made))
    refused = put_secret(ops_world, sid, 1, MARKER, stack="comms", key="X", expect=409)
    answers.append(json.dumps(refused))

    open_ = {
        "/api/v1/servers/{server_id}/passport",
        "/api/v1/projects/{project_id}/secrets",
    }
    gets = [
        route
        for route in _api_routes(inner_app(ops_world.client.app).routes)
        if "GET" in (route.methods or set()) and route.path_format not in open_
    ]
    found = {
        "server": str(sid),
        "project": str(ops_world.projects["a"]),
        "user": str(ops_world.people["super"].id),
    }
    walked = 0
    for route in gets:
        path = re.sub(
            r"\{([^}]+)\}", lambda m: _value(m.group(1), found), route.path_format
        )
        for who in ("super", "pass_a"):
            response = ops_world.client.get(path, headers=ops_world.people[who].headers)
            answers.append(response.text)
            answers.append(json.dumps(dict(response.headers)))
            walked += 1
    assert len(gets) >= 21 and walked == 2 * len(gets)  # every GET, both people
    passport = ops_world.call("super", "GET", f"/api/v1/servers/{sid}/passport")
    assert isinstance(passport, dict) and passport["state"] == "ready"
    # the pair of DM-310: the reading of the passport gives both values
    assert MARKER in json.dumps(passport) and TLS_MARKER in json.dumps(passport)

    work(ops_world)  # changed by DM-246: the copy -- its commit message too
    texts = query_scalar(ops_world.url, "SELECT string_agg(text, '') FROM passports")
    assert isinstance(texts, str)
    answers.append(texts)  # changed by DM-246: no value in the base in the clear
    for value in (MARKER, TLS_MARKER):
        for answer in answers:
            assert value not in answer
        for record in caplog.records:
            assert value not in record.getMessage()
            assert value not in json.dumps(record.__dict__, default=str)
    messages = subprocess.run(
        ["git", "--git-dir", str(ops_side.remote), "log", "--format=%B", "main"],
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    assert MARKER not in messages and TLS_MARKER not in messages
    rows = query_scalar(ops_world.url, "SELECT json_agg(details)::text FROM audit")
    assert isinstance(rows, str)
    assert "asked.comms.TELEGRAM_BOT_TOKEN" in rows  # the edits are audited
    assert MARKER not in rows and TLS_MARKER not in rows

    # the pair: both are there, for the box
    plain = ops_side.as_box(SERVER)
    assert f"TELEGRAM_BOT_TOKEN: {MARKER}" in plain
    assert TLS_MARKER in plain


def test_probe_DM_158_apply_is_an_update_on_the_edit_commit(
    ops_world: World, ops_side: OpsSide
) -> None:
    """ "Apply" queues ``update``; the box takes it and its green verdict names
    the command and reads primer-ops at the edit's commit -- the passport is
    applied. The pair: a green ``update`` that read the commit before the edit
    leaves it pending.

    Changed by DM-229, by the dispatcher's word: names of the data are neutral.

    Changed by DM-246, by the dispatcher's word: applied by the version the
    box took from the Panel (``fetch_passport``: ``source: panel``,
    ``version``) -- the base keeps no commits."""
    box = registered(ops_world, name=SERVER)
    work(ops_world)  # the move of the fixture's passport into the base
    sid = server_of(ops_world, box)
    before = 7
    put_field(ops_world, sid, before, ["domains", "api"], "new-api.alpha.example")
    edit = 8

    def send(run_id: str, version: int, command: str | None) -> None:
        raw = verdict(run_id, command)
        raw["verb"] = "update"
        raw["steps"] = [
            {
                "stack": "pridem-passport",
                "name": "fetch_passport",
                "phase": "main",
                "order": 3,
                "status": "ok",
                "verify": {"source": "panel", "server": SERVER, "version": version},
            }
        ]
        envelope = {
            "verdict": raw,
            "signature": box.sign(verdict_bytes(raw)),
            "report_llm": "a report",
            "signed_on_send": False,
        }
        answer = box.send("POST", f"/runs/{run_id}/verdict", envelope)
        assert answer.status_code == 204, answer.text

    send("2026-11-26T10:00:00Z-aa01", before, None)
    assert read(ops_world, sid)["apply"] == {"version": before, "state": "pending"}

    # Changed by DM-241, by the dispatcher's word: the box takes its passport
    # from the Panel (``source: panel``); a box registers to the server its
    # passport made, and the Panel queues its first ``install`` --
    # done here, so the next command of the queue is the apply's
    execute(
        ops_world.url,
        f"UPDATE commands SET state = 'done' WHERE server_id = '{sid}' "  # noqa: S608
        "AND verb = 'install'",
    )
    made = apply(ops_world, sid)
    command = box.send("GET", "/commands/next").json()
    assert (command["id"], command["verb"], command["args"]) == (
        made["id"],
        "update",
        {},
    )
    send("2026-11-26T11:00:00Z-aa02", edit, str(made["id"]))
    assert read(ops_world, sid)["apply"] == {"version": edit, "state": "applied"}
    state = ops_world.call("super", "GET", f"/api/v1/servers/{sid}/commands")
    assert isinstance(state, list)
    assert [c["state"] for c in state if c["id"] == made["id"]] == ["done"]
