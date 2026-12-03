"""A server's passport replaced by a new file (DM-244): its known secrets
stay and are not asked, its new ones are typed; another server's passport or
secrets are never taken; the version goes one up, the recipients stay.

The SQL of these tests carries the tests' own values only."""

from app.ops.passport import checked, recipients_of
from tests.ops import PASSPORT, SERVER, OpsSide
from tests.people import World, work
from tests.test_connect import TYPED, create
from tests.test_passport import server as moved

KNOWN = "stand-in-telegram-token-of-the-tests"  # the fixture's passport now
NEW_KEY = "comms.MAIL_RELAY_TOKEN"
NEW_VALUE = "typed-new-relay-token-0123456789"


def new_file(name: str = SERVER, extra: bool = True) -> str:
    """The passport anew: SECRET for a secret, one key more (the fixture's
    passport is the box's and the Panel's -- the box's key reads it here)."""
    text = PASSPORT.format(name=name).replace(KNOWN, "SECRET")
    if extra:
        text = text.replace(
            "    MAILGUN_API_KEY: primer-switched-off\n",
            "    MAILGUN_API_KEY: primer-switched-off\n    MAIL_RELAY_TOKEN: SECRET\n",
        )
    return text


def read(text: str) -> tuple[int, dict[str, str]]:
    """A decrypted passport's version and its comms secrets, as the machine's
    loader reads it."""
    data = checked(text.encode()).data
    version, asked = data["version"], data["asked"]
    assert isinstance(version, int) and isinstance(asked, dict)
    comms = asked["comms"]
    assert isinstance(comms, dict)
    return version, {str(k): str(v) for k, v in comms.items()}


def path(world: World, server: object, tail: str) -> str:
    return f"/api/v1/servers/{server}/passport/{tail}"


def test_a_new_passport_says_its_known_and_its_new_secrets(
    ops_world: World, ops_side: OpsSide
) -> None:
    server = moved(ops_world, SERVER, age=ops_side.box_public)
    said = ops_world.call(
        "super", "POST", path(ops_world, server, "file/check"), {"passport": new_file()}
    )
    assert isinstance(said, dict)
    assert said["problems"] == []
    assert said["known"] == ["comms.TELEGRAM_BOT_TOKEN"]
    assert said["secrets"] == [NEW_KEY]  # the switched-off one is not asked


def test_a_replaced_passport_keeps_the_known_and_takes_the_typed(
    ops_world: World, ops_side: OpsSide
) -> None:
    server = moved(ops_world, SERVER, age=ops_side.box_public)
    before = ops_side.raw(SERVER)
    version, _ = read(ops_side.opened(before, ops_side.box_key))
    made = ops_world.call(
        "super",
        "PUT",
        path(ops_world, server, "file"),
        {"passport": new_file(), "secrets": {NEW_KEY: NEW_VALUE}},
    )
    assert isinstance(made, dict) and made["version"] == version + 1
    work(ops_world)  # changed by DM-246: the copy follows in the background
    after = ops_side.raw(SERVER)
    version_after, comms = read(ops_side.opened(after, ops_side.box_key))
    assert comms["TELEGRAM_BOT_TOKEN"] == KNOWN
    assert comms["MAIL_RELAY_TOKEN"] == NEW_VALUE
    assert comms["MAILGUN_API_KEY"] == "primer-switched-off"
    assert "SECRET" not in ops_side.opened(after, ops_side.box_key)
    assert version_after == version + 1
    assert sorted(recipients_of(after)) == sorted(recipients_of(before))
    assert NEW_VALUE.encode() not in after


def test_a_replacement_is_refused_without_its_new_secret_or_for_another_server(
    ops_world: World, ops_side: OpsSide
) -> None:
    server = moved(ops_world, SERVER, age=ops_side.box_public)
    head = ops_side.head()
    for body, words in (
        ({"passport": new_file()}, f"secrets not given: {NEW_KEY}"),
        (
            {
                "passport": new_file(),
                "secrets": {
                    NEW_VALUE and NEW_KEY: NEW_VALUE,
                    "comms.TELEGRAM_BOT_TOKEN": "x" * 20,
                },
            },
            "no new secrets of the passport: comms.TELEGRAM_BOT_TOKEN",
        ),
        (
            {
                "passport": new_file(name="alpha-test-7"),
                "secrets": {NEW_KEY: NEW_VALUE},
            },
            "server.name [another-server]",
        ),
        (
            {"passport": new_file(), "secrets": {NEW_KEY: "short"}},
            "[R12.secret-length]",
        ),
    ):
        refused = ops_world.call(
            "super", "PUT", path(ops_world, server, "file"), body, expect=422
        )
        message = refused["error"]["message"]  # type: ignore[index]
        assert words in message, message
        assert "short" not in message.replace("secret-length", "")
    assert ops_side.head() == head
    # only who edits the passport replaces it
    ops_world.call(
        "staff_a",
        "PUT",
        path(ops_world, server, "file"),
        {"passport": new_file(), "secrets": {NEW_KEY: NEW_VALUE}},
        expect=403,
    )
    assert ops_side.head() == head


