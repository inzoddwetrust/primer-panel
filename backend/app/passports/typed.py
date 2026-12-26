"""A secret's value as a person typed it (DM-235, the dispatcher's word on the
gate 25.12): a key -- a value that begins with ``-----BEGIN `` -- is kept
with all its lines, the way a file of a key is read (OpenSSH 9.6 refuses one
with its lines glued, or with no line break at its end): the spaces and the
empty lines before it cut, ``CRLF`` (and a lone ``CR``) made ``LF``, a line
break added at its end when none is there. Any other value -- one line, a
JSON object (one with a key inside too) -- is kept byte for byte, as before:
a line break in a secret of the environment fails a roll-out
(``env-unsafe``, DM-378).

The one rule, where a person gives the value: ``PUT …/passport/secret`` (not
TLS: its own window, as before), and the ``secrets`` of a new server and of a
passport replaced -- their checks too. The passport from ``primer-ops`` and
from a box is kept as it comes (``app.passports.store.put`` takes it whole,
every value untouched). The screen keeps the same rule
(``frontend/src/secretValue.ts``)."""

KEY_START = "-----BEGIN "
_BEFORE = " \t\r\n"


def is_key(value: str) -> bool:
    """Whether the value is a key: it begins with ``-----BEGIN ``, after the
    spaces and empty lines before it."""
    return value.lstrip(_BEFORE).startswith(KEY_START)


def as_typed(value: str) -> str:
    """The value kept: a key with its lines (module docstring), anything else
    as it is."""
    if not is_key(value):
        return value
    text = value.lstrip(_BEFORE).replace("\r\n", "\n").replace("\r", "\n")
    return text if text.endswith("\n") else text + "\n"
