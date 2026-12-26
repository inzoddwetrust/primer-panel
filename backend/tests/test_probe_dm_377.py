"""DM-377: "Check the key". A run of the machine v0.1.34 waits for a key with
no term; the button reaches it beside its lock (``key-look``), the box says the
look in the run's own lines. An automatic update says nobody started it, so
its run waits for nobody.

The machine's lines are built by its own models (``pridem.state``), not written
out: what the machine leaves out is left out here. The SQL of these tests
carries the tests' own values only."""
# ruff: noqa: S608

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pridem.state import KeyAttemptNotice, KeyNeededNotice, NoticeLine
from pridem.verbs import VERBS

from app.agent import queue
from app.agent.autoupdate import daily_round
from tests.conftest import alembic_config, execute, query_scalar
from tests.fake_box import FakeBox, header_line
from tests.ops import OpsSide
from tests.people import World
from tests.test_agent import queue_command, registered, server_of
from tests.test_key_wait import KEY, PAGE, finished_step, notice
from tests.test_passport import server as passport_server
from tests.test_probe_dm_312 import page, take
from tests.test_probe_dm_325 import _block, _core

R1 = "2026-12-23T12:00:00Z-aa01"
REPO = "git@github.com:o/alpha.git"


@pytest.fixture(autouse=True)
def short_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(queue, "POLL_WINDOW_S", 0.3)
    monkeypatch.setattr(queue, "POLL_PAUSE_S", 0.05)


def said(seq: int, what: KeyNeededNotice | KeyAttemptNotice) -> dict[str, object]:
    """The line of the journal the machine writes of ``what``."""
    line = NoticeLine(
        event="notice", seq=seq, at=f"2026-12-23T12:00:{seq:02d}.000Z", notice=what
    )
    found = line.model_dump(mode="json")
    assert isinstance(found, dict)
    return found


NEEDED = KeyNeededNotice(kind="key_needed", repo=REPO, key=KEY, page=PAGE, write=False)
DENIED = "git@github.com: Permission denied (publickey)."


def _send(box: FakeBox, run_id: str, *lines: dict[str, object]) -> None:
    first = lines[0]["seq"]
    body = {"from_seq": first, "events": list(lines)}
    answer = box.send("POST", f"/runs/{run_id}/events", body)
    assert answer.status_code == 200, answer.text


def _waiting(world: World) -> tuple[FakeBox, uuid.UUID]:
    """A box whose ``update`` R1 waits for its key."""
    box = registered(world)
    server = server_of(world, box)
    made = queue_command(world, server, "update")
    assert isinstance(made, dict) and take(box) is not None
    header = header_line(R1, verb="update", command=str(made["id"]))
    _send(box, R1, header, said(2, NEEDED))
    return box, server


def test_probe_DM_377_the_machine_s_notice_reads(world: World) -> None:
    """The line the machine writes names no ``wait_s`` and no ``again``: it is
    a wait, on the run's page and on the card (at 0087e2d: ``null`` -- no
    block of the key at all). The look's answer is its attempt, with no next
    look. The pair: a step that fails after it is no wait any more. Changed by
    DM-235, by the dispatcher's word: the card's answer says, beside the wait,
    whether the person may press "Check the key"."""
    line = said(2, NEEDED)["notice"]
    assert isinstance(line, dict) and not {"wait_s", "again"} & set(line)
    box, server = _waiting(world)
    found = page(world, server, R1)
    wait = found["key_wait"]
    assert (wait["key"], wait["page"], wait["state"]) == (KEY, PAGE, "waiting")
    assert (wait["wait_s"], wait["again"], wait["attempt"]) == (None, False, None)
    assert found["can_key_look"] is True and found["can_key_check"] is False
    card = world.call("admin_a", "GET", f"/api/v1/servers/{server}/key-wait")
    assert card == {**wait, "can_key_look": True}
    refused = KeyAttemptNotice(
        kind="key_attempt", repo=REPO, attempt=1, result="refused", answer=[DENIED]
    )
    _send(box, R1, said(3, refused))
    wait = page(world, server, R1)["key_wait"]
    assert wait["state"] == "waiting"
    assert (wait["attempt"]["result"], wait["attempt"]["answer"]) == ("refused", DENIED)
    assert (wait["attempt"]["attempt"], wait["attempt"]["next_s"]) == (1, None)
    _send(box, R1, finished_step(4, "failed"))
    wait = page(world, server, R1)["key_wait"]
    assert (wait["state"], wait["reason"]) == ("not_granted", "deploy_key:no-access")


