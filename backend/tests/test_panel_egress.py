"""The Panel's way out (DM-293 fix): its container reaches GitHub's API for
the machine's releases -- ``api.github.com`` in its ``egress``, and the
pinned machine agrees it for ``primer-panel`` (its ``LISTING``): no host of
the Panel's ``egress`` is unlisted.

Read the way the machine reads it: ``primer.yaml`` by its loader, the
agreement by its own ``unlisted``. On v0.1.24 the same file is unlisted
``api.github.com`` (``pridem check``: "api.github.com of egress are not in the
list agreed with Primer for primer-panel" -- measured, on the machine of
that release)."""

from pathlib import Path

from pridem.stacks.egress import unlisted
from pridem.stacks.schema import Product, load_primer_yaml

PRIMER_YAML = Path(__file__).parents[2] / "primer.yaml"


def test_probe_DM_293_the_panel_goes_out_to_github() -> None:
    product = load_primer_yaml(PRIMER_YAML)
    assert isinstance(product, Product)
    assert "api.github.com" in product.egress
    assert unlisted(product) == []
