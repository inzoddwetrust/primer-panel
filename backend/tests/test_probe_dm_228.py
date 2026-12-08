"""Probes of DM-228 (the Panel's part): a backup through the Panel to the
backup server's double (a real SFTP of the test) and back; the resend of a
cut; a cut mid-file; a sha256 that does not hold; nothing in the clear on the
backup server; the restore of another server's backup of the project.

The SQL of these tests carries the tests' own values only."""
# ruff: noqa: S608

import hashlib
import json

from tests.backups_help import DB, Backups, files, manifest, offer
from tests.conftest import query_scalar
from tests.people import World
from tests.test_agent import registered

PUT = "/backups/{id}/files/{file}"


def send_all(state: Backups, backup_id: str, only: list[str] | None = None) -> None:
    for name, body in files().items():
        if only is not None and name not in only:
            continue
        answer = state.box.upload(
            PUT.format(id=backup_id, file=name.replace("/", "%2F")), body
        )
        assert answer.status_code == 204, answer.text


def test_probe_DM_228_a_backup_goes_through_the_panel_and_back(
    backups: Backups,
) -> None:
    """Offered, its files laid, done: complete and shown; the box of the
    server takes it back -- its manifest, its files decrypted, the bytes the
    box gave. The pair: before ``done`` the backup is not given."""
    made = offer(backups.box)
    assert made.status_code == 201, made.text
    backup_id = made.json()["backup_id"]
    assert made.json()["have"] == []
    send_all(backups, backup_id)
    early = backups.box.send("GET", f"/backups/{backup_id}/manifest")
    assert early.status_code == 404
    assert backups.box.send("POST", f"/backups/{backup_id}/done").status_code == 204
    got = backups.box.send("GET", f"/backups/{backup_id}/manifest")
    assert (
        got.status_code == 200 and got.json()["databases"][0]["file"] == "db-app.dump"
    )
    for name, body in files().items():
        back = backups.box.send(
            "GET", f"/backups/{backup_id}/files/{name.replace('/', '%2F')}"
        )
        assert back.status_code == 200, back.text
        assert back.content == body, name
    assert query_scalar(backups.world.url, "SELECT state FROM backups") == "complete"


def test_probe_DM_228_a_resend_sends_nothing_it_has(backups: Backups) -> None:
    """The same run offered again after a cut: the same backup, ``have``
    names the file laid whole -- the box sends only the rest."""
    first = offer(backups.box)
    backup_id = first.json()["backup_id"]
    send_all(backups, backup_id, only=["db-app.dump"])
    again = offer(backups.box)
    assert again.status_code == 200
    assert again.json() == {"backup_id": backup_id, "have": ["db-app.dump"]}
    refused = backups.box.send("POST", f"/backups/{backup_id}/done")
    assert refused.status_code == 409  # not every file: no backup
    send_all(backups, backup_id, only=["volumes/uploads.tar"])
    assert backups.box.send("POST", f"/backups/{backup_id}/done").status_code == 204


def test_probe_DM_228_a_cut_or_a_wrong_sha256_lays_nothing(backups: Backups) -> None:
    """A file cut short, longer than its manifest, or of another sha256: no
    file on the backup server, nothing ``.part``, not marked as had. The pair:
    the whole file is laid."""
    backup_id = offer(backups.box).json()["backup_id"]
    path = PUT.format(id=backup_id, file="db-app.dump")
    sha = hashlib.sha256(DB).hexdigest()
    for body in (DB[:1000], DB + b"x", DB[:-1] + b"Y"):
        answer = backups.box.upload(path, body, sha256=sha)
        assert answer.status_code in (400, 422), answer.text
    wrong = backups.box.upload(path, DB, sha256="0" * 64)
    assert wrong.status_code in (400, 422)
    laid = [p.name for p in backups.server.root.rglob("*") if p.is_file()]
    assert laid == ["authorized_keys"], laid
    again = offer(backups.box)
    assert again.json()["have"] == []
    assert backups.box.upload(path, DB).status_code == 204


