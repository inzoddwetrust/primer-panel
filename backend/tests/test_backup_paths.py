"""The Panel's routes for a box's backups (DM-228 FIX 3, FIX 4): nginx of the
machine takes a file of any size on ``/agent/v1/backups/`` -- and the offer on
``/agent/v1/backups`` exactly -- and passes it on as it
comes -- never on the Panel's disk, nginx's buffer neither -- while the rest of
the route ``api`` keeps its 1M (``MAX_UPLOAD_MB`` unchanged).

Read the way the machine reads it: ``primer.yaml`` by its loader, the path's
location by its own render of a route's paths (v0.1.21, DM-267)."""

from pathlib import Path

from pridem.stacks.routes import _paths
from pridem.stacks.schema import load_primer_yaml

PRIMER_YAML = Path(__file__).parents[2] / "primer.yaml"


def test_the_backups_take_any_size_as_a_stream_the_rest_keeps_its_limit() -> None:
    product = load_primer_yaml(PRIMER_YAML)
    assert product.host is not None
    api = product.host.routes["api"]
    assert api.max_body == "1M"
    located = {head: rest for head, *rest in _paths("api", api)}
    # changed by DM-228 FIX 4: the offer's exact address too -- the prefix
    # location answers its address without "/" by a 301 (nginx, proxy_pass);
    # changed by DM-317: a box's history, its exact address
    # (test_history_has_its_own_limit); changed by DM-312: a run's lines and
    # verdict, their prefix (test_probe_dm_312)
    assert {head.split()[-1] for head in located} == {
        "/api/v1/streams/",
        "/agent/v1/backups",
        "/agent/v1/backups/",
        "/agent/v1/history",
        "/agent/v1/runs/",
    }
    exact = next(v for h, v in located.items() if h.endswith("/agent/v1/backups"))
    exact_head = next(h for h in located if h.endswith("/agent/v1/backups"))
    backups = next(v for h, v in located.items() if h.endswith("/agent/v1/backups/"))
    streams = next(v for h, v in located.items() if h.endswith("/api/v1/streams/"))
    # the exact one is the machine's exact location (contract 3, 1.39)
    assert exact_head.split()[-2] == "="
    # (read timeout, buffering, max body): no timeout -- a slow box is no
    # cut (DM-267: 32 MiB in 72 s), no buffer, no limit; the same for both
    assert backups == [None, False, "0"]
    assert exact == [None, False, "0"]
    # the stream of a run's lines as it was: 120 s, no buffer, the route's limit
    assert streams == ["120s", False, None]
    for path in ("/agent/v1/backups", "/agent/v1/backups/"):
        knobs = api.paths[path]
        assert knobs.max_body == "0" and knobs.buffering is False, path
