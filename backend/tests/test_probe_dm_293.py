"""Probes of DM-293: the Panel waits for no release of its own for a release
of the machine -- the machine's releases come from GitHub (a stub of its API
here, through ``httpx``'s transport), and a report of a newer machine is taken,
its unknown fields passed over, its signature checked on what the box sent.

The names are neutral (the owner's rule). The SQL carries the tests' values."""
# ruff: noqa: S608

import json
from collections.abc import Callable

import httpx
import pytest
from pridem.events import Json
from pridem.protocol import VerdictEnvelope, verdict_bytes
from pridem.report.schema import Verdict

import app.agent.releases as releases
from app.agent.verbs import MACHINE_PIN
from app.core.state import Core
from tests.conftest import query_scalar
from tests.fake_box import RUN_ID, FakeBox, verdict
from tests.ops import PASSPORT, OpsSide
from tests.people import World
from tests.test_agent import registered, server_of
from tests.test_connect import create
from tests.test_probe_dm_218 import beat, row

REAL_CLIENT = httpx.AsyncClient

GITHUB = [
    {"tag_name": "v0.1.25", "draft": False, "prerelease": False},
    {"tag_name": "v0.1.26", "draft": True, "prerelease": False},
    {"tag_name": "v0.1.27", "draft": False, "prerelease": True},
    {"tag_name": "v0.1.24", "draft": False, "prerelease": False},
    {"tag_name": "v0.1.11", "draft": False, "prerelease": False},
    {"tag_name": "latest", "draft": False, "prerelease": False},
    {"tag_name": "v0.1.12", "draft": False, "prerelease": False},
]


