"""Probes of DM-375: the Panel on comms v4.6.1, the door's word to start
again, and the machine of the batches 1-5 (contract 1 v1.19, contract 3
v1.46) -- a part of a test server on a commit, the checks ``secret_file`` and
``time_sync``, the machine's new codes said in every language of the Panel.

The snapshot and the passport are of the pinned machine's forms
(``pridem.report.box_snapshot``, ``pridem.stacks.passport``); the names are
neutral (the owner's rule)."""

# ruff: noqa: S608 -- the SQL is the tests' own

import json
import re
from collections.abc import Mapping
from pathlib import Path

import yaml
from pridem.stacks.lock import load_primer_lock

from app.agent.verbs import MACHINE_PIN
from app.passports.changes import Change
from tests.conftest import execute
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World
from tests.test_agent import registered, server_of
from tests.test_codes_catalog import read as codes
from tests.test_fleet import snapshot
from tests.test_passport import put_field, read, server

REPO = Path(__file__).resolve().parents[2]
API = "/api/v1/servers"
SKIN = "ceaf412abcd1" + "0" * 28
STORE = "9b1d07e5f2a4" + "1" * 28
NEW_CODES = {
    "build:release-bind-kept": ["service", "source", "why"],
    "build:release-file": ["entry"],
    "build:secret-file-check": ["exit", "key", "service"],
    "fetch_packages:missing-commit": ["commit", "repo", "slot"],
    "fetch_services:missing-commit": ["commit", "repo", "service"],
    "nginx:edge-address": ["path", "problem"],
    "passport/R9.package-commit": ["path"],
    "preflight:clock-not-synced": ["why"],
    "preflight:edge-address": ["path", "problem"],
    "render_env:host-ip-unknown": ["key"],
    "restored:restored": ["command", "entry"],
    "step:restored": [],
}
"""The codes of the machine after v0.1.32, written out (the gate's П2)."""


# --- comms ------------------------------------------------------------------------


def test_probe_DM_375_comms_in_the_lock() -> None:
    """comms in the lock at the tag's commit, written out; the pair: the
    range of ``primer.yaml`` holds it.

    Changed by DM-398, by the dispatcher's word 24.12: the lock is comms
    v4.6.2, was v4.6.1 ("Allow" pressed twice keeps the connection; no
    migration since v4.6.0); the test's name said the version."""
    lock = load_primer_lock(REPO / "primer.lock")
    comms = lock.dependencies["comms"]
    assert (comms.version, comms.tag, comms.commit) == (
        "4.6.2",
        "v4.6.2",
        "340d67d668520cf83ef8d0250282c29570454f7e",
    )
    product = yaml.safe_load((REPO / "primer.yaml").read_text())
    assert product["dependencies"]["comms"]["version"] == ">=4.3,<5"


def test_probe_DM_375_signin_retry() -> None:
    """The page comms v4.6.1 draws on a consent decided already or past its
    time (410) says why and where to start again, in every language of the
    Panel, written out; the pair: the other texts of the door stay."""
    said = {
        language: yaml.safe_load(
            (REPO / "comms-profile" / "templates" / f"{language}.yaml").read_text()
        )["oauth"]
        for language in ("en", "ru")
    }
    assert said["en"]["signin_retry"] == (
        "This sign-in has already been used or has expired. "
        "Start again from the assistant."
    )
    assert said["ru"]["signin_retry"] == (
        "Этот вход уже использован или истёк. Начните заново из ассистента."
    )
    assert said["en"]["consent_allow"] == "Allow"  # the pair


# --- the snapshot -------------------------------------------------------------------


def _on_commits() -> dict[str, object]:
    """A full heartbeat's state: a package and a service on their commits
    (DM-354), the product on its tag."""
    return {
        **snapshot(),
        "components": {
            "machine": {"version": MACHINE_PIN.removeprefix("v")},
            "product": {
                "stack": "alpha",
                "release": "v1.2.0",
                "ref": "v1.2.0",
                "kind": "tag",
                "remote": {"tags": []},
            },
            "brand": [
                {
                    "slot": "skin",
                    "repo": "alpha-skin",
                    "ref": SKIN,
                    "kind": "commit",
                    "release": f"alpha-skin@{SKIN[:12]}",
                    "remote": {"tags": []},
                }
            ],
            "services": [
                {
                    "stack": "store",
                    "release": STORE,
                    "locked": "v4.2.0",
                    "tried": True,
                    "by_passport": True,
                    "newest": None,
                }
            ],
        },
    }


