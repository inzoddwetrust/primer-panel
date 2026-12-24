"""Probes of DM-398: the Panel on comms v4.6.2 -- "Allow" pressed twice keeps
the connection -- and the texts the door of the AI clients cannot do without.

The Panel's texts lie in its own profile (``comms-profile/templates/``): with
a text of the page missing in a language of the instance, comms does not
start. ``comms validate --profile`` of the CI refuses a sheet that lacks a
text; a language with no sheet at all it takes as good, so the languages here
are those ``primer.yaml`` declares, never the files that happen to be there."""

import re
from pathlib import Path

import yaml
from pridem.stacks.lock import check_lock, load_primer_lock
from pridem.stacks.schema import Product, load_primer_yaml

REPO = Path(__file__).resolve().parents[2]
PROFILE = REPO / "comms-profile"
CONSENT = ("consent_heading", "consent_allow", "consent_deny")
"""What the consent says and its two buttons, written out (comms v4.6.2,
``app/profile/oauth.py``)."""


def _product() -> Product:
    product = load_primer_yaml(REPO / "primer.yaml")
    assert isinstance(product, Product)
    return product


def test_probe_DM_398_comms_in_the_lock() -> None:
    """comms v4.6.2 in the lock at the tag's commit, written out; the README's
    line of ``primer.lock`` names the tag of the lock. The pair: the range of
    ``primer.yaml`` holds it."""
    lock = load_primer_lock(REPO / "primer.lock")
    comms = lock.dependencies["comms"]
    assert (comms.version, comms.tag, comms.commit) == (
        "4.6.2",
        "v4.6.2",
        "340d67d668520cf83ef8d0250282c29570454f7e",
    )
    said = re.findall(
        r"^- `primer\.lock` -- the exact comms: `([^`]+)`",
        (REPO / "README.md").read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert said == [comms.tag]
    assert check_lock(_product(), lock) == []


def test_probe_DM_398_the_consent_has_its_words() -> None:
    """In every language ``primer.yaml`` declares there is a sheet, and in it
    words for the consent, for its two buttons and for every right of
    ``types.yaml``: a new right or a new language without its texts is red.
    The pair: there are languages and rights to ask for."""
    languages = _product().languages
    types = yaml.safe_load((PROFILE / "types.yaml").read_text(encoding="utf-8"))
    rights = types["oauth"]["scopes"]
    assert languages and rights
    missing: list[str] = []
    for language in languages:
        sheet = PROFILE / "templates" / f"{language}.yaml"
        if not sheet.is_file():
            missing.append(f"{language}: no sheet")
            continue
        texts = yaml.safe_load(sheet.read_text(encoding="utf-8"))["oauth"]
        said = {key: texts.get(key) for key in CONSENT}
        scopes = texts.get("scopes") or {}
        said |= {f"scopes.{right}": scopes.get(right) for right in rights}
        missing += [
            f"{language}: {key}"
            for key, text in said.items()
            if not isinstance(text, str) or not text.strip()
        ]
    assert missing == []
