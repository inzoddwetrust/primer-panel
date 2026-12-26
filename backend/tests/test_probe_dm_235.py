"""DM-235, delivery 1: a key typed in the Panel reaches the passport whole --
a value that begins with ``-----BEGIN `` keeps its lines, ``LF`` and a line
break at its end -- from each place a person gives a secret: a secret's
window (``PUT …/passport/secret``), a new server (``secrets``), a passport
replaced (``secrets``). Any other value -- one line, a JSON object with a key
inside, TLS -- byte for byte as before, and a passport changed elsewhere
keeps its secrets as they lie. "Check the key" on the card: who may press it
is the answer's.

The keys here are made by the test or made up; none is anybody's."""
# ruff: noqa: S608

import subprocess
import uuid
from pathlib import Path

import yaml

from app.ops.router import SecretIn
from tests.conftest import execute
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World, work
from tests.test_key_wait import KEY, RUN, notice, waiting_run
from tests.test_passport import put_field, put_secret, read
from tests.test_passport import server as moved
from tests.test_replace import NEW_KEY, new_file, path
from tests.test_replace import read as read_comms

TOKEN = "comms.TELEGRAM_BOT_TOKEN"  # noqa: S105 -- a path, no value
MADE_UP = (
    "-----BEGIN OPENSSH PRIVATE KEY-----\n"
    "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n"
    "QyNTUxOQAAACBtYWRlLXVwLWtleS1vZi10aGUtdGVzdHMtb25seS0wMQAAAJgAAAAAAAAA\n"
    "-----END OPENSSH PRIVATE KEY-----\n"
)
"""A key's form, made up: its lines as a file holds them."""
PEM = (
    "-----BEGIN PRIVATE KEY-----\n"
    "bWFkZS11cC1wZW0tb2YtdGhlLXRlc3Rz\n"
    "-----END PRIVATE KEY-----\n"
)


def as_pasted(text: str) -> str:
    """As a browser on another system sends it: CRLF, no line break at its
    end, an empty line before."""
    return "\r\n  \r\n" + text.rstrip("\n").replace("\n", "\r\n")


def kept(world: World, side: OpsSide, name: str = SERVER) -> dict[str, str]:
    """The comms secrets of the passport as the box reads it."""
    work(world)
    return read_comms(side.as_box(name))[1]


def base_of(world: World, server_id: uuid.UUID) -> object:
    return read(world, server_id)["base"]


def test_probe_DM_235_a_key_kept_whole(ops_world: World, ops_side: OpsSide) -> None:
    """Each of the three places: a key pasted with CRLF, an empty line before
    and no line break at its end is kept with LF and one at its end."""
    server_id = moved(ops_world, SERVER, age=ops_side.box_public)
    # the window of a secret
    put_secret(
        ops_world,
        server_id,
        base_of(ops_world, server_id),
        as_pasted(MADE_UP),
        stack="comms",
        key="TELEGRAM_BOT_TOKEN",
    )
    assert kept(ops_world, ops_side)["TELEGRAM_BOT_TOKEN"] == MADE_UP
    # a passport replaced: its new secret
    ops_world.call(
        "super",
        "PUT",
        path(ops_world, server_id, "file"),
        {"passport": new_file(), "secrets": {NEW_KEY: as_pasted(PEM)}},
    )
    assert kept(ops_world, ops_side)["MAIL_RELAY_TOKEN"] == PEM
    # a new server: its secrets, in the file the owner opens
    name = "alpha-test-4"
    ops_world.call(
        "super",
        "POST",
        f"/api/v1/projects/{ops_world.projects['a']}/servers",
        {
            "passport": PASSPORT.format(name=name),
            "secrets": {TOKEN: as_pasted(MADE_UP)},
        },
        expect=201,
    )
    work(ops_world)
    opened = ops_side.opened(ops_side.raw(name), ops_side.owner_key)
    assert read_comms(opened)[1]["TELEGRAM_BOT_TOKEN"] == MADE_UP


