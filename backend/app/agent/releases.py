"""The releases of the machine, from GitHub (DM-293, the owner's word of
13.12: a release of the machine is one action -- the servers take it from the
Panel, no release of the Panel for a line of a version).

The Panel asks GitHub's API, with no key, through the machine's proxy
(``HTTPS_PROXY``): the published releases of ``inzoddwetrust/primer`` -- no
draft, no prerelease -- tagged ``vX.Y.Z``, not below ``FIRST`` (the first with
``self-update``), in the order of their versions. It keeps them in Redis (a
cache, the owner's word on the gate), every ``EVERY`` by its background work
and when the form of "↑" opens and the list is older than ``FRESH``.

GitHub not answering is no refusal: the list kept stays, with the words of
why it is not fresh; none kept yet -- the release of the machine's wheel the
Panel is pinned at (``MACHINE_PIN``), alone. No list of releases in the code.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from packaging.version import InvalidVersion, Version

from app.agent.verbs import FIRST_SELF_UPDATE, MACHINE_PIN
from app.core.state import Core

FIRST = FIRST_SELF_UPDATE
API = "https://api.github.com/repos/inzoddwetrust/primer/releases?per_page=100"
KEY = "machine:releases"
EVERY = timedelta(minutes=10)
FRESH = timedelta(minutes=1)
TIMEOUT_S = 5.0


@dataclass(frozen=True)
class Releases:
    tags: tuple[str, ...]  # by version, the newest last
    at: datetime | None  # when GitHub gave them; None -- never
    said: str | None  # why they are not fresh; None -- they are
    asked: datetime | None = None  # when GitHub was asked last (answered or not)

    @property
    def newest(self) -> str:
        return self.tags[-1]


def _version(tag: str) -> Version | None:
    if not tag.startswith("v"):
        return None
    try:
        found = Version(tag[1:])
    except InvalidVersion:
        return None
    return found if str(found) == tag[1:] and len(found.release) == 3 else None


def ordered(tags: list[str]) -> tuple[str, ...]:
    """The tags of releases the Panel offers: ``vX.Y.Z``, not below ``FIRST``,
    each once, by version."""
    first = _version(FIRST)
    found = {tag: v for tag in tags if (v := _version(tag)) is not None}
    kept = [tag for tag, v in found.items() if first is None or v >= first]
    return tuple(sorted(kept, key=lambda tag: found[tag]))


def from_github(answer: object) -> tuple[str, ...]:
    """The published releases of GitHub's answer, ordered."""
    if not isinstance(answer, list):
        raise ValueError("GitHub's answer is no list of releases")
    tags = [
        str(item.get("tag_name"))
        for item in answer
        if isinstance(item, dict)
        and not item.get("draft")
        and not item.get("prerelease")
    ]
    return ordered(tags)


async def known(core: Core) -> Releases:
    """The releases kept; none kept -- the pinned one alone, never fresh."""
    raw = await core.redis.get(KEY)
    if raw:
        data = json.loads(raw)
        tags = ordered([str(t) for t in data.get("tags", [])])
        if tags:
            at, asked = data.get("at"), data.get("asked")
            return Releases(
                tags,
                datetime.fromisoformat(at) if at else None,
                data.get("said"),
                datetime.fromisoformat(asked) if asked else None,
            )
    return Releases((MACHINE_PIN,), None, "not asked of GitHub yet")


async def refresh(core: Core, older_than: timedelta | None = None) -> Releases:
    """Ask GitHub, when it was last asked longer than ``older_than`` ago (None
    -- always): a GitHub that does not answer is asked no oftener than that
    either (60 an hour with no key); keep what it gave, or the list kept with
    the words of why not."""
    known_list = await known(core)
    last = known_list.asked
    if (
        older_than is not None
        and last is not None
        and datetime.now(UTC) - last < older_than
    ):
        return known_list
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, trust_env=True) as client:
            answer = await client.get(
                API, headers={"Accept": "application/vnd.github+json"}
            )
            answer.raise_for_status()
            tags = from_github(answer.json())
        if not tags:
            raise ValueError("GitHub gave no release of the machine")
    except (httpx.HTTPError, ValueError) as error:
        said = f"GitHub did not answer: {type(error).__name__}: {error}"[:300]
        kept = Releases(known_list.tags, known_list.at, said, datetime.now(UTC))
    else:
        moment = datetime.now(UTC)
        kept = Releases(tags, moment, None, moment)
    await core.redis.set(
        KEY,
        json.dumps(
            {
                "tags": list(kept.tags),
                "at": kept.at.isoformat() if kept.at else None,
                "said": kept.said,
                "asked": kept.asked.isoformat() if kept.asked else None,
            }
        ),
    )
    return kept