def test_a_secret_of_another_server_is_never_taken(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Another server of the project has the same key, its own value: the
    replaced passport keeps this server's value, the other's is nowhere."""
    other = PASSPORT.format(name="alpha-test-9")
    create(ops_world, other)  # its TELEGRAM_BOT_TOKEN is TYPED's
    server = moved(ops_world, SERVER, age=ops_side.box_public)
    ops_world.call(
        "super",
        "PUT",
        path(ops_world, server, "file"),
        {"passport": new_file(), "secrets": {NEW_KEY: NEW_VALUE}},
    )
    opened = ops_side.opened(ops_side.raw(SERVER), ops_side.box_key)
    assert KNOWN in opened
    assert TYPED["comms.TELEGRAM_BOT_TOKEN"] not in opened


def test_the_secrets_the_machine_found_missing_are_asked(
    ops_world: World, ops_side: OpsSide
) -> None:
    """DM-244, P3: a secret the product asks and the passport lacks -- the
    machine says it (``render_env``: ``missing``); the passport's screen says
    it, until the passport has it."""
    from tests.test_dm_229 import verdict

    server = moved(ops_world, SERVER, age=ops_side.box_public)
    verdict(
        ops_world,
        server,
        "2026-12-02T10:00:00Z-ab01",
        {
            "verb": "install",
            "result": "red",
            "finished": "2026-12-02T10:00:09Z",
            "steps": [
                {
                    "stack": "comms",
                    "name": "render_env",
                    "phase": "env",
                    "status": "failed",
                    "reason": {
                        "code": "missing",
                        "fields": ["asked.comms.ZOOM_SECRET", "params.comms.X"],
                    },
                }
            ],
        },
    )
    seen = ops_world.call("super", "GET", path(ops_world, server, ""))
    assert isinstance(seen, dict) and seen["missing"] == ["comms.ZOOM_SECRET"]
    # given in the Panel ("replace" of a secret), it is no longer said
    base = seen["base"]
    ops_world.call(
        "super",
        "PUT",
        path(ops_world, server, "secret"),
        {"base": base, "stack": "comms", "key": "ZOOM_SECRET", "value": "z" * 24},
    )
    again = ops_world.call("super", "GET", path(ops_world, server, ""))
    assert isinstance(again, dict) and again["missing"] == []


def test_the_new_file_s_word_is_first(ops_world: World, ops_side: OpsSide) -> None:
    """DM-244 FIX 2 / DM-246, B1: ``primer-switched-off`` in the new file stays
    switched off, whatever the server had; a path the new file has not goes;
    a secret the new file writes itself (not ``SECRET``) is typed again --
    the file's value is never taken; ``SECRET`` and known -- kept."""
    server = moved(ops_world, SERVER, age=ops_side.box_public)
    text = (
        PASSPORT.format(name=SERVER)
        .replace(KNOWN, "primer-switched-off")  # was set: now off
        .replace("    MAILGUN_API_KEY: primer-switched-off\n", "")  # gone
        + ""
    )
    text = text.replace(
        "asked:\n  comms:\n",
        "asked:\n  alpha:\n    ZOOM: written-in-the-file-0001\n  comms:\n",
    )
    said = ops_world.call(
        "super", "POST", path(ops_world, server, "file/check"), {"passport": text}
    )
    assert isinstance(said, dict)
    assert said["known"] == [] and said["secrets"] == ["alpha.ZOOM"]
    # a known secret the new file writes a value of itself: asked again --
    # the file's value is never taken, nor is the one the server had kept
    written = text.replace(
        "TELEGRAM_BOT_TOKEN: primer-switched-off", "TELEGRAM_BOT_TOKEN: written-0002"
    )
    again = ops_world.call(
        "super", "POST", path(ops_world, server, "file/check"), {"passport": written}
    )
    assert isinstance(again, dict)
    assert again["known"] == []
    assert sorted(again["secrets"]) == ["alpha.ZOOM", "comms.TELEGRAM_BOT_TOKEN"]
    ops_world.call(
        "super",
        "PUT",
        path(ops_world, server, "file"),
        {"passport": text, "secrets": {"alpha.ZOOM": "typed-zoom-0123456789"}},
    )
    work(ops_world)
    data = checked(ops_side.as_box(SERVER).encode()).data
    asked = data["asked"]
    assert isinstance(asked, dict)
    assert asked["comms"] == {"TELEGRAM_BOT_TOKEN": "primer-switched-off"}
    assert asked["alpha"] == {"ZOOM": "typed-zoom-0123456789"}
    assert "written-in-the-file-0001" not in ops_side.as_box(SERVER)
