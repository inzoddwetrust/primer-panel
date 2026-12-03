"""The passports in the Panel's base (DM-246): the seal of a secret, no git
nor sops on a person's request, the YAML the Panel writes read back by the
machine, the background work (the box's file, the copy, its tries, the move)
and "refresh from the store" -- its difference says no secret's value.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import asyncio
import uuid
from datetime import UTC, datetime

import pytest

import app.ops.run as run_module
from app.ops.passport import checked
from app.ops.passport import encrypted as ops_encrypted
from app.ops.repo import OpsPlaces
from app.passports.crypto import Sealed, UnreadSecretError, key_of, seal, unseal
from app.passports.store import split, text_of
from tests.conftest import execute, query_scalar
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World, work
from tests.test_passport import passer, put_field, put_secret, read, server


def test_a_secret_opens_only_on_its_server_and_path(ops_side: OpsSide) -> None:
    key = key_of(ops_side.places.age_key.read_text())
    one, two = uuid.uuid4(), uuid.uuid4()
    sealed = seal(key, one, "asked.s.K", "a-value-of-the-test-0001")
    assert b"a-value-of-the-test-0001" not in sealed.value_enc
    assert unseal(key, one, "asked.s.K", sealed) == "a-value-of-the-test-0001"
    for server_id, path in ((two, "asked.s.K"), (one, "asked.s.L")):
        with pytest.raises(UnreadSecretError):
            unseal(key, server_id, path, sealed)
    other = key_of(ops_side.box_key.read_text())  # another age key
    with pytest.raises(UnreadSecretError):
        unseal(other, one, "asked.s.K", Sealed(sealed.value_enc, sealed.nonce))


def test_the_panel_s_yaml_is_read_back_by_the_machine_dates_as_dates() -> None:
    """A preview passport (``server.expires_at``, a date): split, written by
    PyYAML, read back by the machine's loader -- the same passport, its
    secrets ``SECRET`` in the text and in the values only."""
    text = (
        PASSPORT.format(name="alpha-preview-1")
        .replace(
            "  role: test\n", "  role: preview\n  expires_at: 2026-12-31T00:00:00Z\n"
        )
        .replace("  ref: main\n", "  ref: v1.0.0\n")
    )
    plain = checked(text.encode())
    assert plain.problems == [], plain.problems
    kept, values = split(plain.data)
    assert values == {
        "asked.comms.TELEGRAM_BOT_TOKEN": "stand-in-telegram-token-of-the-tests"
    }
    assert "stand-in-telegram-token-of-the-tests" not in kept
    assert "TELEGRAM_BOT_TOKEN: SECRET" in kept
    again = checked(text_of(plain.data).encode())
    assert again.problems == [] and again.data == plain.data
    server_part = again.data["server"]
    assert isinstance(server_part, dict)
    assert server_part["expires_at"] == datetime(2026, 12, 31, tzinfo=UTC)


def test_no_request_of_a_person_calls_git_nor_sops(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A1: reading, an edit of a field and of a secret, "apply" -- not one
    command of git or sops; the pair: the background work calls them."""
    sid = server(ops_world, age=ops_side.box_public)
    calls: list[list[str]] = []
    real = run_module.run

    async def counted(argv: list[str], **kwargs: object) -> run_module.Ran:
        calls.append(list(argv))
        return await real(argv, **kwargs)  # type: ignore[arg-type]

    for module in ("app.ops.repo", "app.ops.passport"):
        monkeypatch.setattr(f"{module}.run", counted)
    read(ops_world, sid)
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example")
    put_secret(ops_world, sid, 8, "b" * 24, stack="comms", key="TELEGRAM_BOT_TOKEN")
    ops_world.call("super", "POST", f"/api/v1/servers/{sid}/passport/apply", {})
    assert calls == []
    work(ops_world)
    assert any(argv[0] == "git" for argv in calls)
    assert any(argv[0] == "sops" for argv in calls)