def test_probe_DM_375_snapshot_commit(world: World) -> None:
    """A box's heartbeat whose package stands on a commit is taken and its
    card says it as the box does -- ``kind: commit``, the release
    ``<repo>@<commit12>``; a service on a commit, its release the commit. The
    pair: a kind no machine says is refused, the last state kept."""
    box = registered(world)
    sid = server_of(world, box)
    state = _on_commits()
    beat = {
        "measured_at": state["measured_at"],
        "machine_version": MACHINE_PIN.removeprefix("v"),
        "lock_open_by": [],
        "journals_without_verdict": [],
        "state": state,
    }
    taken = box.send("POST", "/heartbeat", beat)
    assert taken.status_code == 204, taken.text
    card = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict)
    [brand] = card["components"]["brand"]
    assert (brand["kind"], brand["ref"], brand["release"]) == (
        "commit",
        SKIN,
        f"alpha-skin@{SKIN[:12]}",
    )
    [service] = card["components"]["services"]
    assert (service["release"], service["by_passport"]) == (STORE, True)
    components = state["components"]
    assert isinstance(components, dict)
    components["brand"][0]["kind"] = "hash"
    refused = box.send("POST", "/heartbeat", beat)
    assert refused.status_code == 422
    kept = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(kept, dict) and kept["components"]["brand"][0]["kind"] == "commit"


# --- the passport -------------------------------------------------------------------


def _fields(found: dict[str, object]) -> dict[str, object]:
    """The passport's fields as the Panel shows them, by their dotted path."""
    fields = found["fields"]
    assert isinstance(fields, list)
    return {".".join(field["path"]): field["value"] for field in fields}


def _base(found: dict[str, object]) -> int:
    base = found["base"]
    assert isinstance(base, int)
    return base


def _passport_with(
    ops_side: OpsSide, name: str, role: str, extra: Mapping[str, object]
) -> None:
    data = yaml.safe_load(PASSPORT.format(name=name))
    data["server"]["role"] = role
    data["product"]["ref"] = "v1.2.0"
    data.update(extra)
    ops_side.put(name, ops_side.encrypt(yaml.safe_dump(data, sort_keys=False)))


def test_probe_DM_375_passport_commit(ops_world: World, ops_side: OpsSide) -> None:
    """A passport whose package and service stand on commits is read and
    shown whole; an edit of a commit is kept, the passport's version up; a
    service's "↑" -- the whole ``services.<stack>`` -- takes its commit away.
    On prod a package on a commit is the machine's refusal R9.package-commit,
    on preview a service's commit its R20, the passport as it was. The
    pairs: a package on a tag on prod, an edit of another field there."""
    held = {
        "packages": {
            "skin": {"repo": "git@github.com:o/alpha-skin.git", "commit": SKIN}
        },
        "services": {"store": {"commit": STORE}},
    }
    _passport_with(ops_side, SERVER, "test", held)
    sid = server(ops_world, age=ops_side.box_public)
    found = read(ops_world, sid)
    assert found["state"] == "ready" and found["problems"] == []
    fields = _fields(found)
    assert fields["packages.skin.commit"] == SKIN
    assert fields["packages.skin.repo"] == "git@github.com:o/alpha-skin.git"
    assert fields["services.store.commit"] == STORE
    base = _base(found)
    other = "b" * 40
    made = put_field(ops_world, sid, base, ["packages", "skin", "commit"], other)
    again = read(ops_world, sid)
    fields = _fields(again)
    assert fields["packages.skin.commit"] == other
    assert made["version"] == _base(again) == base + 1
    put_field(ops_world, sid, _base(again), ["services", "store"], {"version": "4.3.0"})
    up = read(ops_world, sid)
    fields = _fields(up)
    assert fields["services.store.version"] == "4.3.0"
    assert "services.store.commit" not in fields
    # the field beside the commit: two refs, the machine's refusal
    put_field(
        ops_world, sid, _base(up), ["services", "store", "commit"], STORE, expect=422
    )
    # prod: a package on a commit refused by its code; on a tag -- kept
    _passport_with(ops_side, "alpha-prod-1", "prod", {})
    prod = server(ops_world, "alpha-prod-1", role="prod", age=ops_side.box_public)
    on_prod = read(ops_world, prod)
    assert on_prod["state"] == "ready", on_prod["problems"]
    refused = put_field(
        ops_world,
        prod,
        _base(on_prod),
        ["packages", "skin"],
        {"repo": "git@github.com:o/alpha-skin.git", "commit": SKIN},
        expect=422,
    )
    assert "packages.skin.commit [R9.package-commit]" in json.dumps(refused)
    assert _base(read(ops_world, prod)) == _base(on_prod)
    put_field(
        ops_world,
        prod,
        _base(on_prod),
        ["packages", "skin"],
        {"repo": "git@github.com:o/alpha-skin.git", "version": "0.3.0"},
    )
    # preview: a service's commit is the lock's place there -- R20
    _passport_with(ops_side, "alpha-preview-1", "preview", {})
    preview = server(
        ops_world, "alpha-preview-1", role="preview", age=ops_side.box_public
    )
    on_preview = read(ops_world, preview)
    refused = put_field(
        ops_world,
        preview,
        _base(on_preview),
        ["services", "store"],
        {"commit": STORE},
        expect=422,
    )
    assert "R20.service-version-role" in json.dumps(refused)


