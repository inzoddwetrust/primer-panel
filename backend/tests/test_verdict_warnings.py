"""The warnings of a verdict (DM-291 fix, the machine's v0.1.24): a step that
found something out of step and went on -- ``report.warnings`` -- leaves the
run green; the Panel takes such a verdict (live and in a box's history) and
its run's page carries the warnings; a verdict without them -- as before.

The SQL of these tests carries the tests' own values only."""

import json

from pridem.events import Json
from pridem.protocol import VerdictEnvelope, verdict_bytes
from pridem.report.schema import Verdict

from tests.fake_box import RUN_ID, FakeBox, verdict
from tests.people import World
from tests.test_agent import registered, server_of

WARNING: dict[str, Json] = {
    "stack": "dep-a",
    "name": "seams_check",
    "code": "seams_check:package-missing",
    "slot": "skin",
    "dependency": "dep-a",
}


def warned(box: FakeBox, run_id: str, warnings: bool = True) -> VerdictEnvelope:
    raw = verdict(run_id)
    if warnings:
        report = raw["report"]
        assert isinstance(report, dict)
        report["warnings"] = [WARNING]
    return VerdictEnvelope(
        verdict=Verdict.model_validate(raw),
        signature=box.sign(verdict_bytes(raw)),
        report_llm="a report",
        signed_on_send=False,
    )


def page(world: World, box: FakeBox, run_id: str) -> dict[str, object]:
    sid = server_of(world, box)
    found = world.call("super", "GET", f"/api/v1/servers/{sid}/runs/{run_id}")
    assert isinstance(found, dict)
    return found


def test_probe_DM_291_a_verdict_with_warnings_is_taken_and_shown(world: World) -> None:
    """Live (``…/verdict``) and in the history (``/history``): taken, the
    run green, its page carrying the warnings; the pair: a verdict without
    them -- no warnings on its page."""
    box = registered(world)
    live = warned(box, RUN_ID)
    answer = box.send("POST", f"/runs/{RUN_ID}/verdict", live)
    assert answer.status_code == 204, answer.text
    found = page(world, box, RUN_ID)
    findings = found["findings"]
    assert isinstance(found["verdict"], dict) and found["verdict"]["result"] == "green"
    assert isinstance(findings, dict) and findings["warnings"] == [WARNING]
    held = "2026-11-24T11:00:01Z-aa02"
    plain = "2026-11-24T11:00:02Z-aa03"
    sent = {
        "envelopes": [
            json.loads(warned(box, held).model_dump_json(by_alias=True)),
            json.loads(
                warned(box, plain, warnings=False).model_dump_json(by_alias=True)
            ),
        ]
    }
    assert box.send("POST", "/history", sent).json() == {"run_ids": [held, plain]}
    held_findings = page(world, box, held)["findings"]
    assert isinstance(held_findings, dict) and held_findings["warnings"] == [WARNING]
    plain_findings = page(world, box, plain)["findings"]
    assert isinstance(plain_findings, dict) and plain_findings["warnings"] is None