def github(
    monkeypatch: pytest.MonkeyPatch, answer: Callable[[httpx.Request], httpx.Response]
) -> list[str]:
    """GitHub's API as the stub answers it; the addresses asked."""
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return answer(request)

    def client(**given: object) -> httpx.AsyncClient:
        return REAL_CLIENT(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    return asked


def self_update(world: World, sid: object) -> dict[str, object]:
    found = world.call("super", "GET", f"/api/v1/servers/{sid}/verbs")
    assert isinstance(found, list)
    buttons: list[dict[str, object]] = [b for b in found if isinstance(b, dict)]
    [button] = [b for b in buttons if b["verb"] == "self-update"]
    return button


def test_probe_DM_293_the_releases_come_from_github(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GitHub has v0.1.25: "↑" offers it (published only, vX.Y.Z from v0.1.12,
    by version), the command of a new server installs it, a box at v0.1.24 is
    behind it -- no release of the Panel."""
    world = ops_world
    asked = github(monkeypatch, lambda _: httpx.Response(200, json=GITHUB))
    box = registered(world)
    sid = server_of(world, box)
    beat(box, "0.1.24")
    button = self_update(world, sid)
    assert asked == [releases.API]
    schema = button["schema"]
    assert isinstance(schema, dict)
    assert schema["properties"]["tag"]["enum"] == ["v0.1.12", "v0.1.24", "v0.1.25"]
    told = button["releases"]
    assert isinstance(told, dict) and told["said"] is None and told["at"]
    assert row(world, "alpha-test-1")["machine_release"] == "0.1.25"
    assert "machine-behind" in row(world, "alpha-test-1")["reasons"]  # type: ignore[operator]
    made = create(world, PASSPORT.format(name="alpha-test-7"))
    assert isinstance(made, dict) and "/v0.1.25/install.sh" in str(made["command"])
    # asked again within the minute -- not asked of GitHub
    self_update(world, sid)
    assert asked == [releases.API]


def test_probe_DM_293_github_down_keeps_the_list(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GitHub not answering: the list kept stays, the form says why -- no
    refusal; none kept yet -- the Panel's pin alone, said too."""

    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to api.github.com")

    github(monkeypatch, down)
    box = registered(world)
    sid = server_of(world, box)
    first = self_update(world, sid)
    schema = first["schema"]
    assert isinstance(schema, dict)
    assert schema["properties"]["tag"]["enum"] == [MACHINE_PIN]
    told = first["releases"]
    assert isinstance(told, dict) and "GitHub did not answer" in str(told["said"])
    # GitHub answers; then it does not -- the list it gave stays
    github(monkeypatch, lambda _: httpx.Response(200, json=GITHUB))
    world.client.portal.call(releases.refresh, _core(world))  # type: ignore[union-attr]
    github(monkeypatch, down)
    kept = world.client.portal.call(releases.refresh, _core(world))  # type: ignore[union-attr]
    assert kept.tags == ("v0.1.12", "v0.1.24", "v0.1.25")
    assert kept.said is not None and kept.at is not None
    # an empty answer is no list either
    github(monkeypatch, lambda _: httpx.Response(200, json=[]))
    empty = world.client.portal.call(releases.refresh, _core(world))  # type: ignore[union-attr]
    assert empty.tags == ("v0.1.12", "v0.1.24", "v0.1.25") and empty.said


def _core(world: World) -> Core:
    from tests.failing import inner_app

    core = inner_app(world.client.app).state.core
    assert isinstance(core, Core)
    return core


def newer(box: FakeBox, run_id: str) -> tuple[dict[str, Json], VerdictEnvelope]:
    """A verdict of a newer machine: a field unknown at its top, in its report,
    in a step and in a step's reason (a member of a tagged union), signed as
    the box sends it."""
    raw = verdict(run_id)
    raw["verb"] = "update"
    raw["exit_code"] = 1
    raw["result"] = "red"
    raw["new_top"] = {"x": 1}
    report = raw["report"]
    assert isinstance(report, dict)
    report["new_in_report"] = [1, 2]
    raw["steps"] = [
        {
            "stack": "dep-a",
            "name": "up",
            "phase": "main",
            "order": 1,
            "status": "failed",
            "started": "2026-11-24T12:00:01Z",
            "duration_s": 1.0,
            "reason": {
                "code": "command-failed",
                "argv": ["docker", "compose", "up"],
                "exit_code": 1,
                "new_in_reason": "x",
            },
            "new_in_step": 2,
        }
    ]
    # what the box signs is its own whole verdict, unknown fields too
    signature = box.sign(verdict_bytes(raw))
    known = json.loads(json.dumps(raw))
    for target, key in (
        (known, "new_top"),
        (known["report"], "new_in_report"),
        (known["steps"][0], "new_in_step"),
        (known["steps"][0]["reason"], "new_in_reason"),
    ):
        del target[key]
    envelope = VerdictEnvelope(
        verdict=Verdict.model_validate(known),
        signature=signature,
        report_llm="a report",
        signed_on_send=False,
    )
    return raw, envelope


def sent(raw: dict[str, Json], envelope: VerdictEnvelope) -> dict[str, object]:
    body: dict[str, object] = json.loads(envelope.model_dump_json(by_alias=True))
    body["verdict"] = raw
    return body


def test_probe_DM_293_a_verdict_of_a_newer_machine_is_taken(world: World) -> None:
    """Live and in the history: taken (204), verified on what the box signed,
    its known fields shown; the pair -- a body broken otherwise is refused."""
    box = registered(world)
    raw, envelope = newer(box, RUN_ID)
    answer = box.send("POST", f"/runs/{RUN_ID}/verdict", sent(raw, envelope))
    assert answer.status_code == 204, answer.text
    verified = f"SELECT verified FROM verdicts WHERE run_id = '{RUN_ID}'"
    assert query_scalar(world.url, verified) is True
    sid = server_of(world, box)
    page = world.call("super", "GET", f"/api/v1/servers/{sid}/runs/{RUN_ID}")
    assert isinstance(page, dict)
    findings = page["findings"]
    assert isinstance(findings, dict)
    [step] = findings["steps"]
    assert step["name"] == "up" and step["reason"]["code"] == "command-failed"
    assert "new_in_step" not in step and "new_in_reason" not in step["reason"]
    held = "2026-11-24T11:00:01Z-aa02"
    raw2, envelope2 = newer(box, held)
    taken = box.send("POST", "/history", {"envelopes": [sent(raw2, envelope2)]})
    assert taken.json() == {"run_ids": [held]}
    # the pair: a field of the wrong kind is no unknown field -- refused
    broken = sent(*newer(box, "2026-11-24T11:00:02Z-aa03"))
    broken["verdict"]["exit_code"] = "one"  # type: ignore[index]
    assert (
        box.send("POST", "/runs/2026-11-24T11:00:02Z-aa03/verdict", broken).status_code
        == 422
    )


def test_the_rule_of_a_loc() -> None:
    """A step of a ``loc`` that is no key of its node is a tagged union's
    member, passed over; the last step is a key, or nothing is taken (and the
    refusal stands)."""
    from app.agent.tolerant import _drop

    data: dict[str, object] = {"steps": [{"reason": {"code": "c", "x": 1}}]}
    assert _drop(data, ("steps", 0, "reason", "command-failed", "x"))
    assert data == {"steps": [{"reason": {"code": "c"}}]}
    assert not _drop(data, ("steps", 0, "reason", "nothing"))
    assert not _drop(data, ("steps", 5, "reason"))
    assert data == {"steps": [{"reason": {"code": "c"}}]}