def test_probe_DM_375_commit_changes(ops_world: World, ops_side: OpsSide) -> None:
    """ "Apply on the server" says a package's commit and a service's commit
    the passport asks against what the box runs: the same -- no line, the
    service not "back to the lock"; another -- its line, the commits. The
    pair: a service tried past the lock and not held goes back to it."""
    held = {
        "packages": {
            "skin": {"repo": "git@github.com:o/alpha-skin.git", "commit": SKIN}
        },
        "services": {"store": {"commit": STORE}},
    }
    _passport_with(ops_side, SERVER, "test", held)
    sid = server(ops_world, age=ops_side.box_public)
    state = _on_commits()
    components = state["components"]
    assert isinstance(components, dict)
    components["services"].append(
        {
            "stack": "mail",
            "release": "v2.1.0",
            "locked": "v2.0.0",
            "tried": True,
            "by_passport": False,
            "newest": None,
        }
    )
    execute(
        ops_world.url,
        "INSERT INTO server_states (server_id, last_heartbeat_at, measured_at, "
        "machine_version, protocol_version, lock_open_by, "
        "journals_without_verdict, snapshot) VALUES "
        f"('{sid}', now(), now(), '0.1.33', 1, '[]', '[]', "
        f"$${json.dumps(state)}$$::jsonb)",
    )
    changes = f"{API}/{sid}/passport/changes"

    def lines() -> list[Change]:
        said = ops_world.call("super", "GET", changes, expect=200)
        assert isinstance(said, dict)
        return [Change.model_validate(row) for row in said["changes"]]

    assert lines() == [
        Change(component="service mail", now="v2.1.0", will="v2.0.0", lower=True)
    ]
    base = _base(read(ops_world, sid))
    put_field(ops_world, sid, base, ["packages", "skin", "commit"], "b" * 40)
    put_field(ops_world, sid, base + 1, ["services", "store", "commit"], "c" * 40)
    assert lines() == [
        Change(component="brand skin", now=SKIN, will="b" * 40),
        Change(component="service store", now=STORE, will="c" * 40),
        Change(component="service mail", now="v2.1.0", will="v2.0.0", lower=True),
    ]


# --- the checks and the codes -------------------------------------------------------


def test_probe_DM_375_new_checks(ops_world: World, ops_side: OpsSide) -> None:
    """``secret_file`` and ``time_sync`` among the checks of the passport,
    each with what it holds (the machine's words), on when the passport says
    nothing, off when it says off. The pair: a name the machine does not know
    holds nothing."""
    _passport_with(
        ops_side,
        SERVER,
        "test",
        {
            "policies": {
                **yaml.safe_load(PASSPORT.format(name=SERVER))["policies"],
                "checks": {"time_sync": "off"},
            }
        },
    )
    sid = server(ops_world, age=ops_side.box_public)
    listed = read(ops_world, sid)["checks"]
    assert isinstance(listed, list)
    checks = {c["name"]: c for c in listed}
    for name in ("secret_file", "time_sync"):
        assert isinstance(checks[name]["holds"], str) and checks[name]["holds"], name
    assert checks["secret_file"]["on"] is True
    assert checks["time_sync"]["on"] is False
    assert "secret file" in checks["secret_file"]["holds"]
    assert "NTP" in checks["time_sync"]["holds"]


def test_probe_DM_375_new_codes() -> None:
    """Each code the machine said after v0.1.32 has its words in English (the
    machine's) and in Russian (the Panel's own, not the English), with the
    same parameters, written out."""
    english, russian = codes("en"), codes("ru")
    named = re.compile(r"\{([a-z_]+)(?:![rs])?\}")
    for code, parameters in NEW_CODES.items():
        assert sorted(set(named.findall(english[code]))) == parameters, code
        assert sorted(set(named.findall(russian[code]))) == parameters, code
        assert russian[code] != english[code], code
        assert re.search("[\u0430-\u044f\u0451]", russian[code]), code


def test_probe_DM_375_machine_pin() -> None:
    """The Panel speaks the machine v0.1.36 (changed by DM-406, by the
    dispatcher's word; v0.1.35 by DM-394, by the
    dispatcher's word: the pin of the card; it was v0.1.34 for "Check the
    key" (DM-377), v0.1.33 -- the release of the batches 1-5 and of DM-364),
    at its commit, written out: the
    Panel's ``MACHINE_PIN``, the commit the workflow installs beside the wheel and
    says the release of, the release the README names. The wheel of the locks and of
    ``pyproject.toml`` is held equal to the pin by DM-218's probe and DM-212's
    (``test_probe_DM_218_*``, ``test_probe_DM_212_*``). Not the installed
    version: CI installs the machine from its commit beside the wheel, whose
    own version is ``0.0.0.dev0`` there."""
    assert MACHINE_PIN == "v0.1.36"
    workflow = (REPO / ".github" / "workflows" / "ci.yml").read_text()
    assert "PRIDEM_COMMIT: bf6f7717fe7dac008dbfb5336eba27b27f56649b\n" in workflow
    assert "release v0.1.36\n" in workflow
    readme = (REPO / "README.md").read_text()
    assert "release v0.1.36, `PRIDEM_COMMIT` in the workflow." in readme
