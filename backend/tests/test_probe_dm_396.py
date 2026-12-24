"""The probes of DM-396: a start refused by its environment names the variable
and shows nothing of the settings.

pydantic puts ``input_value`` into the text of an error: the end of the whole
set of settings when a variable is missing, the value itself when it is wrong;
the traceback in the start's log is that text. ``hide_input_in_errors`` leaves
it out. Each probe has its pair: ``Shown``, the same settings but for that one
line, shows on the same input what ``Settings`` must not.

The set is in the order of the class's fields, whatever the order it is given
in, and ``model_validate`` reads the environment too: a secret is the last of
the set when no field after it is given, and every variable of the settings is
taken out of the environment first.
"""

import os
import traceback
from collections.abc import Callable, Mapping

import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict

from app.config import Settings
from tests.test_settings import GOOD

PLANTED = "invented-qzxv-0396-wkjy-7315-jqxz"
COMMS = "http://comms-comms-app:8000"


class Shown(Settings):
    """``Settings`` without the line the probes hold."""

    model_config = SettingsConfigDict(hide_input_in_errors=False)


def _names() -> set[str]:
    """Every name the settings are read by, in lower case: a field's own and
    its variable's."""
    found = set(Settings.model_fields)
    for field in Settings.model_fields.values():
        assert isinstance(field.validation_alias, str)
        found.add(field.validation_alias)
    return {name.lower() for name in found}


Refusal = Callable[[type[Settings], Mapping[str, str]], str]


@pytest.fixture(params=["environment", "mapping"])
def refusal(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Refusal:
    """The traceback of a start refused on ``given`` and nothing else."""
    for name in [name for name in os.environ if name.lower() in _names()]:
        monkeypatch.delenv(name)

    def refused(settings: type[Settings], given: Mapping[str, str]) -> str:
        with pytest.raises(ValidationError) as found, monkeypatch.context() as patch:
            if request.param == "mapping":
                settings.model_validate(dict(given))
            else:
                for name, value in given.items():
                    patch.setenv(name, value)
                settings()
        return "".join(traceback.format_exception(found.value))

    return refused


def _pieces(secret: str, text: str) -> list[str]:
    """The pieces of ``secret``, six signs each, ``text`` has."""
    pieces = [secret[at : at + 6] for at in range(len(secret) - 5)]
    return [piece for piece in pieces if piece in text]


@pytest.mark.parametrize(
    ("last", "missing"),
    [
        ("REDIS_URL", "SUPERADMIN_TELEGRAM_ID"),
        ("COMMS_SERVICE_TOKEN", "OPS_REPO"),
    ],
)
def test_probe_DM_396_a_missing_variable_shows_no_secret(
    refusal: Refusal, last: str, missing: str
) -> None:
    """Required variables are missing, the last of the set is a secret."""
    fields = [str(f.validation_alias) for f in Settings.model_fields.values()]
    whole = {**GOOD, "COMMS_API_URL": COMMS, last: PLANTED}
    upto = fields[: fields.index(last) + 1]
    given = {name: value for name, value in whole.items() if name in upto}
    said = refusal(Settings, given)
    assert missing in said.splitlines()
    assert "input_value" not in said
    assert _pieces(PLANTED, said) == []
    shown = refusal(Shown, given)
    assert "input_value" in shown and _pieces(PLANTED, shown)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SUPERADMIN_TELEGRAM_ID", PLANTED),
        ("OPS_REPO", f"https://x:{PLANTED}@github.com/o/primer-ops.git"),
        ("COMMS_API_URL", f"http://x:{PLANTED}@comms:8000/path"),
        ("REDIS_URL", ""),
    ],
)
def test_probe_DM_396_a_wrong_value_is_not_shown(
    refusal: Refusal, name: str, value: str
) -> None:
    """One variable is wrong or empty: its name and why, nothing of the value."""
    given = {**GOOD, name: value}
    said = refusal(Settings, given)
    assert name in said.splitlines()
    assert "input_value" not in said
    assert _pieces(PLANTED, said) == []
    shown = refusal(Shown, given)
    assert "input_value" in shown
    assert bool(_pieces(PLANTED, shown)) == bool(value)


@pytest.mark.parametrize(
    ("name", "value"), [("COMMS_API_URL", COMMS), ("COMMS_SERVICE_TOKEN", PLANTED)]
)
def test_probe_DM_396_half_of_comms_shows_no_settings(
    refusal: Refusal, name: str, value: str
) -> None:
    """One of comms' two variables: both names, nothing of the set. Every
    required variable is there by then, so the last of the set is no secret:
    the pair shows ``input_value``, no piece of one."""
    given = {**GOOD, name: value}
    said = refusal(Settings, given)
    assert "COMMS_API_URL and COMMS_SERVICE_TOKEN go together" in said
    assert "input_value" not in said
    assert "input_value" in refusal(Shown, given)
