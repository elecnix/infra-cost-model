"""Every handler prices in the node's own region, never a built-in one (#171).

PR #171 removed `region="us-east-1"` defaults from the cost helpers, and
`test_no_region_default.py` inspects their signatures. A signature check
cannot see a handler that ignores the region it was given and writes a
literal into the call. This test prices every bundled example with each
regional node moved to a region no handler uses as a default, and asserts that
each catalog lookup names that region. A handler that reintroduces a
`us-east-1` literal queries `us-east-1` and fails here.
"""

import warnings
from pathlib import Path

import pytest
import yaml

from infra_cost_model.engine import CostEngine
from infra_cost_model.pricing.catalog import PricingCatalog

EXAMPLES = sorted((Path(__file__).resolve().parent.parent / "examples").glob("*.yaml"))
MOVED_TO = "ap-southeast-2"
# Regions that name no place: a global service prices in `global`.
NOT_A_PLACE = {"global"}


def _moved_model(path: Path) -> dict:
    model = yaml.safe_load(path.read_text())
    for node in model["nodes"].values():
        if node.get("region") == "us-east-1":
            node["region"] = MOVED_TO
    return model


def _has_regional_node(model: dict) -> bool:
    return any(n.get("region") == MOVED_TO for n in model["nodes"].values())


@pytest.fixture
def recorded_regions(monkeypatch):
    seen = []
    real_query = PricingCatalog.query

    def query(self, vendor, service, region, usage_metric, *args, **kwargs):
        seen.append((vendor, service, usage_metric, region))
        return real_query(self, vendor, service, region, usage_metric, *args, **kwargs)

    monkeypatch.setattr(PricingCatalog, "query", query)
    return seen


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_every_lookup_uses_the_node_region(path, seed_catalog, recorded_regions):
    model = _moved_model(path)
    expected = {n["region"] for n in model["nodes"].values()} | NOT_A_PLACE
    engine = CostEngine(model, catalog=seed_catalog, time_basis="monthly")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        engine.compute()
    assert recorded_regions, f"{path.name}: no catalog lookup was recorded"
    strays = sorted({entry for entry in recorded_regions if entry[3] not in expected})
    assert strays == [], (
        f"{path.name}: lookups in a region that no node names: {strays}")
    if _has_regional_node(model):
        assert any(entry[3] == MOVED_TO for entry in recorded_regions), (
            f"{path.name}: no lookup used the moved region {MOVED_TO}")
