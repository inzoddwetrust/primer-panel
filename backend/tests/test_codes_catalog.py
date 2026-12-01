"""The words of the machine's codes in the Panel (DM-238): the catalog of the
pinned machine -- its reasons, its incomplete entries and every step's codes
(``pridem.verbs.report.machine_catalog``) -- is exported to the frontend's
``texts/codes/en.json``, and each other language is a file of the same keys
with the same parameters. The machine names a code; the Panel says it in the
person's language. A new code of a new pinned machine reddens the export
until it is in every language (the owner's rule: everything through i18n).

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


def differences(want: dict[str, str], have: dict[str, str]) -> list[str]:
    """Keys missing, keys extra, and keys whose parameters differ."""
    found = [f"missing {key}" for key in sorted(set(want) - set(have))]
    found += [f"extra {key}" for key in sorted(set(have) - set(want))]
    for key in sorted(set(want) & set(have)):
        if set(PARAM.findall(want[key])) != set(PARAM.findall(have[key])):
            found.append(f"parameters {key}")
    return found


def read(language: str) -> dict[str, str]:
    data = json.loads((CODES / f"{language}.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return {str(key): str(value) for key, value in data.items()}


def test_the_english_codes_are_the_pinned_machine_s_catalog() -> None:
    assert read("en") == exported()


def test_every_language_has_every_code_with_its_parameters() -> None:
    english = exported()
    languages = sorted(path.stem for path in CODES.glob("*.json"))
    assert "ru" in languages  # the pair: not an empty directory
    for language in languages:
        assert differences(english, read(language)) == [], language


def test_differences_find_a_missing_an_extra_and_a_parameter() -> None:
    """The check itself: planted faults are found, a clean pair is not."""
    want = {"a:x": "{key} is missing", "b:y": "done"}
    assert differences(want, dict(want)) == []
    assert differences(want, {"b:y": "done"}) == ["missing a:x"]
    assert differences(want, {**want, "c:z": "z"}) == ["extra c:z"]
    assert differences(want, {"a:x": "{name} нет", "b:y": "готово"}) == [
        "parameters a:x"
    ]