def test_probe_DM_377_a_key_look_beside_a_run(world: World) -> None:
    """The run holds the box and waits: ``key-look`` is given at once, beside
    its command, ``doctor`` behind it is not; the box's ``key-asked`` makes it
    done. The press again -- the same. The pair: a foreign box, and another
    command -- ``run-foreign``."""
    box, server = _waiting(world)
    other = registered(world, "alpha-test-2")
    queue_command(world, server, "doctor")
    for _ in range(2):
        made = queue_command(world, server, "key-look", {"run_id": R1})
        assert isinstance(made, dict)
        given = take(box)
        assert given is not None
        assert (given["verb"], given["args"]) == ("key-look", {"run_id": R1})
        assert take(box) is None  # the doctor waits for the box
        path = f"/commands/{made['id']}/key-asked"
        foreign = other.send("POST", path, {"run_id": R1})
        assert (foreign.status_code, foreign.json()) == (403, {"code": "run-foreign"})
        stopped = box.send("POST", f"/commands/{made['id']}/stopped", {"run_id": R1})
        assert stopped.json() == {"code": "run-foreign"}
        for _again in range(2):
            assert box.send("POST", path, {"run_id": R1}).status_code == 204
        state = f"SELECT state FROM commands WHERE id = '{made['id']}'"
        assert query_scalar(world.url, state) == "done"
    audit = "SELECT count(*) FROM audit WHERE action = 'command.key_asked'"
    assert query_scalar(world.url, audit) == 2
    # no button of the card: the run's page has it
    buttons = world.call("super", "GET", f"/api/v1/servers/{server}/verbs")
    assert isinstance(buttons, list) and buttons
    assert "key-look" not in {b["verb"] for b in buttons}


def test_a_key_look_is_of_a_run_that_waits(world: World) -> None:
    """Refused before the queue: no such run; a run that waits for nothing; a
    machine that looks by itself (its notice says for how long) and knows no
    such command; a wait that is over. A member without the permission has no
    button and is refused."""
    box = registered(world)
    server = server_of(world, box)

    def look(expect: int, who: str = "admin_a") -> None:
        queue_command(world, server, "key-look", {"run_id": R1}, who=who, expect=expect)

    look(422)
    _send(box, R1, header_line(R1, verb="update"))
    look(409)
    _send(box, R1, {**notice(2), "seq": 2})  # wait_s: a machine before DM-309
    look(409)
    _send(box, R1, said(3, NEEDED))
    look(201)
    assert page(world, server, R1)["can_key_look"] is True
    _send(box, R1, finished_step(4, "ok"))
    look(409)


def _beat(box: FakeBox, version: str) -> None:
    body = {
        "measured_at": "2026-12-23T12:00:00Z",
        "machine_version": version,
        "lock_open_by": [],
        "journals_without_verdict": [],
    }
    assert box.send("POST", "/heartbeat", body).status_code == 204


def test_probe_DM_377_an_automatic_update_says_so(
    ops_world: World, ops_side: OpsSide
) -> None:
    """The daily round queues its update ``attended`` false; a person's button
    -- true, and the message of it says nothing of the field. Changed by
    DM-394, by the dispatcher's word: one update of a server at a time --
    the daily command done before the person's button."""
    sid = passport_server(ops_world, age=ops_side.box_public)
    _block(ops_world, sid, daily="06:00")
    portal = ops_world.client.portal
    assert portal is not None
    day = datetime(2026, 12, 23, tzinfo=UTC) + timedelta(hours=6)
    assert portal.call(daily_round, _core(ops_world), day) == [sid]
    kept = "SELECT json_agg(attended ORDER BY requested_at) FROM commands"
    assert query_scalar(ops_world.url, kept) == [False]
    execute(ops_world.url, "UPDATE commands SET state = 'done'")
    queue_command(ops_world, sid, "update", confirmed=True)
    assert query_scalar(ops_world.url, kept) == [False, True]


