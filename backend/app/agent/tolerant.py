"""A box's report read by what the Panel knows of it (DM-293, the owner's word
of 13.12: tolerance, not strictness): a field of a newer machine the pinned
machine's model does not know is passed over -- the rest is read and shown as
before, without a release of the Panel for each release of the machine.

The model says itself what it does not know: its errors ``extra_forbidden``.
Each such key is taken out of a copy of the body, by the error's ``loc``, and
the body is read again -- until the model takes it, or refuses it for anything
else (that refusal stands, as before). A ``loc`` names the member of a tagged
union between the keys (``reason``/``command-failed``/``x``, measured on the
models of v0.1.24, again of v0.1.25, of v0.1.26, of v0.1.27 and of
v0.1.28): a step of a ``loc`` that is no key of the node it is at is that
member's tag, and is passed over.

What a box signed is checked on its own bytes, never on what is read here."""

import json

from pydantic import BaseModel, ValidationError

ROUNDS = 64
"""The most rounds of taking out: a body of more unknown keys than that is no
report of a machine."""


def _drop(data: object, loc: tuple[int | str, ...]) -> bool:
    """The key at ``loc`` taken out of ``data``; whether it was there."""
    node = data
    for at, step in enumerate(loc):
        last = at == len(loc) - 1
        if isinstance(node, dict):
            if step not in node:
                if last:
                    return False
                continue  # a tagged union's member between the keys
            if last:
                del node[step]
                return True
            node = node[step]
        elif isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            if last:
                return False
            node = node[step]
        else:
            return False
    return False


def read_known[M: BaseModel](model: type[M], body: bytes) -> M:
    """``body`` by ``model``, its keys unknown to the model passed over."""
    try:
        return model.model_validate_json(body)
    except ValidationError as error:
        first = error
    data = json.loads(body)
    for _ in range(ROUNDS):
        unknown = [e["loc"] for e in first.errors() if e["type"] == "extra_forbidden"]
        if not unknown:
            raise first  # refused for nothing unknown: it stands
        if not all(_drop(data, tuple(loc)) for loc in unknown):
            raise first
        try:
            return model.model_validate_json(json.dumps(data))
        except ValidationError as error:
            first = error
    raise first