def test_probe_DM_228_nothing_in_the_clear_on_the_backup_server(
    backups: Backups,
) -> None:
    backup_id = offer(backups.box).json()["backup_id"]
    send_all(backups, backup_id)
    assert backups.box.send("POST", f"/backups/{backup_id}/done").status_code == 204
    laid = [
        p
        for p in backups.server.root.rglob("*")
        if p.is_file() and ".ssh" not in p.parts
    ]
    assert sorted(p.name for p in laid) == [
        "db-app.dump",
        "manifest.json",
        "uploads.tar",
    ]
    for path in laid:
        text = path.read_bytes()
        assert text.startswith(b"age-encryption.org/v1"), path
        for plain in (b"PGDMP", b"a tar of a volume", b"alpha-test-1", b'"schema"'):
            assert plain not in text, (path, plain)
    assert (
        query_scalar(
            backups.world.url, f"SELECT place FROM backups WHERE id = '{backup_id}'"
        )
        == "a/alpha-test-1/2026-12-08T10-00-00Z"
    )


def test_probe_DM_228_another_server_of_the_project_restores_it(
    backups: Backups,
) -> None:
    """A move: a box of another server of the project takes the backup; a box
    of another project does not find it."""
    backup_id = offer(backups.box).json()["backup_id"]
    send_all(backups, backup_id)
    backups.box.send("POST", f"/backups/{backup_id}/done")
    other = registered(backups.world, name="alpha-test-2")
    got = other.send("GET", f"/backups/panel:{backup_id}/files/db-app.dump")
    assert got.status_code == 200 and got.content == DB
    foreign = registered(backups.world, name="beta-test-1", project="b")
    assert foreign.send("GET", f"/backups/{backup_id}/manifest").status_code == 404


def test_probe_DM_228_the_rule_of_keeping(backups: Backups) -> None:
    """7 days, 4 weeks, 3 months -- the newest of each; the rest taken off
    the backup server and marked pruned; a server's only backup stays."""
    import asyncio
    from datetime import UTC, datetime, timedelta

    from app.backups.keeping import kept, prune
    from tests.failing import inner_app

    now = datetime(2026, 12, 8, 12, tzinfo=UTC)
    made = [(f"b{n}", now - timedelta(days=n)) for n in range(120)]
    keep = kept(made, now)
    assert {f"b{n}" for n in range(7)} <= keep  # the 7 days
    assert len(keep) <= 7 + 4 + 3
    assert "b119" not in keep
    assert kept([("only", now - timedelta(days=400))], now) == {"only"}
    # through the account and the backup server: an old one goes, the only
    # one of another server stays
    ids = []
    for days, run in ((0, "r0"), (40, "r40"), (41, "r41")):
        stamp = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        answer = backups.box.send(
            "POST",
            "/backups",
            {"run_id": run, "manifest": {**manifest(made_at=stamp)}},
        )
        backup_id = answer.json()["backup_id"]
        send_all(backups, backup_id)
        assert backups.box.send("POST", f"/backups/{backup_id}/done").status_code == 204
        ids.append(backup_id)
    # a rule of one day only, so that the account's round takes the older two
    import app.backups.keeping as keeping

    for name, size in (("DAYS", 1), ("WEEKS", 0), ("MONTHS", 0)):
        setattr(keeping, name, size)
    try:
        core = inner_app(backups.world.client.app).state.core
        portal = backups.world.client.portal
        assert portal is not None
        gone = portal.call(prune, core, now)
    finally:
        keeping.DAYS, keeping.WEEKS, keeping.MONTHS = 7, 4, 3
    assert sorted(gone) == sorted(ids[1:])
    states = query_scalar(
        backups.world.url, "SELECT string_agg(state, ',' ORDER BY made_at) FROM backups"
    )
    assert states == "pruned,pruned,complete"
    assert len(list(backups.server.root.rglob("db-app.dump"))) == 1
    assert asyncio.iscoroutinefunction(prune)


