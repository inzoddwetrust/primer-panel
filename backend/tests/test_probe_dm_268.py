"""Probes of DM-268: a new parameter of the passport, ``params.<stack>.<key>``
-- added by "Новый параметр" through the field's route with ``new``, checked
whole by the machine's loader, kept as a version; the same key a second time
is no new one.

The names are neutral (the owner's rule): the stack ``dep-a``, the key
``OPT_X``. The SQL of these tests carries the tests' own values only."""

import json

from tests.ops import OpsSide
from tests.people import World, work
from tests.test_passport import passer, read, server

FIELD = "/api/v1/servers/{sid}/passport/field"


def add(
    world: World,
    sid: object,
    base: int,
    path: list[str],
    value: object,
    who: str = "super",
    expect: int = 200,
) -> object:
    body = {"base": base, "path": path, "value": value, "new": True}
    return world.call(who, "PUT", FIELD.format(sid=sid), body, expect=expect)


def test_probe_DM_268_a_new_param_is_a_version_and_not_twice(
    ops_world: World, ops_side: OpsSide
) -> None:
    """A passport without ``params.dep-a`` at all: "Новый параметр" OPT_X = v
    -> the version one up, the machine's loader takes the passport with a
    stack of ``params`` it had not, the reading shows the field with v, the
    box reads it; the pair: the same key a second time -- 409, the version
    stays."""
    sid = server(ops_world, age=ops_side.box_public)
    fields = read(ops_world, sid)["fields"]
    assert isinstance(fields, list)
    assert not any(f["path"][:2] == ["params", "dep-a"] for f in fields)
    made = add(ops_world, sid, 7, ["params", "dep-a", "OPT_X"], "v")
    assert made == {"version": 8}
    after = read(ops_world, sid)
    assert after["state"] == "ready" and after["version"] == 8
    assert {"path": ["params", "dep-a", "OPT_X"], "value": "v"} in after["fields"]  # type: ignore[operator]
    work(ops_world)
    assert "OPT_X: v" in ops_side.as_box("alpha-test-1")
    refused = add(ops_world, sid, 8, ["params", "dep-a", "OPT_X"], "w", expect=409)
    assert "already" in json.dumps(refused)
    assert read(ops_world, sid)["version"] == 8


def test_a_new_param_is_of_the_machine_s_forms_only(
    ops_world: World, ops_side: OpsSide
) -> None:
    """Only ``params.<stack>.<key>``: a stack of ``Ident``, a key of
    ``EnvKey``, a string not empty; a value like a number stays a string;
    who may not edit the passport adds none."""
    sid = server(ops_world, age=ops_side.box_public)
    for path, value in (
        (["domains", "extra"], "x"),  # out of params
        (["params", "dep-a"], "x"),  # no key
        (["params", "dep-a", "OPT_X", "deeper"], "x"),
        (["params", "Dep A", "OPT_X"], "x"),  # a stack of no form
        (["params", "dep-a", "OPT X"], "x"),  # a key of no form
        (["params", "dep-a", "9OPT"], "x"),
        (["params", "dep-a", "OPT_X"], ""),  # empty
        (["params", "dep-a", "OPT_X"], 5),  # no string
    ):
        add(ops_world, sid, 7, path, value, expect=422)
    assert read(ops_world, sid)["version"] == 7
    # a path of three out of params: refused by the Panel's own words
    out = add(ops_world, sid, 7, ["policies", "gc", "OPT_X"], "x", expect=422)
    assert "params.<stack>.<key>" in json.dumps(out)
    add(ops_world, sid, 7, ["params", "dep-a", "OPT_N"], "8708750417")
    fields = read(ops_world, sid)["fields"]
    assert {"path": ["params", "dep-a", "OPT_N"], "value": "8708750417"} in fields  # type: ignore[operator]
    # the version of the screen outdated -- 409; without the permission -- 403
    add(ops_world, sid, 7, ["params", "dep-a", "OPT_Y"], "y", expect=409)
    add(ops_world, sid, 8, ["params", "dep-a", "OPT_Y"], "y", who="staff_a", expect=403)
    add(ops_world, sid, 8, ["params", "dep-a", "OPT_Y"], "y", who=passer(ops_world))