def test_probe_DM_235_other_secrets_as_today(
    ops_world: World, ops_side: OpsSide
) -> None:
    """One line -- its line break too, as the API takes it --, a JSON object
    in lines with a key inside, and TLS: byte for byte. A passport whose key
    lies with no line break at its end, its domain changed: the key as it
    lay."""
    server_id = moved(ops_world, SERVER, age=ops_side.box_public)
    given = {
        "one line": "typed-token-0123456789\n",
        "a JSON object with a key inside": (
            '{\r\n  "type": "service_account",\n  "private_key": '
            '"-----BEGIN PRIVATE KEY-----\\nbWFkZS11cA==\\n'
            '-----END PRIVATE KEY-----\\n"\n}'
        ),
        "an indented JSON object": '  {"private_key": "-----BEGIN X"}',
    }
    for value in given.values():
        put_secret(
            ops_world,
            server_id,
            base_of(ops_world, server_id),
            value,
            stack="comms",
            key="TELEGRAM_BOT_TOKEN",
        )
        assert kept(ops_world, ops_side)["TELEGRAM_BOT_TOKEN"] == value
    # TLS: its own window, as before -- the value the route takes, untouched
    # (a pair of TLS the loader passes is more than this probe needs)
    asked = SecretIn(base=1, tls="key", value=as_pasted(PEM))
    assert asked.value == as_pasted(PEM)
    assert SecretIn(base=1, stack="s", key="K", value=as_pasted(PEM)).value == PEM
    # a key that lies with no line break at its end, the domain changed
    other = "alpha-test-3"
    lying = MADE_UP.rstrip("\n")
    text = PASSPORT.format(name=other)
    data = yaml.safe_load(text)
    data["asked"]["comms"]["TELEGRAM_BOT_TOKEN"] = lying
    ops_side.put(other, ops_side.encrypt(yaml.safe_dump(data, sort_keys=False)))
    lies = moved(ops_world, other, age=ops_side.box_public)
    assert kept(ops_world, ops_side, other)["TELEGRAM_BOT_TOKEN"] == lying
    put_field(
        ops_world,
        lies,
        base_of(ops_world, lies),
        ["domains", "frontend"],
        "test2.alpha.example",
    )
    assert kept(ops_world, ops_side, other)["TELEGRAM_BOT_TOKEN"] == lying


def test_probe_DM_235_the_key_reads_from_the_file(
    ops_world: World, ops_side: OpsSide, tmp_path: Path
) -> None:
    """A key of OpenSSH, sent as the field sends a paste (CRLF, no line break
    at its end): decrypted out of the passport the box takes, ``ssh-keygen
    -y`` reads it. The pair: the same key glued in one line is not read."""
    made = tmp_path / "made"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "made", "-f", str(made)],
        check=True,
    )
    key = made.read_text()
    public = made.with_suffix(".pub").read_text().split()[1]
    server_id = moved(ops_world, SERVER, age=ops_side.box_public)
    put_secret(
        ops_world,
        server_id,
        base_of(ops_world, server_id),
        as_pasted(key),
        stack="comms",
        key="TELEGRAM_BOT_TOKEN",
    )
    file = tmp_path / "from-the-passport"
    file.write_text(kept(ops_world, ops_side)["TELEGRAM_BOT_TOKEN"])
    file.chmod(0o600)
    said = subprocess.run(
        ["ssh-keygen", "-y", "-f", str(file)], capture_output=True, text=True
    )
    assert said.returncode == 0, said.stderr
    assert said.stdout.split()[1] == public
    glued = tmp_path / "glued"
    glued.write_text(key.replace("\n", ""))
    glued.chmod(0o600)
    refused = subprocess.run(
        ["ssh-keygen", "-y", "-f", str(glued)], capture_output=True, text=True
    )
    assert refused.returncode != 0


def test_probe_DM_235_the_card_says_who_may_look(world: World) -> None:
    """The card's answer of a wait says whether the person may press "Check
    the key": one with the permission ``deploy`` of the role -- yes; one
    without it, or a member with no permission at all -- no. The run's page
    says the same of the same run."""
    target = waiting_run(world, notice(2, wait_s=None))
    world.staff("super", "a", "outsider", ["seeds"])
    world.person("bare_a", 7000000888)
    world.join("bare_a", world.invite("super", "a", []))
    for who, may in (("admin_a", True), ("outsider", False), ("bare_a", False)):
        found = world.call(who, "GET", f"/api/v1/servers/{target}/key-wait")
        assert isinstance(found, dict)
        assert (found["key"], found["can_key_look"]) == (KEY, may)
        page = world.call(who, "GET", f"/api/v1/servers/{target}/runs/{RUN}")
        assert isinstance(page, dict) and page["can_key_look"] is may
    execute(world.url, f"UPDATE runs SET ended_at = now() WHERE run_id = '{RUN}'")
    assert world.call("admin_a", "GET", f"/api/v1/servers/{target}/key-wait") is None
