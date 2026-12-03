"""The Panel's commands and their pipes (DM-244 FIX 2): the Panel runs under
uvloop on primer.team, where a write to the stdin of a process that has
exited -- ``communicate(b"")`` to a ``git ls-tree`` that reads none -- raises
``RuntimeError: unable to perform operation on <WriteUnixTransport
closed=True>`` and fails the request (the passport's page, the box's
``GET passport``). The stdlib loop the other tests run on hides it.

Every kind of call is run here under uvloop, its process given time to end
before anything is written: ``git`` (any command), ``sops`` in each mode
(decrypt, set, encrypt, rotate), ``ssh``; and a process that exits without
reading the input it is given -- its own exit code decides, the closed pipe
does not."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
import uvloop

from app.ops import passport as ops_passport
from app.ops.passport import age_public_key, decrypted, encrypted
from app.ops.run import Ran, run
from tests.ops import OpsSide

ROUNDS = 20


@pytest.fixture
def slow_feed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each process gets time to end before the Panel writes a byte to it:
    the race of primer.team, made certain."""
    real = asyncio.create_subprocess_exec

    async def started(*argv: str, **kwargs: object) -> asyncio.subprocess.Process:
        process = await real(*argv, **kwargs)  # type: ignore[arg-type]
        await asyncio.sleep(0.05)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", started)


def under_uvloop(call: Callable[[], Awaitable[object]]) -> list[str]:
    """``call`` ``ROUNDS`` times under uvloop; the failures, by their words."""
    failed: list[str] = []
    for _ in range(ROUNDS):
        try:
            uvloop.run(call())  # type: ignore[arg-type]
        except Exception as error:
            failed.append(f"{type(error).__name__}: {error}")
    return failed


ENV = {"PATH": os.environ["PATH"]}


@pytest.mark.usefixtures("slow_feed")
@pytest.mark.parametrize(
    "argv",
    [
        ["git", "--version"],
        ["git", "ls-tree", "--name-only", "HEAD"],
        ["ssh", "-V"],
        ["sops", "--version"],
    ],
)
def test_a_command_that_reads_no_input_never_fails_its_request(
    argv: list[str], tmp_path: Path
) -> None:
    async def call() -> Ran:
        return await run(
            argv,
            what=argv[0],
            env={**ENV, "GIT_DIR": str(tmp_path)},
            timeout_s=10,
            expect=(0, 128),
        )

    assert under_uvloop(call) == []


@pytest.mark.usefixtures("slow_feed")
def test_a_process_that_exits_without_reading_its_input_is_judged_by_its_code() -> None:
    """Input given, the process exits unread: its exit code decides -- 0 is
    a result, 3 an OpsCommandError -- never the closed pipe."""

    async def ok() -> Ran:
        return await run(
            ["true"], what="true", env=ENV, timeout_s=10, stdin=b"x" * 65536
        )

    async def three() -> Ran:
        return await run(
            ["sh", "-c", "exit 3"], what="sh", env=ENV, timeout_s=10, stdin=b"x" * 65536
        )

    assert under_uvloop(ok) == []
    failed = under_uvloop(three)
    assert len(failed) == ROUNDS
    assert all(f.startswith("OpsCommandError: sh: exit code 3") for f in failed)


@pytest.mark.usefixtures("slow_feed")
def test_sops_in_each_mode_under_uvloop(ops_side: OpsSide) -> None:
    """decrypt and encrypt (changed by DM-246: set and rotate are gone) -- the
    Panel's own functions, each
    process given time to end before its input is written."""
    places = ops_side.places
    panel = age_public_key(places.age_key.read_text())
    plain = b"schema: 1\nasked:\n  s:\n    K: stand-in-value-of-the-test-0001\n"

    async def all_modes() -> None:
        content = await encrypted(places, plain, [panel, ops_side.box_public])
        opened = await decrypted(places, content)
        assert b"stand-in-value-of-the-test-0001" in opened

    assert under_uvloop(all_modes) == []
    assert ops_passport.SOPS[0] == "sops"


@pytest.mark.usefixtures("slow_feed")
def test_git_through_the_repository_under_uvloop(ops_side: OpsSide) -> None:
    """The reads of the passport's page and of ``GET passport``: the head and
    the file at it (``git ls-remote``/``fetch``, ``ls-tree``, ``cat-file``)."""
    from app.ops.passport import passport_path
    from app.ops.repo import OpsRepo
    from tests.ops import SERVER

    async def read() -> None:
        repo = OpsRepo(ops_side.url, ops_side.places)
        head = await repo.head()
        assert head is not None
        found = await repo.file(head, passport_path(SERVER))
        assert found is not None

    assert under_uvloop(read) == []


@pytest.mark.usefixtures("slow_feed")
def test_a_hundred_passports_in_a_row_are_a_hundred_answers(
    ops_world: object, ops_side: OpsSide, migrated_db: str, redis_url: str
) -> None:
    """B: ``GET /agent/v1/passport`` on primer-ops' own reading path, the app
    under uvloop as on primer.team -- a hundred requests, a hundred 200, each
    the version the Panel holds."""
    from fastapi.testclient import TestClient

    from tests.conftest import FRONTEND
    from tests.fake_box import FakeBox
    from tests.people import World, access_app
    from tests.test_add_server import token_of
    from tests.test_connect import create

    assert isinstance(ops_world, World)
    from tests.ops import PASSPORT

    made = create(ops_world, PASSPORT.format(name="alpha-test-9"))
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert box.register(token_of(made)).status_code == 201
    app = access_app(
        migrated_db,
        redis_url,
        ops=(ops_side.url, ops_side.places),
        owner_age=ops_side.owner_public,
    )
    with TestClient(
        app, headers=FRONTEND, backend_options={"use_uvloop": True}
    ) as client:
        box.client = client
        codes = [box.send("GET", "/passport").status_code for _ in range(100)]
    assert codes == [200] * 100
