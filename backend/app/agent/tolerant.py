"""A box's report read by what the Panel knows of it (DM-293, the owner's word
of 13.12: tolerance, not strictness): a field of a newer machine the pinned
machine's model does not know is passed over -- the rest is read and shown as
before, without a release of the Panel for each release of the machine.

The model says itself what it does not know: its errors ``extra_forbidden``.
Each such key is taken out of a copy of the body, by the error's ``loc``, and
the body is read again -- until the model takes it, or refuses it for anything
else (that refusal stands, as before). A ``loc`` names the member of a tagged
union between the keys (``reason``/``command-failed``/``x``, measured on the
models of v0.1.24, again of v0.1.25, of v0.1.26, of v0.1.27, of v0.1.28,
of v0.1.29 and of v0.1.30): a step of a ``loc`` that is no key of the node
it is at is that member's tag, and is passed over -- between a list and its
item too (``stacks``/``list[StackPart]``/``0``, measured on v0.1.29, DM-338).

Changed by DM-326 (the pin v0.1.29): the other way round too -- a key a
newer machine added, which a box of an older machine does not send, is read
as what its absence means there (``ADDED``): the box keeps its card when the
Panel's pin goes past its machine.

What a box signed is checked on its own bytes, never on what is read here."""

import json

from pydantic import BaseModel, ValidationError

ADDED: dict[str, object] = {"by_passport": False, "newest": None}
"""The keys the pinned machine's models require and an older machine does not
send, and what their absence means: v0.1.29's ``by_passport`` of a service
(DM-326, rule 20) -- before it no passport held a service's version;
v0.1.30's ``newest`` of a service (DM-326) -- not known."""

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
        elif isinstance(node, list) and isinstance(step, str) and not last:
            continue  # DM-338: a union's member between a list and its item
        elif isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            if last:
                return False
            node = node[step]
        else:
            return False
    return False


def _add(data: object, loc: tuple[int | str, ...]) -> bool:
    """The key of ``ADDED`` at ``loc``, absent, put with its meaning."""
    key = loc[-1] if loc else None
    if not isinstance(key, str) or key not in ADDED:
        return False
    node = data
    for step in loc[:-1]:
        if isinstance(node, list):
            if isinstance(step, str):
                continue  # a union's member between the list and its item
            if not 0 <= step < len(node):
                return False
            node = node[step]
        elif isinstance(node, dict):
            # a step that is no key: a tagged union's member between the keys
            node = node.get(step, node)
        else:
            return False
    if not isinstance(node, dict) or key in node:
        return False
    node[key] = ADDED[key]
    return True


def read_known[M: BaseModel](model: type[M], body: bytes) -> M:
    """``body`` by ``model``, its keys unknown to the model passed over."""
    try:
        return model.model_validate_json(body)
    except ValidationError as error:
        first = error
    return _rounds(model, json.loads(body), first)


def known_of[M: BaseModel](model: type[M], data: object) -> M:
    """``data`` -- a body read already, as the base keeps it -- by ``model``
    as ``read_known`` reads a body."""
    try:
        return model.model_validate(data)
    except ValidationError as error:
        first = error
    return _rounds(model, json.loads(json.dumps(data)), first)


def _rounds[M: BaseModel](model: type[M], data: object, first: ValidationError) -> M:
    for _ in range(ROUNDS):
        unknown = [e["loc"] for e in first.errors() if e["type"] == "extra_forbidden"]
        # DM-338: an explicit null the model forbids names its keys at the
        # object's ``loc`` -- a newer field said null (v0.1.30's ``warnings``),
        # taken out as unknown; a known one taken out is omitted, as the
        # machine's own rule says a null is ("omit the key instead")
        unknown += [
            (*e["loc"], key)
            for e in first.errors()
            if e["type"] == "null_forbidden"
            for key in str((e.get("ctx") or {}).get("keys", "")).split(", ")
            if key
        ]
        absent = [e["loc"] for e in first.errors() if e["type"] == "missing"]
        if not unknown and not absent:
            raise first  # refused for nothing unknown: it stands
        if not all(_drop(data, tuple(loc)) for loc in unknown):
            raise first
        if not all(_add(data, tuple(loc)) for loc in absent):
            raise first
        try:
            return model.model_validate_json(json.dumps(data))
        except ValidationError as error:
            first = error
    raise first