@pytest.mark.parametrize(
    ("machine", "told"), [("0.1.34", True), ("0.1.40", True), ("0.1.33", False)]
)
def test_a_command_nobody_started_says_so_to_a_machine_that_reads_it(
    world: World, machine: str, told: bool
) -> None:
    """``attended: false`` goes to a machine from v0.1.34; an older one refuses
    a command with a field it does not know -- it is not told, and waits for
    no key anyway. The pair: a person's command never carries the field."""
    box = registered(world)
    server = server_of(world, box)
    _beat(box, machine)
    made = queue_command(world, server, "update")
    assert isinstance(made, dict)
    execute(
        world.url, f"UPDATE commands SET attended = false WHERE id = '{made['id']}'"
    )
    given = take(box)
    assert given is not None
    assert given.get("attended", "absent") == (False if told else "absent")
    execute(world.url, f"UPDATE commands SET state = 'done' WHERE id = '{made['id']}'")
    queue_command(world, server, "update")
    given = take(box)
    assert given is not None and "attended" not in given


def test_a_key_look_beside_a_run_goes_down_and_up(world: World) -> None:
    """Migration 0016 goes down -- a ``key-look`` taken beside a run is
    expired, the old index holds -- and up: every command a person's."""
    from alembic import command

    _, server = _waiting(world)
    made = queue_command(world, server, "key-look", {"run_id": R1})
    assert isinstance(made, dict)
    execute(world.url, f"UPDATE commands SET state = 'taken' WHERE id = '{made['id']}'")
    command.downgrade(alembic_config(), "0015")
    state = f"SELECT state FROM commands WHERE id = '{made['id']}'"
    assert query_scalar(world.url, state) == "expired"
    command.upgrade(alembic_config(), "head")
    assert query_scalar(world.url, "SELECT bool_and(attended) FROM commands") is True


def test_no_word_of_the_machine_sends_a_person_to_the_console() -> None:
    """The owner's word 23.12: no command of a console on the Panel's screen --
    no reason of the catalog says to run ``key-check``."""
    from tests.test_codes_catalog import CODES

    for language in ("en", "ru"):
        words = json.loads((CODES / f"{language}.json").read_text(encoding="utf-8"))
        assert "deploy_key:no-access" in words
        told = {k for k, v in words.items() if "key-check" in v}
        assert told == set(), language


def test_probe_DM_377_machine_pin() -> None:
    """The Panel stands on the first machine that waits for "Check the key":
    its pin reads the commands it sends there -- ``key-look`` and ``attended``
    -- and both locks and the project name its one wheel, by one hash.
    Changed by DM-406, by the dispatcher's word: the pin is v0.1.36. Changed
    by DM-394, by the dispatcher's word: the pin was v0.1.35, past
    the first machine that waits (``FIRST_ATTENDED``, v0.1.34) -- the two
    apart."""
    from pathlib import Path

    from app.agent.verbs import FIRST_ATTENDED, MACHINE_PIN, reads_attended

    assert FIRST_ATTENDED == "v0.1.34"
    assert MACHINE_PIN == "v0.1.36"
    assert reads_attended(MACHINE_PIN) and "key-look" in VERBS
    backend = Path(__file__).resolve().parents[1]
    wheel = "releases/download/v0.1.36/pridem-0.1.36-py3-none-any.whl"
    digest = "cd87cd2f00d8462cd8f00f5206bd77ef3ea9e73f6df959e869d67653ef91e6fc"
    for lock in ("requirements.lock", "requirements-dev.lock"):
        text = (backend / lock).read_text()
        assert f"{wheel} \\\n    --hash=sha256:{digest}\n" in text, lock
        assert text.count("pridem-0.1.") == 1, lock
    assert wheel in (backend / "pyproject.toml").read_text()
