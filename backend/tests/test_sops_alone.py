"""Every call of sops in the Panel stands alone (the fix of DM-244, as a
class): no ``.sops.yaml`` -- of primer-ops' clone, of the directory the Panel
runs in, of any directory above the file -- chooses the recipients or refuses
the file; sops reads the plain text from its own stdin, no path opened for it
(``/dev/stdin`` -- sops' exit code 2 on primer.team). Each call is tried with a
``.sops.yaml`` in every such place, its rules naming a stranger's key.

And a failure of sops is said in its own words, not as a 500 the page reads
as "no connection"; every 500 of the API carries CORS's headers."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ops import passport as ops_passport
from tests.conftest import FRONTEND, FRONTEND_ORIGIN
from tests.fake_box import FakeBox
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World
from tests.test_connect import TYPED, create
from tests.test_replace import NEW_KEY, NEW_VALUE, new_file


def rules_for_a_stranger(where: Path) -> None:
    """A ``.sops.yaml`` whose rules would choose another key, or refuse."""
    key = where / "stranger.key"
    subprocess.run(["age-keygen", "-o", str(key)], capture_output=True, check=True)
    stranger = subprocess.run(
        ["age-keygen", "-y", str(key)], capture_output=True, check=True, text=True
    ).stdout.strip()
    (where / ".sops.yaml").write_text(
        f"creation_rules:\n  - path_regex: never-this\\.yaml$\n    age: {stranger}\n"
    )


@pytest.fixture
def sops_configs(
    ops_side: OpsSide, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``.sops.yaml`` in primer-ops' clone, in the Panel's places, and where the
    Panel runs -- each a trap for a call of sops that reads one."""
    for where in (ops_side.places.home, tmp_path):
        where.mkdir(parents=True, exist_ok=True)
        rules_for_a_stranger(where)
    for clone in ops_side.places.home.rglob(".git"):
        rules_for_a_stranger(clone.parent)
    monkeypatch.chdir(tmp_path)


def test_every_call_of_sops_carries_no_configuration_and_no_path_of_stdin() -> None:
    """The class by its form: each call of sops begins with ``SOPS`` (its
    configuration given, none) and names no ``/dev/stdin``."""
    text = Path(ops_passport.__file__).read_text()
    assert ops_passport.SOPS == ("sops", "--config", "/dev/null")
    # changed by DM-246: decrypt and encrypt -- set and rotate are gone with
    # the edits of primer-ops' files
    assert text.count("*SOPS,") == 2
    assert '"sops",' not in text.replace('SOPS = ("sops",', "")
    assert "/dev/stdin" not in text.replace("/dev/stdin is", "")


def test_a_server_is_made_its_passport_read_set_replaced_and_given_a_box_key(
    ops_world: World, ops_side: OpsSide, sops_configs: None
) -> None:
    """Changed by DM-246: sops is the background work's and "refresh from the
    store"'s -- decrypt (the move, the comparison), encrypt (the box's file,
    for the owner, the box) -- all with the traps set."""
    from tests.people import work
    from tests.test_add_server import token_of
    from tests.test_passport import server as moved

    made = create(ops_world, PASSPORT.format(name="alpha-test-9"))
    assert made["state"] == "waiting"
    work(ops_world)  # encrypt: the copy, for the Panel and the owner
    opened = ops_side.opened(ops_side.raw("alpha-test-9"), ops_side.owner_key)
    assert TYPED["comms.TELEGRAM_BOT_TOKEN"] in opened
    box = FakeBox(ops_world.client, age_public=ops_side.box_public)
    assert box.register(token_of(made)).status_code == 201
    assert box.send("GET", "/passport").status_code == 200  # encrypt: the box's
    server = moved(ops_world, SERVER, age=ops_side.box_public)  # decrypt: the move
    seen = ops_world.call("super", "GET", f"/api/v1/servers/{server}/passport")
    assert isinstance(seen, dict) and seen["state"] == "ready"
    ops_world.call(
        "super",
        "PUT",
        f"/api/v1/servers/{server}/passport/file",
        {"passport": new_file(), "secrets": {NEW_KEY: NEW_VALUE}},
    )
    work(ops_world)
    assert NEW_VALUE in ops_side.as_box(SERVER)
    compared = ops_world.call(  # decrypt: the comparison with primer-ops
        "super", "GET", f"/api/v1/servers/{server}/passport/store"
    )
    assert isinstance(compared, dict) and compared["same"] is True


def test_a_refusal_of_sops_is_said_in_its_words_and_breaks_nothing(
    ops_world: World, ops_side: OpsSide, monkeypatch: pytest.MonkeyPatch
) -> None:
    """sops refuses (a stand-in that exits 2 with its words). Changed by
    DM-246: an edit is kept all the same (no sops on its way); the copy says
    it is behind with sops' words; "refresh from the store" answers 503
    ``encryption`` with them -- not a 500."""
    from tests.people import work
    from tests.test_passport import server as moved

    server = moved(ops_world, SERVER, age=ops_side.box_public)
    bin_dir = ops_side.places.home / "fake-bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    fake = bin_dir / "sops"
    fake.write_text(
        "#!/bin/sh\n"
        "echo 'Error reading file: open /dev/stdin: permission denied' >&2\n"
        "exit 2\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/local/bin:/usr/bin:/bin")
    edited = ops_world.call(
        "super",
        "PUT",
        f"/api/v1/servers/{server}/passport/field",
        {"base": 7, "path": ["domains", "api"], "value": "a.example"},
    )
    assert isinstance(edited, dict) and edited["version"] == 8
    work(ops_world)
    seen = ops_world.call("super", "GET", f"/api/v1/servers/{server}/passport")
    assert isinstance(seen, dict)
    copy = seen["copy"]
    assert isinstance(copy, dict) and copy["behind"] is True
    assert "permission denied" in str(copy["error"])
    answer = ops_world.call(
        "super", "GET", f"/api/v1/servers/{server}/passport/store", expect=503
    )
    assert isinstance(answer, dict)
    assert answer["error"]["class"] == "encryption"
    assert "permission denied" in answer["error"]["message"]


def test_a_500_of_the_api_carries_cors_and_the_one_form(
    migrated_db: str, redis_url: str
) -> None:
    """An error no handler answers -- the 500 is answered inside CORS: the
    page reads the Panel's failure, not "no connection"."""
    from tests.failing import inner_app
    from tests.people import access_app

    app = access_app(migrated_db, redis_url)

    @inner_app(app).get("/probe/failing-here")
    async def failing() -> None:
        raise RuntimeError("a request the application fails")

    with TestClient(app, raise_server_exceptions=False) as client:
        answer = client.get("/probe/failing-here", headers=FRONTEND)
    assert answer.status_code == 500
    assert answer.json()["error"]["class"] == "internal"
    assert answer.headers.get("access-control-allow-origin") == FRONTEND_ORIGIN
