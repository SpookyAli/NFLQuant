import pytest

from nfl_quant.models.spread_home_margin_champion import definitions as d


def test_frozen_identities():
    assert d.CHAMPION_CONTRACT_VERSION == "spread_home_margin_champion_v1"
    assert d.ACTIVE_MODEL_VERSION == "spread_home_margin_ridge_elo_v1"
    assert d.ROLLBACK_MODEL_VERSION == "spread_home_margin_ridge_v1"
    assert d.ACTIVE_MODEL_VERSION != d.ROLLBACK_MODEL_VERSION
    assert d.ACTIVE_MODEL_VERSION == d.elo.MODEL_VERSION
    assert d.ROLLBACK_MODEL_VERSION == d.ridge.SPREAD_HOME_MARGIN_BASELINE_VERSION
    d.validate_contract()


@pytest.mark.parametrize(
    "package,field", [(d.elo, "MODEL_VERSION"), (d.ridge, "SPREAD_HOME_MARGIN_BASELINE_VERSION")]
)
def test_package_drift_fails(monkeypatch, package, field):
    monkeypatch.setattr(package, field, "drift")
    with pytest.raises(ValueError, match="identity drift"):
        d.validate_contract()


def test_active_rollback_must_differ(monkeypatch):
    monkeypatch.setattr(d, "ROLLBACK_MODEL_VERSION", d.ACTIVE_MODEL_VERSION)
    with pytest.raises(ValueError, match="must differ"):
        d.validate_contract()
