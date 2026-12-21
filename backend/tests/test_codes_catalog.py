"""The words of the machine's codes in the Panel (DM-238): the catalog of the
pinned machine -- its reasons, its incomplete entries and every step's codes
(``pridem.verbs.report.machine_catalog``) -- is exported to the frontend's
``texts/codes/en.json``. The machine names a code; the Panel says it.
Changed by DM-323: English alone -- no other language to keep in step.

Exported: every key but the renderers' own (``@...``), except the few the
Panel presents parameters with -- ``@at``, ``@empty``, ``@null:<name>``.

Changed by DM-241 (the live check of v0.1.5): and the name of every step of
the pinned machine for a person (``Step.title``), as ``step:<name>`` -- the
Panel keeps no list of steps of its own; a new step of a new machine comes
with its words."""

import json
import re
from pathlib import Path

import pridem.plan
import pridem.verbs  # noqa: F401 -- every step registers its codes
from pridem.steps.base import Step
from pridem.verbs.report import machine_catalog

CODES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "texts" / "codes"
KEPT = re.compile(r"^@(at|empty|null:[a-z_]+)$")
PARAM = re.compile(r"\{([a-z_]+)(?:![rs])?\}")
"""A parameter of a template, ``{name}`` or ``{name!r}`` (``str.format``)."""


def step_titles() -> dict[str, str]:
    """``step:<name>`` -> the step's title, for every step class of the machine
    that names itself (a step named by its instance has no name of its class)."""
    found: dict[str, str] = {}
    pending: list[type[Step]] = list(Step.__subclasses__())
    while pending:
        cls = pending.pop()
        pending.extend(cls.__subclasses__())
        name = cls.__dict__.get("name")
        if isinstance(name, str) and cls.title:
            found[f"step:{name}"] = cls.title
    return found


def exported() -> dict[str, str]:
    catalog = {**machine_catalog(), **step_titles()}
    return {
        key: catalog[key]
        for key in sorted(catalog)
        if not key.startswith("@") or KEPT.match(key)
    }


def read(language: str) -> dict[str, str]:
    data = json.loads((CODES / f"{language}.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return {str(key): str(value) for key, value in data.items()}


def test_the_english_codes_are_the_pinned_machine_s_catalog() -> None:
    assert read("en") == exported()


def test_english_and_russian_the_same_codes() -> None:
    """Changed by the owner's word 21.12 (the Panel in two languages; DM-323
    had left English alone): two catalogs, and the Russian one says every
    code of the English one -- no more, no less -- with the same parameters."""
    assert sorted(path.stem for path in CODES.glob("*.json")) == ["en", "ru"]
    english, russian = read("en"), read("ru")
    assert sorted(russian) == sorted(english)
    named = re.compile(r"\{[^{}]+\}")
    for code, text in english.items():
        assert sorted(set(named.findall(russian[code]))) == sorted(
            set(named.findall(text))
        ), code
