"""The backups' world of the tests (DM-228): the Panel of ``ops_world`` (its
age key, the owner's) with the backup server's double set in its settings,
and a box of a server of project A that makes backups."""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass

import httpx2
import pytest

import app.backups.sftp as sftp_module
from tests.failing import inner_app
from tests.fake_box import FakeBox
from tests.ops import OpsSide
from tests.people import World
from tests.sftp_double import Double
from tests.test_agent import registered

DB = b"PGDMP the dump of a database of the test\n" * 3000
VOLUME = b"a tar of a volume of the test\n" * 2000


@dataclass
class Backups:
    world: World
    side: OpsSide
    server: Double
    box: FakeBox
    box_server: object  # the id of the box's server


def files() -> dict[str, bytes]:
    return {"db-app.dump": DB, "volumes/uploads.tar": VOLUME}


def manifest(
    name: str = "alpha-test-1", made_at: str = "2026-12-08T10:00:00Z"
) -> dict[str, object]:
    """A manifest of the machine's form (``pridem/backup.py``), written out."""
    return {
        "schema": 1,
        "server": name,
        "role": "test",
        "made_at": made_at,
        "made_by": "pridem 0.1.19",
        "composition": {"pridem": "0.1.19"},
        "databases": [
            {
                "entry": "app",
                "stack": "alpha",
                "file": "db-app.dump",
                "bytes": len(DB),
                "sha256": hashlib.sha256(DB).hexdigest(),
                "toc": 12,
            }
        ],
        "volumes": [
            {
                "entry": "uploads",
                "volume": "alpha_uploads",
                "file": "volumes/uploads.tar",
                "bytes": len(VOLUME),
                "sha256": hashlib.sha256(VOLUME).hexdigest(),
                "files": 3,
            }
        ],
    }


def offer(
    box: FakeBox, run_id: str = "2026-12-08T10:00:00Z-ab01", **given: object
) -> httpx2.Response:  # changed by DM-249: the TestClient is httpx2's
    body = {"run_id": run_id, "manifest": {**manifest(), **given}}
    return box.send("POST", "/backups", json.loads(json.dumps(body)))


@pytest.fixture
def backups(
    ops_world: World,
    ops_side: OpsSide,
    backup_server: Double,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Backups]:
    core = inner_app(ops_world.client.app).state.core
    for name, value in (
        ("backup_host", backup_server.host),
        ("backup_port", backup_server.port),
        ("backup_user", backup_server.user),
        ("backup_host_key", backup_server.host_key),
    ):
        object.__setattr__(core.settings, name, value)
    monkeypatch.setattr(sftp_module, "KEY_FILE", backup_server.key_file)
    box = registered(ops_world)
    from tests.test_agent import server_of

    yield Backups(ops_world, ops_side, backup_server, box, server_of(ops_world, box))