def test_probe_DM_228_the_panel_s_own_copy(backups: Backups) -> None:
    """By the button: the Panel's database dumped, encrypted, laid in
    panel/<moment>/ beside its manifest; shown on the Panel's list; the owner's
    key opens it (a Panel lost with its key is restored by it)."""
    import subprocess

    made = backups.world.call("super", "POST", "/api/v1/panel/backups", expect=201)
    assert isinstance(made, dict)
    listed = backups.world.call("super", "GET", "/api/v1/panel/backups")
    assert isinstance(listed, dict) and [r["id"] for r in listed["own"]] == [made["id"]]
    dumps = list(backups.server.root.glob("panel/*/panel.dump"))
    assert len(dumps) == 1 and dumps[0].read_bytes().startswith(
        b"age-encryption.org/v1"
    )
    opened = subprocess.run(
        ["age", "-d", "-i", str(backups.side.owner_key), str(dumps[0])],
        capture_output=True,
        check=True,
    ).stdout
    assert opened.startswith(b"PGDMP")
    backups.world.call("admin_a", "POST", "/api/v1/panel/backups", expect=403)


def test_a_backup_laid_by_hand_is_taken_in_by_reread(backups: Backups) -> None:
    """The manual way: a backup on the backup server the account has not --
    its manifest of the machine's form, its files there -- taken in as
    complete; one of a server the Panel has not, or without its files, is not."""
    import subprocess

    from tests.failing import inner_app

    core = inner_app(backups.world.client.app).state.core
    panel_public = subprocess.run(
        ["age-keygen", "-y", str(core.ops.places.age_key)],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()
    place = backups.server.root / "a" / "alpha-test-1" / "by-hand"
    place.mkdir(parents=True)
    for name, body in [
        *files().items(),
        ("manifest.json", json.dumps(manifest()).encode()),
    ]:
        (place / name).parent.mkdir(parents=True, exist_ok=True)
        (place / name).write_bytes(
            subprocess.run(
                ["age", "-r", panel_public], input=body, capture_output=True, check=True
            ).stdout
        )
    taken = backups.world.call("super", "POST", "/api/v1/backups/reread")
    assert taken == {"taken": 1}
    again = backups.world.call("super", "POST", "/api/v1/backups/reread")
    assert again == {"taken": 0}
    listed = backups.world.call(
        "super", "GET", f"/api/v1/servers/{backups.box_server}/backups"
    )
    assert isinstance(listed, dict) and len(listed["own"]) == 1


def test_a_server_connected_with_a_backup_installs_with_its_restore(
    backups: Backups,
) -> None:
    """Installed with a backup's restore: the backup of the project chosen at the
    connection -- the first install the Panel queues puts it back; a backup
    of no such id is refused."""
    from tests.fake_box import FakeBox
    from tests.ops import PASSPORT
    from tests.test_add_server import token_of
    from tests.test_connect import TYPED

    backup_id = offer(backups.box).json()["backup_id"]
    send_all(backups, backup_id)
    backups.box.send("POST", f"/backups/{backup_id}/done")
    path = f"/api/v1/projects/{backups.world.projects['a']}/servers"
    body = {"passport": PASSPORT.format(name="alpha-test-9"), "secrets": TYPED}
    backups.world.call("super", "POST", path, {**body, "restore": "nosuch"}, expect=422)
    made = backups.world.call(
        "super", "POST", path, {**body, "restore": backup_id}, expect=201
    )
    assert isinstance(made, dict)
    box = FakeBox(backups.world.client, age_public=backups.side.box_public)
    assert box.register(token_of(made)).status_code == 201
    assert box.send("GET", "/passport").status_code == 200
    args = query_scalar(
        backups.world.url,
        "SELECT args::text FROM commands WHERE verb = 'install'",
    )
    assert json.loads(str(args)) == {"restore": f"panel:{backup_id}"}


def test_a_restore_gives_never_more_than_the_manifest(backups: Backups) -> None:
    """A file on the backup server longer than its manifest (laid otherwise):
    the box is given its manifest's size, not a byte more."""
    import subprocess

    from tests.failing import inner_app

    backup_id = offer(backups.box).json()["backup_id"]
    send_all(backups, backup_id)
    backups.box.send("POST", f"/backups/{backup_id}/done")
    core = inner_app(backups.world.client.app).state.core
    panel = subprocess.run(
        ["age-keygen", "-y", str(core.ops.places.age_key)],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()
    laid = next(backups.server.root.rglob("db-app.dump"))
    laid.write_bytes(
        subprocess.run(
            ["age", "-r", panel], input=DB + b"more", capture_output=True, check=True
        ).stdout
    )
    got = backups.box.send("GET", f"/backups/{backup_id}/files/db-app.dump")
    assert got.status_code == 200 and got.content == DB


def test_the_newest_stays_whatever_the_rule(monkeypatch: object) -> None:
    from datetime import UTC, datetime, timedelta

    import pytest

    import app.backups.keeping as keeping

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    for name in ("DAYS", "WEEKS", "MONTHS"):
        monkeypatch.setattr(keeping, name, 0)
    now = datetime(2026, 12, 8, tzinfo=UTC)
    made = [("old", now - timedelta(days=9)), ("new", now - timedelta(days=2))]
    assert keeping.kept(made, now) == {"new"}


def test_a_new_server_restores_no_backup_of_another_project(backups: Backups) -> None:
    from tests.ops import PASSPORT
    from tests.test_connect import TYPED

    foreign = registered(backups.world, name="beta-test-1", project="b")
    stamp = "2026-12-08T09:00:00Z"
    body = {
        "run_id": "r-b",
        "manifest": {**manifest(name="beta-test-1", made_at=stamp)},
    }
    backup_id = foreign.send("POST", "/backups", body).json()["backup_id"]
    for name, data in files().items():
        foreign.upload(PUT.format(id=backup_id, file=name.replace("/", "%2F")), data)
    assert foreign.send("POST", f"/backups/{backup_id}/done").status_code == 204
    path = f"/api/v1/projects/{backups.world.projects['a']}/servers"
    chosen = {
        "passport": PASSPORT.format(name="alpha-test-9"),
        "secrets": TYPED,
        "restore": backup_id,
    }
    backups.world.call("super", "POST", path, chosen, expect=422)


def test_a_backup_server_of_empty_values_is_not_set(world: World) -> None:
    """DM-228 fix: the compose file asks every variable of the backup server
    (${VAR:?}); the Panel takes empty values as "not set" -- a backup offered
    is answered 503 in words, the server's list says it. The pair: an empty
    port is the default one, no error of the settings."""
    from app.config import Settings
    from tests.conftest import settings_for

    box = registered(world)
    answer = offer(box)
    assert answer.status_code == 503
    assert "not set" in answer.json()["error"]["message"]
    sid = query_scalar(world.url, "SELECT id FROM servers")
    listed = world.call("super", "GET", f"/api/v1/servers/{sid}/backups")
    assert isinstance(listed, dict) and listed["store"] is False
    values = settings_for(world.url, "redis://127.0.0.1:6379/0").model_dump(
        by_alias=False
    )
    empty = Settings.model_validate(
        {
            **{k.upper(): v for k, v in values.items()},
            "DATABASE_URL": world.url,
            "REDIS_URL": "redis://127.0.0.1:6379/0",
            "BACKUP_HOST": "",
            "BACKUP_PORT": "",
        }
    )
    assert empty.backup_port == 22 and empty.backup_host == ""