def test_a_copy_not_laid_is_tried_again_and_said(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A3: primer-ops out of reach -- the edit is kept, the copy says its
    words and its next try; back in reach, the next round lays it."""
    sid = server(ops_world, age=ops_side.box_public)
    hidden = ops_side.remote.with_name("away.git")
    ops_side.remote.rename(hidden)
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example")
    work(ops_world)
    copy = read(ops_world, sid)["copy"]
    assert isinstance(copy, dict) and copy["behind"] is True and copy["error"]
    # the next try in 30 s -- not now, not never
    due = datetime.fromisoformat(str(copy["next_at"]))
    assert 0 < (due - datetime.now(UTC)).total_seconds() <= 31
    assert (
        query_scalar(
            ops_world.url, f"SELECT copy_tries FROM passports WHERE server_id = '{sid}'"
        )
        == 1
    )
    hidden.rename(ops_side.remote)
    # not due yet: the round leaves it
    work(ops_world)
    assert read(ops_world, sid)["copy"]["behind"] is True  # type: ignore[index]
    execute(ops_world.url, "UPDATE passports SET copy_next_at = now()")
    work(ops_world)
    assert read(ops_world, sid)["copy"] == {
        "version": 8,
        "behind": False,
        "error": None,
        "next_at": None,
    }
    assert "api: a.example" in ops_side.as_box(SERVER)


def test_a_box_file_of_an_older_version_never_covers_a_newer(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The race of an edit and the background work: an edit lands while sops
    makes the file of version 8 -- the file is not kept as the file of 9; the
    next round makes the file of 9."""
    import app.passports.work as passport_work

    sid = server(ops_world, age=ops_side.box_public)
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example")  # 8, file due
    real = ops_encrypted
    version = f"SELECT sops_version FROM passports WHERE server_id = '{sid}'"

    bump = f"UPDATE passports SET version = 9 WHERE server_id = '{sid}'"

    async def meanwhile(
        places: OpsPlaces, plain: bytes, recipients: list[str]
    ) -> bytes:
        made = await real(places, plain, recipients)
        await asyncio.to_thread(execute, ops_world.url, bump)  # the edit lands
        return made

    monkeypatch.setattr(passport_work, "encrypted", meanwhile)
    work(ops_world)
    assert query_scalar(ops_world.url, version) == 7  # the file of 8 kept for none
    monkeypatch.undo()
    work(ops_world)
    assert query_scalar(ops_world.url, version) == 9


def test_refresh_from_the_store_says_no_value_and_takes_it_on_the_word(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A4: the store's passport differs -- a field by its values, a secret
    by its change only; taken on the version compared, one up."""
    sid = server(ops_world, age=ops_side.box_public)
    changed = (
        PASSPORT.format(name=SERVER)
        .replace("test.alpha.example", "store.alpha.example")
        .replace("stand-in-telegram-token-of-the-tests", "store-telegram-token-0001")
    )
    ops_side.put(
        SERVER, ops_side.encrypt(changed, [ops_side.panel_public, ops_side.box_public])
    )
    seen = ops_world.call("super", "GET", f"/api/v1/servers/{sid}/passport/store")
    assert isinstance(seen, dict)
    assert seen["same"] is False and seen["base"] == 7
    assert {
        "path": "domains.frontend",
        "panel": "test.alpha.example",
        "store": "store.alpha.example",
    } in seen["fields"]
    assert seen["secrets"] == [
        {"path": "asked.comms.TELEGRAM_BOT_TOKEN", "change": "changed"}
    ]
    assert "store-telegram-token-0001" not in str(seen)
    assert "stand-in-telegram-token-of-the-tests" not in str(seen)
    ops_world.call(
        "super",
        "POST",
        f"/api/v1/servers/{sid}/passport/store",
        {"base": 6},
        expect=409,
    )
    taken = ops_world.call(
        "super", "POST", f"/api/v1/servers/{sid}/passport/store", {"base": 7}
    )
    assert taken == {"version": 8}
    found = read(ops_world, sid)
    assert {"path": ["domains", "frontend"], "value": "store.alpha.example"} in found[
        "fields"
    ]  # type: ignore[operator]
    work(ops_world)
    assert "store-telegram-token-0001" in ops_side.as_box(SERVER)
    # who may not edit the passport compares nothing
    ops_world.call(
        "staff_a", "GET", f"/api/v1/servers/{sid}/passport/store", expect=403
    )


def test_a_move_that_failed_is_mended_by_refresh_from_the_store(
    ops_world: World, ops_side: OpsSide
) -> None:
    ops_side.put(SERVER, b"not: a sops file\n")
    sid = server(ops_world)
    assert read(ops_world, sid)["state"] == "not-moved"
    work(ops_world)  # tried once: no second try by itself
    assert query_scalar(ops_world.url, "SELECT count(*) FROM passport_moves") == 1
    ops_side.put(SERVER, ops_side.encrypt(PASSPORT.format(name=SERVER)))
    ops_world.call("super", "POST", f"/api/v1/servers/{sid}/passport/store", {})
    assert read(ops_world, sid)["state"] == "ready"
    assert query_scalar(ops_world.url, "SELECT count(*) FROM passport_moves") == 0


def test_refresh_of_every_server_counts_and_takes_the_marked(
    ops_world: World, ops_side: OpsSide
) -> None:
    """ "Серверы" -> "Обновить из GitHub": each server the person may edit the
    passport of, its count of changes; the marked ones taken, each on its
    version; another project's server is not among them, nor takeable."""
    who = passer(ops_world)  # project A, the permission passport alone
    first = server(ops_world, age=ops_side.box_public)
    ops_side.put("alpha-test-2", ops_side.encrypt(PASSPORT.format(name="alpha-test-2")))
    second = server(ops_world, name="alpha-test-2")
    foreign = server(ops_world, name="beta-test-1", project="b")
    changed = PASSPORT.format(name=SERVER).replace(
        "test.alpha.example", "store.alpha.example"
    )
    ops_side.put(SERVER, ops_side.encrypt(changed))
    every = ops_world.call(who, "GET", "/api/v1/passports/store")
    assert isinstance(every, list)
    by_name = {row["name"]: row for row in every}
    assert set(by_name) == {SERVER, "alpha-test-2"}
    # domains.frontend and domains.api (its "api-test.alpha.example")
    assert by_name[SERVER]["changes"] == 2 and by_name[SERVER]["same"] is False
    assert by_name["alpha-test-2"]["same"] is True
    ops_world.call(
        who,
        "POST",
        "/api/v1/passports/store",
        {"servers": [{"id": str(foreign), "base": None}]},
        expect=404,
    )
    taken = ops_world.call(
        who,
        "POST",
        "/api/v1/passports/store",
        {"servers": [{"id": str(first), "base": 7}]},
    )
    assert taken == [{"id": str(first), "version": 8}]
    assert read(ops_world, first)["version"] == 8
    assert read(ops_world, second)["version"] == 7


def test_the_box_never_takes_a_file_older_than_its_passport(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A2: an edit lands after the box's file was made, and the file is not
    made again (the work holds it) -- the box hears ``passport-none``, never
    the file of the version before; the pair: made again, it takes the new."""
    import app.agent.router as agent_router
    from tests.fake_box import FakeBox
    from tests.test_add_server import token_of
    from tests.test_connect import create

    made = create(ops_world, PASSPORT.format(name="alpha-test-9"))
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert box.register(token_of(made)).status_code == 201
    assert box.send("GET", "/passport").status_code == 200
    sid = query_scalar(
        ops_world.url, "SELECT id FROM servers WHERE name = 'alpha-test-9'"
    )
    assert isinstance(sid, uuid.UUID)
    put_field(ops_world, sid, 7, ["domains", "api"], "a.example")

    async def held(*_: object) -> bool:
        return True  # as if the file were made: it is not

    monkeypatch.setattr(agent_router, "connect_box", held)
    got = box.send("GET", "/passport")
    assert (got.status_code, got.json()) == (404, {"code": "passport-none"})
    monkeypatch.undo()
    assert box.send("GET", "/passport").status_code == 200


def test_a_server_on_an_old_copy_is_said_on_its_card(
    ops_world: World, ops_side: OpsSide
) -> None:
    """B4: the box's last verified run took a copy older than the Panel's
    passport -- the card says which, which is newer and why; the pair: a run
    that took it from the Panel says nothing."""
    from tests.test_passport import verdict_row

    sid = server(ops_world)
    fact = {"source": "copy", "version": 6, "panel": "down"}
    verdict_row(ops_world, sid, "2026-12-02T10:00:00Z-aa01", fact)
    card = ops_world.call("super", "GET", f"/api/v1/servers/{sid}")
    assert isinstance(card, dict)
    assert card["old_copy"] == {"running": 6, "newest": 7, "why": "down"}
    fresh = {"source": "panel", "version": 7}
    verdict_row(ops_world, sid, "2026-12-02T11:00:00Z-aa02", fresh)
    card = ops_world.call("super", "GET", f"/api/v1/servers/{sid}")
    assert isinstance(card, dict) and card["old_copy"] is None


def test_the_progress_of_a_run_is_read_from_its_lines() -> None:
    """The board "Установка": the steps that ended and the one running now,
    by the run's own lines; between two steps -- none running."""
    from app.runs.router import progress_of

    lines: list[tuple[int, object]] = [
        (1, {"event": "run_started"}),
        (2, {"event": "step_started", "name": "fetch_passport", "stack": "p"}),
        (3, {"event": "step_finished", "name": "fetch_passport", "stack": "p"}),
        (4, {"event": "step_started", "name": "build", "stack": "alpha"}),
    ]
    now = progress_of(lines)
    assert now.done == 1 and now.current == {"name": "build", "stack": "alpha"}
    between = progress_of(lines[:3])
    assert between.done == 1 and between.current is None


def test_the_steps_say_their_number_of_the_plan_and_what_acted() -> None:
    """DM-252 (the machine's DM-250): ``index`` and ``total`` of a started
    step of the main phase; the verdict's ``acted`` -- empty when nothing
    changed, none from a machine before it."""
    from app.runs.findings import findings_of
    from app.runs.router import progress_of

    lines: list[tuple[int, object]] = [
        (
            1,
            {
                "event": "step_started",
                "name": "build",
                "stack": "a",
                "index": 9,
                "total": 31,
            },
        ),
    ]
    assert progress_of(lines).current == {
        "name": "build",
        "stack": "a",
        "index": 9,
        "total": 31,
    }
    body: dict[str, object] = {"steps": [], "report": {"incomplete": [], "acted": []}}
    found = findings_of(body)
    assert found is not None and found.acted == []
    older = findings_of({"steps": [], "report": {"incomplete": []}})
    assert older is not None and older.acted is None
