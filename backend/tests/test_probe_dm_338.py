"""Probes of DM-338 (the Panel's side): a stack's warnings (protocol 1.19) from
the box's snapshot to the server's card -- the machine v0.1.30 says them at
each entry with an app, ``list[str] | null``; the card says them of its
stack.

The names are neutral (the owner's rule)."""

import pytest

from tests.people import World
from tests.test_dm_238 import new_machine
from tests.test_fleet import server as fleet_server

API = "/api/v1/servers"
EXTRA = "The key old-shop is not of this instance: remove it from its keys."


def test_probe_DM_338_warnings_reach_the_card(world: World) -> None:
    """A stack's lines as its entries say them, each once; ``null`` -- not
    known. The pair: a box that says no warnings -- no word of them."""
    state = new_machine()
    stacks = state["stacks"]
    assert isinstance(stacks, list) and stacks
    entry = stacks[0]["entries"][0]

    def warned(lines: object) -> list[object]:
        part = {**stacks[0], "entries": [{**entry, "warnings": lines}]}
        return [part, *stacks[1:]]

    said = warned([EXTRA, EXTRA])
    sid = fleet_server(world, "alpha-test", state={**state, "stacks": said})
    card = world.call("super", "GET", f"{API}/{sid}", expect=200)
    assert isinstance(card, dict)
    first = card["stacks"][0]
    assert (first["warnings"], first["warnings_read"]) == ([EXTRA], True)
    unknown = warned(None)
    other = fleet_server(world, "alpha-two", state={**state, "stacks": unknown})
    card = world.call("super", "GET", f"{API}/{other}", expect=200)
    assert isinstance(card, dict)
    first = card["stacks"][0]
    assert (first.get("warnings"), first["warnings_read"]) == (None, True)
    old = fleet_server(world, "alpha-old", state=state)
    card = world.call("super", "GET", f"{API}/{old}", expect=200)
    assert isinstance(card, dict)
    first = card["stacks"][0]
    assert "warnings" not in first and "warnings_read" not in first


def test_probe_DM_338_a_newer_key_of_a_stack_is_passed_over() -> None:
    """A key a newer machine adds to a stack -- in a list, said or null -- is
    passed over, the snapshot read (DM-293's tolerance, a list's item and an
    explicit null too). The pair: a known key broken is still a refusal."""
    from pridem.report.box_snapshot import BoxSnapshot
    from pydantic import ValidationError

    from app.agent.tolerant import known_of

    state = new_machine()
    stacks = state["stacks"]
    assert isinstance(stacks, list)
    for value in (["a line"], None):
        newer = [{**stacks[0], "future": value}, *stacks[1:]]
        read = known_of(BoxSnapshot, {**state, "stacks": newer})
        assert (
            isinstance(read.stacks, list) and read.stacks[0].stack == stacks[0]["stack"]
        )
    broken = [{**stacks[0], "release": None}, *stacks[1:]]
    try:
        known_of(BoxSnapshot, {**state, "stacks": broken})
    except ValidationError:
        pass
    else:
        raise AssertionError("a stack with no release is read")


def test_probe_DM_338_panel_health_warnings(
    world: World, migrated_db: str, redis_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Panel's own /health by the blank's primer_report (protocol 1.19):
    no warnings of its own -- the key left out, status as before. The pairs:
    the Panel's builder with a line -- its /health says it, status ok; a
    report with lines -- they are said."""
    import asyncio

    import app.main as main
    from app.main import create_app, panel_warnings
    from primer_report import Limits, PrimerReport, Seams
    from tests.conftest import client_for, settings_for

    said = world.client.get("/health").json()
    assert "warnings" not in said and panel_warnings() == []
    monkeypatch.setattr(main, "panel_warnings", lambda: [EXTRA])
    for client in client_for(create_app(settings_for(migrated_db, redis_url))):
        warned_panel = client.get("/health").json()
        assert warned_panel["warnings"] == [EXTRA]
        assert warned_panel["status"] == said["status"]

    async def revision() -> str:
        return "0001"

    def report(lines: list[str]) -> PrimerReport:
        return PrimerReport(
            service="panel",
            release="v0.0.0",
            commit="0" * 40,
            edition="core",
            modules=[],
            limits=Limits(max_upload_mb=1),
            seams=Seams(provides=[], requires_satisfied=True),
            db=revision,
            warnings=lambda: lines,
        )

    warned = asyncio.run(report([EXTRA]).health()).model_dump(exclude_unset=True)
    assert warned["warnings"] == [EXTRA] and warned["status"] == "ok"
    quiet = asyncio.run(report([]).health()).model_dump(exclude_unset=True)
    assert "warnings" not in quiet
